from sqlalchemy import select,update,insert
from app.infrastructure.persistence.tenant_repository import insert_once
from app.infrastructure.persistence.tenant_faq_tables import catalogs,receipts
class SqlFaq:
    def get(self,tx,scope):
        return tx.execute(select(catalogs).where(catalogs.c.scope_key==scope)).mappings().first()
    def lock(self,tx,scope,tenant_id):
        insert_once(tx,catalogs,dict(scope_key=scope,tenant_id=tenant_id,revision=0,draft=[],published=[],published_revision=0,published_at=None),['scope_key'])
        return tx.execute(select(catalogs).where(catalogs.c.scope_key==scope).with_for_update()).mappings().one()
    def save(self,tx,scope,values):
        tx.execute(update(catalogs).where(catalogs.c.scope_key==scope).values(**values))
    def receipt(self,tx,scope,key):
        return tx.execute(select(receipts).where(receipts.c.scope_key==scope,receipts.c.request_key==key)).mappings().first()
    def add_receipt(self,tx,scope,key,fingerprint,revision):
        tx.execute(insert(receipts).values(scope_key=scope,request_key=key,fingerprint=fingerprint,revision=revision))
