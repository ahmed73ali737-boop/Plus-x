from sqlalchemy import select, insert, update
from app.infrastructure.persistence.tenant_service_settings_tables import service_settings as settings, service_settings_receipts as receipts, tax_drafts, policies, tax_credits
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

    def tax_history(self, tx, tenant_id, before):
        query = select(tax_drafts).where(tax_drafts.c.tenant_id == tenant_id)
        if before is not None:
            query = query.where(tax_drafts.c.revision < before)
        return tx.execute(query.order_by(tax_drafts.c.revision.desc()).limit(11)).mappings().all()

    def tax_receipt(self, tx, tenant_id, key):
        return tx.execute(select(tax_drafts).where(tax_drafts.c.tenant_id == tenant_id,
            tax_drafts.c.request_key == key)).mappings().first()

    def append_tax(self, tx, values):
        return insert_once(tx, tax_drafts, values, ['tenant_id', 'revision'])

    def policy_page(self, tx, tenant_id, area, before):
        query = select(policies).where(policies.c.tenant_id == tenant_id, policies.c.area == area)
        if before is not None:
            query = query.where(policies.c.revision < before)
        return tx.execute(query.order_by(policies.c.revision.desc()).limit(11)).mappings().all()

    def policy_receipt(self, tx, tenant_id, key):
        return tx.execute(select(policies).where(policies.c.tenant_id == tenant_id,
            policies.c.request_key == key)).mappings().first()

    def append_policy(self, tx, values):
        return insert_once(tx, policies, values, ['tenant_id', 'area', 'revision'])

    def credits(self, tx, tid, draft):
        c = tax_credits.c
        return tx.execute(select(c.snapshot).where(c.tenant_id == tid, c.draft_revision == draft)
                          .order_by(c.sequence).limit(201)).scalars().all()

    def credit_receipt(self, tx, tid, key):
        c = tax_credits.c
        return tx.execute(select(tax_credits).where(c.tenant_id == tid, c.request_key == key)).mappings().first()

    def append_credit(self, tx, values):
        return insert_once(tx, tax_credits, values, ['tenant_id','draft_revision','sequence'])
