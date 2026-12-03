from sqlalchemy import select, insert, update
from app.infrastructure.persistence.tenant_service_settings_tables import service_settings as settings, service_settings_receipts as receipts
from app.infrastructure.persistence.tenant_repository import insert_once
from app.domain.tenant_service_settings import same

class SqlTenantServiceSettings:
    def get(self,tx,tenant_id):
        return tx.execute(select(settings).where(settings.c.tenant_id==tenant_id)).mappings().first()

    def save(self,tx,tenant_id,values,expected_revision):
        if expected_revision == 0:
            same(insert_once(tx,settings,dict(tenant_id=tenant_id,**values),['tenant_id']),True)
        else:
            result=tx.execute(update(settings).where(settings.c.tenant_id==tenant_id,settings.c.revision==expected_revision).values(**values))
            same(result.rowcount,1)

    def receipt(self,tx,tenant_id,request_key):
        return tx.execute(select(receipts).where(receipts.c.tenant_id==tenant_id,receipts.c.request_key==request_key)).mappings().first()

    def add_receipt(self,tx,tenant_id,request_key,fingerprint,revision):
        tx.execute(insert(receipts).values(tenant_id=tenant_id,request_key=request_key,fingerprint=fingerprint,revision=revision))
