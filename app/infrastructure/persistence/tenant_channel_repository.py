from datetime import datetime, timedelta, timezone
from sqlalchemy import select, insert, update, and_, or_
from app.infrastructure.persistence.tenant_channel_tables import consents, intents, attempts
from app.infrastructure.persistence.tenant_chat_tables import messages, participants, channels, outbox
from app.infrastructure.persistence.tenant_tables import tenant_memberships as members, tenant_ownerships as owners
from app.infrastructure.persistence.tables import users, user_phones, phone_verifications
from app.infrastructure.persistence.tenant_chat_repository import SqlTenantChat
from app.infrastructure.persistence.tenant_chat_moderation_repository import message_is_visible
from app.domain.values import new_id, now

MAX_ATTEMPTS=5

class SqlTenantChannels:
    intents=intents
    attempts=attempts
    consents=consents
    def lock_users(self,tx,user_ids):
        return list(tx.execute(select(users.c.id,users.c.active).where(users.c.id.in_(sorted(set(user_ids)))).order_by(users.c.id).with_for_update()).mappings())

    def close_claims(self,tx,conditions):
        intents,attempts=self.intents,self.attempts
        tokens=select(intents.c.lease_token).where(*conditions,intents.c.state=='claimed')
        tx.execute(update(attempts).where(attempts.c.id.in_(tokens),attempts.c.outcome=='started').values(outcome='unknown',finished_at=now()))

    def cancel_intents(self,tx,conditions):
        intents=self.intents
        conditions=[*conditions,intents.c.state.in_(['pending','unknown','claimed','unconfigured','rejected','dead_letter'])]
        self.close_claims(tx,conditions)
        return tx.execute(update(intents).where(*conditions).values(state='cancelled',lease_token=None,lease_until=None)).rowcount

    def revoke_participant(self, tx, tid, rid, uid):
        self.cancel_intents(tx,[self.intents.c.tenant_id==tid,self.intents.c.room_id==rid,self.intents.c.user_id==uid])

    def preferences(self, tx, tid, uid):
        consents=self.consents
        return [dict(r) for r in tx.execute(select(consents.c.channel,consents.c.enabled).join(members,and_(members.c.tenant_id==consents.c.tenant_id,
            members.c.user_id==consents.c.user_id,members.c.joined_at==consents.c.member_stamp)).where(
            consents.c.tenant_id==tid,consents.c.user_id==uid)).mappings()]

    def consent(self, tx, tid, uid, channel, enabled):
        consents,intents=self.consents,self.intents
        stamp=tx.execute(select(members.c.joined_at).where(members.c.tenant_id==tid,members.c.user_id==uid)).scalar_one()
        current=tx.execute(select(consents).where(consents.c.tenant_id==tid,consents.c.user_id==uid,consents.c.channel==channel)).mappings().first()
        if current and current['member_stamp']==stamp and current['enabled']==enabled:return
        values=dict(tenant_id=tid,user_id=uid,channel=channel,enabled=enabled,generation=new_id(),member_stamp=stamp,updated_at=now())
        tx.execute(SqlTenantChat()._insert(tx,consents).values(**values).on_conflict_do_update(
            index_elements=['tenant_id','user_id','channel'],set_=values))
        # Genuine opt-out/re-opt-in never revives older notification intents.
        self.cancel_intents(tx,[intents.c.tenant_id==tid,intents.c.user_id==uid,intents.c.channel==channel])

    def enqueue(self, tx, values):
        message=tx.execute(select(messages).where(messages.c.id==values['message_id'])).mappings().one()
        q=select(participants.c.user_id,participants.c.joined_at,consents.c.generation).join(members,and_(
            members.c.tenant_id==participants.c.tenant_id,members.c.user_id==participants.c.user_id,
            members.c.joined_at==participants.c.joined_at)).join(consents,and_(consents.c.tenant_id==members.c.tenant_id,
            consents.c.user_id==members.c.user_id,consents.c.member_stamp==members.c.joined_at)).join(users,users.c.id==members.c.user_id).where(
            participants.c.tenant_id==values['tenant_id'],participants.c.room_id==message['room_id'],
            participants.c.user_id!=message['author_id'],users.c.active==1,consents.c.channel==values['channel'],consents.c.enabled.is_(True))
        for row in tx.execute(q).mappings():
            tx.execute(insert(intents).values(id=new_id(),outbox_id=values['id'],tenant_id=values['tenant_id'],
                user_id=row['user_id'],room_id=message['room_id'],message_id=message['id'],channel=values['channel'],
                provider_ref=values['provider_ref'],member_stamp=row['joined_at'],consent_generation=row['generation'],
                state='pending',attempts=0,available_at=values['created_at'],created_at=values['created_at']))

    def listing(self, tx, tid, offset, limit):
        rows=tx.execute(select(intents).where(intents.c.tenant_id==tid).order_by(intents.c.created_at.desc(),intents.c.id).offset(offset).limit(limit+1)).mappings().all()
        fields=('id','user_id','channel','message_id','state','attempts','available_at','created_at')
        return {'intents':[{k:r[k] for k in fields} for r in rows[:limit]],'has_more':len(rows)>limit}

    def history(self, tx, tid, ident):
        return [dict(r) for r in tx.execute(select(attempts.c.number,attempts.c.started_at,attempts.c.finished_at,attempts.c.outcome).join(
            intents,intents.c.id==attempts.c.intent_id).where(intents.c.tenant_id==tid,intents.c.id==ident).order_by(attempts.c.number)).mappings()]

    def action(self, tx, tid, ident, action):
        intents,attempts=self.intents,self.attempts
        allowed=['pending','unknown','unconfigured','rejected','dead_letter']
        q=update(intents).where(intents.c.tenant_id==tid,intents.c.id==ident,intents.c.state.in_(allowed))
        if action=='retry':
            q=q.where(intents.c.attempts<MAX_ATTEMPTS).values(state='pending',available_at=now())
        else:
            q=q.values(state='cancelled')
        return tx.execute(q).rowcount==1

    def claim(self, tx, tid, ident=None):
        intents,attempts=self.intents,self.attempts
        # Lock ordering matches dispatch and tenant mutations: owner, then intent.
        # A reclaim cannot pass an in-flight transport holding this tenant lock.
        tx.execute(select(owners.c.tenant_id).where(owners.c.tenant_id==tid).with_for_update()).first()
        at=now()
        self.close_claims(tx,[intents.c.tenant_id==tid,intents.c.lease_until<=at,intents.c.attempts>=MAX_ATTEMPTS])
        tx.execute(update(intents).where(intents.c.tenant_id==tid,intents.c.state=='claimed',
            intents.c.lease_until<=at,intents.c.attempts>=MAX_ATTEMPTS).values(state='dead_letter',lease_token=None,lease_until=None))
        row=tx.execute(select(intents).where(intents.c.id==ident if ident is not None else True,intents.c.tenant_id==tid,intents.c.attempts<MAX_ATTEMPTS,intents.c.available_at<=at,
            or_(intents.c.state.in_(['pending','unknown']),and_(intents.c.state=='claimed',intents.c.lease_until<=at))).order_by(
            intents.c.created_at,intents.c.id).limit(1).with_for_update(skip_locked=True)).mappings().first()
        if row is None:
            return None
        token=new_id(); until=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat()
        changed=tx.execute(update(intents).where(intents.c.id==row['id'],intents.c.attempts==row['attempts'],intents.c.state==row['state']).values(
            state='claimed',attempts=row['attempts']+1,lease_token=token,lease_until=until)).rowcount
        if not changed:
            return None
        # A prior process may have lost its acknowledgement before persisting it.
        tx.execute(update(attempts).where(attempts.c.intent_id==row['id'],attempts.c.outcome=='started').values(outcome='unknown',finished_at=at))
        tx.execute(insert(attempts).values(id=token,intent_id=row['id'],number=row['attempts']+1,started_at=at,outcome='started'))
        return dict(row,lease_token=token,attempts=row['attempts']+1)

    def authorized_destination(self, tx, row, registry):
        # Same owner lock as all tenant writes; held through bounded transport to order revocation.
        owner=tx.execute(select(owners).where(owners.c.tenant_id==row['tenant_id']).with_for_update()).mappings().first()
        if not owner or owner['state']!='active': return None
        current=tx.execute(select(intents.c.state,intents.c.lease_token,intents.c.lease_until).where(
            intents.c.id==row['id']).with_for_update()).mappings().one()
        if (current['state']!='claimed' or current['lease_token']!=row['lease_token'] or
                current['lease_until'] is None or current['lease_until']<=now()): return None
        if not tx.execute(select(message_is_visible(row['tenant_id'],row['message_id']))).scalar_one(): return None
        config=tx.execute(select(channels).where(channels.c.tenant_id==row['tenant_id'],channels.c.channel==row['channel'])).mappings().first()
        if not config or not config['enabled'] or config['provider_ref']!=row['provider_ref']: return None
        q=select(users.c.email).select_from(participants).join(members,and_(members.c.tenant_id==participants.c.tenant_id,
            members.c.user_id==participants.c.user_id,members.c.joined_at==participants.c.joined_at)).join(users,users.c.id==members.c.user_id).join(
            consents,and_(consents.c.tenant_id==members.c.tenant_id,consents.c.user_id==members.c.user_id)).where(
            participants.c.tenant_id==row['tenant_id'],participants.c.room_id==row['room_id'],participants.c.user_id==row['user_id'],
            participants.c.joined_at==row['member_stamp'],users.c.active==1,consents.c.channel==row['channel'],
            consents.c.member_stamp==row['member_stamp'],consents.c.generation==row['consent_generation'],consents.c.enabled.is_(True))
        email=tx.execute(q).scalar_one_or_none()
        if email is None: return None
        if row['channel']=='email':
            return email if registry.verified_emails.get(row['user_id'])==email else None
        proof=select(phone_verifications.c.id).where(
            phone_verifications.c.user_id==user_phones.c.user_id,
            phone_verifications.c.phone==user_phones.c.phone,
            phone_verifications.c.verified_at.is_not(None)).exists()
        return tx.execute(select(user_phones.c.phone).where(user_phones.c.user_id==row['user_id'],proof)).scalar_one_or_none()

    def finish(self, tx, row, outcome):
        intents,attempts=self.intents,self.attempts
        at=now(); state=outcome
        if outcome=='unknown' and row['attempts']>=MAX_ATTEMPTS: state='dead_letter'
        retry=(datetime.now(timezone.utc)+timedelta(seconds=min(3600,30*2**row['attempts']))).isoformat()
        changed=tx.execute(update(intents).where(intents.c.id==row['id'],intents.c.state=='claimed',
            intents.c.lease_token==row['lease_token'],intents.c.lease_until>at).values(state=state,available_at=retry,lease_token=None,lease_until=None)).rowcount
        tx.execute(update(attempts).where(attempts.c.id==row['lease_token']).values(finished_at=at,outcome=outcome if changed else 'unknown'))
        return state if changed else 'lease_lost'
