"""Bounded generation of internal reminder source events; never sends to a provider."""
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.application import tenant_billing as billing
from app.domain import subscription_reminders as rules
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.tenant_billing import check
from app.domain.values import new_id
from app.domain.errors import DomainError


def fence(tx, user, tenant_id, owner):
    closure = persistence.tenant_closure.get(tx, tenant_id)
    require_active(owner)
    require_open(closure)
    return dict(owner_id=user['id'], owner_revision=owner['revision'], state_revision=owner['state_revision'],
                member_stamp=persistence.tenants.membership_stamp(tx, tenant_id, user['id']),
                closure_revision=closure['revision'] if closure else 0)


def detail(tx, user, tenant_id, store, after='', limit=25):
    check(type(limit) is int and 1 <= limit <= 100, 'REMINDER_LIMIT_INVALID')
    check(isinstance(after, str) and len(after) <= 100 and all(32 <= ord(c) < 127 for c in after), 'REMINDER_CURSOR_INVALID')
    owner = persistence.tenants.lock_owner(tx, tenant_id)
    require_tenant_owner(tx, user, tenant_id)
    row = store.get(tx, tenant_id)
    settings = {**rules.DEFAULT, 'revision': 0} if row is None else {k: row[k] for k in (*rules.FIELDS, 'revision')}
    reason = None
    try:
        current_fence = fence(tx, user, tenant_id, owner)
        if row and row['enabled'] and row['fence'] != current_fence:
            reason = 'REMINDER_AUTHORITY_CHANGED'
    except DomainError as exc:
        reason = exc.code
    return dict(settings=settings, writable=owner['state'] == 'active' and not (persistence.tenant_closure.get(tx, tenant_id) or {}).get('closed_at'),
                reconfirmation_required=bool(reason), eligibility_reason=reason,
                channel_delivery='queued_only_when_explicitly_enabled_and_existing_consent_allows; never_sent_here',
                **store.history(tx, tenant_id, after, limit))


def update(tx, user, tenant_id, body, store):
    owner = persistence.tenants.lock_owner(tx, tenant_id)
    require_tenant_owner(tx, user, tenant_id)
    authority = fence(tx, user, tenant_id, owner)
    values = rules.settings(body)
    fingerprint = rules.digest(dict(values=values, revision=body['revision'], fence=authority))
    saved = store.receipt(tx, tenant_id, body['request_key'])
    if saved:
        check(saved['fingerprint'] == fingerprint, 'REMINDER_IDEMPOTENCY_CONFLICT')
        return {**detail(tx, user, tenant_id, store), 'replayed': True, 'applied_revision': saved['revision']}
    row = store.get(tx, tenant_id)
    rules.same(row['revision'] if row else 0, body['revision'])
    result = {**values, 'revision': body['revision'] + 1, 'fence': authority, 'updated_at': billing.now()}
    store.save(tx, tenant_id, result)
    store.add_receipt(tx, tenant_id, body['request_key'], dict(fingerprint=fingerprint, revision=result['revision']))
    write_audit(tx, user, None, 'tenant_subscription_reminders_updated', dict(tenant_id=tenant_id, revision=result['revision']))
    return {**detail(tx, user, tenant_id, store), 'replayed': False, 'applied_revision': result['revision']}


