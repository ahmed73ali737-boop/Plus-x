"""Owner-only rehearsals. Each preview stands alone, never summed across alternatives."""
import hashlib
import json

from app.application.audit_service import write_audit
from app.application.tenant_decisions import active
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain import proration
from app.domain.tenant_decisions import allocation
from app.domain.tenant_billing import check, key
from app.domain.tenant_closure import require_open
from app.domain.tenants import require_active
from app.domain.values import now


def history(tx, user, tenant_id, before):
    persistence.billing_party.lock_users(tx, [user["id"]])
    require_tenant_owner(tx, user, tenant_id, lock=True)
    rows = persistence.tenant_billing.proration_page(tx, tenant_id, before)
    items = [dict(row['snapshot'], reversed_by=row['reversed_by']) for row in rows[:10]]
    return {'items': items, 'next_before': items[-1]['revision'] if len(rows) > 10 else None}


def _source(tx, tenant_id, receipt):
    store = persistence.tenant_billing
    saved = store.receipt(tx, tenant_id, receipt)
    check(saved and saved['request'].get('action') == 'proration_preview', 'PRORATION_PREVIEW_MISSING')
    preview = saved['response']
    code = preview['target_plan_code']
    current = store.get(tx, tenant_id)
    invoice = store.invoice(tx, tenant_id, preview['source_invoice_id'])
    plan = persistence.plan_catalog.locked(tx, code)
    check(plan and plan['published_version'] == preview['target_plan_version'], 'PRORATION_TARGET_STALE')
    published = persistence.plan_catalog.version(tx, code, preview['target_plan_version'])
    check(current and current.get('invoice_id') == preview['source_invoice_id'] and
          proration.compare_saved(preview, current, invoice, published)['state'] == 'same_inputs',
          'PRORATION_SOURCE_STALE')
    proration.verify_receipt(preview["simulation"], published)
    return preview


def _digest(tenant_id, actor_id, request_key, snapshot):
    # Never pin the clock or the next global revision, which unrelated trials may advance.
    payload = dict(tenant_id=tenant_id, actor_id=actor_id, request_key=request_key, item=snapshot)
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def record(tx, user, tenant_id, command, *, preview_only=False):
    persistence.billing_party.lock_users(tx, [user['id']])
    tenant = require_tenant_owner(tx, user, tenant_id, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tenant_id))
    store = persistence.tenant_billing
    request_key = command['request_key']
    inputs = {k:v for k,v in command.items() if k != 'request_key'}
    if inputs.get('preview_digest') is None:
        inputs.pop('preview_digest', None)
    if not inputs.get('settlements'):
        inputs.pop('settlements', None)  # retain compatibility with existing receipts
    old = store.proration_entry(tx, tenant_id, request_key=request_key)
    if old:
        check(not preview_only, 'PRORATION_TRIAL_ALREADY_RECORDED')
        check(old['actor_id'] == user['id'] and old['snapshot']['inputs'] == inputs,
              'BILLING_IDEMPOTENCY_CONFLICT')
        return {'item':old['snapshot'], 'replayed':True}
    receipt = 'proration-preview:' + key(inputs['preview_key'])
    action = inputs['action']
    check(not store.proration_entry(tx, tenant_id, receipt=receipt, action=action),
          'PRORATION_TRIAL_ALREADY_RECORDED')
    if action == 'simulate':
        check(inputs['original_revision'] is None and inputs['reason'] is None, 'PRORATION_TRIAL_INVALID')
        preview = _source(tx, tenant_id, receipt)
        delta = preview['simulation']['difference_minor']
        ledger = proration.settlement(delta, inputs.get('settlements', []))
        event = 'tenant_proration_trial_saved'
    else:
        original = store.proration_entry(tx, tenant_id, receipt=receipt, action='simulate')
        check(original and original['revision'] == inputs['original_revision'] and inputs['reason'],
              'PRORATION_TRIAL_INVALID')
        # Reverse exactly the stored amount, even if today's price or contract changed.
        preview = original['snapshot']['preview']
        delta = -original['snapshot']['delta_minor']
        check('settlements' not in inputs, 'PRORATION_TRIAL_INVALID')
        ledger = proration.compensate(original['snapshot'].get('ledger') or proration.settlement(-delta, []))
        event = 'tenant_proration_trial_reversed'
    pin = inputs.pop('preview_digest', None)
    snapshot = dict(inputs=inputs, preview=preview,
                    delta_minor=delta, ledger=ledger, resulting_minor=ledger['remaining_minor'],
                    financial_effect='none')
    from app.domain import trial_journal
    snapshot['journals'] = trial_journal.proration(snapshot)
    if action == 'simulate':
        policy = active(tx, tenant_id, 'proration')
        if policy and delta < 0:
            check(policy['values']['currency'] == preview['simulation']['currency'], 'DECISION_CURRENCY')
            snapshot.update(policy=policy, allocation=allocation(ledger['remaining_minor'], policy['values']))
    elif original['snapshot'].get('allocation'):
        snapshot.update(policy=original['snapshot']['policy'],
                        allocation={k: -v for k, v in original['snapshot']['allocation'].items()})
    if preview_only or pin:
        digest = _digest(tenant_id, user['id'], request_key, snapshot)
        if preview_only:
            return dict(item=snapshot, digest=digest, preview_only=True)
        check(pin == digest, 'PRORATION_TRIAL_PREVIEW_STALE')
        inputs['preview_digest'] = pin
    latest = store.proration_page(tx, tenant_id, None)
    revision = latest[0]['snapshot']['revision'] + 1 if latest else 1
    snapshot.update(revision=revision, created_at=now())
    check(store.append_proration(tx, dict(tenant_id=tenant_id, revision=revision,
          action=action, preview_receipt=receipt, request_key=request_key, snapshot=snapshot,
          actor_id=user['id'])), 'PRORATION_TRIAL_ALREADY_RECORDED')
    write_audit(tx, user, None, event, dict(tenant_id=tenant_id, revision=revision))
    return {'item':snapshot, 'replayed':False}


def review(tx, user, tenant_id, command):
    from app.domain import proration_review
    persistence.billing_party.lock_users(tx, [user['id']])
    require_tenant_owner(tx,user,tenant_id,lock=True)
    store = persistence.tenant_billing
    receipt = 'proration-preview:' + key(command['preview_key'])
    source = store.proration_entry(tx, tenant_id, receipt=receipt, action='simulate')
    check(source and source['revision']==command['revision'], 'PRORATION_PREVIEW_MISSING')
    undo = store.proration_entry(tx, tenant_id, receipt=receipt, action='reverse')
    check((undo['revision'] if undo else None)==command['reversal_revision'],
          'PRORATION_REVIEW_CHANGED')
    saved = store.receipt(tx,tenant_id,receipt)
    check(saved and saved['request'].get('action')=='proration_preview' and
          saved['response']==source['snapshot']['preview'] and
          source['snapshot']['revision']==source['revision'] and
          (not undo or undo['snapshot']['revision']==undo['revision']), 'PRORATION_EVIDENCE_INCOMPLETE')
    result=proration_review.worksheet(tenant_id, source['snapshot'], undo['snapshot'] if undo else None,
                                      command['accounts'], include_allocation=command.get('include_allocation', False))
    action='tenant_proration_review_prepared'
    if command['content'] is not None:
        result['comparison']=proration_review.compare(result,command['content'])
        action='tenant_proration_review_compared'
    write_audit(tx,user,None,action,dict(tenant_id=tenant_id, revision=source['revision']))
    return result
