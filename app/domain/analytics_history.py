"""Bounded aggregate snapshots and explicit local threshold evaluations."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone

from app.domain.errors import fail
from app.domain.metrics_filters import FILTER_KEYS, normalize_filters
from app.domain.metrics_time import _measures
from app.domain.values import CODE

SNAPSHOT_LIMIT = 20
SNAPSHOT_DAYS = 30
SNAPSHOT_MAX_BYTES = 524288
RULE_LIMIT = 20
EVENT_LIMIT = 100
EVENT_DAYS = 30
CATALOG_LIMIT = 300
OPERATORS = ('gt', 'gte', 'lt', 'lte')
SNAPSHOT_FIELDS = (
    'schema_version', 'as_of', 'generated_at', 'latest_received_at', 'scope', 'filters',
    'filter_options', 'counter_definitions', 'counts', 'source_counts', 'page_sessions',
    'browser_ids_estimate', 'kiosk_sessions', 'verified_people', 'site_visits', 'site_visit_breakdown',
    'questions', 'question_labels', 'question_statistics', 'text_answer_counts', 'answer_values_policy',
    'nps', 'matrix', 'allocations', 'rankings', 'scales', 'time_series', 'groups', 'comparison',
    'ratings', 'rating_criteria', 'rating_versions', 'legacy_rating_fields', 'notes',
)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode('utf-8')).hexdigest()


def request_fields(body, allowed, required=()):
    if not isinstance(body, dict) or set(body) - set(allowed) or set(required) - set(body):
        fail('ANALYTICS_INPUT_INVALID')


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        fail('ANALYTICS_INPUT_INVALID')
    return value


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        fail('ANALYTICS_LABEL_INVALID')
    return value.strip()


def request_key(value):
    if not isinstance(value, str) or not CODE.fullmatch(value):
        fail('ANALYTICS_REQUEST_KEY_INVALID')
    return value


def snapshot_request(body):
    request_fields(body, ('title', 'filters', 'request_key'), ('title', 'request_key'))
    filters = normalize_filters(body.get('filters'))
    return {'title': label(body['title']), 'request_key': request_key(body['request_key']),
            'filters': {key: filters[key] for key in FILTER_KEYS}}


def snapshot_payload(report):
    # Explicit allowlist: manager-only notes/contact rows and any future private
    # report fields cannot enter a saved artifact by accident.
    projection = {key: report[key] for key in SNAPSHOT_FIELDS if key in report}
    value = encoded(projection)
    size = len(value.encode('utf-8'))
    if size > SNAPSHOT_MAX_BYTES:
        fail('ANALYTICS_SNAPSHOT_TOO_LARGE')
    return value, size


def metric_catalog(report):
    result = []
    priority = {'counts': 0, 'overview': 1, 'nps': 2, 'scales': 3, 'ratings': 4, 'matrix': 5, 'rankings': 6, 'allocations': 7}
    measures = _measures(report)
    for key in sorted(measures, key=lambda key: (priority.get(key[0], 8), key)):
        measure = measures[key]
        descriptor = {key: measure.get(key) for key in ('section', 'metric', 'question', 'dimension', 'site_id', 'version', 'unit')}
        result.append({**descriptor, 'id': fingerprint(descriptor), 'label': measure.get('label'),
                       'value': measure['value'], 'denominator': measure['denominator'],
                       'requires_sample': not measure['relative']})
    return result


def rule_values(body):
    operator = body.get('operator', 'gte')
    threshold = body.get('threshold')
    if operator not in OPERATORS or type(threshold) not in (int, float):
        fail('ANALYTICS_THRESHOLD_INVALID')
    try:
        valid = math.isfinite(threshold) and -1_000_000_000 <= threshold <= 1_000_000_000
    except (OverflowError, ValueError):
        valid = False
    if not valid:
        fail('ANALYTICS_THRESHOLD_INVALID')
    enabled = body.get('enabled', True)
    if type(enabled) is not bool:
        fail('ANALYTICS_INPUT_INVALID')
    return {'title': label(body['title']), 'operator': operator, 'threshold': threshold,
            'window_hours': integer(body.get('window_hours', 24), 1, 720),
            'cooldown_minutes': integer(body.get('cooldown_minutes', 60), 1, 10080),
            'minimum_count': integer(body.get('minimum_count', 5), 5, 1_000_000), 'enabled': enabled}


def rule_request(body):
    request_fields(body, ('title', 'metric_id', 'operator', 'threshold', 'window_hours', 'cooldown_minutes',
                          'minimum_count', 'enabled', 'filters', 'request_key'),
                   ('title', 'metric_id', 'threshold', 'request_key'))
    metric_id = body['metric_id']
    if not isinstance(metric_id, str) or len(metric_id) != 64 or any(char not in '0123456789abcdef' for char in metric_id):
        fail('ANALYTICS_METRIC_INVALID')
    selected = body.get('filters') if body.get('filters') is not None else {}
    request_fields(selected, ('kind', 'source'))
    selected = normalize_filters(selected)
    return {**rule_values(body), 'metric_id': metric_id, 'request_key': request_key(body['request_key']),
            'filters': {'kind': selected['kind'], 'source': selected['source']}}


def instant(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            fail('ANALYTICS_TIME_INVALID')
        return parsed.astimezone(timezone.utc)
    except (AttributeError, ValueError, OverflowError):
        fail('ANALYTICS_TIME_INVALID')


def rolling_filters(rule, at):
    end = instant(at)
    return {**rule['filters'], 'received_from': (end - timedelta(hours=rule['window_hours'])).isoformat(),
            'received_until': end.isoformat(), 'bucket': 'auto'}


def evaluate(rule, measure, at):
    bounds = rolling_filters(rule, at)
    result = {'at': at, 'received_from': bounds['received_from'], 'received_until': bounds['received_until'],
              'value': None, 'denominator': None, 'status': 'disabled', 'next_eligible_at': None,
              'unit': rule['definition']['unit'], 'delivery': 'in_app_only', 'evaluation_mode': 'explicit_request'}
    if not rule['enabled']:
        return result
    if measure is None or measure['value'] is None:
        return {**result, 'status': 'metric_unavailable'}
    result.update(value=measure['value'], denominator=measure['denominator'])
    if measure['requires_sample'] and (measure['denominator'] or 0) < rule['minimum_count']:
        return {**result, 'status': 'insufficient_data'}
    value, threshold = measure['value'], rule['threshold']
    satisfied = {'gt': value > threshold, 'gte': value >= threshold, 'lt': value < threshold, 'lte': value <= threshold}[rule['operator']]
    if not satisfied:
        return {**result, 'status': 'clear'}
    if rule.get('last_triggered_at'):
        next_eligible = instant(rule['last_triggered_at']) + timedelta(minutes=rule['cooldown_minutes'])
        result['next_eligible_at'] = next_eligible.isoformat()
        if instant(at) < next_eligible:
            return {**result, 'status': 'cooldown'}
    return {**result, 'status': 'triggered',
            'next_eligible_at': (instant(at) + timedelta(minutes=rule['cooldown_minutes'])).isoformat()}


def delivery_consent(body):
    from app.domain.errors import fail
    if body != {'consent': True, 'purpose': 'rule_trigger_v1'} or body.get('consent') is not True:
        fail('ANALYTICS_DELIVERY_CONSENT_REQUIRED')


def require_visible_event(candidates, ident):
    from app.domain.errors import fail, NotFound
    if not any(row['id'] == ident for row in candidates):
        fail('ANALYTICS_EVENT_UNAVAILABLE', NotFound)
