"""Owner-submitted evidence with an independent manual review in one transaction."""
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenant_notifications import billing_event
from app.application.tenants import require_tenant_owner
from app.domain import payment_evidence as rules, evidence_statement
from app.domain.accounts import require_platform
from app.domain.errors import Forbidden, NotFound
from app.domain.tenant_billing import check
from app.domain.tenant_closure import require_open
from app.domain.tenants import require_active
from app.domain.values import new_id, now


def scope(tx, user, tid, *, platform=False, write=True):
    if platform:
        require_platform(user)
    actors = persistence.billing_party.lock_users(tx, [user['id']])
    check(actors and actors[0]['active'], 'ACCOUNT_SUSPENDED', Forbidden)
    ownership = persistence.tenants.lock_owner(tx, tid)
    check(ownership, 'TENANT_NOT_FOUND', NotFound)
    if not platform:
        require_tenant_owner(tx, user, tid)
    if write:
        require_active(ownership)
        require_open(persistence.tenant_closure.get(tx, tid))
        if platform:
            check(user['id'] != ownership['user_id'], 'EVIDENCE_INDEPENDENT_REVIEW', Forbidden)
    return ownership


def page(tx, user, tid, before, pending, invoice, *, platform=False):
    scope(tx, user, tid, platform=platform, write=False)
    store = persistence.tenant_billing
    rows = store.evidence_page(tx, tid, before, pending, invoice)
    totals = store.refund_totals(tx, tid)
    return {'items': [rules.public(row) for row in rows[:20]],
            'next_before': rows[19]['revision'] if len(rows) > 20 else None,
            'refunded_minor': totals, 'provider_executed': False,
            'statement': rules.statement(store.invoices(tx, tid), totals)}


def audit(tx, user, tid, row, state):
    write_audit(tx, user, None, 'tenant_evidence_' + state, {
        'tenant_id': tid, 'invoice_id': row['invoice_id'], 'revision': row['revision']})
    if state in ('declined', 'approved'):
        billing_event(tx, tid, user['id'], 'evidence:' + str(row['revision']),
                      'billing_evidence_' + state)


def submit(tx, user, tid, body):
    owner = scope(tx, user, tid)
    check(body["confirmed"] is True, "EVIDENCE_CONFIRMATION_REQUIRED")
    store = persistence.tenant_billing
    invoice_id = body['invoice_id']
    existing = store.evidence_entry(tx, tid, key=body['request_key'])
    if existing:
        check(existing['submission']['actor_id'] == user['id'] and
              all(existing['submission'][k] == v for k, v in body.items()),
              'BILLING_IDEMPOTENCY_CONFLICT')
        return rules.public(existing)
    invoice = store.invoice(tx, tid, invoice_id)
    rules.validate(invoice, body, store.refund_totals(tx, tid).get(invoice_id, 0))
    check(not store.evidence_page(tx, tid, pending=True, invoice=invoice_id), 'EVIDENCE_PENDING')
    last = store.evidence_page(tx, tid)
    revision = last[0]['revision'] + 1 if last else 1
    check(revision <= 2147483647, 'EVIDENCE_LIMIT')
    row = dict(tenant_id=tid, revision=revision, invoice_id=invoice_id, state='pending',
               amount_minor=body['amount_minor'], request_key=body['request_key'], kind=body['kind'],
               submission={**body, 'actor_id': user['id'], 'owner_revision': owner['revision'],
                           'submitted_at': now()}, decision=None)
    store.add_evidence(tx, row)
    audit(tx, user, tid, row, 'submitted')
    return rules.public(row)


def compare_evidence(tx, user, tid, revision, body):
    ownership = scope(tx, user, tid, platform=True)
    row = persistence.tenant_billing.evidence_entry(tx, tid, revision=revision)
    check(row, 'EVIDENCE_NOT_FOUND', NotFound)
    check(row['state'] == 'pending', 'EVIDENCE_CLOSED')
    proof = row['submission']
    check(user['id'] != proof['actor_id'], 'EVIDENCE_INDEPENDENT_REVIEW', Forbidden)
    check(ownership['revision'] == proof['owner_revision'] and ownership['user_id'] == proof['actor_id'],
          'EVIDENCE_OWNER_CHANGED')
    report = evidence_statement.compare(row, body)
    audit(tx, user, tid, row, 'compared')
    return report


