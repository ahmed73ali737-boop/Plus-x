from sqlalchemy import select,insert,update,func,and_,or_
from app.infrastructure.persistence.tenant_usage_tables import usage
from app.infrastructure.persistence.tenant_chat_file_tables import files


class SqlTenantUsage:
    def active(self,tx,tid,metric,operation_key):
        row=tx.execute(select(usage).where(usage.c.tenant_id==tid,usage.c.metric==metric,
            usage.c.operation_key==operation_key,usage.c.state.in_(('reserved','consumed')))).mappings().first()
        return dict(row) if row else None

    def get(self,tx,tid,metric,operation_key,period_key):
        row=tx.execute(select(usage).where(usage.c.tenant_id==tid,usage.c.metric==metric,
            usage.c.operation_key==operation_key,usage.c.period_key==period_key)).mappings().first()
        return dict(row) if row else None

    def add(self,tx,row):
        tx.execute(insert(usage).values(**row))

    def state(self,tx,row,state,at,*,snapshot=None):
        tx.execute(update(usage).where(usage.c.tenant_id==row['tenant_id'],usage.c.metric==row['metric'],
            usage.c.operation_key==row['operation_key'],usage.c.period_key==row['period_key']).values(state=state,updated_at=at,**({'snapshot':snapshot} if snapshot is not None else {})))

    def total(self,tx,tid,metric,period_key):
        return int(tx.execute(select(func.coalesce(func.sum(usage.c.amount),0)).where(
            usage.c.tenant_id==tid,usage.c.metric==metric,usage.c.period_key==period_key,
            usage.c.state.in_(('reserved','consumed')))).scalar_one())

    def retained_bytes(self,tx,tid):
        return int(tx.execute(select(func.coalesce(func.sum(files.c.size),0)).where(files.c.tenant_id==tid)).scalar_one())

    def history(self,tx,tid,after,limit):
        query=select(usage).where(usage.c.tenant_id==tid)
        if after:
            at,metric,operation_key,period_key=after
            query=query.where(or_(usage.c.created_at>at,
                and_(usage.c.created_at==at,usage.c.metric>metric),
                and_(usage.c.created_at==at,usage.c.metric==metric,usage.c.operation_key>operation_key),
                and_(usage.c.created_at==at,usage.c.metric==metric,usage.c.operation_key==operation_key,usage.c.period_key>period_key)))
        return [dict(row) for row in tx.execute(query.order_by(usage.c.created_at,usage.c.metric,usage.c.operation_key,usage.c.period_key).limit(limit)).mappings()]
