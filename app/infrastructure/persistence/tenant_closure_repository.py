from sqlalchemy import select,update,insert
from app.infrastructure.persistence.tenant_closure_tables import closures

class SqlTenantClosure:
    def inventory(self, tx, tenant_id):
        from app.infrastructure.persistence.tenant_retention_inventory import inventory
        return inventory(tx, tenant_id)

    def get(self,tx,tenant_id):
        return tx.execute(select(closures).where(closures.c.tenant_id==tenant_id)).mappings().first()
    def save(self,tx,tenant_id,values,exists):
        statement=update(closures).where(closures.c.tenant_id==tenant_id) if exists else insert(closures).values(tenant_id=tenant_id)
        tx.execute(statement.values(**values))
