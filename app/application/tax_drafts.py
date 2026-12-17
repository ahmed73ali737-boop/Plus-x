"""Append-only owner simulations with tenant-scoped replay and optimistic revisions."""
import json

from app.core.security import digest
from app.core.serialization import canonical_json

from app.application.audit_service import write_audit
from app.application.tenant_decisions import active
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain import now, tax_drafts as rules
from app.domain.tenant_billing import check
from app.domain.tenant_decisions import enforce_tax_policy
from app.domain.tenant_closure import require_open
from app.domain.tenants import require_active


def view(row):
    return dict(revision=row['revision'], created_at=row['created_at'], **json.loads(row['snapshot']))


def history(tx, user, tenant_id, before):
    require_tenant_owner(tx, user, tenant_id)
    rows = persistence.tenant_service_settings.tax_history(tx, tenant_id, before)
    return dict(items=[view(row) for row in rows[:10]],
                next_before=rows[9]['revision'] if len(rows) > 10 else None)


def preview(tx, user, tenant_id, body):
    return _calculate(tx, user, tenant_id, body, persist=False)


def save(tx, user, tenant_id, body, preview_digest=None):
    return _calculate(tx, user, tenant_id, body, persist=True, preview_digest=preview_digest)


def _calculate(tx, user, tenant_id, body, *, persist, preview_digest=None):
    tenant = require_tenant_owner(tx, user, tenant_id, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tenant_id))
    snapshot = rules.command(body)
    store = persistence.tenant_service_settings
    revision = body['revision'] + 1
    key = body['request_key']
    link = body.get('correction')
    previous = store.tax_receipt(tx, tenant_id, key)
    if previous:
        rules.require_current(persist)
        saved = json.loads(previous['snapshot'])
        rules.require_same_link(saved, link)
        rules.require_current(saved.get('preview_digest') == preview_digest)
        rules.require_current((saved.get('invoice') or {}).get('id') == body['invoice_id'])
        rules.require_current(previous['actor_id'] == user['id'] and previous['revision'] == revision
                              and saved['inputs'] == snapshot['inputs'])
        return dict(item=view(previous), replayed=True)
    if body['invoice_id']:
        invoice = persistence.tenant_billing.invoice(tx, tenant_id, body['invoice_id'])
        snapshot['invoice'] = rules.source_invoice(invoice, snapshot['inputs'])
    latest = store.tax_history(tx, tenant_id, None)
    rules.require_current(body['revision'] == (latest[0]['revision'] if latest else 0))
    if link is not None:
        # Descending, tenant-scoped keyset lookup. The domain checks the exact revision.
        candidates = store.tax_history(tx, tenant_id, link['source_revision'] + 1)
        source = view(candidates[0]) if candidates else None
        snapshot['correction'] = rules.comparison(link, source, snapshot)
    snapshot['draft_number'] = f"SIM-{snapshot['inputs']['jurisdiction']}-{revision:08d}"
    if link and snapshot['correction']['delta']['gross_minor'] < 0:
        rules.require_current(source['inputs']['jurisdiction'] == snapshot['inputs']['jurisdiction'])
        snapshot['credit_note_preview'] = dict(
            number=f'SIM-CN-{revision:08d}', source_revision=link['source_revision'],
            gross_minor=-snapshot['correction']['delta']['gross_minor'],
            tax_minor=-snapshot['correction']['delta']['tax_minor'], financial_effect='none')
    policy = active(tx, tenant_id, 'tax')
    if policy:
        enforce_tax_policy(policy['values'], snapshot['inputs'])
        if persist and 'treatments' in policy['values']:
            check(preview_digest is not None, 'TAX_PROFILE_PREVIEW_REQUIRED')
        snapshot.update(policy=policy, draft_number=f"DRAFT-{policy['values']['prefix']}-{revision}")
    from app.domain import trial_journal
    snapshot['journal'] = trial_journal.tax(snapshot['inputs']['currency'], snapshot)
    if preview_digest is not None or not persist:
        # Reuse the locked calculation for both paths. A preview does not reserve
        # a revision or legal document number, or append a draft or audit event.
        fingerprint = digest(canonical_json([tenant_id, user['id'], revision, key, snapshot]))
        if not persist:
            return dict(item=snapshot, preview_digest=fingerprint, persisted=False)
        check(fingerprint == preview_digest, 'TAX_PREVIEW_STALE')
        snapshot['preview_digest'] = fingerprint
    row = dict(tenant_id=tenant_id, actor_id=user['id'], request_key=key, revision=revision,
               created_at=now(), snapshot=json.dumps(snapshot, sort_keys=True))
    rules.require_current(store.append_tax(tx, row))
    write_audit(tx, user, None, 'tenant_tax_draft_saved', dict(tenant_id=tenant_id, revision=revision))
    return dict(item=view(row), replayed=False)