def generate(tx, actor, tenant_id, settings, store, at):
    """Caller holds tenant and actor locks; all receipts and inbox writes share its transaction."""
    contract = persistence.tenant_billing.get(tx, tenant_id)
    result = dict(generated=0, skipped_late=0, suppressed_preference=0)
    recipients = persistence.tenant_notifications.billing_recipients(tx, tenant_id)
    check(len(recipients) == 1 and recipients[0]['user_id'] == actor['id'], 'REMINDER_RECIPIENT_CHANGED')
    for event in rules.events(contract, settings, at):
        if store.event(tx, tenant_id, event['event_key']):
            continue
        notice_id = None
        outcome = event['outcome']
        if outcome == 'due':
            notice_id = persistence.tenant_notifications.emit(tx, tenant_id, recipients[0], event['event_key'],
                'billing', rules.KINDS[event['kind']], tenant_id, enqueue_channels=settings['queue_channels'])
            outcome = 'generated' if notice_id else 'suppressed_preference'
        snapshot = {**event, 'outcome': outcome, 'created_at': at, 'notification_id': notice_id,
                    'settings_revision': settings['revision'], 'settings': {key: settings[key] for key in rules.FIELDS},
                    'owner_revision': settings['fence']['owner_revision'], 'recipient_id': actor['id'],
                    'external_delivery': 'not_performed'}
        store.add_event(tx, tenant_id, snapshot)
        result[outcome] += 1
    return result


def run_batch(engine, store, *, limit=25, after='', dry_run=True):
    check(type(limit) is int and 1 <= limit <= 100, 'REMINDER_LIMIT_INVALID')
    check(type(dry_run) is bool, 'REMINDER_MODE_INVALID')
    check(isinstance(after, str) and len(after) <= 64 and all(32 <= ord(c) < 127 for c in after), 'REMINDER_CURSOR_INVALID')
    with engine.begin() as tx:
        candidates = store.candidates(tx, after, limit)
    result = dict(checked=0, generated=0, skipped_late=0, suppressed_preference=0, errors=0,
                  dry_run=dry_run, next_after=candidates[-1] if len(candidates) == limit else None, outcomes=[])
    for tenant_id in candidates:
        counts = dict(generated=0, skipped_late=0, suppressed_preference=0)
        code = 'eligible' if dry_run else 'applied'
        try:
            with engine.begin() as tx:
                # Read only a lock-selection hint, then follow user -> tenant
                # ordering shared with billing readers/profile/delegation writes.
                hint = store.get(tx, tenant_id)
                result['checked'] += 1
                if not hint or not hint['enabled']:
                    continue
                actor = store.lock_actor(tx, hint['fence']['owner_id'])
                owner = persistence.tenants.lock_owner(tx, tenant_id)
                settings = store.get(tx, tenant_id)
                if not settings or not settings['enabled']:
                    continue
                try:
                    with tx.begin_nested():
                        check(settings['fence']['owner_id'] == hint['fence']['owner_id'], 'REMINDER_AUTHORITY_CHANGED')
                        check(actor is not None and actor['active'] == 1, 'REMINDER_ACTOR_INACTIVE')
                        require_tenant_owner(tx, actor, tenant_id)
                        check(fence(tx, actor, tenant_id, owner) == settings['fence'], 'REMINDER_AUTHORITY_CHANGED')
                        at = billing.now()
                        if dry_run:
                            preview = tx.begin_nested()
                            try:
                                counts = generate(tx, actor, tenant_id, settings, store, at)
                            finally:
                                preview.rollback()
                        else:
                            counts = generate(tx, actor, tenant_id, settings, store, at)
                except DomainError as exc:
                    code = exc.code
                except Exception:
                    code = 'REMINDER_GENERATION_FAILED'
                if code not in ('eligible', 'applied'):
                    counts = dict(generated=0, skipped_late=0, suppressed_preference=0)
                if not dry_run:
                    store.add_attempt(tx, tenant_id, dict(id=new_id(), created_at=billing.now(), code=code,
                        settings_revision=settings['revision'], **counts))
            # Report effects only after commit, including transaction failures.
            if code not in ('eligible', 'applied'):
                result['errors'] += 1
            for key, value in counts.items():
                result[key] += value
            result['outcomes'].append(dict(tenant_id=tenant_id, code=code, **counts))
        except Exception:
            result['errors'] += 1
            result['outcomes'].append(dict(tenant_id=tenant_id, code='REMINDER_STORAGE_FAILED'))
    return result
