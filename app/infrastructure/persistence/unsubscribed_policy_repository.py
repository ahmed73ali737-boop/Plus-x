from sqlalchemy import select, update, insert, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.unsubscribed_policy_tables import drafts, versions, transitions, receipts


def one(tx, query):
    row = tx.execute(query).mappings().first()
    return dict(row) if row else None


def save(tx, table, key, expected, values):
    if expected == 0:
        factory = pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert
        return tx.execute(factory(table).values(**key, revision=1, **values).on_conflict_do_nothing(
            index_elements=list(key)).returning(table.c.revision)).scalar_one_or_none() is not None
    conditions = [table.c[k] == v for k, v in key.items()]
    return tx.execute(update(table).where(*conditions, table.c.revision == expected).
        values(revision=expected + 1, **values).returning(table.c.revision)).scalar_one_or_none() is not None


class SqlUnsubscribedPolicy:
    def inventory(self, tx, tenant_id):
        from app.infrastructure.persistence.tenant_tables import tenant_memberships
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
        from app.infrastructure.persistence.device_tenant_tables import device_tenant_bindings
        from app.infrastructure.persistence.tables import devices
        from app.infrastructure.persistence.metadata_record_tables import records as metadata_records
        from app.infrastructure.persistence.metadata_definition_tables import definitions as metadata_definitions
        return {
            'users': tx.execute(select(func.count()).select_from(tenant_memberships).where(tenant_memberships.c.tenant_id == tenant_id)).scalar_one(),
            'sites': tx.execute(select(func.count()).select_from(resource_ownerships).where(resource_ownerships.c.tenant_id == tenant_id,
                resource_ownerships.c.kind.in_(('event', 'agency')))).scalar_one(),
            'devices': tx.execute(select(func.count()).select_from(device_tenant_bindings).join(devices,
                devices.c.id == device_tenant_bindings.c.device_id).where(device_tenant_bindings.c.tenant_id == tenant_id,
                devices.c.status == 'active')).scalar_one(),
            'metadata_records': tx.execute(select(func.count()).select_from(metadata_records).where(
                metadata_records.c.tenant_id == tenant_id)).scalar_one(),
            'metadata_definitions': tx.execute(select(func.count()).select_from(metadata_definitions).where(
                metadata_definitions.c.tenant_id == tenant_id)).scalar_one(),
        }

    def draft(self, tx, lock=False):
        query = select(drafts).where(drafts.c.id == 'default')
        return one(tx, query.with_for_update() if lock else query)

    def save_draft(self, tx, expected, values):
        return save(tx, drafts, {'id': 'default'}, expected, values)

    def versions(self, tx):
        return [dict(row) for row in tx.execute(select(versions).order_by(versions.c.version.desc()).limit(100)).mappings()]

    def version(self, tx, version):
        return one(tx, select(versions).where(versions.c.version == version))

    def publication_by_key(self, tx, actor_id, key):
        return one(tx, select(versions).where(versions.c.approved_by == actor_id, versions.c.request_key == key))

    def publish(self, tx, row):
        tx.execute(insert(versions).values(**row))

    def transition(self, tx, tenant_id):
        return one(tx, select(transitions).where(transitions.c.tenant_id == tenant_id))

    def save_transition(self, tx, tenant_id, expected, values):
        return save(tx, transitions, {'tenant_id': tenant_id}, expected, values)

    def transition_by_key(self, tx, tenant_id, actor_id, key):
        return one(tx, select(receipts).where(receipts.c.tenant_id == tenant_id,
            receipts.c.actor_id == actor_id, receipts.c.request_key == key))

    def add_receipt(self, tx, row):
        tx.execute(insert(receipts).values(**row))

    def history(self, tx, tenant_id):
        return [dict(row) for row in tx.execute(select(receipts).where(receipts.c.tenant_id == tenant_id).
            order_by(receipts.c.created_at.desc(), receipts.c.id.desc()).limit(30)).mappings()]
