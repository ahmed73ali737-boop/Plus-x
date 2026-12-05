"""Opt-in single renewal, applied explicitly by the current consenting owner.

No worker, provider action, proration or automatic settlement; published access policy is validated.
All reads of fences and mutations occur under the existing tenant lock.
"""
from app.application import tenant_billing as billing
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain.tenant_billing import check
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.errors import NotFound
from app.domain.values import new_id

repository=None  # Bound by the API composition installer; replaceable in tests.


def _authority(tx,user,tenant_id):
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    require_tenant_owner(tx,user,tenant_id)
    return ownership


def _fence(tx,user,tenant_id,ownership):
    closure=persistence.tenant_closure.get(tx,tenant_id)
    require_active(ownership)
    require_open(closure)
    return dict(owner_id=user['id'],owner_revision=ownership['revision'],state_revision=ownership['state_revision'],
                membership_stamp=persistence.tenants.membership_stamp(tx,tenant_id,user['id']),
                closure_revision=closure['revision'] if closure else 0)


def status(tx,user,tenant_id):
    _authority(tx,user,tenant_id)
    return {'renewals':repository.list(tx,tenant_id),'application':'explicit_owner_only'}


def schedule(tx,user,tenant_id,body):
    ownership=_authority(tx,user,tenant_id)
    fence=_fence(tx,user,tenant_id,ownership)
    check(body.get('consent') is True,'RENEWAL_CONSENT_REQUIRED')
    data=billing.rules.fields('renew',body)
    existing=repository.by_key(tx,tenant_id,data['request_key'])
    if existing:
        check(existing['request']==data and existing['fence']==fence,'RENEWAL_IDEMPOTENCY_CONFLICT')
        return {'renewal':existing}
    current=persistence.tenant_billing.get(tx,tenant_id)
    billing.rules.transition(current,'renew',data)
    plan=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
    check(plan is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    billing.rules.require_plan_period(data,plan['definition'])
    billing.rules.access_deadline({**data,'access_policy':plan['definition'].get('access_policy',{})})
    check(repository.pending(tx,tenant_id) is None,'RENEWAL_ALREADY_SCHEDULED')
    check(data['period_start']>billing.now(),'RENEWAL_START_NOT_FUTURE')
    row=dict(id=new_id(),tenant_id=tenant_id,status='scheduled',request=data,fence=fence,
             definition=plan['definition'],created_at=billing.now(),due_at=data['period_start'],result=None)
    repository.add(tx,row)
    write_audit(tx,user,None,'tenant_renewal_scheduled',{'tenant_id':tenant_id,'renewal_id':row['id']})
    return {'renewal':row}


def cancel(tx,user,tenant_id,ident):
    _authority(tx,user,tenant_id)
    row=repository.get(tx,tenant_id,ident)
    check(row is not None,'RENEWAL_NOT_FOUND',NotFound)
    if row['status']=='cancelled':
        return {'renewal':row}
    check(row['status']=='scheduled','RENEWAL_STATE_CONFLICT')
    row={**row,'status':'cancelled','cancelled_at':billing.now()}
    repository.save(tx,row)
    write_audit(tx,user,None,'tenant_renewal_cancelled',{'tenant_id':tenant_id,'renewal_id':ident})
    return {'renewal':row}


def apply(tx,user,tenant_id,ident):
    ownership=_authority(tx,user,tenant_id)
    row=repository.get(tx,tenant_id,ident)
    check(row is not None,'RENEWAL_NOT_FOUND',NotFound)
    fence=_fence(tx,user,tenant_id,ownership)
    check(row['fence']==fence,'RENEWAL_AUTHORITY_CHANGED')
    if row['status']=='applied':
        return {'renewal':row}
    check(row['status']=='scheduled','RENEWAL_STATE_CONFLICT')
    check(row['due_at']<=billing.now(),'RENEWAL_NOT_DUE')
    current=persistence.tenant_billing.get(tx,tenant_id)
    billing.rules.transition(current,'renew',row['request'])
    # Existing billing path rechecks revision, current plan, quotas and period.
    # A generated key cannot collide with an unrelated client billing operation.
    result=billing.mutate(tx,user,tenant_id,'renew',{**row['request'],'request_key':'scheduled-renewal:'+ident})
    row={**row,'status':'applied','applied_at':billing.now(),'result':result}
    repository.save(tx,row)
    return {'renewal':row}


def plan(tx,user,tenant_id,code,version):
    require_tenant_owner(tx,user,tenant_id)
    result=persistence.plan_catalog.version(tx,code,version)
    check(result is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    return {'plan':result}
