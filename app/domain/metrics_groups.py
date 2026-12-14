"""Safe groups of received records, never inferred groups of people.

Question groups use one configured categorical answer on the same response.
There is no join on visitor/session identifiers, contact fields or free text.
Small score cells are withheld; category counts remain ordinary report counts.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from app.domain.errors import fail
from app.domain.metrics_questions import SCALE_TYPES, option_keys, safe_answer
from app.domain.submissions import KINDS, SOURCES

CATEGORY_TYPES = frozenset({'single', 'single_choice', 'dropdown', 'image_choice', 'quiz', 'yes_no'})
MAX_GROUPS = 100
MAX_COHORT_OPTIONS = 200
MAX_SCORES_PER_GROUP = 100
MIN_SCORE_RESPONSES = 5


def question_key(site_id, version, code):
    return f'{site_id} / v{version} / {code}'


def _answers(record):
    payload = record.get('payload') or {}
    if record['kind'] == 'survey':
        answers = payload.get('answers')
        return answers if isinstance(answers, dict) else {}
    if record['kind'] == 'poll':
        return {record.get('target'): payload.get('answer')}
    return {}


def _categories(question):
    if question.get('qtype') == 'yes_no':
        return {'yes': 'نعم', 'no': 'لا'}
    if question.get('qtype') not in CATEGORY_TYPES or option_keys(question) is None:
        return None
    return {option['key']: option.get('label', option['key']) for option in question['options']}


def _definitions(version_map):
    definitions = {}
    for (site_id, version), config in sorted(version_map.items()):
        for question in config.get('records', []):
            if not question.get('code') or not question.get('enabled', True):
                continue
            categories = _categories(question)
            if categories is not None:
                key = question_key(site_id, version, question['code'])
                definitions[key] = {'key': key, 'site_id': site_id, 'version': version,
                                    'code': question['code'], 'title': question.get('title', question['code']),
                                    'categories': categories, '_question': question}
    return definitions


def _scores(entries, version_map):
    collected, labels = defaultdict(list), {}
    for record in entries:
        questions = {question['code']: question for question in version_map.get((record['site_id'], record['version']), {}).get('records', [])
                     if question.get('code') and question.get('qtype') in SCALE_TYPES}
        for code, value in _answers(record).items():
            question = questions.get(code)
            if question is None or value is None:
                continue
            number, reason = safe_answer(question, value)
            if reason:
                continue
            key = question_key(record['site_id'], record['version'], code)
            collected[key].append(number)
            labels[key] = {'question': key, 'title': question.get('title', code), 'type': question['qtype'],
                           'site_id': record['site_id'], 'version': record['version']}
    rows = []
    for key in sorted(collected)[:MAX_SCORES_PER_GROUP]:
        values = collected[key]
        suppressed = len(values) < MIN_SCORE_RESPONSES
        nps = labels[key]['type'] == 'nps'
        score = 100 * (sum(value >= 9 for value in values) - sum(value <= 6 for value in values)) / len(values) if nps else sum(values) / len(values)
        rows.append({**labels[key], 'value': None if suppressed else round(score, 4),
                     'count': None if suppressed else len(values), 'suppressed': suppressed,
                     'reason': 'below_minimum_valid_response_count' if suppressed else None,
                     'unit': 'NPS_points' if nps else 'scale_points',
                     'denominator': 'valid_received_answers_in_this_response_group'})
    return rows, max(0, len(collected) - MAX_SCORES_PER_GROUP)


def response_groups(entries, version_map, filters, *, scope=None):
    definitions = _definitions(version_map)
    if scope and scope.get('kind') == 'agency' and scope.get('site_id'):
        definitions = {key: value for key, value in definitions.items() if value['site_id'] == scope['site_id']}
    choices = [{key: value for key, value in item.items() if key not in ('_question', 'categories')}
               for item in definitions.values()]
    dimension = filters.get('group_by', 'none')
    common = {'dimension': dimension, 'unit': 'received_submission_records', 'not_people': True,
              'identity_join': False, 'verified_people': None, 'score_minimum_responses': MIN_SCORE_RESPONSES,
              'count_policy': 'record_counts_are_visible_small_score_cells_are_withheld',
              'max_groups': MAX_GROUPS, 'max_scores_per_group': MAX_SCORES_PER_GROUP,
              'cohort_options': choices[:MAX_COHORT_OPTIONS],
              'cohort_options_omitted_count': max(0, len(choices) - MAX_COHORT_OPTIONS)}
    if dimension == 'none':
        return {**common, 'available': False, 'reason': 'not_requested', 'rows': []}
    groups, labels = defaultdict(list), {}
    unmatched, missing, invalid = 0, 0, 0
    selected = None
    if dimension == 'question':
        selected = definitions.get(filters.get('cohort'))
        if selected is None:
            fail('METRICS_COHORT_UNAVAILABLE')
        labels = selected['categories']
        for category in labels:
            groups[category] = []
    for record in entries:
        if dimension == 'question':
            question = selected['_question']
            matches_form = (record['kind'] == 'survey' and record.get('target') == question.get('form_id', 'main'))
            matches_poll = record['kind'] == 'poll' and record.get('target') == selected['code']
            if (record['site_id'] != selected['site_id'] or record['version'] != selected['version']
                    or not (matches_form or matches_poll)):
                unmatched += 1
                continue
            value = _answers(record).get(selected['code'])
            if value is None or value == '':
                missing += 1
                continue
            if not isinstance(value, str) or value not in labels:
                invalid += 1
                continue
            group = value
        elif dimension == 'source':
            group = record['source'] if record.get('source') in SOURCES else '__unknown_source__'
            labels[group] = group
        else:
            group = record['site_id']
            labels[group] = group
        groups[group].append(record)
    retained = sorted(groups)[:MAX_GROUPS]
    total = sum(len(rows) for rows in groups.values())
    rows = []
    for key in retained:
        records = groups[key]
        scores, omitted_scores = _scores(records, version_map)
        counts = Counter(record['kind'] for record in records)
        rows.append({'key': key, 'label': labels[key], 'record_count': len(records),
                     'record_percentage': round(100 * len(records) / total, 4) if total else None,
                     'counts': {kind: counts[kind] for kind in KINDS}, 'scores': scores,
                     'omitted_score_count': omitted_scores})
    return {**common, 'available': True, 'rows': rows, 'grouped_record_count': total,
            'unmatched_record_count': unmatched, 'unanswered_group_count': missing, 'invalid_group_count': invalid,
            'omitted_group_count': max(0, len(groups) - len(retained)),
            'omitted_record_count': sum(len(group) for key, group in groups.items() if key not in retained),
            'cohort': {key: value for key, value in selected.items() if key not in ('_question', 'categories')} if selected else None,
            'membership': 'configured_category_on_the_same_received_response' if selected else 'received_record_metadata',
            'longitudinal_retention_available': False}
