"""Private sandbox. No registered callback, external request or real payment action."""
import hashlib
import hmac
import secrets

from app.application.audit_service import write_audit
from app.application.tenant_decisions import active
from app.application.ports import persistence
from app.application.tenant_billing_ports import VerifiedPaymentEvents
from app.application.tenants import require_tenant_owner
from app.domain import payment_trials as rules
from app.domain.tenant_closure import require_open
from app.domain.tenants import require_active
from app.domain.values import new_id, now


def history(tx, user, tid, before, invoice_id=None, review_only=False):
    persistence.billing_party.lock_users(tx, [user['id']])
    require_tenant_owner(tx, user, tid, lock=True)
    rows = persistence.tenant_billing.trials(tx, tid, before, invoice_id, review_only)
    items = [row['snapshot'] for row in rows[:10]]
    # Keep the current invoice state separate from each immutable simulation.
    ids = {item['inputs']['invoice_id'] for item in items}
    return dict(items=items, invoice_states=persistence.tenant_billing.trial_invoice_states(tx, tid, ids),
                next_before=rows[9]['revision'] if len(rows)>10 else None)


def run(tx, user, tid, command):
    persistence.billing_party.lock_users(tx, [user['id']])
    tenant = require_tenant_owner(tx, user, tid, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tid))
    store = persistence.tenant_billing
    key = command['request_key']
    inputs = {k:v for k,v in command.items() if k != 'request_key'}
    saved = store.trial_receipt(tx, tid, key)
    if saved:
        rules.require_match(saved['actor_id'] == user['id'] and saved['snapshot']['inputs'] == inputs)
        return dict(item=saved['snapshot'], replayed=True)
    invoice = store.invoice(tx, tid, command['invoice_id'])
    rules.validate(invoice, command)
    latest = store.trials(tx, tid, None)
    revision = latest[0]['revision']+1 if latest else 1
    checkout = dict(checkout_id=new_id(), tenant_id=tid, invoice_id=invoice['id'],
                    currency=invoice['currency'], amount_minor=invoice['amount_minor'])
    # A new ephemeral signer per synthetic checkout, never wired into live payments.
    signing_key = secrets.token_bytes(32)
    verifier: VerifiedPaymentEvents = rules.TrialVerifier(signing_key)
    verified = []
    for event in rules.scenario_events(checkout, command['scenario'], command['refund_minor']):
        payload = rules.canonical(event)
        signature = hmac.new(signing_key, payload, hashlib.sha256).hexdigest()
        verified.append(verifier.verify(payload, signature))
    snapshot = dict(**rules.project(checkout, verified), checkout_id=checkout['checkout_id'],
                    revision=revision, created_at=now(), inputs=inputs, plan_code=invoice['plan_code'],
                    plan_version=invoice['plan_version'], minor_unit_exponent=invoice['minor_unit_exponent'])
    policy = active(tx, tid, 'payment')
    if policy:
        exceeded = snapshot['refunded_minor'] * 10000 > policy['values']['refund_limit_bps'] * snapshot['captured_minor']
        snapshot.update(policy=policy, refund_limit_exceeded=exceeded,
                        review_required=exceeded or snapshot['review_required'])
    rules.require_match(store.append_trial(tx, dict(tenant_id=tid, actor_id=user['id'], request_key=key,
                                                   revision=revision, snapshot=snapshot)))
    write_audit(tx, user, None, 'tenant_payment_trial_saved', dict(tenant_id=tid, revision=revision))
    return dict(item=snapshot, replayed=False)