def finish(tx, user, tid, row, state, reason, match=None):
    decision = {'actor_id': user['id'], 'reason': reason, 'decided_at': now()}
    if match:
        decision.update(statement_digest=match['digest'], booking=match['booking'])
    check(persistence.tenant_billing.decide_evidence(tx, tid, row['revision'], state, decision),
          'EVIDENCE_CLOSED')
    audit(tx, user, tid, row, state)
    return rules.public({**row, 'state': state, 'decision': decision})


def void_pending(tx, user, tid, invoice_id):
    for row in persistence.tenant_billing.evidence_page(tx, tid, pending=True, invoice=invoice_id):
        finish(tx, user, tid, row, 'void', 'invoice_void')


def decide(tx, user, tid, revision, body, *, platform):
    ownership = scope(tx, user, tid, platform=platform)
    store = persistence.tenant_billing
    row = store.evidence_entry(tx, tid, revision=revision)
    check(row, 'EVIDENCE_NOT_FOUND', NotFound)
    submission = row['submission']
    state, reason = body['state'], body['reason']
    check((platform and state in ('approved', 'declined')) or
          (not platform and state == 'withdrawn'), 'FORBIDDEN_ROLE', Forbidden)
    if platform:
        check(user['id'] != submission['actor_id'], 'EVIDENCE_INDEPENDENT_REVIEW', Forbidden)
    if state == 'approved':
        check(body["confirmed"] is True, "EVIDENCE_CONFIRMATION_REQUIRED")
        check(all(body[k] == submission[k] for k in
                  ('reference', 'invoice_id', 'currency', 'amount_minor', 'kind')), 'EVIDENCE_MISMATCH')
    pin = body.get('statement')
    match = None
    if pin:
        match = evidence_statement.compare(row, pin['source'])
        check(match.get('digest') == pin['digest'], 'EVIDENCE_PREVIEW_CHANGED')
    if row['state'] != 'pending':
        check(row['decision'].get('statement_digest') == (pin or {}).get('digest'),
              'EVIDENCE_CLOSED')
        check(row['state'] == state and row['decision']['actor_id'] == user['id'] and
              row['decision']['reason'] == reason, 'EVIDENCE_CLOSED')
        return rules.public(row)
    if state != 'approved':
        return finish(tx, user, tid, row, state, reason)
    check(ownership['revision'] == submission['owner_revision'] and
          ownership['user_id'] == submission['actor_id'], 'EVIDENCE_OWNER_CHANGED')
    invoice_id = row['invoice_id']
    invoice = store.invoice(tx, tid, invoice_id)
    refunded = store.refund_totals(tx, tid).get(invoice_id, 0)
    rules.validate(invoice, submission, refunded)
    # Close before calling the existing manual path. A failed claim, quota or
    # subscription check rolls back the decision, notifications and audit too.
    result = finish(tx, user, tid, row, state, reason, match)
    if row['kind'] == 'payment':
        from app.application.tenant_billing import reconcile
        reconcile(tx, user, tid, invoice_id, {**submission, 'request_key': 'proof-' + new_id()})
    else:
        check(store.claim_manual_ref(tx, tid, invoice_id, submission['reference']),
              'PAYMENT_REFERENCE_ALREADY_USED')
        check(store.refund_totals(tx, tid).get(invoice_id) == refunded + row['amount_minor'],
              'REFUND_TOTAL_CONFLICT')
    return result


def reconcile(tx, user, tid, body, *, platform):
    scope(tx, user, tid, platform=platform, write=False)
    store = persistence.tenant_billing
    key = body['invoice_id']
    invoice = store.invoice(tx, tid, key)
    check(invoice, 'INVOICE_NOT_FOUND', NotFound)
    check(invoice['status'] == 'settled' and invoice.get('settlement') == 'manual_platform_attestation',
          'MANUAL_SETTLEMENT_REQUIRED')
    refunds = store.approved_refunds(tx, tid, key)
    check(len(refunds) < 200, 'STATEMENT_CAPACITY_EXCEEDED')
    pending = bool(store.evidence_page(tx, tid, pending=True, invoice=key))
    result = evidence_statement.review_invoice(tid, invoice, refunds, pending, body)
    write_audit(tx, user, None, 'tenant_invoice_statement_reviewed',
                {'tenant_id': tid, 'invoice_id': key})
    return result
