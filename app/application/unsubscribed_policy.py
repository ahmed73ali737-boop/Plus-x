"""Reviewed access policy, explicit transition preview and preserved history."""
from app.application.ports import persistence
from app.application.audit_service import write_audit
from app.application.tenants import require_tenant_owner, require_tenant_member
from app.core.security import digest
from app.core.serialization import canonical_json
from app.domain import Conflict, Forbidden, NotFound, fail, now, text
from app.domain.accounts import require_platform
from app.domain.tenant_billing import key
from app.domain.tenants import require_active
from app.domain.values import new_id
from app.domain import unsubscribed_policy as rules


def catalog(tx, actor):
    require_platform(actor)
    return {'draft': persistence.unsubscribed_policy.draft(tx),
            'versions': persistence.unsubscribed_policy.versions(tx), 'automatic_rollout': False}


def save_draft(tx, actor, body):
    require_platform(actor)
    if set(body) != {'revision', 'definition'}:
        fail('ACCESS_POLICY_INVALID')
    revision = rules.revision(body['revision'])
    definition = rules.definition(body['definition'])
    repo = persistence.unsubscribed_policy
    old = repo.draft(tx, lock=True)
    rules.same_revision(old['revision'] if old else 0, revision)
    if old and old['state'] == 'submitted':
        fail('ACCESS_POLICY_AWAITING_REVIEW', Conflict)
    if not repo.save_draft(tx, revision, {'definition': definition, 'state': 'draft',
        'author_id': actor['id'], 'submitted_by': None, 'updated_at': now(), 'review_reason': None}):
        fail('ACCESS_POLICY_CHANGED', Conflict)
    write_audit(tx, actor, None, 'unsubscribed_policy_drafted', {'revision': revision + 1})
    return catalog(tx, actor)


def submit(tx, actor, body):
    require_platform(actor)
    if set(body) != {'revision'}:
        fail('ACCESS_POLICY_INVALID')
    repo = persistence.unsubscribed_policy
    old = repo.draft(tx, lock=True)
    if not old or old['state'] not in ('draft', 'rejected'):
        fail('ACCESS_POLICY_STATE', Conflict)
    rules.same_revision(old['revision'], body['revision'])
    if not repo.save_draft(tx, old['revision'], {'state': 'submitted', 'submitted_by': actor['id'], 'updated_at': now()}):
        fail('ACCESS_POLICY_CHANGED', Conflict)
    write_audit(tx, actor, None, 'unsubscribed_policy_submitted', {'revision': old['revision'] + 1})
    return catalog(tx, actor)


def review(tx, actor, body):
    require_platform(actor)
    if set(body) != {'revision', 'action', 'reason', 'request_key'} or body['action'] not in ('approve', 'reject'):
        fail('ACCESS_POLICY_INVALID')
    request_key, reason = key(body['request_key']), text(body['reason'], 1000, True)
    revision = rules.revision(body['revision'])
    repo = persistence.unsubscribed_policy
    old = repo.draft(tx, lock=True)
    replay = repo.publication_by_key(tx, actor['id'], request_key)
    if replay:
        if replay['draft_revision'] != revision or replay['reason'] != reason or body['action'] != 'approve':
            fail('ACCESS_POLICY_KEY_CONFLICT', Conflict)
        return {'publication': replay, 'replayed': True}
    if not old or old['state'] != 'submitted':
        fail('ACCESS_POLICY_STATE', Conflict)
    rules.same_revision(old['revision'], revision)
    if actor['id'] in (old['author_id'], old['submitted_by']):
        fail('ACCESS_POLICY_INDEPENDENT_REVIEW_REQUIRED', Forbidden)
    for ident in {old['author_id'], old['submitted_by']}:
        contributor = persistence.identity.user(tx, ident)
        if not contributor or not contributor['active'] or contributor['role'] != 'platform':
            fail('ACCESS_POLICY_CONTRIBUTOR_CHANGED', Conflict)
    approved = body['action'] == 'approve'
    if not repo.save_draft(tx, revision, {'state': 'approved' if approved else 'rejected', 'review_reason': reason, 'updated_at': now()}):
        fail('ACCESS_POLICY_CHANGED', Conflict)
    publication = None
    if approved:
        history = repo.versions(tx)
        publication = {'version': (history[0]['version'] if history else 0) + 1, 'definition': old['definition'],
            'draft_revision': revision, 'author_id': old['author_id'], 'submitted_by': old['submitted_by'],
            'approved_by': actor['id'], 'published_at': now(), 'request_key': request_key, 'reason': reason}
        repo.publish(tx, publication)
    write_audit(tx, actor, None, 'unsubscribed_policy_reviewed',
                {'revision': revision, 'action': body['action'], 'version': publication['version'] if publication else None})
    return {'publication': publication, 'state': 'approved' if approved else 'rejected', 'automatic_rollout': False}