def _saved_draft(tx, user, tid, revision, *, write):
    rules.check(1 <= revision < 2147483647)
    tenant = require_tenant_owner(tx, user, tid, lock=True)
    if write:
        require_active(tenant)
        require_open(persistence.tenant_closure.get(tx, tid))
    store = persistence.tenant_service_settings
    rows = store.tax_history(tx, tid, revision+1)
    rules.require_current(rows and rows[0]['revision']==revision)
    return view(rows[0])


def credit_context(tx, user, tid, revision, *, write=False):
    draft = _saved_draft(tx, user, tid, revision, write=write)
    store = persistence.tenant_service_settings
    # Embedded plans and linked corrections are separate what-if branches.
    check(not draft.get('credit_schedule') and not draft.get('correction'), 'TAX_CREDIT_BRANCH')
    return draft, [json.loads(raw)['item'] for raw in store.credits(tx, tid, revision)]


def credit_history(tx, user, tid, revision):
    from app.domain import tax_credits
    draft, history = credit_context(tx, user, tid, revision)
    return dict(items=history, **tax_credits.summary(draft, history))


def record_credit(tx, user, tid, revision, body):
    from app.domain import tax_credits
    persistence.billing_party.lock_users(tx, [user['id']])
    draft, history = credit_context(tx, user, tid, revision, write=True)
    store = persistence.tenant_service_settings
    key = body['request_key']
    body = {k:v for k,v in body.items() if k!='request_key'}
    previous = store.credit_receipt(tx, tid, key)
    if previous:
        saved = json.loads(previous['snapshot'])
        check(previous['actor_id']==user['id'] and previous['draft_revision']==revision
              and saved['command']==body, 'TAX_CREDIT_STALE')
        return dict(item=saved['item'], replayed=True)
    item = dict(tax_credits.create(draft, history, body), created_at=now())
    values = dict(tenant_id=tid, draft_revision=revision, actor_id=user['id'], sequence=item['sequence'],
                  request_key=key, snapshot=json.dumps(dict(command=body, item=item), sort_keys=True))
    check(store.append_credit(tx, values), 'TAX_CREDIT_STALE')
    write_audit(tx, user, None, 'tenant_tax_credit_saved', dict(tenant_id=tid, revision=revision,
                sequence=item['sequence'], action=item['action']))
    return dict(item=item, replayed=False)


def review(tx, user, tid, revision, through, opening=None):
    from app.domain import tax_credits
    draft = _saved_draft(tx, user, tid, revision, write=True)
    rows = persistence.tenant_service_settings.credits(tx, tid, revision)
    history = [json.loads(raw)['item'] for raw in rows]
    report = tax_credits.review(tid, draft, history, through, opening)
    payload = canonical_json(report)
    sequence = report['through_sequence']
    details = dict(tenant_id=tid, revision=revision, sequence=sequence)
    if opening is not None:
        details['opening_sequence'] = opening
    write_audit(tx, user, None, 'tenant_tax_review_prepared', details)
    # The watermark stays outside the digest so prior cuts can be reproduced.
    return dict(document=payload, sha256=digest(payload), through_sequence=sequence,
                latest_sequence=len(history), financial_effect='none')
