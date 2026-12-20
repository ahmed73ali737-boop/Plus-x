"""Quota writes share the tenant lock and the business transaction.

Only configured metrics are metered. Existing message/export history is not
fabricated on opt-in. Historical storage scope remains chat files; registered-v2
is an explicit immutable plan-version choice.
"""
import json
from datetime import timedelta
from app.application.tenant_decisions import active as decision
from app.domain.values import new_id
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


def _new_operation(tx,tid,operation):
    tenant=persistence.tenants.lock_owner(tx,tid)
    require_active(tenant)
    from app.application.unsubscribed_policy import require_new
    # Export byte accounting is part of the already-defined export operation.
    require_new(tx,tid,'export_jobs' if operation=='export_bytes' else operation)


def _storage_used(tx,tid,value,inventory=None):
    if rules.storage_scope(value)=='registered-v2':
        return (inventory or persistence.tenant_usage.storage_inventory(tx,tid))['capacity_bytes']
    return inventory['chat_files'] if inventory is not None else persistence.tenant_usage.retained_bytes(tx,tid)


def _admission(ctx,metric):
    contract=ctx['contract']
    return {'plan_code':contract['plan_code'],'plan_version':contract['version'],
        'period_start':contract['period_start'],'period_end':contract['period_end'],
        'limit':ctx['policy']['limits'][metric],'financial_effect':'none','at':ctx['at'],
        **({'storage_scope':rules.storage_scope(ctx['policy'])} if metric=='storage_bytes' else {})}


def check_retained_capacity(tx,tid,*,operation='storage_bytes',category=None):
    """Guard a newly added registered component in the same business transaction.

    Caller holds the tenant lock before mutation (and before per-resource locks).
    Snapshot/media additions use this after insertion/pruning so rollback is
    atomic. Legacy chat-only plans do not acquire a new denominator implicitly.
    This inventory guard deliberately creates no historical usage events.
    """
    _new_operation(tx,tid,operation)
    ctx=context(tx,tid,require_service=True)
    value=ctx['policy'] if ctx else None
    covered=bool(ctx and rules.storage_scope(value)=='registered-v2')
    inventory=persistence.tenant_usage.storage_inventory(tx,tid)
    if category:
        rules.require_category_capacity(inventory,decision(tx,tid,'storage'),category,0)
    limit=value['limits']['storage_bytes'] if covered else None
    contracts.check(not covered or limit is None or inventory['capacity_bytes']<=limit,
                    'TENANT_USAGE_STORAGE_BYTES_EXCEEDED')
    return {'metered':covered,'storage_scope':rules.storage_scope(value),'limit':limit,
            'covered_bytes':inventory['capacity_bytes'] if covered else None,
            'known_retained_bytes':inventory['retained_bytes'],'financial_effect':'none',
            'admission':_admission(ctx,'storage_bytes') if covered else None}


def record(tx,tid,metric,resource_id,amount=1,*,reserved=False):
    # Callers authorize their operation first. This lock serializes all members,
    # plan changes and quota consumers; it never grants a role or room permission.
    _new_operation(tx,tid,metric)
    ctx=context(tx,tid,require_service=True)
    metered=bool(ctx and rules.metered(ctx['policy'],metric))
    storage_policy=decision(tx,tid,'storage') if metric=='storage_bytes' else None
    if not metered and not storage_policy:return None
    repo=persistence.tenant_usage
    key=rules.operation(resource_id)
    existing=repo.active(tx,tid,metric,key) if metered else None
    if existing:
        contracts.check(existing['amount']==amount,'USAGE_OPERATION_CONFLICT')
        return existing
    if storage_policy:
        rules.require_category_capacity(repo.storage_inventory(tx,tid),storage_policy,'chat_files',amount)
    if not metered:return None
    bucket='retained' if metric=='storage_bytes' else ctx['period_key']
    used=_storage_used(tx,tid,ctx['policy']) if metric=='storage_bytes' else repo.total(tx,tid,metric,bucket)
    rules.capacity(metric,used,amount,ctx['policy']['limits'][metric])
    state='reserved' if reserved else 'consumed'
    admission=_admission(ctx,metric)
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
             'limit':ctx['policy']['limits'][metric],'financial_effect':'none',
             **({'storage_scope':rules.storage_scope(ctx['policy'])} if metric=='storage_bytes' else {})}}
    if reserved:row['snapshot'].update(latest_reservation=admission,reservation_history=[admission])
    repo.add(tx,row)
    return row


