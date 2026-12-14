"""Prepared advanced-report acceptance cases; execution is deferred by the owner.

Fixtures describe received records, not verified people. No external service is
needed by these domain cases.
"""
import csv
import io
import json

import pytest

from app.domain import InvalidInput, metrics
from app.domain.metrics_export import metrics_csv
from app.domain.metrics_filters import normalize_filters, previous_filters


def entry(kind='survey', **values):
    return {'kind': kind, 'site_id': 'a', 'event_id': 'event', 'version': 1, 'target': 'main',
            'payload': {}, 'source': 'web', 'visitor_id': 'PRIVATE_BROWSER_ID', 'session_id': 'PRIVATE_SESSION_ID',
            'received_at': '2026-12-14T10:00:00+00:00', **values}


def question(code, qtype, **values):
    return {'kind': 'question', 'code': code, 'title': code, 'qtype': qtype, 'form_id': 'main',
            'enabled': True, 'required': False, 'options': [], **values}


def options(*keys):
    return [{'key': key, 'label': key} for key in keys]


def answer(code, value, **values):
    return entry(payload={'answers': {code: value}}, **values)


def report(rows, questions, **kwargs):
    return metrics.build_metrics(rows, {('a', 1): {'records': questions}}, '2026-12-15T00:00:00Z', **kwargs)


def test_matrix_rows_have_independent_denominators_missingness_and_bounded_bins():
    configured = question('matrix', 'matrix', rows=['Service', 'Access'], min=1, max=5)
    rows = [answer('matrix', {'Service': 4, 'Access': 2}), answer('matrix', {'Service': 2}),
            answer('matrix', {'PRIVATE_ROW': 3}), answer('matrix', {'Service': True}), answer('matrix', None)]
    result = report(rows, [configured])
    matrix = result['matrix']['a / v1 / matrix']
    assert (matrix['count'], matrix['invalid_count'], matrix['missing_count']) == (2, 2, 1)
    service, access = matrix['rows']
    assert (service['count'], service['average'], service['missing_count']) == (2, 3, 1)
    assert (access['count'], access['average'], access['missing_count']) == (1, 2, 2)
    assert all(row['excluded_answer_count'] == 2 for row in matrix['rows'])
    assert all(sum(item['count'] for item in row['distribution']) == row['count'] for row in matrix['rows'])
    assert result['question_statistics']['a / v1 / matrix']['counted_item_count'] == 3
    assert result['text_answer_counts']['a / v1 / matrix'] == 2
    assert 'PRIVATE_' not in json.dumps(result)


def test_matrix_fractional_answers_match_collection_contract_and_required_rows_are_atomic():
    configured = question('matrix', 'matrix', rows=['One', 'Two'], min=0, max=10, required=True)
    result = report([answer('matrix', {'One': 3.25, 'Two': 10}), answer('matrix', {'One': 4})], [configured])
    matrix = result['matrix']['a / v1 / matrix']
    assert (matrix['count'], matrix['invalid_count']) == (1, 1)
    assert matrix['rows'][0]['average'] == 3.25
    assert matrix['rows'][1]['distribution'][-1]['count'] == 1


@pytest.mark.parametrize('bad', [True, '4', float('inf'), float('nan'), -1, 11, {'PRIVATE': 'VALUE'}])
def test_invalid_matrix_scalars_do_not_survive_into_json(bad):
    result = report([answer('matrix', {'Row': bad})], [question('matrix', 'matrix', rows=['Row'], min=0, max=10)])
    assert result['matrix']['a / v1 / matrix']['count'] == 0
    encoded = json.dumps(result, allow_nan=False)
    assert 'PRIVATE' not in encoded


