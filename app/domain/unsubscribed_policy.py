"""Explicit compatibility transition. Never a charge or a historical read gate."""
from datetime import datetime, timedelta, timezone
from app.domain.errors import Conflict, Forbidden, fail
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
