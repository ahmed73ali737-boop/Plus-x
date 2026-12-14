"""Privacy-preserving, versioned summaries of received visitor submissions.

Raw answers are never a fallback for unknown question types or invalid stored
values. Private contact/note rows require a server-authorized, single-site
projection supplied by the application use case.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from app.domain.metrics_filters import filter_options, previous_filters, received_time
from app.domain.metrics_groups import response_groups
from app.domain.metrics_questions import SUMMARY_TYPES, safe_answer, summarize
from app.domain.metrics_time import period_comparison, receipt_buckets
from app.domain.surveys import visible
from app.domain.values import CODE, text

NOTE_LIMIT = 100
METRICS_NOTES = [
    'زيارات الجهات لا تُجمع باعتبارها أشخاصًا فريدين.',
    'عدد الأجهزة/المتصفحات تقريبي، وبيانات المصدر معلنة من العميل.',
    'المستلم فقط يدخل هذه النتائج؛ الطوابير غير المتصلة غير محسوبة بعد.',
]
CHOICE_TYPES = frozenset({'single', 'single_choice', 'dropdown', 'image_choice', 'quiz'})
SCALE_TYPES = frozenset({'rating', 'emoji', 'nps', 'slider'})


def _answers_of(record: dict) -> dict:
    payload = record.get('payload') or {}
    if record['kind'] == 'survey':
        answers = payload.get('answers', {})
        return answers if isinstance(answers, dict) else {}
    if record['kind'] == 'poll':
        return {record['target']: payload.get('answer')}
    return {}


def _numeric(value, low, high, *, integer=False):
    if type(value) not in (int, float):
        return None
    try:
        if not math.isfinite(value) or not low <= value <= high or (integer and int(value) != value):
            return None
    except (OverflowError, ValueError):
        return None
    return value


def _average(values) -> dict:
    return {'count': len(values), 'average': round(sum(values) / len(values), 2) if values else None}


def _question_key(record, code):
    return f"{record['site_id']} / v{record['version']} / {code}"


def _question_label(record, question):
    return {
        'site_id': record['site_id'], 'version': record['version'], 'code': question['code'],
        'title': question.get('title', question['code']), 'type': question.get('qtype'),
        'options': {o['key']: o['label'] for o in question.get('options', [])},
    }


def _safe_items(question, value):
    """Only configured categorical options and short bounded scales are reportable.

    Dates, contact fields, URLs, arbitrary numbers, free text and unknown types
    remain answer counts. Matrix/allocation combinations have separate numeric
    summaries. Invalid values are never echoed as labels.
    """
    if question is None:
        return None, 'unknown_question'
    qtype = question.get('qtype')
    if qtype in SUMMARY_TYPES:
        clean, reason = safe_answer(question, value)
        if reason:
            return None, reason
        if qtype in ('matrix', 'allocation'):
            return [], None
        if qtype == 'ranking':
            return [f'{item} / rank {index + 1}' for index, item in enumerate(clean)], None
        return [str(int(clean) if int(clean) == clean else clean)], None
    options = {option['key'] for option in question.get('options', [])}
    if qtype in CHOICE_TYPES:
        return ([str(value)], None) if isinstance(value, str) and value in options else (None, 'invalid_value')
    if qtype == 'multiple_choice':
        if (not isinstance(value, list) or not value
                or any(not isinstance(item, str) or item not in options for item in value)
                or len(set(value)) != len(value)):
            return None, 'invalid_value'
        return list(value), None
    if qtype == 'yes_no':
        return ([value], None) if value in ('yes', 'no') else (None, 'invalid_value')
    if qtype == 'consent':
        return (['true'], None) if value is True else (None, 'invalid_value')
    return None, 'sensitive_or_unstructured_type'


def _rating_context(record, version_map):
    target_site = (record.get('target') or '').partition(':')[0]
    saved = (record.get('payload') or {}).get('rating_context')
    if (isinstance(saved, dict) and saved.get('site_id') == target_site
            and type(saved.get('version')) is int and saved['version'] > 0):
        version = saved['version']
    elif target_site == record['site_id']:
        version = record['version']
    else:
        return target_site, None, {}, 'legacy_target_version_unknown'
    config = version_map.get((target_site, version))
    return target_site, version, config or {}, 'published' if config else 'published_version_missing'


def _rating_group(record, version_map):
    target_site, version, config, status = _rating_context(record, version_map)
    criteria = config.get('rating_criteria') or []
    if not isinstance(criteria, list):
        criteria = []
    weights = {}
    valid_weights = bool(criteria)
    labels = {}
    for criterion in criteria:
        if not isinstance(criterion, dict):
            valid_weights = False
            continue
        key = criterion.get('key')
        weight = _numeric(criterion.get('weight'), 0, 100)
        if not isinstance(key, str) or not CODE.fullmatch(key) or key in weights:
            valid_weights = False
            continue
        labels[key] = criterion.get('label') or key
        weights[key] = weight
        if weight is None:
            valid_weights = False
    if valid_weights and sum(weights.values()) <= 0:
        valid_weights = False
    scoring = 'weighted' if config.get('rating_scoring') == 'weighted' else 'arithmetic'
    if status != 'published':
        reason = status
    elif scoring != 'weighted':
        reason = 'not_configured'
    elif not valid_weights:
        reason = 'invalid_weights'
    else:
        reason = None
    return {
        'target': record['target'], 'site_id': target_site, 'version': version,
        'config_status': status, 'scoring': scoring, 'criteria_labels': labels, 'criteria_weights': weights,
        'response_count': 0, 'invalid_rating_count': 0, 'invalid_criteria_count': 0,
        'weighted_reason': reason, '_ratings': [], '_criteria': defaultdict(list), '_weighted': [],
    }


def _add_rating(record, group, ratings, criteria_ratings):
    payload = record.get('payload') or {}
    group['response_count'] += 1
    raw_rating = payload.get('rating')
    rating = _numeric(raw_rating, 1, 5, integer=True)
    if rating is not None:
        ratings[record['target']].append(rating)
        group['_ratings'].append(rating)
    elif raw_rating is not None:
        group['invalid_rating_count'] += 1
    criteria = payload.get('criteria') or {}
    if not isinstance(criteria, dict):
        group['invalid_criteria_count'] += 1
        criteria = {}
    valid = {}
    for criterion, value in criteria.items():
        score = _numeric(value, 1, 5, integer=True)
        if not isinstance(criterion, str) or not CODE.fullmatch(criterion) or score is None:
            group['invalid_criteria_count'] += 1
            continue
        # Unknown historical codes remain codes, never labels from today's draft.
        valid[criterion] = score
        criteria_ratings[record['target']][criterion].append(score)
        group['_criteria'][criterion].append(score)
    weights = group['criteria_weights']
    if group['weighted_reason'] is None and set(valid) == set(weights) and len(valid) == len(criteria):
        group['_weighted'].append(sum(valid[key] * weight for key, weight in weights.items()) / sum(weights.values()))


def _finish_rating(group):
    values = group.pop('_weighted')
    group['rating'] = _average(group.pop('_ratings'))
    group['criteria'] = {key: _average(scores) for key, scores in group.pop('_criteria').items()}
    group['weighted_average'] = _average(values)['average']
    group['weighted_count'] = len(values)
    group['weighted_excluded_count'] = group['response_count'] - len(values)
    group['weighted_formula'] = 'mean(sum(criterion_score * historical_weight) / sum(historical_weights))'
    group['weighted_missing_policy'] = 'exclude_response_unless_all_configured_criteria_are_valid'
    if group['weighted_reason'] is None and not values:
        group['weighted_reason'] = 'no_complete_valid_responses'
    return group


def _nps_result(group):
    values = group['values']
    count = len(values)
    promoters = sum(value >= 9 for value in values)
    detractors = sum(value <= 6 for value in values)
    passives = count - promoters - detractors
    return {
        'count': count, 'promoters': promoters, 'passives': passives, 'detractors': detractors,
        'score': round(100 * (promoters - detractors) / count, 2) if count else None,
        'promoter_percentage': round(100 * promoters / count, 2) if count else None,
        'detractor_percentage': round(100 * detractors / count, 2) if count else None,
        'missing_count': max(0, group['eligible'] - group['received']),
        'eligible_count': max(group['eligible'], group['received']),
        'invalid_count': group['invalid'], 'unit': 'NPS_points',
        'denominator': 'valid_received_answers_0_to_10',
        'missing_definition': 'received_form_responses_where_question_was_visible_but_unanswered',
        'formula': '100 * (promoters_9_to_10 - detractors_0_to_6) / valid_answers',
    }


def _counter_definitions(scope):
    common = {'scope': scope, 'time_field': 'received_at', 'only_received': True}
    return {
        'counts': {**common, 'unit': 'accepted_submission_records', 'grouped_by': 'kind'},
        'page_sessions': {**common, 'unit': 'received_visit_events', 'not_people': True},
        'browser_ids_estimate': {**common, 'unit': 'distinct_client_browser_ids',
                                 'excludes_source': 'kiosk', 'verified': False},
        'kiosk_sessions': {**common, 'unit': 'distinct_client_kiosk_session_ids', 'verified': False},
        'verified_people': {**common, 'unit': 'verified_unique_people', 'available': False},
        'site_visits': {**common, 'unit': 'received_visit_events', 'grouped_by': 'site_id', 'not_people': True},
        'questions': {**common, 'unit': 'selected_items_or_rank_positions', 'versioned': True},
        'ratings': {**common, 'unit': 'arithmetic_mean_of_valid_ratings_1_to_5', 'versioned': False},
        'rating_criteria': {**common, 'unit': 'arithmetic_mean_of_valid_criterion_scores_1_to_5', 'versioned': False},
        'matrix': {**common, 'unit': 'bounded_scale_points_per_configured_row', 'versioned': True},
        'allocations': {**common, 'unit': 'allocation_points_out_of_100_per_valid_response', 'versioned': True},
        'rankings': {**common, 'unit': 'rank_position_in_complete_ranking', 'versioned': True},
        'scales': {**common, 'unit': 'bounded_scale_points', 'versioned': True},
        'time_series': {**common, 'unit': 'accepted_submission_records', 'timezone': 'UTC'},
        'groups': {**common, 'unit': 'received_submission_records', 'not_people': True, 'identity_join': False},
    }


def build_metrics(entries: list[dict], version_map: dict, as_of: str, *, private_site_id=None,
                  scope=None, filters=None, prior_entries=None) -> dict:
    """Aggregate only; application authorization may enable one site's private rows.

    ``version_map`` contains immutable published configs. Legacy average fields
    retain their shape; ``rating_versions`` is the authoritative labeled report.
    """
    scope = dict(scope or {'kind': 'provided_entries', 'aggregate': private_site_id is None})
    if scope.get('aggregate') or scope.get('kind') in ('event', 'platform'):
        private_site_id = None
    counts = Counter(record['kind'] for record in entries)
    visits = [record for record in entries if record['kind'] == 'visit']
    per_site = Counter(record['site_id'] for record in visits)
    question_counts, question_stats = defaultdict(Counter), {}
    ratings, criteria_ratings = defaultdict(list), defaultdict(lambda: defaultdict(list))
    withheld_answers, question_labels = Counter(), {}
    rating_versions = {}
    nps = defaultdict(lambda: {'values': [], 'eligible': 0, 'received': 0, 'invalid': 0})
    question_summaries = {}

    def summary_group(key, question):
        return question_summaries.setdefault(key, {'question': question, 'values': [], 'eligible': 0})

    for record in entries:
        source_config = version_map.get((record['site_id'], record['version']), {})
        questions = {question['code']: question for question in source_config.get('records', [])
                     if question.get('qtype') and question.get('code')}
        answers = _answers_of(record)
        if record['kind'] == 'survey':
            for question in questions.values():
                if (question.get('qtype') in SUMMARY_TYPES and question.get('enabled', True)
                        and question.get('form_id', 'main') == record.get('target') and visible(question, answers)):
                    question_key = _question_key(record, question['code'])
                    summary_group(question_key, question)['eligible'] += 1
                    if question.get('qtype') == 'nps':
                        nps[question_key]['eligible'] += 1
                    question_labels[question_key] = _question_label(record, question)
        if record['kind'] == 'poll':
            question = questions.get(record.get('target'))
            if question and question.get('qtype') in SUMMARY_TYPES:
                question_key = _question_key(record, question['code'])
                summary_group(question_key, question)['eligible'] += 1
                question_labels[question_key] = _question_label(record, question)
                if question.get('qtype') == 'nps':
                    nps[question_key]['eligible'] += 1
        for key, value in answers.items():
            if value is None or value == '' or value == [] or value == {}:
                continue
            question = questions.get(key)
            question_key = _question_key(record, key if question else '__unknown__')
            if question:
                question_labels[question_key] = _question_label(record, question)
                if question.get('qtype') in SUMMARY_TYPES:
                    summary_group(question_key, question)['values'].append(value)
            else:
                question_labels[question_key] = {
                    'site_id': record['site_id'], 'version': record['version'], 'code': None,
                    'title': 'سؤال غير معروف في النسخة المحفوظة', 'type': None, 'options': {},
                }
            stats = question_stats.setdefault(question_key, {
                'response_count': 0, 'counted_item_count': 0, 'withheld_answer_count': 0,
                'distribution_unit': 'selected_items_or_rank_positions', 'withheld_reasons': Counter(),
            })
            stats['response_count'] += 1
            items, reason = _safe_items(question, value)
            if items is None:
                withheld_answers[question_key] += 1
                stats['withheld_answer_count'] += 1
                stats['withheld_reasons'][reason] += 1
            else:
                if items:
                    question_counts[question_key].update(items)
                qtype = question.get('qtype')
                if qtype == 'matrix':
                    stats['counted_item_count'] += len(value)
                    stats['distribution_unit'] = 'valid_matrix_row_scores'
                elif qtype == 'allocation':
                    stats['counted_item_count'] += len(question.get('options', []))
                    stats['distribution_unit'] = 'configured_allocation_options_per_valid_response'
                else:
                    stats['counted_item_count'] += len(items)
            if question and question.get('qtype') == 'nps':
                group = nps[question_key]
                group['received'] += 1
                if items is None:
                    group['invalid'] += 1
                else:
                    group['values'].append(value)
        if record['kind'] == 'feedback':
            _, version, _, status = _rating_context(record, version_map)
            version_key = f"{record['target']} / v{version}" if version is not None else f"{record['target']} / {status}"
            if version_key not in rating_versions:
                rating_versions[version_key] = _rating_group(record, version_map)
            group = rating_versions[version_key]
            _add_rating(record, group, ratings, criteria_ratings)

    notes, follow_requests = [], []
    for record in entries:
        if private_site_id is None:
            break
        payload = record.get('payload') or {}
        target_site = (record.get('target') or '').partition(':')[0]
        if record['kind'] == 'feedback' and target_site == private_site_id:
            note = text(payload.get('note'), 2000)
            if note:
                notes.append({'target': record['target'], 'note': note, 'rating': payload.get('rating'),
                              'criteria': payload.get('criteria') or {}, 'received_at': record['received_at'],
                              'site_id': record['site_id']})
        if record['kind'] == 'follow' and record['site_id'] == private_site_id:
            follow_requests.append({
                'name': payload.get('name', ''), 'phone': payload.get('phone', ''), 'email': payload.get('email', ''),
                'job': payload.get('job', ''), 'message': payload.get('message', ''),
                'preferred_channel': payload.get('preferred_channel', 'any'), 'marketing': bool(payload.get('marketing')),
                'received_at': record['received_at'], 'site_id': record['site_id'],
            })
    site_breakdown = []
    for site_id in sorted(per_site):
        site_entries = [record for record in visits if record['site_id'] == site_id]
        site_breakdown.append({
            'site_id': site_id, 'page_sessions': len(site_entries),
            'browser_ids_estimate': len({record['visitor_id'] for record in site_entries if record['source'] != 'kiosk'}),
            'kiosk_sessions': len({record['session_id'] for record in site_entries if record['source'] == 'kiosk'}),
            'source_counts': dict(Counter(record['source'] for record in site_entries)),
            'unit': 'received_visit_events',
        })
    received = [value for record in entries if (value := received_time(record)) is not None]
    newest_first = dict(key=lambda item: item['received_at'], reverse=True)
    summaries = {key: summarize(group['question'], group['values'], group['eligible'])
                 for key, group in question_summaries.items()}
    report = {
        'schema_version': 2,
        'as_of': as_of, 'generated_at': as_of,
        'latest_received_at': max(received).isoformat() if received else None,
        'scope': scope, 'filters': dict(filters or {}), 'filter_options': filter_options(),
        'counter_definitions': _counter_definitions(scope),
        'counts': dict(counts), 'source_counts': dict(Counter(record['source'] for record in entries)),
        'page_sessions': len(visits),
        'browser_ids_estimate': len({record['visitor_id'] for record in visits if record['source'] != 'kiosk'}),
        'kiosk_sessions': len({record['session_id'] for record in visits if record['source'] == 'kiosk'}),
        'verified_people': None, 'site_visits': dict(per_site), 'site_visit_breakdown': site_breakdown,
        'questions': {key: dict(value) for key, value in question_counts.items()}, 'question_labels': question_labels,
        'question_statistics': {key: {**value, 'withheld_reasons': dict(value['withheld_reasons'])}
                                for key, value in question_stats.items()},
        'text_answer_counts': dict(withheld_answers),
        'answer_values_policy': 'configured_categories_and_bounded_scales_only',
        'nps': {key: _nps_result(value) for key, value in nps.items()},
        'matrix': {key: value for key, value in summaries.items() if question_labels[key]['type'] == 'matrix'},
        'allocations': {key: value for key, value in summaries.items() if question_labels[key]['type'] == 'allocation'},
        'rankings': {key: value for key, value in summaries.items() if question_labels[key]['type'] == 'ranking'},
        'scales': {key: value for key, value in summaries.items() if question_labels[key]['type'] in SCALE_TYPES},
        'time_series': receipt_buckets(entries, filters or {}, as_of),
        'groups': response_groups(entries, version_map, filters or {}, scope=scope),
        'ratings': {key: _average(value) for key, value in ratings.items()},
        'rating_criteria': {target: {criterion: _average(values) for criterion, values in groups.items()}
                            for target, groups in criteria_ratings.items()},
        'rating_versions': {key: _finish_rating(value) for key, value in rating_versions.items()},
        'legacy_rating_fields': {'versioned': False, 'labeled_report': 'rating_versions'},
        'feedback_notes': sorted(notes, **newest_first)[:NOTE_LIMIT],
        'follow_requests': sorted(follow_requests, **newest_first)[:NOTE_LIMIT],
        'private_row_limit': NOTE_LIMIT,
        'notes': list(METRICS_NOTES),
    }
    prior = previous_filters(filters or {})
    if prior is not None and prior_entries is not None:
        previous = build_metrics(prior_entries, version_map, as_of, scope=scope, filters=prior)
        report['comparison'] = period_comparison(report, previous, prior)
    else:
        report['comparison'] = {'available': False, 'mode': (filters or {}).get('comparison', 'none'),
                                'reason': 'previous_period_not_loaded' if prior else 'not_requested'}
    return report