def test_allocation_counts_missing_options_as_zero_and_names_both_denominators():
    configured = question('budget', 'allocation', options=options('one', 'two'))
    rows = [answer('budget', {'one': 50, 'two': 50}), answer('budget', {'one': 100}),
            answer('budget', {'one': 99}), answer('budget', {'one': True, 'two': 99}),
            answer('budget', {'PRIVATE_OPTION': 100}), answer('budget', None)]
    result = report(rows, [configured])
    allocation = result['allocations']['a / v1 / budget']
    assert (allocation['count'], allocation['total_points'], allocation['invalid_count'], allocation['missing_count']) == (2, 200, 3, 1)
    one, two = allocation['options']
    assert (one['total_points'], one['average_points'], one['share_percentage']) == (150, 75, 75)
    assert (two['total_points'], two['average_points'], two['nonzero_count']) == (50, 25, 1)
    assert allocation['denominator'] == 'valid_received_allocations'
    assert allocation['share_denominator'] == 'total_allocated_points_across_valid_responses'
    assert 'PRIVATE_' not in json.dumps(result)


def test_rankings_require_complete_permutations_and_share_tied_summary_ranks():
    configured = question('rank', 'ranking', options=options('one', 'two', 'three'))
    rows = [answer('rank', ['one', 'two', 'three']), answer('rank', ['two', 'one', 'three']),
            answer('rank', ['one', 'two']), answer('rank', ['one', 'one', 'three']),
            answer('rank', ['PRIVATE_OPTION', 'two', 'three'])]
    result = report(rows, [configured])
    ranking = result['rankings']['a / v1 / rank']
    assert ranking['count'] == 2 and ranking['invalid_count'] == 3
    one, two, three = ranking['options']
    assert one['mean_rank'] == two['mean_rank'] == 1.5
    assert one['summary_rank'] == two['summary_rank'] == 1 and three['summary_rank'] == 3
    assert one['borda_points'] == two['borda_points'] == 3 and three['borda_points'] == 0
    assert one['first_place_percentage'] == two['first_place_percentage'] == 50
    assert all(sum(position['count'] for position in option['position_counts']) == 2 for option in ranking['options'])
    assert 'PRIVATE_' not in json.dumps(result)


def test_structured_history_uses_each_immutable_schema_and_zero_valid_stays_null():
    one = question('matrix', 'matrix', rows=['Original row'], min=1, max=5)
    two = question('matrix', 'matrix', rows=['Renamed row'], min=0, max=10)
    result = metrics.build_metrics([answer('matrix', {'Original row': 4}), answer('matrix', None, version=2)],
                                   {('a', 1): {'records': [one]}, ('a', 2): {'records': [two]}}, 'NOW')
    assert result['matrix']['a / v1 / matrix']['rows'][0]['label'] == 'Original row'
    newer = result['matrix']['a / v2 / matrix']
    assert newer['rows'][0]['label'] == 'Renamed row' and newer['rows'][0]['average'] is None
    assert newer['missing_count'] == 1 and newer['scale']['max'] == 10


def test_scale_summary_rejects_unbounded_identifiers_and_keeps_slider_bins_bounded():
    configured = [question('score', 'slider', min=0, max=100), question('identifier', 'slider', min=0, max=9999999999)]
    result = report([answer('score', value) for value in (0, 50.25, 100)] + [answer('identifier', 967777777)], configured)
    scale = result['scales']['a / v1 / score']
    assert scale['count'] == 3 and len(scale['distribution']) == 10
    assert sum(item['count'] for item in scale['distribution']) == 3
    assert result['scales']['a / v1 / identifier']['count'] == 0
    assert '967777777' not in json.dumps(result)


def test_utc_buckets_include_zero_gaps_and_respect_exact_receipt_instants():
    selected = normalize_filters({'received_from': '2026-12-14T00:30:00Z', 'received_until': '2026-12-14T03:15:00Z', 'bucket': 'hour'})
    rows = [entry('visit', received_at='2026-12-14T03:30:00+03:00'), entry('visit', received_at='2026-12-14T03:00:00Z'),
            entry('follow', received_at='broken')]
    result = report(rows, [], filters=selected)
    series = result['time_series']
    assert [row['submission_count'] for row in series['rows']] == [1, 0, 0, 1]
    assert series['rows'][0]['window_from'] == '2026-12-14T00:30:00+00:00'
    assert series['rows'][-1]['window_until'] == '2026-12-14T03:15:00+00:00'
    assert series['rows'][0]['partial_boundary'] is True and series['rows'][-1]['partial_boundary'] is True
    assert series['invalid_received_at_count'] == 1 and series['included_record_count'] == 2