def reserve_export_bytes(tx,tid,ident,size):
    """Reserve exact staged UTF-8 bytes under the live tenant and export-job locks.

    Called again immediately before publication. A period change reallocates
    an unconsumed reservation to the currently effective period, preserving the
    released record. Successful exports count once in their publication period.
    """
    contracts.check(type(size) is int and 0<size<=rules.MAX_LIMIT,'USAGE_AMOUNT_INVALID')
    _new_operation(tx,tid,'export_bytes')
    ctx=context(tx,tid,require_service=True)
    repo=persistence.tenant_usage
    at=billing.now();value=ctx['policy'] if ctx else None
    inventory=repo.storage_inventory(tx,tid)
    previous_storage=repo.storage_reservation(tx,tid,ident)
    previous_size=previous_storage['size_bytes'] if previous_storage and previous_storage['state']=='reserved' else 0
    covered=bool(ctx and rules.storage_scope(value)=='registered-v2')
    storage_policy=decision(tx,tid,'storage')
    rules.require_category_capacity(inventory,storage_policy,'audit_exports',size-previous_size)
    storage_limit=value['limits']['storage_bytes'] if covered else None
    if covered:rules.capacity('storage_bytes',inventory['capacity_bytes']-previous_size,size,storage_limit)
    key=rules.operation(ident)
    previous=repo.active(tx,tid,'export_bytes',key)
    metered=rules.metered(value,'export_bytes')
    if previous:
        contracts.check(previous['state']=='reserved','USAGE_OPERATION_CONFLICT')
        if not metered or previous['period_key']!=ctx['period_key']:
            repo.state(tx,previous,'released',at)
            previous=None
    if metered:
        bucket=ctx['period_key']
        used=repo.total(tx,tid,'export_bytes',bucket)-(previous['amount'] if previous else 0)
        rules.capacity('export_bytes',used,size,value['limits']['export_bytes'])
        old=previous or repo.get(tx,tid,'export_bytes',key,bucket)
        admission={**_admission(ctx,'export_bytes'),'amount':size}
        if old:
            snapshot=dict(old['snapshot'])
            history=list(snapshot.get('reservation_history',[]))
            latest=snapshot.get('latest_reservation',{})
            if old['state']=='released' or any(latest.get(k)!=v for k,v in admission.items() if k!='at'):
                history.append(admission)
            snapshot.update(latest_reservation=admission,reservation_history=history)
            repo.state(tx,old,'reserved',at,snapshot=snapshot,amount=size)
        else:
            repo.add(tx,{'tenant_id':tid,'metric':'export_bytes','operation_key':key,'period_key':bucket,
                'amount':size,'state':'reserved','created_at':at,'updated_at':at,
                'snapshot':{**{k:v for k,v in admission.items() if k not in ('at','amount')},
                    'latest_reservation':admission,'reservation_history':[admission]}})
    receipt={'bytes':size,'storage_scope':rules.storage_scope(value),'storage_metered':covered,
        'storage_limit':storage_limit,'export_metered':metered,
        'export_limit':value['limits']['export_bytes'] if metered else None,
        'period':{k:ctx['contract'][k] for k in ('plan_code','version','period_start','period_end')} if ctx else None,
        'financial_effect':'none','at':at}
    if storage_policy:
        receipt.update(category_policy_revision=storage_policy['revision'],
                       category_limit=storage_policy['values']['audit_exports'])
    history=list(previous_storage['receipt'].get('admission_history',[])) if previous_storage else []
    latest=history[-1] if history else {}
    if (not previous_storage or previous_storage['state']=='released'
            or any(latest.get(k)!=v for k,v in receipt.items() if k!='at')):
        history.append(dict(receipt))
    receipt['admission_history']=history
    repo.save_storage_reservation(tx,{'tenant_id':tid,'export_id':ident,'size_bytes':size,'state':'reserved',
        'created_at':at,'updated_at':at,'receipt':receipt})
    return receipt


