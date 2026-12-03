from datetime import datetime,timedelta,timezone
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain import now
from app.domain import tenant_closure as rules


def detail(tx,user,tenant_id):
    require_tenant_owner(tx,user,tenant_id)
    return {'closure':rules.view(persistence.tenant_closure.get(tx,tenant_id),now())}


def change(tx,user,tenant_id,body,operation):
    tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
    row=persistence.tenant_closure.get(tx,tenant_id)
    current=row['revision'] if row else 0
    revision=rules.revision(body)
    at=now()
    values=dict(row) if row else dict(closed_at=None,retain_until=None,retention_days=None,legal_hold=0)
    values.pop('tenant_id',None)
    if operation=='close':
        days=rules.retention(body)
        if row and row['closed_at'] and row['retention_days']==days and revision in (current,current-1):
            return detail(tx,user,tenant_id)
        rules.check_revision(current,revision)
        values.update(closed_at=at,retention_days=days,retain_until=(datetime.fromisoformat(at)+timedelta(days=days)).isoformat())
        if tenant['state']!='suspended':
            persistence.tenants.set_lifecycle(tx,tenant_id,'suspended')
    elif operation=='reopen':
        if row and not row['closed_at'] and revision in (current,current-1):
            return detail(tx,user,tenant_id)
        rules.check_revision(current,revision)
        values.update(closed_at=None,retain_until=None)
    else:
        enabled=rules.hold(body)
        if row and bool(row['legal_hold'])==enabled and revision in (current,current-1):
            return detail(tx,user,tenant_id)
        rules.check_revision(current,revision)
        values['legal_hold']=int(enabled)
    values['revision']=current+1
    persistence.tenant_closure.save(tx,tenant_id,values,row is not None)
    write_audit(tx,user,None,'tenant_closure_'+operation,{'tenant_id':tenant_id,'revision':current+1})
    return detail(tx,user,tenant_id)