def _authority(tx, actor, tid, admin=False):
    if admin:
        require_platform(actor)
        owner = persistence.tenants.lock_owner(tx, tid)
        if not owner:
            fail('TENANT_NOT_FOUND', NotFound)
    else:
        require_tenant_owner(tx, actor, tid, lock=True)
        owner = persistence.tenants.lock_owner(tx, tid)
    require_active(owner)
    return owner


def transition_preview(tx, actor, tid, version, *, admin=False):
    owner = _authority(tx, actor, tid, admin)
    version = rules.revision(version)
    repo = persistence.unsubscribed_policy
    policy = repo.version(tx, version)
    if not policy:
        fail('ACCESS_POLICY_NOT_PUBLISHED', NotFound)
    if persistence.tenant_billing.get(tx, tid) is not None:
        fail('ACCESS_POLICY_SUBSCRIBED_TENANT', Conflict)
    old = repo.transition(tx, tid)
    if old and not admin:
        # An owner may opt into the initial published transition, but cannot
        # restart an elapsed grace period or select an older permissive version.
        fail('ACCESS_TRANSITION_ADMIN_REQUIRED', Forbidden)
    usage = repo.inventory(tx, tid)
    basis = {'tenant_id': tid, 'owner_id': owner['user_id'], 'owner_revision': owner['revision'],
             'tenant_state_revision': owner['state_revision'], 'version': version,
             'transition_revision': old['revision'] if old else 0, 'definition': policy['definition'], 'usage': usage}
    return {'preview_hash': digest(canonical_json(basis)), **basis, 'existing_resource_counts': usage,
            'count_basis': 'explicit_resource_mapping_current_memberships_active_devices_tenant_metadata', 'grace_starts': 'on_internal_notice_creation',
            'historical_reads_preserved': True, 'financial_effect': 'none', 'external_delivery': False}


def apply_transition(tx, actor, tid, body, *, admin=False):
    _authority(tx, actor, tid, admin)
    if set(body) != {'version', 'revision', 'preview_hash', 'request_key', 'reason', 'notify_in_app'} or body['notify_in_app'] is not True:
        fail('ACCESS_TRANSITION_INVALID')
    request_key, reason = key(body['request_key']), text(body['reason'], 1000, True)
    request_hash = digest(canonical_json(body))
    repo = persistence.unsubscribed_policy
    previous = repo.transition_by_key(tx, tid, actor['id'], request_key)
    if previous:
        if previous['request_hash'] != request_hash:
            fail('ACCESS_POLICY_KEY_CONFLICT', Conflict)
        return previous['response']
    preview = transition_preview(tx, actor, tid, body['version'], admin=admin)
    rules.same_revision(preview['transition_revision'], body['revision'])
    if preview['preview_hash'] != body['preview_hash']:
        fail('ACCESS_TRANSITION_PREVIEW_CHANGED', Conflict)
    at = now()
    data = {'version': preview['version'], 'definition': preview['definition'], 'noticed_at': at,
            'grace_until': rules.deadline(at, preview['definition']['grace_days']), 'actor_id': actor['id'],
            'notice_channel': 'tenant_internal_record'}
    if not repo.save_transition(tx, tid, preview['transition_revision'], data):
        fail('ACCESS_POLICY_CHANGED', Conflict)
    response = {'tenant_id': tid, 'revision': preview['transition_revision'] + 1, **data,
                'reason': reason, 'financial_effect': 'none', 'external_delivery': False}
    repo.add_receipt(tx, {'id': new_id(), 'tenant_id': tid, 'actor_id': actor['id'], 'request_key': request_key,
        'request_hash': request_hash, 'response': response, 'created_at': at})
    # The durable transition itself is always visible to current members. Inbox
    # preference may suppress an additional badge; no external channel is queued.
    store = persistence.tenant_notifications
    for recipient in store.billing_recipients(tx, tid):
        store.emit(tx, tid, recipient, 'access-transition:' + str(response['revision']), 'billing',
                   'billing_access_transition', tid, enqueue_channels=False)
    write_audit(tx, actor, None, 'unsubscribed_access_transitioned',
                {'tenant_id': tid, 'version': data['version'], 'revision': response['revision'], 'grace_until': data['grace_until']})
    return response


def tenant_view(tx, actor, tid):
    tenant = require_tenant_member(tx, actor, tid)
    repo = persistence.unsubscribed_policy
    row = repo.transition(tx, tid)
    subscribed = persistence.tenant_billing.get(tx, tid) is not None
    return {'transition': row, 'state': rules.state(row, now(), subscribed=subscribed),
            'versions': repo.versions(tx) if tenant['role'] == 'owner' and not subscribed else [],
            'history': repo.history(tx, tid) if tenant['role'] == 'owner' else [],
            'can_choose': tenant['role'] == 'owner' and row is None and not subscribed and tenant['state'] == 'active',
            'historical_reads_preserved': True, 'financial_effect': 'none'}


def require_new(tx, tid, operation):
    # Caller holds the tenant authority lock. There is deliberately no global
    # default: only an explicitly previewed/noticed tenant transition applies.
    if persistence.tenant_billing.get(tx, tid) is None:
        rules.require_operation(persistence.unsubscribed_policy.transition(tx, tid), operation, now())
