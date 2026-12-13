"""Quota writes share the tenant lock and the business transaction.

Only configured contracts are metered. Existing message/export history is not
fabricated on opt-in. Storage always includes all retained registered chat files.
"""
import json
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application import tenant_billing as billing
from app.domain import tenant_billing as contracts, tenant_usage as rules
from app.domain.tenants import require_active


def _policy(tx,contract):
    if not contract:return None
    plan=persistence.plan_catalog.version(tx,contract['plan_code'],contract['version'])
    contracts.check(plan is not None,'PLAN_VERSION_NOT_FOUND')
    value=plan['definition'].get('usage_policy')
    return value if value and value['enabled'] else None


def context(tx,tid,*,require_service=False):
    current=persistence.tenant_billing.get(tx,tid)
    at=billing.now()
    contract=contracts.access_contract(current,at)
    value=_policy(tx,contract)
    if not value:
        # An enabled but inactive contract cannot bypass limits simply because
        # it has no effective access source. A legacy contract remains unchanged.
        configured=bool(current and (_policy(tx,current) or _policy(tx,current.get('previous_access'))))
        if require_service and configured and contract is None:contracts.check(False,'SUBSCRIPTION_INACTIVE')
        return None
    return {'contract':contract,'policy':value,'period_key':rules.period(contract),'at':at}


def require_service(tx,tid):
    return context(tx,tid,require_service=True)


def record(tx,tid,metric,resource_id,amount=1,*,reserved=False):
    # Callers authorize their operation first. This lock serializes all members,
    # plan changes and quota consumers; it never grants a role or room permission.
    tenant=persistence.tenants.lock_owner(tx,tid)
    require_active(tenant)
    ctx=context(tx,tid,require_service=True)
    if ctx is None:return None
    repo=persistence.tenant_usage
    key=rules.operation(resource_id)
    existing=repo.active(tx,tid,metric,key)
    if existing:
        contracts.check(existing['amount']==amount,'USAGE_OPERATION_CONFLICT')
        return existing
    bucket='retained' if metric=='storage_bytes' else ctx['period_key']
    used=repo.retained_bytes(tx,tid) if metric=='storage_bytes' else repo.total(tx,tid,metric,bucket)
    rules.capacity(metric,used,amount,ctx['policy']['limits'][metric])
    state='reserved' if reserved else 'consumed'
    contract=ctx['contract']
    admission={'plan_code':contract['plan_code'],'plan_version':contract['version'],
        'period_start':contract['period_start'],'period_end':contract['period_end'],
        'limit':ctx['policy']['limits'][metric],'financial_effect':'none','at':ctx['at']}
    previous=repo.get(tx,tid,metric,key,bucket)
    if previous:
        contracts.check(previous['amount']==amount,'USAGE_OPERATION_CONFLICT')
        snapshot=dict(previous['snapshot'])
        if reserved:
            # Preserve original evidence; a retry records the new admission terms.
            initial={**{k:v for k,v in snapshot.items() if k not in ('latest_reservation','reservation_history')},'at':previous['created_at']}
            history=list(snapshot.get('reservation_history',[initial]))
            snapshot.update(latest_reservation=admission,reservation_history=[*history,admission])
        repo.state(tx,previous,state,ctx['at'],snapshot=snapshot)
        return {**previous,'state':state,'updated_at':ctx['at'],'snapshot':snapshot}
    contract=ctx['contract']
    row={'tenant_id':tid,'metric':metric,'operation_key':key,'period_key':bucket,'amount':amount,'state':state,
         'created_at':ctx['at'],'updated_at':ctx['at'],'snapshot':{
             'plan_code':contract['plan_code'],'plan_version':contract['version'],
             'period_start':contract['period_start'],'period_end':contract['period_end'],
             'limit':ctx['policy']['limits'][metric],'financial_effect':'none'}}
    if reserved:row['snapshot'].update(latest_reservation=admission,reservation_history=[admission])
    repo.add(tx,row)
    return row


def finish_export(tx,tid,ident,*,completed):
    persistence.tenants.lock_owner(tx,tid)
    repo=persistence.tenant_usage
    row=repo.active(tx,tid,'export_jobs',rules.operation(ident))
    if row and row['state']=='reserved':repo.state(tx,row,'consumed' if completed else 'released',billing.now())


def status(tx,user,tid,after='',limit=25):
    tenant=require_tenant_owner(tx,user,tid,lock=True)
    contracts.check(type(limit) is int and 1<=limit<=100,'USAGE_PAGE_INVALID')
    contracts.check(isinstance(after,str) and len(after)<=512,'USAGE_CURSOR_INVALID')
    cursor=None
    if after:
        try:cursor=json.loads(after)
        except (ValueError,TypeError):contracts.check(False,'USAGE_CURSOR_INVALID')
        contracts.check(isinstance(cursor,list) and len(cursor)==4 and all(isinstance(x,str) and len(x)<=64 and all(32<=ord(c)<127 for c in x) for x in cursor),'USAGE_CURSOR_INVALID')
    ctx=context(tx,tid)
    current=persistence.tenant_billing.get(tx,tid)
    effective=contracts.access_contract(current,billing.now())
    service_available=tenant['state']=='active' and (current is None or effective is not None)
    # Display the last contractual period even when it grants no current access.
    display=effective or current
    if effective is None and current and (current['status']=='pending' or contracts.instant(billing.now())<contracts.instant(current['period_start'])):
        display=current.get('previous_access') or current
    display_policy=ctx['policy'] if ctx else _policy(tx,display)
    allowance_available=bool(ctx and service_available)
    repo=persistence.tenant_usage
    metrics={}
    for metric in rules.METRICS:
        used=repo.retained_bytes(tx,tid) if metric=='storage_bytes' else repo.total(tx,tid,metric,rules.period(display)) if display else 0
        cap=display_policy['limits'][metric] if display_policy else None
        metrics[metric]={'used':used,'limit':cap,'remaining':None if not allowance_available or cap is None else max(0,cap-used),
            'over_limit':cap is not None and used>cap,'reset_at':display['period_end'] if allowance_available and metric!='storage_bytes' else None,
            'kind':'retained_registered_bytes' if metric=='storage_bytes' else 'period_consumed_and_reserved'}
    rows=repo.history(tx,tid,cursor,limit+1);page=rows[:limit]
    next_after=json.dumps([page[-1][k] for k in ('created_at','metric','operation_key','period_key')],separators=(',',':')) if len(rows)>limit else None
    return {'service_available':service_available,'allowance_available':allowance_available,'period_source':'effective' if ctx else 'historical' if display else 'none','enabled':ctx is not None,'tenant_active':tenant['state']=='active','service_status':contracts.effective_status(current,billing.now()),
            'period':None if display is None else {k:display[k] for k in ('period_start','period_end','plan_code','version')},
            'metrics':metrics,'history':page,'next_after':next_after,'financial_effect':'none',
            'accounting':'opt_in_events_only; retained_storage_includes_existing_files; export_reservations_release_on_failure_cancel_expiry'}
