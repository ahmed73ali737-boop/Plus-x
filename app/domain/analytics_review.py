"""Owner-only in-app alert triage. A due snooze is projected at read time."""
from datetime import timedelta

from app.domain import Conflict, fail
from app.domain.analytics_history import EVENT_DAYS, instant, integer, request_fields

MIN_MINUTES, MAX_MINUTES = 5, 10080


def view(row, at):
    state = row['review_state']
    if state == 'snoozed' and instant(row['remind_at']) <= instant(at):
        state = 'open'
    return {'state': state, 'revision': row['review_revision'], 'updated_at': row['reviewed_at'],
            'remind_at': row['remind_at'] if state == 'snoozed' else None}


def require_write(updated):
    if not updated:
        fail('ANALYTICS_REVIEW_CHANGED', Conflict)


def change(row, body, at):
    request_fields(body, ('state', 'revision', 'minutes'), ('state', 'revision'))
    state = body['state']
    if state not in ('open', 'acknowledged', 'snoozed') or ('minutes' in body) != (state == 'snoozed'):
        fail('ANALYTICS_INPUT_INVALID')
    revision = integer(body['revision'], 0, 2147483646)
    duration = timedelta(minutes=integer(body['minutes'], MIN_MINUTES, MAX_MINUTES)) if state == 'snoozed' else None
    if revision + 1 == row['review_revision'] and state == row['review_state']:
        # Retry of the committed command. Compare against the original server time.
        if duration is None or instant(row['reviewed_at']) + duration == instant(row['remind_at']):
            return None
    require_write(revision == row['review_revision'])
    if state != 'snoozed' and state == view(row, at)['state']:
        return None
    remind_at = instant(at) + duration if duration else None
    if remind_at and remind_at >= instant(row['created_at']) + timedelta(days=EVENT_DAYS):
        fail('ANALYTICS_REVIEW_EXPIRES')
    return {'review_state': state, 'review_revision': revision + 1, 'reviewed_at': at,
            'remind_at': remind_at.isoformat() if remind_at else None}
