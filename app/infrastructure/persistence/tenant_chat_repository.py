from app.infrastructure.persistence import tenant_channel_tables  # register additive ledger
from sqlalchemy import select, insert, update, delete, and_, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tables import users, sites
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as owned
from app.infrastructure.persistence.tenant_chat_tables import recovery, continuation_requests as requests, successors, reopen_delegates, event_archives, event_rooms, rooms, participants, messages, channels, outbox
from app.infrastructure.persistence.tenant_chat_moderation_repository import ChatModerationStorage, message_projection
from app.infrastructure.persistence.tenant_chat_moderation_tables import visibility
from app.infrastructure.persistence.tenant_tables import tenant_memberships as members, tenant_ownerships as ownerships


class SqlTenantChat(ChatModerationStorage):
    def _insert(self, tx, table):
        return (pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert)(table)

    def _participant(self, tenant_id, uid, stamp=None):
        query = select(participants.c.user_id).join(members,and_(members.c.tenant_id==participants.c.tenant_id,
            members.c.user_id==participants.c.user_id,members.c.joined_at==participants.c.joined_at)).join(users,users.c.id==members.c.user_id).where(users.c.active==1,
            participants.c.tenant_id==tenant_id,participants.c.room_id==rooms.c.id)
        if uid is not None:
            query = query.where(participants.c.user_id == uid)
        if stamp is not None:
            query = query.where(participants.c.joined_at == stamp)
        return query.correlate(rooms, requests).exists()

    def _orphans(self, tid):
        return self._scoped_rooms(tid).where(
            event_archives.c.archived.is_(True), ~self._participant(tid, None)
        ).with_only_columns(rooms.c.id.label('room_id'), event_rooms.c.event_id,
                            event_archives.c.revision.label('archive_revision'), maintain_column_froms=True)

    def orphans(self, tx, tid, after, limit):
        linked = select(successors.c.source_room_id).where(
            successors.c.tenant_id == tid, successors.c.source_room_id == rooms.c.id).exists()
        query = self._orphans(tid).where(~linked, rooms.c.id > after).order_by(rooms.c.id).limit(limit)
        return tx.execute(query).mappings().all()

    def orphan(self, tx, tid, rid):
        return tx.execute(self._orphans(tid).where(rooms.c.id == rid)).mappings().first()

    def successor(self, tx, tid, rid):
        return tx.execute(select(successors).where(successors.c.tenant_id == tid,
                          successors.c.source_room_id == rid)).mappings().first()

    def record_successor(self, tx, values):
        tx.execute(insert(successors).values(**values))

    def continuation_request(self, tx, tid, rid, uid):
        c = requests.c
        return tx.execute(select(requests).where(c.tenant_id==tid, c.room_id==rid, c.user_id==uid)).mappings().first()

    def continuation_by_id(self, tx, tid, ident):
        return tx.execute(select(requests).where(requests.c.tenant_id==tid,
                          requests.c.id==ident)).mappings().first()

    def set_continuation(self, tx, values):
        keys = ['tenant_id','room_id','user_id']
        stmt = self._insert(tx, requests).values(**values)
        tx.execute(stmt.on_conflict_do_update(index_elements=keys,
                   set_={k:v for k,v in values.items() if k not in keys}))

    def continuation_page(self, tx, tid, owner, after, limit, *, event_id=None, requester=None, mine=False):
        c = requests.c
        linked = select(successors.c.source_room_id).where(successors.c.tenant_id == tid,
            successors.c.source_room_id == rooms.c.id).exists()
        query = self._scoped_rooms(tid).join(requests, and_(c.tenant_id==tid, c.room_id==rooms.c.id,
            c.archive_revision==event_archives.c.revision)).where(
            c.owner_revision==owner['revision'], c.requested.is_(True), c.id > after,
            event_archives.c.archived.is_(True), ~linked, ~self._participant(tid,owner['user_id']),
            self._participant(tid,c.user_id, c.joined_at))
        if event_id is not None:
            query = query.where(event_rooms.c.event_id == event_id)
        if requester is not None:
            query = query.where(c.user_id == requester)
        # Only a requester with current participation may see archive metadata.
        if mine:
            if not requester:
                raise ValueError('requester required')
            fields = (c.room_id, rooms.c.name, c.owner_revision, c.archive_revision, c.revision)
        else:
            fields = (c.user_id,)
        query = query.with_only_columns(c.id, c.changed_at, event_rooms.c.event_id,
                                        *fields, maintain_column_froms=True)
        return tx.execute(query.order_by(c.id).limit(limit)).mappings().all()

    def _events(self, tid):
        return select(sites.c.id, sites.c.slug).join(owned, and_(
            owned.c.kind == sites.c.kind, owned.c.resource_id == sites.c.id
        )).where(sites.c.kind == 'event', owned.c.tenant_id == tid)

    def events(self, tx, tid, after, limit):
        query = self._events(tid).where(sites.c.id > after).order_by(sites.c.id).limit(limit)
        return tx.execute(query).mappings().all()

    def bind_event(self, tx, tid, rid, event_id):
        event = tx.execute(self._events(tid).where(sites.c.id == event_id).with_for_update()).first()
        if event is None:
            return None
        tx.execute(insert(event_rooms).values(tenant_id=tid, room_id=rid, event_id=event_id))
        return event_id

    def set_archive(self, tx, tid, rid, archived, revision, at):
        # All mutations run under the same tenant lock as messages and files.
        values = dict(archived=archived, revision=revision+1, changed_at=at)
        if revision == 0:
            tx.execute(insert(event_archives).values(tenant_id=tid, room_id=rid, **values))
        else:
            tx.execute(update(event_archives).where(event_archives.c.tenant_id==tid,
                event_archives.c.room_id==rid, event_archives.c.revision==revision).values(**values))

    def reopen_delegate(self, tx, tid, rid):
        return tx.execute(select(reopen_delegates).where(reopen_delegates.c.tenant_id == tid,
            reopen_delegates.c.room_id == rid)).mappings().first()

    def replace_delegate(self, tx, tid, rid, values):
        tx.execute(delete(reopen_delegates).where(reopen_delegates.c.tenant_id == tid,
            reopen_delegates.c.room_id == rid))
        if values:
            tx.execute(insert(reopen_delegates).values(tenant_id=tid, room_id=rid, **values))

    def _scoped_rooms(self, tid):
        current = self._events(tid).where(sites.c.id == event_rooms.c.event_id).exists()
        return select(rooms, event_rooms.c.event_id, event_archives.c.archived,
                      event_archives.c.revision.label('archive_revision'),
                      event_archives.c.changed_at.label('archive_changed_at')).outerjoin(event_rooms, and_(
            event_rooms.c.tenant_id == rooms.c.tenant_id, event_rooms.c.room_id == rooms.c.id
        )).outerjoin(event_archives, and_(
            event_archives.c.tenant_id == rooms.c.tenant_id, event_archives.c.room_id == rooms.c.id
        )).where(rooms.c.tenant_id == tid, or_(event_rooms.c.room_id.is_(None), current))

    def room(self, tx, tid, rid, uid=None):
        q=self._scoped_rooms(tid).where(rooms.c.id==rid)
        if uid is not None:
            q=q.where(self._participant(tid,uid))
        return tx.execute(q).mappings().first()

    def rooms(self, tx, tid, uid, offset, limit, archived=None):
        query = self._scoped_rooms(tid).where(self._participant(tid,uid))
        if archived is True:
            query = query.where(event_archives.c.archived.is_(True))
        elif archived is False:
            query = query.where(event_archives.c.archived.is_not(True))
        return tx.execute(query.order_by(
            rooms.c.created_at,rooms.c.id).offset(offset).limit(limit)).mappings().all()

    def create(self, tx, values):
        keys=['tenant_id','creator_id','request_key']
        added=tx.execute(self._insert(tx,rooms).values(**values).on_conflict_do_nothing(index_elements=keys).returning(rooms.c.id)).scalar_one_or_none()
        return tx.execute(select(rooms).where(*(rooms.c[k]==values[k] for k in keys))).mappings().one(),bool(added)

    def add_participant(self, tx, tid, rid, uid, stamp):
        tx.execute(self._insert(tx,participants).values(tenant_id=tid,room_id=rid,user_id=uid,joined_at=stamp,last_read_sequence=0).
            on_conflict_do_update(index_elements=['tenant_id','room_id','user_id'],set_={'joined_at':stamp,'last_read_sequence':0},
                where=participants.c.joined_at!=stamp))

    def remove_participant(self, tx, tid, rid, uid):
        from app.infrastructure.persistence.tenant_channel_repository import SqlTenantChannels
        SqlTenantChannels().revoke_participant(tx, tid, rid, uid)
        tx.execute(delete(participants).where(participants.c.tenant_id==tid,participants.c.room_id==rid,participants.c.user_id==uid))

    def participants(self, tx, tid, rid):
        return tx.execute(select(participants.c.user_id,participants.c.last_read_sequence).join(members,and_(
            members.c.tenant_id==participants.c.tenant_id,members.c.user_id==participants.c.user_id,
            members.c.joined_at==participants.c.joined_at)).join(users,users.c.id==members.c.user_id).where(users.c.active==1,participants.c.tenant_id==tid,participants.c.room_id==rid).
            order_by(participants.c.user_id)).mappings().all()

    def messages(self, tx, tid, rid, after, limit):
        return tx.execute(message_projection().where(messages.c.tenant_id==tid,messages.c.room_id==rid,messages.c.sequence>after).
            order_by(messages.c.sequence).limit(limit)).mappings().all()

    def replay(self, tx, tid, rid, uid, key):
        return tx.execute(select(messages).where(messages.c.tenant_id==tid,messages.c.room_id==rid,
            messages.c.author_id==uid,messages.c.request_key==key)).mappings().first()

    def send(self, tx, values):
        seq=tx.execute(update(rooms).where(rooms.c.tenant_id==values['tenant_id'],rooms.c.id==values['room_id']).values(
            sequence=rooms.c.sequence+1).returning(rooms.c.sequence)).scalar_one()
        tx.execute(insert(messages).values(**values,sequence=seq))
        return seq

    def read(self, tx, tid, rid, uid, sequence):
        scope=(participants.c.tenant_id==tid,participants.c.room_id==rid,participants.c.user_id==uid)
        tx.execute(update(participants).where(*scope,participants.c.last_read_sequence<sequence).values(last_read_sequence=sequence))
        return tx.execute(select(participants.c.last_read_sequence).where(*scope)).scalar_one()

    def channels(self, tx, tid):
        return tx.execute(select(channels).where(channels.c.tenant_id==tid).order_by(channels.c.channel)).mappings().all()

    def configure(self, tx, tid, channel, enabled, ref):
        tx.execute(self._insert(tx,channels).values(tenant_id=tid,channel=channel,enabled=enabled,provider_ref=ref).
            on_conflict_do_update(index_elements=['tenant_id','channel'],set_={'enabled':enabled,'provider_ref':ref}))

    def enqueue(self, tx, values):
        tx.execute(insert(outbox).values(**values))
        from app.infrastructure.persistence.tenant_channel_repository import SqlTenantChannels
        SqlTenantChannels().enqueue(tx, values)

    def claim(self, tx, ident, token, at, until):
        # Recheck enabled configuration and active tenant before each attempt.
        configured=select(channels.c.tenant_id).where(channels.c.tenant_id==outbox.c.tenant_id,
            channels.c.channel==outbox.c.channel,channels.c.enabled.is_(True),channels.c.provider_ref==outbox.c.provider_ref).exists()
        active=select(ownerships.c.tenant_id).where(ownerships.c.tenant_id==outbox.c.tenant_id,ownerships.c.state=='active').exists()
        # Restoring visibility never silently retries a legacy notification that
        # was suppressed by moderation. The original outbox history is retained.
        unsuppressed=~select(visibility.c.message_id).where(visibility.c.tenant_id==outbox.c.tenant_id,
            visibility.c.message_id==outbox.c.message_id).exists()
        return tx.execute(update(outbox).where(outbox.c.id==ident,configured,active,unsuppressed,outbox.c.available_at<=at,
            or_(outbox.c.state=='pending',and_(outbox.c.state=='claimed',outbox.c.lease_until<=at))).values(
            state='claimed',lease_token=token,lease_until=until,attempts=outbox.c.attempts+1).returning(outbox)).mappings().first()

    def finish(self, tx, ident, token, at, retry_at=None):
        values=dict(state='pending',available_at=retry_at,lease_token=None,lease_until=None) if retry_at else dict(
            state='delivered',delivered_at=at,lease_token=None,lease_until=None)
        return tx.execute(update(outbox).where(outbox.c.id==ident,outbox.c.state=='claimed',outbox.c.lease_token==token,
            outbox.c.lease_until>at).values(**values)).rowcount==1

    def recovery(self, tx, tid, *, room=None, ident=None):
        c = recovery.c
        match = c.room_id == room if room is not None else c.id == ident
        return tx.execute(select(recovery).where(c.tenant_id == tid, match)).mappings().first()

    def recovery_page(self, tx, tid, generation, after, limit):
        c = recovery.c
        return tx.execute(select(recovery).where(c.tenant_id == tid, c.owner_revision == generation,
            c.state == 'ready', c.id > after).order_by(c.id).limit(limit)).mappings().all()

    def recovery_members(self, tx, tid, rid):
        # Include temporarily disabled members. They must not silently lower the quorum.
        c = participants.c
        return tx.execute(select(c.user_id, c.joined_at, users.c.active).join(members, and_(
            members.c.user_id == c.user_id, members.c.tenant_id == c.tenant_id,
            members.c.joined_at == c.joined_at)).join(users, users.c.id == c.user_id).where(
            c.tenant_id == tid, c.room_id == rid).order_by(c.user_id)).mappings().all()

    def save_recovery(self, tx, values):
        keys = ['tenant_id','room_id']
        stmt = self._insert(tx, recovery).values(**values)
        tx.execute(stmt.on_conflict_do_update(index_elements=keys,
                   set_={k:v for k,v in values.items() if k not in keys}))

    def recover_archive(self, tx, tid, rid, revision, archive, at):
        c = event_archives.c
        return tx.execute(update(event_archives).where(c.tenant_id == tid, c.room_id == rid,
            c.revision == revision, c.archived.is_(not archive)).values(archived=archive,
            revision=revision+1, changed_at=at).returning(c.revision)).scalar_one_or_none()
