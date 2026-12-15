from sqlalchemy import select, insert, update
from app.infrastructure.persistence.tenant_renewal_tables import renewals


class SqlTenantRenewals:
    def get(self,tx,tenant_id,ident):
        return tx.execute(select(renewals.c.value).where(renewals.c.tenant_id==tenant_id,renewals.c.id==ident)).scalar_one_or_none()

    def by_key(self,tx,tenant_id,key):
        return tx.execute(select(renewals.c.value).where(renewals.c.tenant_id==tenant_id,renewals.c.request_key==key)).scalar_one_or_none()

    def pending(self,tx,tenant_id):
        return tx.execute(select(renewals.c.value).where(renewals.c.tenant_id==tenant_id,renewals.c.status=='scheduled')).scalar_one_or_none()

    def list(self,tx,tenant_id):
        return tx.execute(select(renewals.c.value).where(renewals.c.tenant_id==tenant_id).order_by((renewals.c.status=='scheduled').desc(),renewals.c.id.desc()).limit(100)).scalars().all()

    def add(self,tx,row):
        tx.execute(insert(renewals).values(id=row['id'],tenant_id=row['tenant_id'],request_key=row['request']['request_key'],status=row['status'],value=row))

    def save(self,tx,row):
        tx.execute(update(renewals).where(renewals.c.tenant_id==row['tenant_id'],renewals.c.id==row['id']).values(status=row['status'],value=row))

    def candidates(self,tx,after,limit):
        return list(tx.execute(select(renewals.c.id,renewals.c.tenant_id).where(renewals.c.status=='scheduled',renewals.c.id>after).order_by(renewals.c.id).limit(limit)).mappings())

    def lock_actor(self,tx,ident):
        # PostgreSQL FOR NO KEY UPDATE still serializes revocation and actor
        # edits, while allowing notification FK checks holding the tenant lock.
        from app.infrastructure.persistence.tables import users
        return tx.execute(select(users.c.id,users.c.active).where(users.c.id==ident).with_for_update(key_share=True)).mappings().first()
