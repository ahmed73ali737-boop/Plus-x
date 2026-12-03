from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tenant_tables import tenant_memberships as members
from app.infrastructure.persistence.tenant_support_tables import tickets, messages, events, ratings


class SqlTenantSupport:
    def _scope(self, tenant, uid):
        scope = tickets.c.tenant_id == tenant['id']
        if tenant['role'] != 'owner':
            current_assignment = select(members.c.user_id).where(
                members.c.tenant_id == tickets.c.tenant_id, members.c.user_id == uid,
                members.c.joined_at == tickets.c.assignee_joined_at).exists()
            scope = and_(scope, or_(tickets.c.requester_id == uid,
                                    and_(tickets.c.assignee_id == uid, current_assignment)))
        return scope

    def membership_stamp(self, tx, tenant_id, uid):
        return tx.execute(select(members.c.joined_at).where(members.c.tenant_id==tenant_id,
                          members.c.user_id==uid)).scalar_one_or_none()

    def tickets(self, tx, tenant, uid, offset, count, filters, as_of):
        query = select(tickets).where(self._scope(tenant,uid)).order_by(tickets.c.created_at.desc(),tickets.c.id.desc())
        for key in ('state','kind','priority'):
            if filters[key] is not None:
                query=query.where(tickets.c[key] == filters[key])
        if filters['overdue'] is not None:
            overdue=and_(tickets.c.state != 'closed',tickets.c.due_at.is_not(None),tickets.c.due_at < as_of)
            query=query.where(overdue if filters['overdue'] else ~overdue)
        return tx.execute(query.offset(offset).limit(count)).mappings().all()

    def ticket(self, tx, tenant, uid, ident, lock=False):
        query = select(tickets).where(self._scope(tenant,uid), tickets.c.id == ident)
        return tx.execute(query.with_for_update() if lock else query).mappings().first()

    def create(self, tx, values):
        dialect_insert = postgres_insert if tx.dialect.name=='postgresql' else sqlite_insert
        keys = ['tenant_id','requester_id','request_key']
        statement = dialect_insert(tickets).values(**values).on_conflict_do_nothing(index_elements=keys)
        added = tx.execute(statement.returning(tickets.c.id)).scalar_one_or_none() is not None
        query = select(tickets).where(*(tickets.c[k]==values[k] for k in keys))
        return tx.execute(query).mappings().one(), added

    def messages(self, tx, tenant_id, ident, offset, count):
        query = select(messages).where(messages.c.tenant_id==tenant_id,messages.c.ticket_id==ident)
        return tx.execute(query.order_by(messages.c.created_at,messages.c.id).offset(offset).limit(count)).mappings().all()

    def reply_by_key(self, tx, tenant_id, ident, uid, key):
        return tx.execute(select(messages).where(messages.c.tenant_id==tenant_id,messages.c.ticket_id==ident,
                          messages.c.author_id==uid,messages.c.request_key==key)).mappings().first()

    def add_message(self, tx, row):
        tx.execute(insert(messages).values(**row))

    def add_event(self, tx, row):
        tx.execute(insert(events).values(**row))

    def recent_events(self, tx, tenant_id, ident):
        query = select(events).where(events.c.tenant_id==tenant_id,events.c.ticket_id==ident)
        return tx.execute(query.order_by(events.c.revision.desc()).limit(20)).mappings().all()

    def update(self, tx, tenant_id, ident, values):
        tx.execute(update(tickets).where(tickets.c.tenant_id==tenant_id,tickets.c.id==ident).values(**values))

    def rating(self, tx, tenant_id, ident):
        return tx.execute(select(ratings).where(ratings.c.tenant_id==tenant_id,
                          ratings.c.ticket_id==ident)).mappings().first()

    def add_rating(self, tx, values):
        dialect_insert = postgres_insert if tx.dialect.name=='postgresql' else sqlite_insert
        added = tx.execute(dialect_insert(ratings).values(**values).on_conflict_do_nothing(
            index_elements=['ticket_id']).returning(ratings.c.ticket_id)).scalar_one_or_none() is not None
        return self.rating(tx,values['tenant_id'],values['ticket_id']), added