def finish_export(tx,tid,ident,*,completed):
    persistence.tenants.lock_owner(tx,tid)
    repo=persistence.tenant_usage
    at=billing.now()
    for metric in ('export_jobs','export_bytes'):
        row=repo.active(tx,tid,metric,rules.operation(ident))
        if row and row['state']=='reserved':repo.state(tx,row,'consumed' if completed else 'released',at)
    repo.finish_storage_reservation(tx,tid,ident,'published' if completed else 'released',at)


def status(tx,user,tid,after='',limit=25):
    tenant=require_tenant_owner(tx,user,tid,lock=True)
    contracts.check(type(limit) is int and 1<=limit<=100,'USAGE_PAGE_INVALID')
    contracts.check(isinstance(after,str) and len(after)<=512,'USAGE_CURSOR_INVALID')
    cursor=None
    if after:
        try:cursor=json.loads(after)
        except (ValueError,TypeError):contracts.check(False,'USAGE_CURSOR_INVALID')
        contracts.check(isinstance(cursor,list) and len(cursor)==4 and all(isinstance(x,str) and len(x)<=64 and all(32<=ord(c)<127 for c in x) for x in cursor),'USAGE_CURSOR_INVALID')
    # Fix one instant after the ownership lock. A renewal boundary must not
    # combine the previous period's limits with the next period's counters.
    current=persistence.tenant_billing.get(tx,tid)
    at=billing.now()
    effective=contracts.access_contract(current,at)
    service_available=tenant['state']=='active' and (current is None or effective is not None)
    # Display the last contractual period even when it grants no current access.
    display=effective or current
    if effective is None and current and (current['status']=='pending' or contracts.instant(at)<contracts.instant(current['period_start'])):
        display=current.get('previous_access') or current
    display_policy=_policy(tx,display)
    enabled=bool(effective and display_policy)
    allowance_available=enabled and service_available
    repo=persistence.tenant_usage
    inventory=repo.storage_inventory(tx,tid,as_of=at)
    totals=repo.period_totals(tx,tid,rules.period(display)) if display else {}
    storage_scope=rules.storage_scope(display_policy)
    metrics={}
    for metric in rules.METRICS:
        if metric=='storage_bytes':
            known=_storage_used(tx,tid,display_policy,inventory)
            reserved=inventory['export_reservations'] if storage_scope=='registered-v2' else 0
        else:
            reserved=totals.get((metric,'reserved'),0)
            known=reserved+totals.get((metric,'consumed'),0)
        metered=rules.metered(display_policy,metric)
        cap=display_policy['limits'][metric] if metered else None
        # Missing export_bytes means unknown pre-opt-in history, never a claim
        # that zero bytes were exported or that an unlimited entitlement exists.
        used=None if metric=='export_bytes' and not metered else known
        threshold_state,utilization_pct,over_limit=rules.utilization(metered,allowance_available,cap,known)
        metrics[metric]={'used':used,'known_recorded':known,'metered':metered,'limit':cap,
            'reserved':reserved if metered else None,
            'committed':known-reserved if metered else None,
            'remaining':None if not allowance_available or not metered or cap is None else max(0,cap-known),
            'over_limit':over_limit,
            'utilization_pct':utilization_pct,
            'threshold_state':threshold_state,
            'reset_at':display['period_end'] if allowance_available and metered and metric!='storage_bytes' else None,
            'kind':'retained_registered_bytes' if metric=='storage_bytes' else 'period_consumed_and_reserved',
            'history_coverage':'known_inventory' if metric=='storage_bytes' else 'opt_in_only' if metered else 'not_metered_unknown_history'}
        if metric=='storage_bytes':metrics[metric]['storage_scope']=storage_scope
    rows=repo.history(tx,tid,cursor,limit+1);page=rows[:limit]
    next_after=json.dumps([page[-1][k] for k in ('created_at','metric','operation_key','period_key')],separators=(',',':')) if len(rows)>limit else None
    downloads=repo.download_summary(tx,tid,at[:10])
    return {'as_of':at,'service_available':service_available,'allowance_available':allowance_available,'period_source':'effective' if effective else 'historical' if display else 'none','enabled':enabled,'tenant_active':tenant['state']=='active','service_status':contracts.effective_status(current,at),
            'period':None if display is None else {k:display[k] for k in ('period_start','period_end','plan_code','version')},
            'category_limits':rules.category_limits(inventory,decision(tx,tid,'storage')),
            'downloads_today':downloads,
            'download_limit':rules.daily_limit(downloads,decision(tx,tid,'download')),
            'metrics':metrics,'history':page,'next_after':next_after,'financial_effect':'none',
            'storage_inventory':{**inventory,'semantics':'tenant_logical_bytes','quota_scope':storage_scope,
                'excluded':['unregistered_legacy_public_media','unmapped_platform_snapshots','private_export_temporary_files',
                            'certificate_assets','external_media','database_and_operational_files'],
                'excluded_bytes':None},
            'accounting':'opt_in_events_only; immutable_storage_scope; no_backfill; export_bytes_at_publication; reservations_release_on_failure_cancel_expiry'}


