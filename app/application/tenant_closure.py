from datetime import datetime,timedelta,timezone
from app.application.tenant_decisions import active
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain.tenant_billing import check
from app.domain import now
from app.domain import tenant_closure as rules
from app.core.security import digest
from app.core.serialization import canonical_json


def detail(tx,user,tenant_id):
    require_tenant_owner(tx,user,tenant_id)
    return {'closure':rules.view(persistence.tenant_closure.get(tx,tenant_id),now())}


def retention_preview(tx, user, tenant_id):
    require_tenant_owner(tx, user, tenant_id, lock=True)
    at = now()
    row = rules.view(persistence.tenant_closure.get(tx, tenant_id), at)
    inventory = persistence.tenant_closure.inventory(tx, tenant_id)
    blockers = ['APPROVED_ERASURE_POLICY_REQUIRED', 'BACKUP_SCOPE_UNVERIFIED', 'SHARED_IDENTITY_POLICY_REQUIRED',
                'FINANCIAL_AND_CONSENT_RECORDS_PRESERVED']
    if row['legal_hold']:
        blockers.append('LEGAL_HOLD_ACTIVE')
    if not row['closed_at']:
        blockers.append('TENANT_NOT_CLOSED')
    elif not row['retention_elapsed']:
        blockers.append('RETENTION_PERIOD_NOT_ELAPSED')
    if inventory['active_export_jobs']:
        blockers.append('EXPORT_JOBS_ACTIVE')
    basis = {'tenant_id': tenant_id, 'closure': row, 'inventory': inventory, 'blockers': blockers}
    policy = active(tx, tenant_id, 'retention')
    if policy:
        basis['retention_policy'] = policy
    classes = active(tx, tenant_id, 'retention_classes')
    if classes:
        basis['retention_classes'] = classes
    return {**basis, 'as_of': at, 'review': rules.review(row, inventory, at), 'preview_hash': digest(canonical_json(basis)),
            'destruction_authorized': False, 'deletion_performed': False,
            'scope': 'registered_records_only_no_file_or_backup_scan'}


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
        policy = active(tx, tenant_id, 'retention')
        check(not policy or days >= policy['values']['minimum_days'], 'DECISION_RETENTION')
        check(not row or not row['closed_at'] or days >= row['retention_days'], 'DECISION_RETENTION')
        classes = active(tx, tenant_id, 'retention_classes')
        if classes:
            check(days >= max(classes['values'][k] for k in ('chat_days','media_days','support_days')),
                  'DECISION_RETENTION')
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
