"""CSV projection of the same authorized aggregate report as the JSON endpoint.

The allowlist intentionally has no submission, contact, note or raw answer
column, including when a site manager's JSON report has private rows.
"""
from __future__ import annotations

import csv
import io
import re

FORMULA_PREFIX = re.compile(r'^[\s\x00-\x1f]*[=+@-]')
METRICS_COLUMNS = (
    'scope_kind', 'scope_id', 'event_id', 'aggregate', 'generated_at', 'latest_received_at',
    'received_from', 'received_until', 'kind_filter', 'source_filter', 'section', 'metric',
    'site_id', 'version', 'target', 'question', 'dimension', 'label', 'value', 'unit',
    'denominator', 'config_status',
    'bucket_filter', 'comparison_filter', 'group_filter', 'cohort_filter',
    'period', 'period_from', 'period_until', 'bucket_start', 'bucket_until',
    'partial_boundary', 'window_complete', 'scale_min', 'scale_max', 'scale_min_label', 'scale_max_label',
    'bin_from', 'bin_until', 'bin_interval', 'rank', 'group_dimension', 'group_key',
)


def _cell(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    value = str(value)
    return "'" + value if FORMULA_PREFIX.match(value) else value


def metrics_csv(report: dict) -> str:
    """Serialize a calculated report; never re-query or expand its scope."""
    scope, filters = report['scope'], report['filters']
    common = {
        'scope_kind': scope.get('kind'), 'scope_id': scope.get('site_id'), 'event_id': scope.get('event_id'),
        'aggregate': scope.get('aggregate'), 'generated_at': report['generated_at'],
        'latest_received_at': report['latest_received_at'], 'received_from': filters.get('received_from'),
        'received_until': filters.get('received_until'), 'kind_filter': filters.get('kind'),
        'source_filter': filters.get('source'),
        'bucket_filter': filters.get('bucket'), 'comparison_filter': filters.get('comparison'),
        'group_filter': filters.get('group_by'), 'cohort_filter': filters.get('cohort'),
    }
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(METRICS_COLUMNS)

    def row(section, metric, value, unit, **details):
        values = {**common, 'section': section, 'metric': metric, 'value': value, 'unit': unit, **details}
        writer.writerow([_cell(values.get(key)) for key in METRICS_COLUMNS])

    row('metadata', 'receipt_interval', filters.get('interval', 'inclusive_start_exclusive_end'), 'definition')
    row('metadata', 'sensitive_fields_included', False, 'boolean')
    row('metadata', 'answer_values_policy', report['answer_values_policy'], 'definition')
    for key in ('page_sessions', 'browser_ids_estimate', 'kiosk_sessions', 'verified_people'):
        definition = report['counter_definitions'][key]
        row('overview', key, report[key], definition['unit'],
            label='unavailable' if key == 'verified_people' else None)
    for kind, count in sorted(report['counts'].items()):
        row('counts', kind, count, 'accepted_submission_records')
    for source, count in sorted(report['source_counts'].items()):
        row('sources', 'submission_count', count, 'accepted_submission_records', dimension=source)
    for site in report['site_visit_breakdown']:
        for key in ('page_sessions', 'browser_ids_estimate', 'kiosk_sessions'):
            row('site_visits', key, site[key], report['counter_definitions'][key]['unit'], site_id=site['site_id'])
        for source, count in sorted(site['source_counts'].items()):
            row('site_visits', 'source_visits', count, 'received_visit_events',
                site_id=site['site_id'], dimension=source)
    for question_key, statistics in sorted(report['question_statistics'].items()):
        question = report['question_labels'].get(question_key, {})
        details = {'site_id': question.get('site_id'), 'version': question.get('version'),
                   'question': question_key, 'label': question.get('title')}
        for key in ('response_count', 'counted_item_count', 'withheld_answer_count'):
            unit = statistics['distribution_unit'] if key == 'counted_item_count' else 'received_answers'
            row('questions', key, statistics[key], unit, **details)
        for option, count in sorted(report['questions'].get(question_key, {}).items()):
            row('questions', 'distribution', count, statistics['distribution_unit'],
                **{**details, 'dimension': option, 'label': question.get('options', {}).get(option, option)},
                denominator=statistics['counted_item_count'])
    for question_key, nps in sorted(report['nps'].items()):
        question = report['question_labels'].get(question_key, {})
        for key in ('score', 'count', 'promoters', 'passives', 'detractors', 'missing_count', 'invalid_count'):
            row('nps', key, nps[key], 'NPS_points' if key == 'score' else 'received_answers',
                site_id=question.get('site_id'), version=question.get('version'), question=question_key,
                label=question.get('title'), denominator=nps['count'])
    for group_key, group in sorted(report['rating_versions'].items()):
        details = {'site_id': group['site_id'], 'version': group['version'], 'target': group['target'],
                   'dimension': group_key, 'config_status': group['config_status']}
        row('ratings', 'overall_average', group['rating']['average'], 'arithmetic_mean_1_to_5',
            **details, denominator=group['rating']['count'])
        for criterion, score in sorted(group['criteria'].items()):
            row('rating_criteria', 'average', score['average'], 'arithmetic_mean_1_to_5',
                **{**details, 'dimension': criterion}, label=group['criteria_labels'].get(criterion, criterion),
                denominator=score['count'])
        row('ratings', 'weighted_average', group['weighted_average'], 'weighted_mean_1_to_5',
            **details, label=group['weighted_reason'], denominator=group['weighted_count'])
        row('ratings', 'weighted_excluded_count', group['weighted_excluded_count'], 'received_feedback_records',
            **details, denominator=group['response_count'])

    def question_details(question_key):
        question = report['question_labels'].get(question_key, {})
        return {'question': question_key, 'site_id': question.get('site_id'), 'version': question.get('version'),
                'label': question.get('title')}

    def scale_details(scale):
        scale = scale or {}
        return {'scale_min': scale.get('min'), 'scale_max': scale.get('max'),
                'scale_min_label': scale.get('min_label'), 'scale_max_label': scale.get('max_label')}

    def distribution_rows(section, result, details):
        for item in result.get('distribution', []):
            row(section, 'distribution_count', item['count'], 'valid_received_scores', **details,
                bin_from=item['from'], bin_until=item['until'], bin_interval=item['interval'],
                denominator=result['count'])

    for section in ('scales', 'matrix', 'allocations', 'rankings'):
        for key, result in sorted(report.get(section, {}).items()):
            details = question_details(key)
            for metric in ('response_count', 'count', 'eligible_count', 'missing_count', 'invalid_count'):
                row(section, metric, result[metric], 'received_answers', **details, denominator=result['eligible_count'])
            if section == 'scales':
                details.update(scale_details(result.get('scale')))
                row(section, 'average', result['average'], result['unit'], **details, denominator=result['count'])
                distribution_rows(section, result, details)
            elif section == 'matrix':
                for matrix_row in result['rows']:
                    selected = {**details, **scale_details(result.get('scale')),
                                'dimension': str(matrix_row['row']), 'label': matrix_row['label']}
                    for metric in ('average', 'count', 'missing_count', 'excluded_answer_count'):
                        row(section, metric, matrix_row[metric], 'scale_points' if metric == 'average' else 'received_row_answers',
                            **selected, denominator=matrix_row['count'])
                    distribution_rows(section, matrix_row, selected)
            elif section == 'allocations':
                row(section, 'points_per_response', result['points_per_response'], 'allocation_points', **details)
                row(section, 'total_points', result['total_points'], 'allocation_points', **details, denominator=result['count'])
                for option in result['options']:
                    selected = {**details, 'dimension': option['key'], 'label': option['label']}
                    for metric in ('total_points', 'average_points', 'share_percentage', 'nonzero_count'):
                        unit = 'percentage_of_allocated_points' if metric == 'share_percentage' else (
                            'received_answers' if metric == 'nonzero_count' else 'allocation_points')
                        denominator = result['total_points'] if metric == 'share_percentage' else result['count']
                        row(section, metric, option[metric], unit, **selected, denominator=denominator)
            else:
                for option in result['options']:
                    selected = {**details, 'dimension': option['key'], 'label': option['label']}
                    for metric in ('summary_rank', 'mean_rank', 'first_place_count', 'first_place_percentage', 'borda_points'):
                        unit = {'first_place_count': 'received_answers', 'first_place_percentage': 'percentage_of_complete_rankings',
                                'borda_points': 'borda_points'}.get(metric, 'rank_position')
                        row(section, metric, option[metric], unit, **selected, denominator=result['count'])
                    for position in option['position_counts']:
                        row(section, 'position_count', position['count'], 'received_rankings', **selected,
                            rank=position['rank'], denominator=result['count'])

    series = report.get('time_series', {})
    row('time_series', 'timezone', series.get('timezone'), 'definition')
    row('time_series', 'bucket', series.get('bucket'), 'definition')
    row('time_series', 'available', series.get('available'), 'boolean', label=series.get('reason'))
    row('time_series', 'invalid_received_at_count', series.get('invalid_received_at_count'), 'received_records')
    for bucket in series.get('rows', []):
        details = {'bucket_start': bucket['start'], 'bucket_until': bucket['until'],
                   'period_from': bucket['window_from'], 'period_until': bucket['window_until'],
                   'partial_boundary': bucket['partial_boundary'], 'window_complete': bucket['window_complete']}
        row('time_series', 'submission_count', bucket['submission_count'], 'accepted_submission_records', **details)
        for kind, count in sorted(bucket['counts'].items()):
            row('time_series', kind, count, 'accepted_submission_records', **details)

    comparison = report.get('comparison', {})
    row('comparison', 'available', comparison.get('available'), 'boolean', label=comparison.get('reason'))
    if comparison.get('available'):
        row('comparison', 'duration_seconds', comparison['duration_seconds'], 'seconds')
        row('comparison', 'current_window_complete', comparison['current_window_complete'], 'boolean')
        for measure in comparison['measures']:
            details = {key: measure.get(key) for key in ('site_id', 'version', 'question', 'dimension', 'label')}
            name = measure['section'] + '.' + measure['metric']
            for period in ('current', 'previous'):
                bounds = comparison[period]
                row('comparison', name, measure[period], measure['unit'], **details, period=period,
                    period_from=bounds['received_from'], period_until=bounds['received_until'],
                    denominator=measure[period + '_denominator'])
            row('comparison', name, measure['absolute_change'], measure['unit'], **details, period='absolute_change')
            row('comparison', name, measure['percentage_change'], 'percentage_change', **details, period='percentage_change',
                config_status=measure['percentage_unavailable_reason'])

    groups = report.get('groups', {})
    row('groups', 'identity_join', False, 'boolean')
    for metric in ('score_minimum_responses', 'omitted_group_count', 'omitted_record_count',
                   'unmatched_record_count', 'unanswered_group_count', 'invalid_group_count'):
        row('groups', metric, groups.get(metric), 'count')
    for group in groups.get('rows', []):
        details = {'group_dimension': groups['dimension'], 'group_key': group['key'], 'label': group['label']}
        row('groups', 'record_count', group['record_count'], 'received_submission_records', **details,
            denominator=groups['grouped_record_count'])
        row('groups', 'record_percentage', group['record_percentage'], 'percentage_of_grouped_records', **details,
            denominator=groups['grouped_record_count'])
        for kind, count in sorted(group['counts'].items()):
            row('groups', kind, count, 'received_submission_records', **details, denominator=group['record_count'])
        for score in group['scores']:
            row('group_scores', 'score', score['value'], score['unit'], **details,
                question=score['question'], site_id=score['site_id'], version=score['version'],
                dimension=score['title'], denominator=score['count'], config_status=score['reason'])
    return buffer.getvalue()
