"""Current alert state for local troubleshooting, with no raw report data."""
import csv
from datetime import timedelta
import hashlib
import io
import json

from app.domain.analytics_history import EVENT_DAYS, instant
from app.domain.errors import fail
from app.domain.metrics_export import _cell


def local_request(event_id):
    """Preserve the exact offline v1 request bytes for existing receipts."""
    payload = dict(kind='rule_trigger_v1', key='metrics:' + event_id)
    data = json.dumps(payload).encode() + b'\n'
    return data, hashlib.sha256(data).hexdigest()


def evidence(row, handoff):
    return {
        'retention_until': (instant(row['created_at']) + timedelta(days=EVENT_DAYS)).isoformat(),
        'local_request_sha256': local_request(row['id'])[1] if handoff else None,
    }


def selectors(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs) or fields.keys() - {'review', 'delivery', 'attempts'}:
        fail('ANALYTICS_INPUT_INVALID')
    review = fields.get('review', 'all')
    delivery = fields.get('delivery', 'all')
    attempts = fields.get('attempts', 'all')
    if (review not in ('all', 'open', 'acknowledged', 'snoozed')
            or delivery not in ('all', 'due', 'none', 'sending', 'accepted', 'retry_required')
            or attempts not in ('all', 'first', 'repeated')):
        fail('ANALYTICS_INPUT_INVALID')
    return review, delivery, attempts


def export_events(rows, at, filters):
    review, delivery, attempts = filters
    stream = io.StringIO(newline='')
    output = csv.writer(stream)
    output.writerow(('generated_at', 'event_id', 'created_at', 'retention_until', 'review_state',
                     'review_revision', 'remind_at', 'handoff_status', 'attempts', 'handoff_updated_at',
                     'retry_at', 'retry_due', 'expected_local_request_sha256'))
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
        output.writerow(map(_cell, (
            at, row['id'], row['created_at'], row['retention_until'], row['review']['state'],
            row['review']['revision'], row['review']['remind_at'], status, attempt, receipt.get('updated_at'),
            receipt.get('retry_at'), receipt.get('retry_due', False), row['local_request_sha256'])))
        count += 1
    return stream.getvalue(), count
