"""Validated report filters, shared by JSON metrics and their aggregate export."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app.domain.errors import fail
from app.domain.submissions import KINDS, SOURCES
from app.domain.values import CODE

FILTER_KEYS = frozenset({'received_from', 'received_until', 'kind', 'source', 'bucket', 'comparison',
                         'group_by', 'cohort'})
BUCKETS = ('auto', 'hour', 'day', 'week', 'month')
COMPARISONS = ('none', 'previous_period')
GROUPS = ('none', 'source', 'site', 'question')
DATE_ONLY = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _boundary(value, *, upper=False):
    if value in (None, ''):
        return None
    if not isinstance(value, str) or len(value) > 80:
        fail('METRICS_DATE_INVALID')
    try:
        if DATE_ONLY.fullmatch(value):
            parsed = datetime.strptime(value, '%Y-%m-%d').replace(tzinfo=timezone.utc)
            # Date inputs name calendar days. Timestamp inputs name exact bounds.
            if upper:
                parsed += timedelta(days=1)
        else:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                fail('METRICS_TIMEZONE_REQUIRED')
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        fail('METRICS_DATE_INVALID')


def normalize_filters(raw=None) -> dict:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - FILTER_KEYS:
        fail('METRICS_FILTER_INVALID')
    kind, source = raw.get('kind') or None, raw.get('source') or None
    if kind is not None and kind not in KINDS:
        fail('METRICS_KIND_INVALID')
    if source is not None and source not in SOURCES:
        fail('METRICS_SOURCE_INVALID')
    start = _boundary(raw.get('received_from'))
    end = _boundary(raw.get('received_until'), upper=True)
    if start and end and datetime.fromisoformat(start) >= datetime.fromisoformat(end):
        fail('METRICS_DATE_RANGE_INVALID')
    bucket = raw.get('bucket') or 'auto'
    comparison = raw.get('comparison') or 'none'
    group_by = raw.get('group_by') or 'none'
    if bucket not in BUCKETS:
        fail('METRICS_BUCKET_INVALID')
    if comparison not in COMPARISONS:
        fail('METRICS_COMPARISON_INVALID')
    if group_by not in GROUPS:
        fail('METRICS_GROUP_INVALID')
    cohort = raw.get('cohort') or None
    if cohort is not None and (not isinstance(cohort, str) or len(cohort) > 250):
        fail('METRICS_COHORT_INVALID')
    if (group_by == 'question') != bool(cohort):
        fail('METRICS_COHORT_REQUIRED' if group_by == 'question' else 'METRICS_COHORT_INVALID')
    if cohort:
        cohort_reference(cohort)
    if comparison == 'previous_period' and (not start or not end):
        fail('METRICS_COMPARISON_REQUIRES_BOUNDS')
    selected = {
        'received_from': start, 'received_until': end, 'kind': kind, 'source': source,
        'bucket': bucket, 'comparison': comparison, 'group_by': group_by, 'cohort': cohort,
        'time_field': 'received_at', 'interval': 'inclusive_start_exclusive_end',
        'date_input_timezone': 'UTC',
    }
    previous_filters(selected)  # Reject a comparison whose earlier bound would underflow.
    return selected


def cohort_reference(value):
    parts = value.split(' / ')
    if (len(parts) != 3 or not CODE.fullmatch(parts[0]) or not CODE.fullmatch(parts[2])
            or not re.fullmatch(r'v[1-9][0-9]{0,8}', parts[1])):
        fail('METRICS_COHORT_INVALID')
    return parts[0], int(parts[1][1:]), parts[2]


def previous_filters(selected):
    """Exact preceding UTC duration with identical source/kind filters."""
    if selected.get('comparison') != 'previous_period':
        return None
    try:
        start = datetime.fromisoformat(selected['received_from'])
        end = datetime.fromisoformat(selected['received_until'])
        prior = start - (end - start)
    except (ValueError, TypeError, OverflowError):
        fail('METRICS_COMPARISON_RANGE_INVALID')
    return {**selected, 'received_from': prior.isoformat(), 'received_until': start.isoformat(),
            'comparison': 'none', 'group_by': 'none', 'cohort': None}


def received_time(record: dict):
    """Server receipt timestamps are aware; invalid legacy values have no inferred time."""
    try:
        raw = record.get('received_at')
        if not isinstance(raw, str):
            return None
        parsed = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def includes(record: dict, filters: dict) -> bool:
    if filters.get('kind') and record['kind'] != filters['kind']:
        return False
    if filters.get('source') and record['source'] != filters['source']:
        return False
    start, end = filters.get('received_from'), filters.get('received_until')
    if not start and not end:
        return True
    received = received_time(record)
    if received is None:
        return False
    return ((not start or received >= datetime.fromisoformat(start))
            and (not end or received < datetime.fromisoformat(end)))


def filter_options() -> dict:
    return {'kinds': list(KINDS), 'sources': list(SOURCES), 'buckets': list(BUCKETS),
            'comparisons': list(COMPARISONS), 'groups': list(GROUPS)}
