"""Explicit compatibility transition. Never a charge or a historical read gate."""
from datetime import datetime, timedelta, timezone
from app.domain.errors import Conflict, Forbidden, NotFound, fail
from app.domain.values import text

OPERATIONS = ('sites', 'users', 'devices', 'chat_messages', 'storage_bytes', 'export_jobs', 'publish', 'reports',
              'metadata_records', 'metadata_actions')


def definition(raw):
    if not isinstance(raw, dict) or set(raw) != {'mode', 'grace_days', 'operations', 'notice_ar'}:
        fail('ACCESS_POLICY_INVALID')
    mode = raw['mode']
    if mode not in ('unmetered', 'grace_then_block_new'):
        fail('ACCESS_POLICY_INVALID')
    days = raw['grace_days']
    if type(days) is not int or not 1 <= days <= 365:
        fail('ACCESS_POLICY_GRACE_INVALID')
    operations = raw['operations']
    if not isinstance(operations, list) or not operations or len(operations) > len(OPERATIONS) or any(x not in OPERATIONS for x in operations):
        fail('ACCESS_POLICY_OPERATIONS_INVALID')
    if len(set(operations)) != len(operations):
        fail('ACCESS_POLICY_OPERATIONS_INVALID')
    return {'mode': mode, 'grace_days': days, 'operations': [x for x in OPERATIONS if x in operations],
            'notice_ar': text(raw['notice_ar'], 2000, True)}


def revision(value):
    if type(value) is not int or not 0 <= value < 2147483647:
        fail('ACCESS_POLICY_REVISION_INVALID')
    return value


def same_revision(actual, expected):
    if actual != revision(expected):
        fail('ACCESS_POLICY_CHANGED', Conflict)


def deadline(at, days):
    return (datetime.fromisoformat(at.replace('Z', '+00:00')).astimezone(timezone.utc) + timedelta(days=days)).isoformat()


def state(transition, at, *, subscribed=False):
    if subscribed:
        return 'subscription_rules'
    if not transition or transition['definition']['mode'] == 'unmetered':
        return 'unmetered'
    return 'grace' if datetime.fromisoformat(at.replace('Z', '+00:00')) < datetime.fromisoformat(transition['grace_until']) else 'new_operations_blocked'


def require_operation(transition, operation, at):
    if operation not in OPERATIONS:
        fail('ACCESS_POLICY_OPERATION_INVALID')
    if (state(transition, at) == 'new_operations_blocked'
            and operation in transition['definition']['operations']):
        fail('UNSUBSCRIBED_GRACE_ENDED', Forbidden)


def draft_fields(body):
    if set(body) != {'revision', 'definition'}:
        fail('ACCESS_POLICY_INVALID')
    expected = revision(body['revision'])
    policy = definition(body['definition'])
    return expected, policy


def require_editable(old, revision):
    same_revision(old['revision'] if old else 0, revision)
    if old and old['state'] == 'submitted':
        fail('ACCESS_POLICY_AWAITING_REVIEW', Conflict)


def require_submission(body):
    if set(body) != {'revision'}:
        fail('ACCESS_POLICY_INVALID')


def require_submittable(old, body):
    if not old or old['state'] not in ('draft', 'rejected'):
        fail('ACCESS_POLICY_STATE', Conflict)
    same_revision(old['revision'], body['revision'])


def require_decision(body):
    if set(body) != {'revision', 'action', 'reason', 'request_key'} or body['action'] not in ('approve', 'reject'):
        fail('ACCESS_POLICY_INVALID')


def require_publication_match(replay, revision, reason, action):
    if replay['draft_revision'] != revision or replay['reason'] != reason or action != 'approve':
        fail('ACCESS_POLICY_KEY_CONFLICT', Conflict)


def require_independent_review(old, revision, actor_id):
    if not old or old['state'] != 'submitted':
        fail('ACCESS_POLICY_STATE', Conflict)
    same_revision(old['revision'], revision)
    if actor_id in (old['author_id'], old['submitted_by']):
        fail('ACCESS_POLICY_INDEPENDENT_REVIEW_REQUIRED', Forbidden)


def require_contributor(contributor):
    if not contributor or not contributor['active'] or contributor['role'] != 'platform':
        fail('ACCESS_POLICY_CONTRIBUTOR_CHANGED', Conflict)


def require_tenant(owner):
    if not owner:
        fail('TENANT_NOT_FOUND', NotFound)


def require_published(policy):
    if not policy:
        fail('ACCESS_POLICY_NOT_PUBLISHED', NotFound)


def require_unsubscribed(subscription):
    if subscription is not None:
        fail('ACCESS_POLICY_SUBSCRIBED_TENANT', Conflict)


def require_transition_authority(old, admin):
    if old and not admin:
        # An owner may opt into the initial published transition, but cannot
        # restart an elapsed grace period or select an older permissive version.
        fail('ACCESS_TRANSITION_ADMIN_REQUIRED', Forbidden)


def require_transition_fields(body):
    if set(body) != {'version', 'revision', 'preview_hash', 'request_key', 'reason', 'notify_in_app'} or body['notify_in_app'] is not True:
        fail('ACCESS_TRANSITION_INVALID')


def require_transition_match(previous, request_hash):
    if previous['request_hash'] != request_hash:
        fail('ACCESS_POLICY_KEY_CONFLICT', Conflict)


def require_current_preview(preview, body):
    same_revision(preview['transition_revision'], body['revision'])
    if preview['preview_hash'] != body['preview_hash']:
        fail('ACCESS_TRANSITION_PREVIEW_CHANGED', Conflict)


def require_saved(saved):
    if not saved:
        fail('ACCESS_POLICY_CHANGED', Conflict)
