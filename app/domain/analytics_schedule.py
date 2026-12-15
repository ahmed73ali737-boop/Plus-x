"""Explicit local schedule consent and technical bounds, independent of a host scheduler."""
from datetime import timedelta

from app.domain import Conflict, fail
from app.domain.analytics_history import fingerprint, instant, integer, request_fields, request_key

CONSENT_VERSION = 1
MIN_INTERVAL_MINUTES = 15
MAX_INTERVAL_MINUTES = 10080
MAX_BATCH = 100
STATES = ('active', 'paused', 'cancelled', 'blocked', 'error')
VIEW_FIELDS = ('revision', 'interval_minutes', 'state', 'consent_version', 'consented_at',
               'consented_rule_revision', 'updated_at', 'next_due_at', 'last_due_at',
               'last_attempted_at', 'last_evaluated_at', 'last_outcome', 'last_error_code',
               'skipped_intervals')
DEFINITION_FIELDS = ('title', 'definition', 'metric_id', 'operator', 'threshold', 'filters',
                     'window_hours', 'cooldown_minutes', 'minimum_count', 'enabled')


def request(body):
    shared = ('mode', 'revision', 'request_key')
    enabling = ('rule_revision', 'interval_minutes', 'consent', 'consent_version')
    request_fields(body, shared + enabling, shared)
    if body['mode'] not in ('enable', 'pause', 'cancel'):
        fail('ANALYTICS_SCHEDULE_INPUT_INVALID')
    result = {'mode': body['mode'], 'revision': integer(body['revision'], 0, 2147483646),
              'request_key': request_key(body['request_key'])}
    if body['mode'] == 'enable':
        if body.get('consent') is not True or type(body.get('consent_version')) is not int or body['consent_version'] != CONSENT_VERSION:
            fail('ANALYTICS_SCHEDULE_CONSENT_REQUIRED')
        result.update(rule_revision=integer(body.get('rule_revision'), 1, 2147483646),
                      interval_minutes=integer(body.get('interval_minutes'), MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES),
                      consent=True, consent_version=CONSENT_VERSION)
    elif set(body) - set(shared):
        fail('ANALYTICS_SCHEDULE_INPUT_INVALID')
    return result


def definition_hash(rule):
    return fingerprint({key: rule.get(key) for key in DEFINITION_FIELDS})


def credential_hash(user):
    value = user.get('password_hash')
    if not isinstance(value, str) or not value or len(value) > 4096:
        fail('ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE', Conflict)
    # This fingerprint is a private equality fence, never an API/audit field.
    return fingerprint({'password_hash': value, 'must_change_password': bool(user.get('must_change_password'))})


def next_due(at, interval):
    return (instant(at) + timedelta(minutes=interval)).isoformat()


def lag_seconds(due_at, at):
    return max(0, (instant(at) - instant(due_at)) // timedelta(seconds=1))


def monitor(visible_rules, at):
    """Only summarize rows already selected for the current owner and scope."""
    counts = dict.fromkeys(('unconfigured', 'scheduled', 'due', 'paused', 'cancelled', 'blocked', 'error'), 0)
    due, upcoming, attempts = [], [], []
    for item in visible_rules:
        schedule = item['schedule']
        status = schedule['status']
        counts[status] += 1
        if status == 'due':
            due.append(schedule['next_due_at'])
        elif status == 'scheduled':
            upcoming.append(schedule['next_due_at'])
        if schedule.get('last_attempted_at'):
            attempts.append(schedule['last_attempted_at'])
    oldest = min(due, key=instant, default=None)
    return {'observed_at': at, 'counts': counts, 'oldest_due_at': oldest,
            'oldest_due_lag_seconds': lag_seconds(oldest, at) if oldest else None,
            'next_future_at': min(upcoming, key=instant, default=None),
            'last_attempted_at': max(attempts, key=instant, default=None)}


def view(row, at):
    if row is None:
        return {'revision': 0, 'state': 'unconfigured', 'status': 'unconfigured', 'interval_minutes': None,
                'next_due_at': None, 'last_evaluated_at': None, 'consent_version': CONSENT_VERSION,
                'observed_at': at, 'execution': 'operator_one_shot_only', 'delivery': 'in_app_only'}
    status = row['state']
    if status == 'active':
        status = 'due' if row['next_due_at'] and instant(row['next_due_at']) <= instant(at) else 'scheduled'
    return {**{key: row.get(key) for key in VIEW_FIELDS}, 'status': status, 'observed_at': at,
            'execution': 'operator_one_shot_only', 'delivery': 'in_app_only',
            'due_lag_seconds': lag_seconds(row['next_due_at'], at) if status == 'due' else None,
            'catch_up': 'skip_missed_intervals'}


def advance(row, at, outcome):
    seconds = max(0, (instant(at) - instant(row['next_due_at'])).total_seconds())
    return {'state': 'active', 'next_due_at': next_due(at, row['interval_minutes']),
            'last_due_at': row['next_due_at'], 'last_attempted_at': at, 'last_evaluated_at': at,
            'last_outcome': outcome, 'last_error_code': None, 'updated_at': at,
            'skipped_intervals': int(seconds // (row['interval_minutes'] * 60))}


def unchanged_hint(row, hint, at):
    return bool(row and row['state'] == 'active' and row['revision'] == hint['revision']
                and row['next_due_at'] == hint['next_due_at'] and row['next_due_at']
                and instant(row['next_due_at']) <= instant(at))