def admit_download(tx, tid, source, size, *, receiver=None):
    contracts.check(source in ('chat', 'audit_export') and type(size) is int and size >= 0,
                    'DOWNLOAD_MEASURE_INVALID')
    persistence.tenants.lock_owner(tx,tid)
    day = billing.now()[:10]
    repo = persistence.tenant_usage
    policy = decision(tx,tid,'download')
    if policy:
        quota = rules.daily_limit(repo.download_summary(tx,tid,day),policy)
        rules.require_download_capacity(quota, size)
    repo.admit_download(tx, tid, source, day, size)
    receipt = None
    if receiver:
        receipt = (new_id(),receiver,persistence.tenants.membership_stamp(tx,tid,receiver))
    return (tid, source, day, size, receipt)


def finish_download(engine, ticket, sent, ended, challenge=None):
    tid, source, day, expected, receipt = ticket
    complete = ended and sent == expected
    with persistence.transactions.write(engine) as tx:
        repo = persistence.tenant_usage
        repo.record_transfer(tx, tid, source, day, sent, complete)
        if complete and receipt and challenge:
            ident,uid,joined_at = receipt
            repo.save_download_receipt(tx,dict(tenant_id=tid,id=ident,source=source,day_utc=day,size_bytes=sent,
                proof=rules.download_proof(ident,uid,joined_at,challenge),
                expires_at=(contracts.instant(billing.now())+timedelta(hours=1)).isoformat()))


def confirm_download(tx, user, tid, ident, challenge):
    from app.application.tenants import require_tenant_member
    require_tenant_member(tx,user,tid,lock=True)
    repo = persistence.tenant_usage
    row = repo.download_receipt(tx,tid,ident)
    at = billing.now()
    stamp = persistence.tenants.membership_stamp(tx,tid,user['id'])
    rules.verify_download(row,ident,user['id'],stamp,challenge,at)
    if row['acknowledged_at'] is None:
        repo.confirm_download(tx,tid,ident,at)
    return dict(confirmed=True, replayed=row['acknowledged_at'] is not None)
