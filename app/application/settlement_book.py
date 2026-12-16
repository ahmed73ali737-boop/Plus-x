"""Append-only local settlements. The shared tenant owner lock serializes evidence and credits."""
import json
from app.application.audit_service import write_audit
from app.application.payment_evidence import scope, reconcile
from app.application.ports import persistence
from app.application.tax_drafts import view
from app.core.security import digest
from app.core.serialization import canonical_json
from app.domain import settlement_book as rules
from app.domain.errors import NotFound, Forbidden
from app.domain.tenant_billing import check
from app.domain.values import now


def _invoice(tx, tid, invoice_id):
    invoice = persistence.tenant_billing.invoice(tx, tid, invoice_id)
    check(invoice, 'INVOICE_NOT_FOUND', NotFound)
    check(invoice['status'] == 'settled' and invoice.get('settlement') == 'manual_platform_attestation',
          'MANUAL_SETTLEMENT_REQUIRED')


def _cut(tx, user, tid, invoice_id, statement, draft_revision, platform):
    check(statement and statement['invoice_id'] == invoice_id, 'SETTLEMENT_SOURCE_REQUIRED')
    report = reconcile(tx, user, tid, statement, platform=platform)
    journals = rules.entries(report)
    tax = None
    if draft_revision is not None:
        store = persistence.tenant_service_settings
        rows = store.tax_history(tx, tid, draft_revision+1)
        check(rows and rows[0]['revision'] == draft_revision, 'SETTLEMENT_TAX_SCOPE')
        history = [json.loads(row)['item'] for row in store.credits(tx, tid, draft_revision)]
        tax = rules.credit_match(report, view(rows[0]), history)
    return dict(operation='settle', invoice_id=invoice_id, currency=report['currency'],
                gross_minor=report['gross_minor'], refunded_minor=report['refunded_minor'],
                net_minor=report['net_minor'], fee_minor=report['settlement']['fee_minor'],
                payout_minor=report['settlement']['payout_minor'], statement_digest=report['digest'],
                journals=journals, tax=tax, provider_verified=False, ledger='local_manual')


def _public(row):
    return {k:row[k] for k in ('invoice_id','revision','action','active_revision','created_at','receipt')}


def _head(tx, tid, invoice_id):
    rows = persistence.tenant_billing.settlement_page(tx, tid, invoice_id)
    return rows[0] if rows else None


def _active(tx, tid, invoice_id, head):
    if head and head['active_revision']:
        return persistence.tenant_billing.settlement_event(tx, tid, invoice_id=invoice_id,
                                                            revision=head['active_revision'])
    return None


def _pending(head):
    return bool(head and head['action'] in ('submit','reverse'))


def page(tx, user, tid, invoice_id, before, platform):
    owner = scope(tx, user, tid, platform=platform, write=False)
    _invoice(tx, tid, invoice_id)
    store = persistence.tenant_billing
    rows = store.settlement_page(tx, tid, invoice_id, before)
    head = _head(tx, tid, invoice_id) if before else (rows[0] if rows else None)
    active = _active(tx, tid, invoice_id, head)
    pending = _pending(head)
    alerts = []
    if pending and owner['revision'] != head['owner_revision']:
        alerts.append('owner_changed')
    current = head if pending and head['action']=='submit' else active
    if current:
        snapshot = current['receipt']
        if store.evidence_page(tx, tid, pending=True, invoice=invoice_id):
            alerts.append('pending_evidence')
        if store.refund_totals(tx, tid).get(invoice_id, 0) != snapshot['refunded_minor']:
            alerts.append('refunds_changed')
        tax = snapshot['tax']
        if tax and len(persistence.tenant_service_settings.credits(tx, tid, tax['draft_revision'])) != tax['through_sequence']:
            alerts.append('credits_changed')
    return dict(revision=head['revision'] if head else 0, pending=_public(head) if pending else None,
                active=_public(active) if active else None, alerts=alerts, items=[_public(r) for r in rows[:10]],
                next_before=rows[9]['revision'] if len(rows)>10 else None)


def _stamp(cut, revision, owner_revision):
    return digest(canonical_json(['manual-book-v1', revision, owner_revision, cut]))


