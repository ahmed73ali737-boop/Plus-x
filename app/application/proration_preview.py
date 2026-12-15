"""Saved simulation evidence, separate from subscription mutation and settlement."""
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain import proration
from app.domain.tenant_billing import check,key
from app.domain.commercial_plans import plan_code,revision
from app.domain.tenants import require_active
from app.domain.values import now


def preview(tx,actor,tenant_id,body):
    tenant=require_tenant_owner(tx,actor,tenant_id,lock=True)
    require_active(tenant)
    request={'action':'proration_preview','request_key':key(body.get('request_key')),
             'revision':revision(body.get('revision')),'plan_code':plan_code(body.get('plan_code')),
             'version':revision(body.get('version')),'effective_at':proration.instant(body.get('effective_at')).isoformat()}
    # Legacy clients may deliberately simulate a pinned historical version.
    # The catalog UI requires the selected version to still be published.
    if 'require_latest_target' in body:
        check(type(body['require_latest_target']) is bool, 'PRORATION_TARGET_GUARD_INVALID')
        request['require_latest_target'] = body['require_latest_target']
    receipt_key='proration-preview:'+request['request_key']
    check(len(receipt_key)<=140,'BILLING_KEY_INVALID')
    store=persistence.tenant_billing
    saved=store.receipt(tx,tenant_id,receipt_key)
    if saved:
        check(saved['request']==request,'BILLING_IDEMPOTENCY_CONFLICT')
        return saved['response']
    current=store.get(tx,tenant_id)
    check(current is not None and current['revision']==request['revision'],'BILLING_REVISION_CONFLICT')
    check(current['status']=='active','PRORATION_SETTLED_CONTRACT_REQUIRED')
    invoice=store.invoice(tx,tenant_id,current['invoice_id'])
    check(invoice is not None and invoice['status']=='settled','PRORATION_SETTLED_CONTRACT_REQUIRED')
    if request.get('require_latest_target'):
        latest = persistence.plan_catalog.locked(tx, request['plan_code'])
        check(latest is not None and latest['published_version'] == request['version'], 'PRORATION_TARGET_STALE')
    plan=persistence.plan_catalog.version(tx,request['plan_code'],request['version'])
    check(plan is not None,'PLAN_VERSION_NOT_FOUND')
    definition=plan['definition']
    settings=definition.get('proration_preview',{'enabled':False,'basis':'seconds','rounding':'half_up'})
    result=proration.calculate(settings,invoice,definition['price'],current['period_start'],current['period_end'],request['effective_at'])
    # Store explicit allowlisted prices rather than invoice metadata in calculation evidence.
    result['old_price']={k:invoice[k] for k in ('amount_minor','currency','interval','minor_unit_exponent')}
    response={'simulation':result,'source_invoice_id':invoice['id'],'source_subscription_revision':current['revision'],
              'target_plan_code':plan['plan_code'],'target_plan_version':plan['version'],'created_at':now(),
              'actor_id':actor['id'],'request_key':request['request_key'],
              'notice':'simulation_only_no_balance_invoice_or_subscription_change'}
    store.add_receipt(tx,tenant_id,receipt_key,{'request':request,'response':response})
    write_audit(tx,actor,None,'tenant_proration_preview_saved',{'tenant_id':tenant_id,'plan_code':plan['plan_code'],'revision':plan['version']})
    return response


def compare_history(tx, tenant_id, page):
    """Enrich a bounded receipt page without saving new calculations or exposing drafts."""
    previews = [(item, item['snapshot']['response']) for item in page['items']
                if item['snapshot'].get('request', {}).get('action') == 'proration_preview'
                and item['snapshot'].get('response', {}).get('simulation')]
    if not previews:
        return page
    codes = {saved['target_plan_code'] for _, saved in previews if isinstance(saved.get('target_plan_code'), str)}
    published = persistence.plan_catalog.published_for(tx, codes)
    store = persistence.tenant_billing
    current = store.get(tx, tenant_id)
    invoice = store.invoice(tx, tenant_id, current['invoice_id']) if current and current.get('invoice_id') else None
    for item, saved in previews:
        target = saved.get('target_plan_code')
        plan = published.get(target) if isinstance(target, str) else None
        item['proration_comparison'] = proration.compare_saved(saved, current, invoice, plan)
    return page
