"""Current alert state for local troubleshooting, with no raw report data."""
import csv
from datetime import timedelta
import hashlib
import io
import json
import re

from app.domain.analytics_history import EVENT_DAYS, instant
from app.domain.errors import fail
from app.domain.metrics_export import _cell


def local_request(event_id):
    """Preserve the exact offline v1 request bytes for existing receipts."""
    payload = dict(kind='rule_trigger_v1', key='metrics:' + event_id)
    data = json.dumps(payload).encode() + b'\n'
    return data, hashlib.sha256(data).hexdigest()


def elapsed_ms(created, receipt, at):
    # Include consent and retries. Accepted events freeze at local confirmation.
    if not receipt:
        return None
    start, updated, end = map(instant, (created, receipt['updated_at'], at))
    if not start <= updated <= end:
        return None
    stop = updated if receipt['status'] == 'accepted' else end
    return ((stop - start) // timedelta(microseconds=1) + 999) // 1000


def timing_band(receipt, elapsed, target):
    if not receipt:
        return 'none'
    if elapsed is None:
        return 'inconsistent'
    late = elapsed > target * 1000
    if receipt['status'] == 'accepted':
        return 'late' if late else 'within'
    return 'overdue' if late else 'waiting'


def evidence(row, handoff, at):
    return {
        'event_to_connector_ms': elapsed_ms(row['created_at'], handoff.get('handoff'), at),
        'retention_until': (instant(row['created_at']) + timedelta(days=EVENT_DAYS)).isoformat(),
        'local_request_sha256': local_request(row['id'])[1] if handoff else None,
    }


def selectors(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs) or fields.keys() - {'review', 'delivery', 'attempts', 'target_seconds', 'timing', 'minimum_bps'}:
        fail('ANALYTICS_INPUT_INVALID')
    review = fields.get('review', 'all')
    delivery = fields.get('delivery', 'all')
    attempts = fields.get('attempts', 'all')
    if (review not in ('all', 'open', 'acknowledged', 'snoozed')
            or delivery not in ('all', 'due', 'none', 'sending', 'accepted', 'retry_required')
            or attempts not in ('all', 'first', 'repeated')):
        fail('ANALYTICS_INPUT_INVALID')
    target = fields.get('target_seconds')
    timing = fields.get('timing', 'all')
    if (timing not in ('all', 'within', 'late', 'waiting', 'overdue', 'none', 'inconsistent')
            or ('timing' in fields and target is None)
            or target is not None and (not re.fullmatch('[1-9][0-9]{0,6}', target)
                                       or int(target) > EVENT_DAYS * 86400)):
        fail('ANALYTICS_INPUT_INVALID')
    minimum = fields.get('minimum_bps')
    if minimum is not None and (
            set(fields) != {'target_seconds', 'minimum_bps'}
            or not re.fullmatch(r'[1-9][0-9]{0,4}', minimum) or int(minimum) > 10000):
        fail('ANALYTICS_INPUT_INVALID')
    return review, delivery, attempts, int(target) if target else None, timing, int(minimum) if minimum else None


def window_summary(rows, at, target, minimum):
    """Measure the entire private window, never a subset selected by outcome."""
    counts = dict(within=0, late=0, overdue=0, waiting=0, inconsistent=0, none=0)
    for row in rows:
        key = timing_band(row.get('handoff'), row['event_to_connector_ms'], target)
        counts[key] += 1
    decided = counts['within'] + counts['late'] + counts['overdue']
    numerator = counts['within'] * 10000
    if counts['inconsistent']:
        result = 'inconsistent'
    elif not decided:
        result = 'insufficient_data'
    else:
        result = 'met' if numerator >= decided * minimum else 'missed'
    return dict(generated_at=at, target_seconds=target, minimum_bps=minimum,
                events=sum(counts.values()), **counts, decided=decided,
                observed_bps=numerator // decided if decided else None, result=result)


def export_events(rows, at, filters):
    review, delivery, attempts, target, timing, minimum = filters
    if minimum is not None:
        summary = window_summary(rows, at, target, minimum)
        stream = io.StringIO(newline='')
        output = csv.writer(stream)
        output.writerow(summary)
        output.writerow(map(_cell, summary.values()))
        return stream.getvalue(), 1
    columns = ('target_seconds', 'event_to_connector_ms', 'timing') if target else ()
    stream = io.StringIO(newline='')
    output = csv.writer(stream)
    output.writerow(('generated_at', 'event_id', 'created_at', 'retention_until', 'review_state',
                     'review_revision', 'remind_at', 'handoff_status', 'attempts', 'handoff_updated_at',
                     'retry_at', 'retry_due', 'expected_local_request_sha256', *columns))
    count = 0
    for row in rows:
        receipt = row.get('handoff', {})
        status = receipt.get('status', 'none')
        attempt = receipt.get('attempt', 0)
        if review != 'all' and row['review']['state'] != review:
            continue
        if delivery == 'due':
            if not receipt.get('retry_due'):
                continue
        elif delivery not in ('all', status):
            continue
        if (attempts == 'first' and attempt != 1) or (attempts == 'repeated' and attempt < 2):
            continue
        extra = ()
        if target:
            elapsed = row['event_to_connector_ms']
            band = timing_band(receipt, elapsed, target)
            if timing not in ('all', band):
                continue
            extra = (target, elapsed, band)
        output.writerow(map(_cell, (
            at, row['id'], row['created_at'], row['retention_until'], row['review']['state'],
            row['review']['revision'], row['review']['remind_at'], status, attempt, receipt.get('updated_at'),
            receipt.get('retry_at'), receipt.get('retry_due', False), row['local_request_sha256'], *extra)))
        count += 1
    return stream.getvalue(), count
