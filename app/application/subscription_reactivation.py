"""Explicit full-price new-period request; never silently restores an old contract."""
import hashlib
import json

from app.application import tenant_billing as billing
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.errors import NotFound


def preview(tx, user, tenant_id, body):
    rules = billing.rules
    tenant = require_tenant_owner(tx, user, tenant_id, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tenant_id))
    data = rules.fields('renew', body)
    store = persistence.tenant_billing
    current = store.get(tx, tenant_id)
    rules.transition(current, 'renew', data)
    at = rules.instant(billing.now())
    rules.check(current['status'] == 'cancelled' or
                rules.effective_status(current, billing.now()) == 'expired',
                'REACTIVATION_NOT_ELIGIBLE')
    rules.check(rules.instant(current['period_end']) <= at,
                'REACTIVATION_PREVIOUS_PERIOD_NOT_ENDED')
    rules.check(rules.instant(data['period_start']) <= at < rules.instant(data['period_end']),
                'REACTIVATION_PERIOD_NOT_CURRENT')
    plan = persistence.plan_catalog.version(tx, data['plan_code'], data['version'])
    rules.check(plan is not None, 'PLAN_VERSION_NOT_FOUND', NotFound)
    definition = plan['definition']
    rules.require_plan_period(data, definition)
    usage = {resource: store.usage(tx, tenant_id, resource) for resource in ('users', 'sites', 'devices')}
    for resource, limit in definition['limits'].items():
        rules.check(limit is None or usage[resource] <= limit, 'TENANT_QUOTA_EXCEEDED')
    # A separate explicit reconciliation must resolve any existing open obligation.
    rules.check(not any(i['status'] == 'open' for i in store.invoices(tx, tenant_id)),
                'REACTIVATION_OPEN_INVOICE')
    from app.application.billing_party import invoice_snapshot
    party = invoice_snapshot(tx, tenant_id)
    quote = dict(subscriber_party=party, policy='new_period_full_price', request=data, tenant_id=tenant_id,
                 current_subscription=current, target_plan=plan, usage=usage,
                 price=definition['price'], credit_minor=0, proration=False,
                 activation='zero_price' if definition['price']['amount_minor'] == 0 else 'manual_reconciliation',
                 notice='No automatic restoration, refund or renewal consent; paid service waits for reconciliation.')
    ownership = persistence.tenants.lock_owner(tx, tenant_id)
    canonical = json.dumps({'quote': quote, 'owner': tenant, 'actor_id': user['id'],
                            'ownership_revision': ownership['revision'], 'owner_id': ownership['user_id']},
                           sort_keys=True, separators=(',', ':'), default=str)
    return {**quote, 'preview_token': hashlib.sha256(canonical.encode()).hexdigest()}


def apply(tx, user, tenant_id, body):
    rules = billing.rules
    tenant = require_tenant_owner(tx, user, tenant_id, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tenant_id))
    data = rules.fields('renew', body)
    token = body.get('preview_token')
    rules.check(isinstance(token, str) and len(token) == 64, 'REACTIVATION_PREVIEW_REQUIRED')
    fingerprint = {'action': 'reactivate', **data, 'preview_token': token}
    # Longer than externally accepted billing keys, but within the receipt column.
    receipt_key = 'reactivation-done:' + hashlib.sha256(data['request_key'].encode()).hexdigest() * 2
    store = persistence.tenant_billing
    previous = store.receipt(tx, tenant_id, receipt_key)
    if previous:
        rules.check(previous['request'] == fingerprint, 'BILLING_IDEMPOTENCY_CONFLICT')
        return previous['response']
    quote = preview(tx, user, tenant_id, data)
    rules.check(token == quote['preview_token'], 'REACTIVATION_PREVIEW_STALE')
    result = billing.mutate(tx, user, tenant_id, 'renew', data)
    response = {**result, 'reactivation': {
        'policy': quote['policy'], 'activation': quote['activation'],
        'previous_revision': data['revision'], 'previous_invoice_id': quote['current_subscription']['invoice_id'],
        'confirmed_at': billing.now(), 'actor_id': user['id'],
        'accepted_preview': {name: quote[name] for name in
                             ('request', 'price', 'subscriber_party', 'usage', 'credit_minor', 'proration')},
    }}
    store.add_receipt(tx, tenant_id, receipt_key, {'request': fingerprint, 'response': response})
    return response
