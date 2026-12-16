from sqlalchemy import select, update, insert, func, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.infrastructure.persistence.tenant_audit_export_tables import jobs, quota, retention


def one(tx, query):
    row = tx.execute(query).mappings().first()
    return dict(row) if row else None


class SqlTenantAuditExports:
    def lock_quota(self, tx):
        statement = pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert
        tx.execute(statement(quota).values(id=1).on_conflict_do_nothing())
        tx.execute(select(quota).where(quota.c.id == 1).with_for_update()).first()

    def retained_count(self, tx, tenant_id=None):
        # Expired files still consume reservation until explicit cleanup completes.
        query = select(func.count()).select_from(jobs).where(jobs.c.state != 'expired')
        if tenant_id is not None: query = query.where(jobs.c.tenant_id == tenant_id)
        return tx.execute(query).scalar_one()

    def by_key(self, tx, tenant_id, requester_id, key):
        return one(tx, select(jobs).where(jobs.c.tenant_id == tenant_id, jobs.c.requester_id == requester_id, jobs.c.request_key == key))

    def add(self, tx, row):
        tx.execute(insert(jobs).values(**row))

    def get(self, tx, ident, lock=False):
        query = select(jobs).where(jobs.c.id == ident)
        return one(tx, query.with_for_update() if lock else query)

    def list(self, tx, tenant_id):
        return [dict(r) for r in tx.execute(select(jobs).where(jobs.c.tenant_id == tenant_id).order_by(jobs.c.created_at.desc(), jobs.c.id).limit(50)).mappings()]

    def candidate(self, tx, at):
        return one(tx, select(jobs).where(jobs.c.expires_at > at,
            or_(jobs.c.state == 'queued', (jobs.c.state == 'running') & (jobs.c.lease_until <= at)))
            .order_by(jobs.c.created_at,jobs.c.id).limit(1).with_for_update(skip_locked=True))

    def update(self, tx, ident, changes):
        tx.execute(update(jobs).where(jobs.c.id == ident).values(**changes))

    def fenced(self, tx, job, at, changes):
        return tx.execute(update(jobs).where(jobs.c.id == job['id'],jobs.c.state == 'running',
            jobs.c.lease_token == job['lease_token'],jobs.c.attempt == job['attempt'],
            jobs.c.lease_until > at,jobs.c.expires_at > at).values(**changes)).rowcount == 1

    def retain(self,tx,values):
        tx.execute(insert(retention).values(**values))

    def retention_for(self,tx,tid,ids):
        c=retention.c
        return {r['job_id']:dict(r) for r in tx.execute(select(retention).where(
            c.tenant_id==tid,c.job_id.in_(ids))).mappings()}

    def expired(self, tx, at):
        from app.infrastructure.persistence.tenant_closure_tables import closures
        held=select(closures.c.tenant_id).where(closures.c.tenant_id==jobs.c.tenant_id,closures.c.legal_hold==1).exists()
        protected=select(retention.c.job_id).where(retention.c.job_id==jobs.c.id,
            retention.c.preserve_until>at).exists()
        # Held completed/failed files must not starve unrelated cleanup batches.
        # An expired held queued/running job is still visited once to release its
        # pending reservations, then retained until the hold is explicitly lifted.
        return [dict(r) for r in tx.execute(select(jobs).where(jobs.c.expires_at <= at,jobs.c.state != 'expired',
            or_(jobs.c.artifact.is_(None),~protected),
            or_(~held,jobs.c.state.in_(('queued','running')))).order_by(jobs.c.expires_at,jobs.c.id)
            .limit(100).with_for_update(skip_locked=True)).mappings()]

    def events(self, tx, tenant_id, limit, action=None, actor_id=None, before_at=None, before_id=None):
        # Do not load arbitrary historical detail objects or oversized values into
        # the worker. SQL bounds each selected scalar before JSON deserialization.
        from sqlalchemy import case, cast, String, and_
        from app.domain.tenant_audit import DETAILS
        from app.infrastructure.persistence.tables import audit
        keys = sorted({key for values in DETAILS.values() for key in values})
        projected = []
        for key in keys:
            value = audit.c.details[key]
            projected.append(case((func.length(cast(value,String)) <= 256,value),else_=None).label('detail_'+key))
        query = select(audit.c.id,audit.c.user_id,audit.c.action,audit.c.at,*projected).where(
            audit.c.site_id.is_(None),audit.c.details['tenant_id'].as_string()==tenant_id,
            audit.c.action.in_(tuple(DETAILS)))
        if action is not None: query=query.where(audit.c.action==action)
        if actor_id is not None: query=query.where(audit.c.user_id==actor_id)
        if before_at is not None:
            query=query.where(or_(audit.c.at<before_at,and_(audit.c.at==before_at,audit.c.id<before_id)))
        result=[]
        for raw in tx.execute(query.order_by(audit.c.at.desc(),audit.c.id.desc()).limit(limit)).mappings():
            row={key:raw[key] for key in ('id','user_id','action','at')}
            row['details']={key:raw['detail_'+key] for key in keys}
            result.append(row)
        return result