def test_utc_buckets_bound_size_without_silently_truncating_whole_report():
    selected = {'received_from': '2026-01-01', 'received_until': '2026-12-31', 'bucket': 'hour'}
    result = report([], [], filters=normalize_filters(selected))
    assert result['time_series']['available'] is False
    assert result['time_series']['reason'] == 'bucket_limit_exceeded'
    result = report([], [], filters=normalize_filters({**selected, 'bucket': 'auto'}))
    assert result['time_series']['bucket'] == 'day' and len(result['time_series']['rows']) == 365
    assert all(row['submission_count'] == 0 for row in result['time_series']['rows'])


def test_calendar_weeks_start_monday_and_months_follow_utc_calendar():
    weekly = report([entry('visit', received_at='2026-12-13T23:30:00-01:00')], [], filters=normalize_filters({'bucket': 'week'}))
    assert weekly['time_series']['rows'][0]['start'] == '2026-12-14T00:00:00+00:00'
    monthly = report([], [], filters=normalize_filters({'received_from': '2026-01-20', 'received_until': '2026-03-05', 'bucket': 'month'}))
    assert [row['start'] for row in monthly['time_series']['rows']] == ['2026-01-01T00:00:00+00:00', '2026-02-01T00:00:00+00:00', '2026-03-01T00:00:00+00:00']


def test_comparison_uses_exact_equal_utc_duration_and_does_not_invent_zero_baseline_percentages():
    selected = normalize_filters({'received_from': '2026-12-14T03:00:00+03:00', 'received_until': '2026-12-15T00:00:00Z', 'comparison': 'previous_period'})
    prior = previous_filters(selected)
    assert prior['received_from'] == '2026-12-13T00:00:00+00:00'
    assert prior['received_until'] == selected['received_from']
    result = report([entry('visit'), entry('visit'), entry('visit'), entry('poll')], [], filters=selected,
                    prior_entries=[entry('visit', received_at='2026-12-13T10:00:00Z')])
    comparison = result['comparison']
    visits = next(item for item in comparison['measures'] if item['section'] == 'counts' and item['metric'] == 'visit')
    polls = next(item for item in comparison['measures'] if item['section'] == 'counts' and item['metric'] == 'poll')
    assert comparison['duration_seconds'] == 86400 and comparison['same_source_scope'] is True
    assert (visits['current'], visits['previous'], visits['absolute_change'], visits['percentage_change']) == (3, 1, 2, 200)
    assert polls['percentage_change'] is None and polls['percentage_unavailable_reason'] == 'previous_period_is_zero'


def test_comparison_never_matches_same_question_code_across_different_versions():
    selected = normalize_filters({'received_from': '2026-12-14', 'received_until': '2026-12-14', 'comparison': 'previous_period'})
    config = {'records': [question('recommend', 'nps')]}
    result = metrics.build_metrics([answer('recommend', 10, version=2)], {('a', 1): config, ('a', 2): config},
                                   '2026-12-15T00:00:00Z', filters=selected,
                                   prior_entries=[answer('recommend', 0, received_at='2026-12-13T10:00:00Z')])
    scores = [item for item in result['comparison']['measures'] if item['section'] == 'nps']
    assert len(scores) == 2 and all(item['absolute_change'] is None for item in scores)
    assert {item['version'] for item in scores} == {1, 2}


@pytest.mark.parametrize('filters', [
    {'comparison': 'previous_period'}, {'comparison': 'previous_period', 'received_from': '2026-12-14'},
    {'bucket': 'millisecond'}, {'group_by': 'visitor_id'}, {'group_by': 'phone'},
    {'group_by': 'question'}, {'cohort': 'a / v1 / segment'}, {'group_by': 'question', 'cohort': 'PRIVATE_VALUE'},
])
def test_advanced_filters_fail_closed(filters):
    with pytest.raises(InvalidInput):
        normalize_filters(filters)


