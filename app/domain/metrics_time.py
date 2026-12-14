"""UTC receipt buckets and explicit equal-duration comparison metadata."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from app.domain.metrics_filters import received_time
from app.domain.submissions import KINDS

MAX_BUCKETS = 366


def _floor(value, bucket):
    day = value.replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket == 'hour':
        return value.replace(minute=0, second=0, microsecond=0)
    if bucket == 'week':
        return day - timedelta(days=day.weekday())
    if bucket == 'month':
        return day.replace(day=1)
    return day


def _next(value, bucket):
    if bucket == 'month':
        if value.year == 9999 and value.month == 12:
            return datetime.max.replace(tzinfo=timezone.utc)
        return value.replace(year=value.year + (value.month == 12), month=1 if value.month == 12 else value.month + 1)
    try:
        return value + timedelta(hours=1) if bucket == 'hour' else value + timedelta(days=7 if bucket == 'week' else 1)
    except OverflowError:
        return datetime.max.replace(tzinfo=timezone.utc)


def _windows(start, end, bucket):
    windows, current = [], _floor(start, bucket)
    while current < end:
        if len(windows) >= MAX_BUCKETS:
            return None
        following = _next(current, bucket)
        if following <= current:
            return None
        windows.append((current, following))
        current = following
    return windows


def receipt_buckets(entries, filters, as_of):
    timed = [(record, received_time(record)) for record in entries]
    valid = [(record, timestamp) for record, timestamp in timed if timestamp is not None]
    requested = filters.get('bucket', 'auto')
    common = {'requested_bucket': requested, 'timezone': 'UTC', 'time_field': 'received_at',
              'interval': 'inclusive_start_exclusive_end', 'unit': 'accepted_submission_records',
              'max_buckets': MAX_BUCKETS, 'invalid_received_at_count': len(timed) - len(valid),
              'only_received': True, 'verified_people': None}
    start = datetime.fromisoformat(filters['received_from']) if filters.get('received_from') else min((stamp for _, stamp in valid), default=None)
    end = datetime.fromisoformat(filters['received_until']) if filters.get('received_until') else None
    if end is None and valid:
        newest = max(stamp for _, stamp in valid)
        try:
            end = newest + timedelta(microseconds=1)
        except OverflowError:
            end = newest
    if start is None or end is None or start >= end:
        return {**common, 'available': True, 'bucket': None if requested == 'auto' else requested,
                'window_from': start.isoformat() if start else None, 'window_until': end.isoformat() if end else None,
                'rows': [], 'included_record_count': 0}
    windows, bucket = None, requested
    for candidate in ('hour', 'day', 'week', 'month') if requested == 'auto' else (requested,):
        windows = _windows(start, end, candidate)
        if windows is not None:
            bucket = candidate
            break
    bounds = {'window_from': start.isoformat(), 'window_until': end.isoformat()}
    if windows is None:
        return {**common, **bounds, 'available': False, 'bucket': bucket, 'rows': [],
                'reason': 'bucket_limit_exceeded', 'suggested_bucket': 'auto'}
    counts = {left: Counter() for left, _ in windows}
    for record, timestamp in valid:
        if start <= timestamp < end:
            counts[_floor(timestamp, bucket)][record['kind']] += 1
    generated = received_time({'received_at': as_of})
    rows = []
    for left, right in windows:
        clipped_left, clipped_right = max(left, start), min(right, end)
        rows.append({'start': left.isoformat(), 'until': right.isoformat(),
                     'window_from': clipped_left.isoformat(), 'window_until': clipped_right.isoformat(),
                     'partial_boundary': clipped_left != left or clipped_right != right,
                     'window_complete': clipped_right <= generated if generated else None,
                     'submission_count': sum(counts[left].values()),
                     'counts': {kind: counts[left][kind] for kind in KINDS}})
    return {**common, **bounds, 'available': True, 'bucket': bucket, 'rows': rows,
            'included_record_count': sum(row['submission_count'] for row in rows),
            'week_start': 'Monday', 'empty_buckets_included': True}


def _measures(report):
    """Stable comparison keys keep different published schemas separate."""
    result = {}

    def add(section, metric, value, unit, *, denominator=None, relative=False, **details):
        key = (section, metric, details.get('question', ''), details.get('dimension', ''))
        question = report['question_labels'].get(details.get('question'), {})
        if question:
            details = {'site_id': question.get('site_id'), 'version': question.get('version'),
                       'label': question.get('title'), **details}
        result[key] = {'section': section, 'metric': metric, 'value': value, 'unit': unit,
                       'denominator': denominator, 'relative': relative, **details}

    for key in ('page_sessions', 'browser_ids_estimate', 'kiosk_sessions'):
        add('overview', key, report[key], report['counter_definitions'][key]['unit'], relative=True)
    for kind in KINDS:
        add('counts', kind, report['counts'].get(kind, 0), 'accepted_submission_records', relative=True)
    for key, group in report.get('nps', {}).items():
        add('nps', 'score', group['score'], 'NPS_points', question=key, denominator=group['count'])
    for key, group in report.get('scales', {}).items():
        if report['question_labels'].get(key, {}).get('type') != 'nps':
            add('scales', 'average', group['average'], 'scale_points', question=key, denominator=group['count'])
    for key, group in report.get('matrix', {}).items():
        for row in group['rows']:
            add('matrix', 'average', row['average'], 'scale_points', question=key,
                dimension=str(row['row']), label=row['label'], denominator=row['count'])
    for key, group in report.get('allocations', {}).items():
        for option in group['options']:
            add('allocations', 'average_points', option['average_points'], 'allocation_points', question=key,
                dimension=option['key'], label=option['label'], denominator=group['count'])
    for key, group in report.get('rankings', {}).items():
        for option in group['options']:
            add('rankings', 'mean_rank', option['mean_rank'], 'rank_position', question=key,
                dimension=option['key'], label=option['label'], denominator=group['count'])
    for key, group in report.get('rating_versions', {}).items():
        add('ratings', 'average', group['rating']['average'], 'scale_points_1_to_5', dimension=key,
            denominator=group['rating']['count'], site_id=group['site_id'], version=group['version'])
        if group['scoring'] == 'weighted':
            add('ratings', 'weighted_average', group['weighted_average'], 'scale_points_1_to_5', dimension=key,
                denominator=group['weighted_count'], site_id=group['site_id'], version=group['version'])
    return result


def period_comparison(current, previous, prior_filters):
    filters = current['filters']
    start, end = (datetime.fromisoformat(filters[key]) for key in ('received_from', 'received_until'))
    current_values, prior_values = _measures(current), _measures(previous)
    measures = []
    for key in sorted(set(current_values) | set(prior_values)):
        left, right = current_values.get(key), prior_values.get(key)
        definition = left or right
        value, baseline = left['value'] if left else None, right['value'] if right else None
        difference = round(value - baseline, 4) if value is not None and baseline is not None else None
        percentage, reason = None, None
        if difference is None:
            reason = 'no_valid_answers_in_one_or_both_periods_for_this_version'
        elif not definition['relative']:
            reason = 'scale_change_is_reported_in_points_not_percent'
        elif baseline == 0:
            reason = 'previous_period_is_zero'
        else:
            percentage = round(100 * difference / baseline, 4)
        details = {name: value for name, value in definition.items() if name not in ('value', 'denominator', 'relative')}
        measures.append({**details, 'current': value, 'previous': baseline, 'absolute_change': difference,
                         'percentage_change': percentage, 'percentage_unavailable_reason': reason,
                         'current_denominator': left['denominator'] if left else 0,
                         'previous_denominator': right['denominator'] if right else 0})
    generated = received_time({'received_at': current['generated_at']})
    return {'available': True, 'mode': 'previous_period', 'timezone': 'UTC', 'time_field': 'received_at',
            'interval': 'inclusive_start_exclusive_end', 'duration_seconds': (end - start).total_seconds(),
            'current': {'received_from': filters['received_from'], 'received_until': filters['received_until']},
            'previous': {'received_from': prior_filters['received_from'], 'received_until': prior_filters['received_until']},
            'current_window_complete': end <= generated if generated else None,
            'same_source_scope': True, 'same_kind_and_source_filters': True, 'version_matching': 'exact_published_version_only',
            'unique_people_comparison': False, 'measures': measures}
