"""Tenant-scoped records. Shared actor/tenant locks precede these row locks."""
import json
from sqlalchemy import and_, func, insert, or_, select, update

from app.domain.errors import Unavailable
from app.infrastructure.persistence.metadata_record_tables import counters, events, pending, receipts, records
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.tables import sites, users
from app.infrastructure.persistence.tenant_repository import insert_once
from app.infrastructure.persistence.tenant_tables import tenant_memberships


def _row(value):
    if value is None:
        return None
    result = dict(value)
    for key in ('values', 'contributors', 'result', 'transition_payload'):
        if isinstance(result.get(key), str):
            try:
                result[key] = json.loads(result[key])
            except (ValueError, TypeError):
                raise Unavailable('METADATA_STORED_RECORD_INVALID') from None
    return result


def _one(tx, statement):
    return _row(tx.execute(statement).mappings().first())


def _all(tx, statement):
    return [_row(row) for row in tx.execute(statement).mappings()]


class SqlMetadataRecords:
    def get(self, tx, tenant_id, record_id, lock=False):
        query = select(records).where(records.c.tenant_id == tenant_id, records.c.id == record_id)
        return _one(tx, query.with_for_update() if lock else query)

    def list(self, tx, tenant_id, *, definition_id=None, state=None, after=None, limit=250):
        query = select(records).where(records.c.tenant_id == tenant_id)
        if definition_id:
            query = query.where(records.c.definition_id == definition_id)
        if state:
            query = query.where(records.c.state == state)
        if after:
            query = query.where(or_(records.c.created_at < after[0],
                and_(records.c.created_at == after[0], records.c.id > after[1])))
        return _all(tx, query.order_by(records.c.created_at.desc(), records.c.id).limit(limit))

    def count(self, tx, tenant_id):
        return tx.execute(select(func.count()).select_from(records).where(records.c.tenant_id == tenant_id)).scalar_one()

    def next_number(self, tx, tenant_id, definition_id):
        insert_once(tx, counters, {'tenant_id': tenant_id, 'definition_id': definition_id, 'last_number': 0},
                    ['tenant_id', 'definition_id'])
        query = update(counters).where(counters.c.tenant_id == tenant_id,
            counters.c.definition_id == definition_id).values(last_number=counters.c.last_number + 1)
        return tx.execute(query.returning(counters.c.last_number)).scalar_one()

    def add(self, tx, row):
        tx.execute(insert(records).values(**row))

    def change(self, tx, tenant_id, record_id, revision, values):
        return tx.execute(update(records).where(records.c.tenant_id == tenant_id, records.c.id == record_id,
            records.c.revision == revision, records.c.revision < 2147483647).values(**values, revision=revision + 1)
            .returning(records.c.id)).first() is not None

    def receipt(self, tx, tenant_id, actor_id, request_key):
        return _one(tx, select(receipts).where(receipts.c.tenant_id == tenant_id,
            receipts.c.actor_id == actor_id, receipts.c.request_key == request_key))

    def add_receipt(self, tx, row):
        tx.execute(insert(receipts).values(**row))

    def history(self, tx, tenant_id, record_id, *, before=None, limit=50):
        query = select(events).where(events.c.tenant_id == tenant_id, events.c.record_id == record_id)
        if before is not None:
            query = query.where(events.c.revision < before)
        return _all(tx, query.order_by(events.c.revision.desc()).limit(limit + 1))

    def add_event(self, tx, row):
        tx.execute(insert(events).values(**row))

    def pending(self, tx, tenant_id, record_id, ident=None):
        query = select(pending).where(pending.c.tenant_id == tenant_id, pending.c.record_id == record_id)
        if ident:
            query = query.where(pending.c.id == ident)
        else:
            query = query.where(pending.c.status == 'pending')
        return _one(tx, query.order_by(pending.c.created_at.desc(), pending.c.id))

    def add_pending(self, tx, row):
        tx.execute(insert(pending).values(**row))

    def close_pending(self, tx, tenant_id, ident, values):
        return tx.execute(update(pending).where(pending.c.tenant_id == tenant_id,
            pending.c.id == ident, pending.c.status == 'pending').values(**values)
            .returning(pending.c.id)).first() is not None

    def pending_expiry(self, tx, tenant_id):
        return dict(tx.execute(select(pending.c.record_id, pending.c.expires_at).where(
            pending.c.tenant_id == tenant_id, pending.c.status == 'pending')).all())

    def active_members(self, tx, tenant_id, *, limit=201, q=''):
        query = select(users.c.id, users.c.name).join(tenant_memberships,
            tenant_memberships.c.user_id == users.c.id).where(tenant_memberships.c.tenant_id == tenant_id,
            users.c.active == 1, users.c.must_change_password == 0)
        if q:
            query = query.where(func.lower(users.c.name).contains(q, autoescape=True))
        return _all(tx, query.order_by(users.c.name, users.c.id).limit(limit))

    def member(self, tx, tenant_id, actor_id):
        return _one(tx, select(users.c.id, users.c.name).join(tenant_memberships,
            tenant_memberships.c.user_id == users.c.id).where(tenant_memberships.c.tenant_id == tenant_id,
            tenant_memberships.c.user_id == actor_id, users.c.active == 1, users.c.must_change_password == 0))

    def sites(self, tx, tenant_id, *, limit=201):
        return _all(tx, select(sites.c.id, sites.c.kind, sites.c.event_id, sites.c.parent_id,
            sites.c.slug, sites.c.draft['title'].as_string().label('label')).join(resource_ownerships, and_(resource_ownerships.c.resource_id == sites.c.id,
            resource_ownerships.c.kind == sites.c.kind)).where(resource_ownerships.c.tenant_id == tenant_id,
            sites.c.kind.in_(('event', 'agency'))).order_by(sites.c.id).limit(limit))