def test_same_response_categories_do_not_join_identifiers_and_withhold_small_score_cells():
    configured = [question('segment', 'single_choice', options=options('one', 'two')), question('recommend', 'nps')]
    rows = [entry(payload={'answers': {'segment': category, 'recommend': 10}}) for category in ['one'] * 5 + ['two'] * 4]
    rows += [entry(payload={'answers': {'segment': 'PRIVATE_CATEGORY', 'recommend': 10}}),
             entry('follow', payload={'phone': 'PRIVATE_PHONE', 'email': 'PRIVATE_EMAIL'})]
    selected = normalize_filters({'group_by': 'question', 'cohort': 'a / v1 / segment'})
    result = report(rows, configured, filters=selected)
    groups = result['groups']
    one, two = groups['rows']
    assert (one['record_count'], two['record_count']) == (5, 4)
    assert one['scores'][0]['value'] == 100 and one['scores'][0]['count'] == 5
    assert two['scores'][0]['suppressed'] is True and two['scores'][0]['value'] is None and two['scores'][0]['count'] is None
    assert groups['invalid_group_count'] == 1 and groups['unmatched_record_count'] == 1
    assert groups['identity_join'] is False and groups['longitudinal_retention_available'] is False
    assert 'PRIVATE_' not in json.dumps(result)


def test_categorical_group_selector_rejects_sensitive_questions_even_with_valid_syntax():
    with pytest.raises(InvalidInput, match='METRICS_COHORT_UNAVAILABLE'):
        report([answer('email', 'PRIVATE_EMAIL')], [question('email', 'email')],
               filters=normalize_filters({'group_by': 'question', 'cohort': 'a / v1 / email'}))


def test_record_groups_have_explicit_bounds_and_empty_groups_stay_available():
    result = report([entry('visit', site_id='site' + str(index)) for index in range(101)], [],
                    filters=normalize_filters({'group_by': 'site'}))
    assert len(result['groups']['rows']) == 100
    assert (result['groups']['omitted_group_count'], result['groups']['omitted_record_count']) == (1, 1)
    empty = report([], [question('segment', 'single_choice', options=options('one', 'two'))],
                   filters=normalize_filters({'group_by': 'question', 'cohort': 'a / v1 / segment'}))
    assert empty['groups']['available'] is True and empty['groups']['grouped_record_count'] == 0
    assert [group['record_count'] for group in empty['groups']['rows']] == [0, 0]


def test_advanced_csv_is_scalar_allowlisted_and_retains_units_periods_and_formula_safety():
    configured = [question('matrix', 'matrix', rows=['=PRIVATE_FORMULA'], min=1, max=5),
                  question('allocation', 'allocation', options=[{'key': 'one', 'label': '@CONFIGURED'}, {'key': 'two', 'label': 'Two'}])]
    rows = [entry(payload={'answers': {'matrix': {'=PRIVATE_FORMULA': 4}, 'allocation': {'one': 100}}}),
            entry('follow', payload={'email': 'DO_NOT_EXPORT_EMAIL'}),
            entry('feedback', target='a:general', payload={'note': 'DO_NOT_EXPORT_NOTE', 'rating': 4})]
    selected = normalize_filters({'received_from': '2026-12-14', 'received_until': '2026-12-14',
                                  'bucket': 'day', 'group_by': 'source', 'comparison': 'previous_period'})
    result = report(rows, configured, private_site_id='a', filters=selected, prior_entries=[],
                    scope={'kind': 'agency', 'site_id': 'a', 'aggregate': False})
    text = metrics_csv(result)
    parsed = list(csv.DictReader(io.StringIO(text)))
    assert 'DO_NOT_EXPORT_' not in text and 'PRIVATE_BROWSER_ID' not in text
    assert "'=PRIVATE_FORMULA" in text and "'@CONFIGURED" in text
    assert {'matrix', 'allocations', 'time_series', 'comparison', 'groups'} <= {row['section'] for row in parsed}
    mean = next(row for row in parsed if row['section'] == 'allocations' and row['metric'] == 'average_points' and row['dimension'] == 'one')
    assert mean['denominator'] == '1' and mean['unit'] == 'allocation_points'
    assert {row['period_from'] for row in parsed if row['period'] == 'previous'} == {'2026-12-13T00:00:00+00:00'}
