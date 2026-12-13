from sqlalchemy import select,update,insert,and_,or_,func
from app.infrastructure.persistence.tenant_notification_tables import notifications as notices,preferences,counters
from app.infrastructure.persistence.tenant_tables import tenant_memberships as members,tenant_ownerships as owners
from app.infrastructure.persistence.tenant_support_tables import tickets
from app.infrastructure.persistence.tables import users
from app.infrastructure.persistence.tenant_repository import insert_once
from app.domain import tenant_notifications as rules
from app.domain.values import now,new_id
from app.domain.errors import InvalidInput

class SqlTenantNotifications:
    def _member(self,tx,tid,uid):
        return tx.execute(select(members.c.joined_at).where(members.c.tenant_id==tid,members.c.user_id==uid)).scalar_one()

    def billing_recipients(self,tx,tid):
        row=tx.execute(select(owners.c.user_id,owners.c.revision,members.c.joined_at).join(members,and_(
            members.c.tenant_id==owners.c.tenant_id,members.c.user_id==owners.c.user_id)).join(users,users.c.id==owners.c.user_id).where(owners.c.tenant_id==tid,users.c.active==1)).mappings().first()
        return [dict(user_id=row['user_id'],member_stamp=row['joined_at'],authority='owner',owner_revision=row['revision'])] if row else []

    def support_recipients(self,tx,tid,ticket):
        recipients={r['user_id']:r for r in self.billing_recipients(tx,tid)}
        for uid,authority in [(ticket['assignee_id'],'assignee'),(ticket['requester_id'],'requester')]:
            if not uid:continue
            stamp=tx.execute(select(members.c.joined_at).join(users,users.c.id==members.c.user_id).where(members.c.tenant_id==tid,members.c.user_id==uid,users.c.active==1)).scalar_one_or_none()
            if stamp and (authority!='assignee' or stamp==ticket['assignee_joined_at']):
                recipients[uid]=dict(user_id=uid,member_stamp=stamp,authority=authority,owner_revision=None)
        return list(recipients.values())

    def revoke_assignments(self,tx,tid,ticket):
        valid=and_(notices.c.user_id==ticket['assignee_id'],notices.c.member_stamp==ticket['assignee_joined_at']) if ticket['assignee_id'] else False
        tx.execute(update(notices).where(notices.c.tenant_id==tid,notices.c.target_id==ticket['id'],notices.c.authority=='assignee',~valid if valid is not False else True).values(revoked=True))

    def preferences(self,tx,tid,uid):
        stamp=self._member(tx,tid,uid)
        rows={r['category']:r for r in tx.execute(select(preferences).where(preferences.c.tenant_id==tid,preferences.c.user_id==uid,preferences.c.member_stamp==stamp)).mappings()}
        return [dict(category=c,enabled=rows[c]['enabled'] if c in rows else True,revision=rows[c]['revision'] if c in rows else 0) for c in rules.CATEGORIES]

    def set_preference(self,tx,tid,uid,category,body):
        stamp=self._member(tx,tid,uid)
        current=next(r for r in self.preferences(tx,tid,uid) if r['category']==category)
        if current['enabled']==body['enabled'] and body['revision']<=current['revision']:return
        rules.same(current['revision'],body['revision'])
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sq_insert
        factory=pg_insert if tx.dialect.name=='postgresql' else sq_insert
        row=dict(tenant_id=tid,user_id=uid,category=category,member_stamp=stamp,enabled=body['enabled'],revision=current['revision']+1)
        tx.execute(factory(preferences).values(**row).on_conflict_do_update(index_elements=['tenant_id','user_id','category'],set_=row))

    def emit(self,tx,tid,recipient,event_key,category,kind,target_id,*,enqueue_channels=True):
        uid=recipient['user_id'];stamp=recipient['member_stamp']
        if not next(p['enabled'] for p in self.preferences(tx,tid,uid) if p['category']==category):return
        exists=tx.execute(select(notices.c.id).where(notices.c.tenant_id==tid,notices.c.user_id==uid,notices.c.member_stamp==stamp,notices.c.event_key==event_key)).first()
        if exists:return exists[0]
        insert_once(tx,counters,dict(tenant_id=tid,user_id=uid,member_stamp=stamp,sequence=0),['tenant_id','user_id'])
        row=tx.execute(select(counters).where(counters.c.tenant_id==tid,counters.c.user_id==uid).with_for_update()).mappings().one()
        sequence=(row['sequence'] if row['member_stamp']==stamp else 0)+1
        if sequence>2147483647:raise InvalidInput('NOTIFICATION_SEQUENCE_LIMIT')
        tx.execute(update(counters).where(counters.c.tenant_id==tid,counters.c.user_id==uid).values(sequence=sequence,member_stamp=stamp))
        notice=dict(id=new_id(),tenant_id=tid,**recipient,sequence=sequence,event_key=event_key,
            category=category,kind=kind,target_id=target_id,created_at=now(),read_at=None,revoked=False)
        tx.execute(insert(notices).values(**notice))
        if enqueue_channels:
            from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
            SqlTenantEventChannels().enqueue_notice(tx,notice)
        return notice['id']

    def _scope(self,tid,uid):
        owner=select(owners.c.tenant_id).where(owners.c.tenant_id==tid,owners.c.user_id==uid,owners.c.revision==notices.c.owner_revision).correlate(notices).exists()
        current_member=select(members.c.user_id).where(members.c.tenant_id==tid,members.c.user_id==uid,members.c.joined_at==notices.c.member_stamp).exists()
        ticket=select(tickets.c.id).where(tickets.c.tenant_id==tid,tickets.c.id==notices.c.target_id,
            or_(and_(notices.c.authority=='owner',owner),and_(notices.c.authority=='requester',tickets.c.requester_id==uid),
                and_(notices.c.authority=='assignee',tickets.c.assignee_id==uid,tickets.c.assignee_joined_at==notices.c.member_stamp))).exists()
        return and_(notices.c.tenant_id==tid,notices.c.user_id==uid,notices.c.revoked.is_(False),current_member,
            or_(and_(notices.c.category=='billing',notices.c.authority=='owner',owner),and_(notices.c.category=='support',ticket)))

    def _cutoff(self,tx,tid,uid):
        return tx.execute(select(counters.c.sequence).join(members,and_(members.c.tenant_id==counters.c.tenant_id,
            members.c.user_id==counters.c.user_id,members.c.joined_at==counters.c.member_stamp)).where(counters.c.tenant_id==tid,counters.c.user_id==uid)).scalar_one_or_none() or 0

    def listing(self,tx,tid,uid,before,limit,category,unread):
        scope=self._scope(tid,uid);cutoff=self._cutoff(tx,tid,uid)
        query=select(notices).where(scope)
        if before:query=query.where(notices.c.sequence<before)
        if category!='all':query=query.where(notices.c.category==category)
        if unread:query=query.where(notices.c.read_at.is_(None))
        rows=tx.execute(query.order_by(notices.c.sequence.desc()).limit(limit+1)).mappings().all()
        fields=('id','sequence','category','kind','target_id','created_at','read_at')
        count=tx.execute(select(func.count()).select_from(notices).where(scope,notices.c.read_at.is_(None))).scalar_one()
        return {'notifications':[{k:r[k] for k in fields} for r in rows[:limit]],'has_more':len(rows)>limit,
            'next_cursor':rows[limit-1]['sequence'] if len(rows)>=limit else 0,'snapshot_sequence':cutoff,'unread_count':count}

    def mark(self,tx,tid,uid,ident,read):
        row=tx.execute(select(notices).where(self._scope(tid,uid),notices.c.id==ident)).mappings().first()
        if not row:return False
        tx.execute(update(notices).where(notices.c.id==ident).values(read_at=(row['read_at'] or now()) if read else None))
        return True

    def mark_batch(self,tx,tid,uid,through,category):
        if through>self._cutoff(tx,tid,uid):raise InvalidInput('NOTIFICATION_CURSOR_INVALID')
        q=select(notices.c.id).where(self._scope(tid,uid),notices.c.sequence<=through,notices.c.read_at.is_(None))
        if category!='all':q=q.where(notices.c.category==category)
        ids=list(tx.execute(q.order_by(notices.c.sequence.desc()).limit(100)).scalars())
        if ids:tx.execute(update(notices).where(notices.c.id.in_(ids)).values(read_at=now()))
        return {'updated':len(ids),'through_sequence':through}
