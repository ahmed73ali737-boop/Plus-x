from sqlalchemy import insert,select,update
from app.infrastructure.persistence.billing_party_tables import parties,grants,receipts
from app.infrastructure.persistence.tables import users
from app.infrastructure.persistence.tenant_repository import insert_once

class SqlBillingParty:
    def lock_users(self,tx,user_ids):
        # PostgreSQL FOR NO KEY UPDATE still serializes revocation and actor
        # edits, while allowing notification FK checks holding the tenant lock.
        return list(tx.execute(select(users.c.id,users.c.active).where(users.c.id.in_(sorted(set(user_ids)))).order_by(users.c.id).with_for_update(key_share=True)).mappings())
    def get(self,tx,tenant_id):
        return tx.execute(select(parties.c.value).where(parties.c.tenant_id==tenant_id)).scalar_one_or_none()
    def save(self,tx,tenant_id,value):
        if not insert_once(tx,parties,dict(tenant_id=tenant_id,value=value),['tenant_id']):
            tx.execute(update(parties).where(parties.c.tenant_id==tenant_id).values(value=value))
    def grant(self,tx,tenant_id,user_id):
        return tx.execute(select(grants.c.value).where(grants.c.tenant_id==tenant_id,grants.c.user_id==user_id)).scalar_one_or_none()
    def save_grant(self,tx,tenant_id,user_id,value):
        if not insert_once(tx,grants,dict(tenant_id=tenant_id,user_id=user_id,value=value),['tenant_id','user_id']):
            tx.execute(update(grants).where(grants.c.tenant_id==tenant_id,grants.c.user_id==user_id).values(value=value))
    def grants(self,tx,tenant_id,after,limit):
        rows=list(tx.execute(select(grants.c.value).where(grants.c.tenant_id==tenant_id,grants.c.user_id>after).order_by(grants.c.user_id).limit(limit+1)).scalars())
        return rows[:limit], rows[limit-1]['user_id'] if len(rows)>limit else None
    def receipt(self,tx,tenant_id,key):
        return tx.execute(select(receipts.c.value).where(receipts.c.tenant_id==tenant_id,receipts.c.request_key==key)).scalar_one_or_none()
    def add_receipt(self,tx,tenant_id,key,value):
        tx.execute(insert(receipts).values(tenant_id=tenant_id,request_key=key,value=value))
