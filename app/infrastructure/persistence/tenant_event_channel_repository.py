from sqlalchemy import select,insert,update,and_,func
from app.domain import tenant_event_channels as rules
from app.domain.values import new_id,now
from app.infrastructure.persistence.tenant_channel_repository import SqlTenantChannels
from app.infrastructure.persistence.tenant_event_channel_tables import policies,intents,attempts,receipts,consents
from app.infrastructure.persistence.tenant_notification_tables import notifications as notices
from app.infrastructure.persistence.tenant_tables import tenant_memberships as members,tenant_ownerships as owners
from app.infrastructure.persistence.tables import users,user_phones,phone_verifications

class SqlTenantEventChannels(SqlTenantChannels):
    intents=intents
    attempts=attempts
    consents=consents

    def policy(self,tx,tid,category,channel):
        row=tx.execute(select(policies).where(policies.c.tenant_id==tid,policies.c.category==category,policies.c.channel==channel)).mappings().first()
        return dict(row) if row else dict(tenant_id=tid,category=category,channel=channel,revision=0,enabled=False,provider_ref=None,template_ref=None,generation=None)

    def configuration(self,tx,tid,category,channel,body):
        previous=self.policy(tx,tid,category,channel);rules.same(previous['revision'],body['revision'])
        if previous['revision'] and all(previous[k]==body[k] for k in ('enabled','provider_ref','template_ref')):return self.public_policy(previous)
        row=dict(tenant_id=tid,category=category,channel=channel,**body,generation=new_id());row['revision']+=1
        from app.infrastructure.persistence.tenant_chat_repository import SqlTenantChat
        tx.execute(SqlTenantChat()._insert(tx,policies).values(**row).on_conflict_do_update(index_elements=['tenant_id','category','channel'],set_=row))
        self.cancel_intents(tx,[intents.c.tenant_id==tid,intents.c.category==category,intents.c.channel==channel])
        return self.public_policy(row)

    @staticmethod
    def public_policy(row):
        return {k:row[k] for k in ('category','channel','revision','enabled','provider_ref','template_ref')}

    def listing(self,tx,tid,offset,limit):
        rows=tx.execute(select(intents).where(intents.c.tenant_id==tid).order_by(intents.c.created_at.desc(),intents.c.id).offset(offset).limit(limit+1)).mappings().all()
        fields=('id','notification_id','user_id','category','kind','target_id','channel','provider_ref','template_ref','state','attempts','created_at')
        return {'intents':[{k:r[k] for k in fields} for r in rows[:limit]],'has_more':len(rows)>limit,
            'policies':[self.public_policy(self.policy(tx,tid,c,ch)) for c in rules.CATEGORIES for ch in rules.CHANNELS]}

    def enqueue_notice(self,tx,notice):
        from app.infrastructure.persistence.tenant_notification_repository import SqlTenantNotifications
        tid=notice['tenant_id'];uid=notice['user_id']
        preference=next(p for p in SqlTenantNotifications().preferences(tx,tid,uid) if p['category']==notice['category'])
        if not preference['enabled']:return
        for config in tx.execute(select(policies).where(policies.c.tenant_id==tid,policies.c.category==notice['category'],policies.c.enabled.is_(True))).mappings():
            consent=tx.execute(select(consents).where(consents.c.tenant_id==tid,consents.c.user_id==uid,
                consents.c.channel==config['channel'],consents.c.member_stamp==notice['member_stamp'],consents.c.enabled.is_(True))).mappings().first()
            if consent is None:continue
            tx.execute(insert(intents).values(id=new_id(),tenant_id=tid,notification_id=notice['id'],user_id=uid,
                member_stamp=notice['member_stamp'],category=notice['category'],kind=notice['kind'],target_id=notice['target_id'],
                channel=config['channel'],provider_ref=config['provider_ref'],template_ref=config['template_ref'],
                policy_generation=config['generation'],consent_generation=consent['generation'],preference_revision=preference['revision'],
                state='pending',attempts=0,available_at=notice['created_at'],created_at=notice['created_at']))

    def authorized_destination(self,tx,row,registry,*,receipt=False):
        from app.infrastructure.persistence.tenant_notification_repository import SqlTenantNotifications
        tid=row['tenant_id'];uid=row['user_id']
        owner=tx.execute(select(owners).where(owners.c.tenant_id==tid).with_for_update()).mappings().first()
        if not owner or owner['state']!='active':return None
        self.lock_users(tx,[uid])
        current=tx.execute(select(intents).where(intents.c.id==row['id'],intents.c.tenant_id==tid).with_for_update()).mappings().first()
        if not current:return None
        if receipt:
            if current['state']!='accepted':return None
        elif current['state']!='claimed' or current['lease_token']!=row['lease_token'] or not current['lease_until'] or current['lease_until']<=now():return None
        config=self.policy(tx,tid,row['category'],row['channel'])
        if not config['enabled'] or config['generation']!=row['policy_generation']:return None
        inbox=SqlTenantNotifications()
        authorized=tx.execute(select(notices.c.id).where(notices.c.id==row['notification_id'],inbox._scope(tid,uid))).first()
        if not authorized:return None
        preference=next(p for p in inbox.preferences(tx,tid,uid) if p['category']==row['category'])
        if not preference['enabled'] or preference['revision']!=row['preference_revision']:return None
        email=tx.execute(select(users.c.email).join(members,members.c.user_id==users.c.id).join(consents,and_(
            consents.c.tenant_id==members.c.tenant_id,consents.c.user_id==members.c.user_id)).where(
            members.c.tenant_id==tid,members.c.user_id==uid,members.c.joined_at==row['member_stamp'],users.c.active==1,
            consents.c.member_stamp==row['member_stamp'],consents.c.channel==row['channel'],consents.c.enabled.is_(True),
            consents.c.generation==row['consent_generation'])).scalar_one_or_none()
        if email is None:return None
        if row['channel']=='email':return email if registry.verified_emails.get(uid)==email else None
        proof=select(phone_verifications.c.id).where(phone_verifications.c.user_id==user_phones.c.user_id,
            phone_verifications.c.phone==user_phones.c.phone,phone_verifications.c.verified_at.is_not(None)).exists()
        return tx.execute(select(user_phones.c.phone).where(user_phones.c.user_id==uid,proof)).scalar_one_or_none()

    def history(self,tx,tid,ident):
        return [dict(r) for r in tx.execute(select(attempts.c.number,attempts.c.started_at,attempts.c.finished_at,attempts.c.outcome,attempts.c.receipt_ref).join(
            intents,intents.c.id==attempts.c.intent_id).where(intents.c.tenant_id==tid,intents.c.id==ident).order_by(attempts.c.number)).mappings()]

    def finish_event(self,tx,row,outcome,receipt_ref):
        state=self.finish(tx,row,outcome)
        if state=='accepted':
            tx.execute(update(attempts).where(attempts.c.id==row['lease_token']).values(receipt_ref=receipt_ref))
        return state

    def receipt_row(self,tx,tid,ident):
        return tx.execute(select(intents).where(intents.c.tenant_id==tid,intents.c.id==ident).with_for_update()).mappings().first()

    def receipt_reference(self,tx,ident):
        return tx.execute(select(attempts.c.receipt_ref).where(attempts.c.intent_id==ident,attempts.c.outcome=='accepted').order_by(attempts.c.number.desc()).limit(1)).scalar_one_or_none()

    def receipt_history(self,tx,tid,ident):
        return [dict(r) for r in tx.execute(select(receipts.c.number,receipts.c.checked_at,receipts.c.outcome,receipts.c.receipt_ref).join(
            intents,intents.c.id==receipts.c.intent_id).where(intents.c.tenant_id==tid,intents.c.id==ident).order_by(receipts.c.number)).mappings()]

    def record_receipt(self,tx,row,outcome,ref):
        number=tx.execute(select(func.count()).select_from(receipts).where(receipts.c.intent_id==row['id'])).scalar_one()+1
        tx.execute(insert(receipts).values(id=new_id(),intent_id=row['id'],number=number,checked_at=now(),outcome=outcome,receipt_ref=ref))
        if outcome in ('delivered','undeliverable'):
            tx.execute(update(intents).where(intents.c.id==row['id'],intents.c.state=='accepted').values(state=outcome))
