"""Opt-in time reminders; UTC calendar boundaries, no financial mutations."""
import hashlib
import json
import re
from datetime import timedelta
from app.domain.tenant_billing import check, instant
from app.domain.errors import Conflict

FIELDS = ('enabled', 'renewal_days_before', 'end_days_after', 'grace_days_before',
          'late_policy', 'max_lateness_hours', 'queue_channels')
DEFAULT = dict(enabled=False, renewal_days_before=[7, 1], end_days_after=[0],
               grace_days_before=[1, 0], late_policy='within_window',
               max_lateness_hours=24, queue_channels=False)
KINDS = {'renewal': 'billing_renewal_reminder', 'ended': 'billing_period_ended',
         'grace': 'billing_grace_reminder'}


def settings(body):
    check(isinstance(body, dict) and set(body) == set(FIELDS) | {'revision', 'request_key'}, 'REMINDER_SETTINGS_INVALID')
    check(type(body['revision']) is int and 0 <= body['revision'] < 2147483647, 'REMINDER_REVISION_INVALID')
    check(isinstance(body['request_key'], str) and re.fullmatch(r'[A-Za-z0-9_-]{1,140}', body['request_key']), 'REMINDER_KEY_INVALID')
    for key in ('enabled', 'queue_channels'):
        check(type(body[key]) is bool, 'REMINDER_SETTINGS_INVALID')
    for key in ('renewal_days_before', 'end_days_after', 'grace_days_before'):
        values = body[key]
        check(isinstance(values, list) and len(values) <= 8 and all(type(v) is int and 0 <= v <= 365 for v in values), 'REMINDER_OFFSETS_INVALID')
        check(len(set(values)) == len(values), 'REMINDER_OFFSETS_INVALID')
    check(body['late_policy'] in ('skip', 'within_window'), 'REMINDER_LATE_POLICY_INVALID')
    check(type(body['max_lateness_hours']) is int and 1 <= body['max_lateness_hours'] <= 8760, 'REMINDER_LATE_POLICY_INVALID')
    return {key: sorted(body[key]) if isinstance(body[key], list) else body[key] for key in FIELDS}


def same(actual, expected):
    check(actual == expected, 'REMINDER_REVISION_CONFLICT', Conflict)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def events(contract, policy, at):
    """At most 24 due events for one immutable contract identity; no catch-up bills."""
    if not contract or contract['status'] != 'active':
        return []
    start, end, current = map(instant, (contract['period_start'], contract['period_end'], at))
    identity = {key: contract[key] for key in ('invoice_id', 'plan_code', 'version', 'period_start', 'period_end')}
    identity_key = digest(identity)
    grace_days = contract.get('access_policy', {}).get('grace_days', 0)
    deadline = end + timedelta(days=grace_days)
    candidates = []
    for kind, key, anchor, direction in (
        ('renewal', 'renewal_days_before', end, -1),
        ('ended', 'end_days_after', end, 1),
        ('grace', 'grace_days_before', deadline, -1),
    ):
        if kind == 'renewal' and contract.get('cancellation'):
            continue
        if kind == 'grace' and (not grace_days or contract.get('cancellation')):
            continue
        for offset in policy[key]:
            try:
                due = anchor + timedelta(days=direction * offset)
            except OverflowError:
                continue
            # No retroactive pre-contract reminders, and grace reminders stay inside grace.
            if due < start or (kind == 'grace' and due < end) or due > current:
                continue
            lateness = current - due
            expired = lateness >= (timedelta(days=1) if policy['late_policy'] == 'skip'
                                    else timedelta(hours=policy['max_lateness_hours']))
            event_key = 'subscription-reminder:' + digest([identity_key, kind, offset])
            candidates.append(dict(event_key=event_key, kind=kind, offset_days=offset,
                                   due_at=due.isoformat(), contract=identity,
                                   outcome='skipped_late' if expired else 'due'))
    return sorted(candidates, key=lambda row: (row['due_at'], row['event_key']))