def preview(tx, user, tid, body):
    owner = scope(tx, user, tid)
    key = body['statement']['invoice_id']
    head = _head(tx, tid, key)
    check(not _pending(head) and not (head and head['active_revision']), 'SETTLEMENT_BUSY')
    cut = _cut(tx, user, tid, key, body['statement'], body['draft_revision'], False)
    rev = head['revision'] if head else 0
    return dict(receipt=cut, revision=rev, digest=_stamp(cut, rev, owner['revision']))


def change(tx, user, tid, body, platform):
    owner = scope(tx, user, tid, platform=platform)
    store = persistence.tenant_billing
    invoice_id, action, key = body['invoice_id'], body['action'], body['request_key']
    check((platform and action in ('approve','decline')) or
          (not platform and action in ('submit','reverse','withdraw')), 'FORBIDDEN_ROLE', Forbidden)
    check(body['confirmed'] is True, 'EVIDENCE_CONFIRMATION_REQUIRED')
    signature = digest(canonical_json(body))
    prior = store.settlement_event(tx, tid, key=key)
    if prior:
        check(prior['actor_id'] == user['id'] and prior['command_hash'] == signature,
              'BILLING_IDEMPOTENCY_CONFLICT')
        return _public(prior)
    _invoice(tx, tid, invoice_id)
    head = _head(tx, tid, invoice_id)
    rev = head['revision'] if head else 0
    check(rev == body['revision'] and rev < 2147483647, 'SETTLEMENT_STALE')
    active = head['active_revision'] if head else None
    if action == 'submit':
        check(not _pending(head) and not active, 'SETTLEMENT_BUSY')
        receipt = _cut(tx, user, tid, invoice_id, body['statement'], body['draft_revision'], False)
        check(body['digest'] == _stamp(receipt, rev, owner['revision']), 'SETTLEMENT_STALE')
    elif action == 'reverse':
        check(not _pending(head) and active == body['source_revision'], 'SETTLEMENT_STALE')
        origin = _active(tx, tid, invoice_id, head)['receipt']
        receipt = dict(operation='reverse', source_revision=active, reason=body['reason'],
                       invoice_id=invoice_id, currency=origin['currency'], ledger='local_manual',
                       statement_digest=origin['statement_digest'], provider_verified=False,
                       journals=rules.compensate(origin['journals']))
    else:
        check(_pending(head), 'SETTLEMENT_STALE')
        if platform:
            check(head['actor_id'] != user['id'], 'EVIDENCE_INDEPENDENT_REVIEW', Forbidden)
        receipt = dict(head['receipt'], request_revision=rev)
        if action == 'approve':
            check(head['owner_revision'] == owner['revision'] and head['actor_id'] == owner['user_id'],
                  'EVIDENCE_OWNER_CHANGED')
            check(receipt['statement_digest'] == body['statement_digest'], 'SETTLEMENT_STALE')
            if head['action'] == 'submit':
                tax = receipt['tax']
                current = _cut(tx, user, tid, invoice_id, body['statement'],
                               tax['draft_revision'] if tax else None, True)
                check(current == head['receipt'], 'SETTLEMENT_STALE')
                active = rev+1
            else:
                check(body['statement'] is None and active == receipt['source_revision'], 'SETTLEMENT_STALE')
                active = None
        else:
            receipt = dict(operation=receipt['operation'], request_revision=rev, reason=body['reason'],
                           statement_digest=receipt['statement_digest'])
    row = dict(tenant_id=tid, invoice_id=invoice_id, revision=rev+1, action=action,
               request_key=key, command_hash=signature, actor_id=user['id'], owner_revision=owner['revision'],
               active_revision=active, receipt=receipt, created_at=now())
    store.append_settlement(tx, row)
    write_audit(tx, user, None, 'tenant_settlement_'+action,
                dict(tenant_id=tid, invoice_id=invoice_id, revision=rev+1))
    return _public(row)


def inbox(tx, user, tid, after, pending, platform):
    scope(tx, user, tid, platform=platform, write=False)
    rows = persistence.tenant_billing.settlement_heads(tx, tid, after, pending)
    items = [dict(invoice_id=row['invoice_id'], revision=row['revision'], action=row['action'],
                  created_at=row['created_at'], active_revision=row['active_revision']) for row in rows[:20]]
    return dict(items=items, next_after=items[-1]['invoice_id'] if len(rows)>20 else None)
