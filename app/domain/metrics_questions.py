"""Bounded, versioned summaries of structured answers.

Only the immutable question definition supplies row/option labels. Unknown
keys, booleans, non-finite numbers and malformed combinations are excluded as
whole answers. No arbitrary answer value becomes a report label.
"""
from __future__ import annotations

import math
from collections import Counter

STRUCTURED_TYPES = frozenset({'matrix', 'allocation', 'ranking'})
SCALE_TYPES = frozenset({'rating', 'emoji', 'nps', 'slider'})
SUMMARY_TYPES = STRUCTURED_TYPES | SCALE_TYPES


def numeric(value, low, high, *, integer=False):
    if type(value) not in (int, float):
        return None
    try:
        if not math.isfinite(value) or not low <= value <= high or (integer and int(value) != value):
            return None
    except (OverflowError, ValueError):
        return None
    return value


def option_keys(question):
    options = question.get('options')
    if not isinstance(options, list) or not 1 <= len(options) <= 50:
        return None
    keys = [item.get('key') if isinstance(item, dict) else None for item in options]
    if any(not isinstance(key, str) or not key for key in keys) or len(set(keys)) != len(keys):
        return None
    return keys


def scale_definition(question):
    qtype = question.get('qtype')
    low, high = (0, 10) if qtype == 'nps' else (question.get('min', 1), question.get('max', 5))
    ceiling = 100 if qtype == 'slider' else 10
    integer = qtype != 'slider'
    if (numeric(low, 0, ceiling, integer=integer) is None
            or numeric(high, 0, ceiling, integer=integer) is None or low >= high):
        return None
    return {'min': low, 'max': high, 'min_label': question.get('min_label', ''),
            'max_label': question.get('max_label', ''), 'unit': 'scale_points',
            'integer_answers': qtype in ('rating', 'emoji', 'nps')}


def matrix_definition(question):
    scale, rows = scale_definition(question), question.get('rows')
    if (scale is None or not isinstance(rows, list) or not 1 <= len(rows) <= 20
            or any(not isinstance(row, str) or not row for row in rows) or len(set(rows)) != len(rows)):
        return None
    return scale


def safe_answer(question, value):
    """Return a bounded normalized answer or a fixed exclusion reason."""
    qtype = question.get('qtype')
    if qtype in SCALE_TYPES:
        scale = scale_definition(question)
        if scale is None:
            return None, 'unbounded_scale'
        value = numeric(value, scale['min'], scale['max'], integer=scale['integer_answers'])
        return (value, None) if value is not None else (None, 'invalid_value')
    if qtype == 'matrix':
        scale, rows = matrix_definition(question), question.get('rows')
        if scale is None:
            return None, 'invalid_matrix_definition'
        if (not isinstance(value, dict) or not value or set(value) - set(rows)
                or (question.get('required') and set(value) != set(rows))):
            return None, 'invalid_matrix_answer'
        clean = {row: numeric(score, scale['min'], scale['max']) for row, score in value.items()}
        if any(score is None for score in clean.values()):
            return None, 'invalid_matrix_answer'
        return clean, None
    keys = option_keys(question)
    if keys is None:
        return None, 'invalid_options_definition'
    if qtype == 'ranking':
        if (not isinstance(value, list) or len(value) != len(keys)
                or any(not isinstance(item, str) for item in value)
                or len(set(value)) != len(value) or set(value) != set(keys)):
            return None, 'invalid_ranking_answer'
        return list(value), None
    if qtype == 'allocation':
        if not isinstance(value, dict) or not value or set(value) - set(keys):
            return None, 'invalid_allocation_answer'
        clean = {key: numeric(value.get(key, 0), 0, 100) for key in keys}
        if any(amount is None for amount in clean.values()) or round(math.fsum(clean.values()), 6) != 100:
            return None, 'invalid_allocation_answer'
        return clean, None
    return None, 'unsupported_summary_type'


def _bins(values, scale):
    low, high = scale['min'], scale['max']
    if scale['integer_answers']:
        counts = Counter(values)
        return [{'from': score, 'until': score, 'interval': 'exact', 'count': counts[score]}
                for score in range(int(low), int(high) + 1)]
    # Matrix and slider inputs may contain fractions. Fixed-width bins avoid
    # unbounded cardinality while retaining every valid score in the mean.
    count = min(10, max(1, math.ceil(high - low)))
    width = (high - low) / count
    counts = Counter(min(count - 1, int((value - low) / width)) for value in values)
    return [{'from': low + index * width, 'until': high if index == count - 1 else low + (index + 1) * width,
             'interval': 'inclusive_both' if index == count - 1 else 'inclusive_start_exclusive_end',
             'count': counts[index]} for index in range(count)]


def scale_summary(values, scale):
    return {'count': len(values), 'average': round(math.fsum(values) / len(values), 4) if values else None,
            'scale': scale, 'distribution': _bins(values, scale), 'unit': 'scale_points',
            'denominator': 'valid_received_scores'}


def summarize(question, values, eligible_count=0):
    """Summarize received non-empty answers; missingness is within received forms."""
    cleaned, invalid = [], Counter()
    for value in values:
        answer, reason = safe_answer(question, value)
        if reason:
            invalid[reason] += 1
        else:
            cleaned.append(answer)
    count = len(cleaned)
    common = {
        'response_count': len(values), 'count': count, 'eligible_count': max(eligible_count, len(values)),
        'missing_count': max(0, eligible_count - len(values)), 'invalid_count': len(values) - count,
        'invalid_reasons': dict(invalid), 'versioned': True,
        'missing_definition': 'received_form_responses_where_question_was_visible_but_unanswered',
        'invalid_policy': 'exclude_whole_answer_if_any_supplied_value_or_structure_is_invalid',
    }
    qtype = question.get('qtype')
    if qtype in SCALE_TYPES:
        scale = scale_definition(question)
        return {**common, **(scale_summary(cleaned, scale) if scale else {
            'average': None, 'scale': None, 'distribution': [], 'unit': 'scale_points',
            'denominator': 'valid_received_scores'})}
    if qtype == 'matrix':
        scale = matrix_definition(question)
        rows = []
        if scale is not None:
            for index, label in enumerate(question['rows']):
                scores = [answer[label] for answer in cleaned if label in answer]
                rows.append({'row': index + 1, 'label': label, **scale_summary(scores, scale),
                             'missing_count': common['missing_count'] + count - len(scores),
                             'excluded_answer_count': common['invalid_count'],
                             'denominator': 'valid_received_answers_for_this_row'})
        return {**common, 'scale': scale, 'rows': rows, 'unit': 'scale_points',
                'denominator': 'valid_received_answers_per_row',
                'row_missing_definition': 'unanswered_visible_question_or_omitted_row_in_valid_partial_matrix'}
    keys = option_keys(question) or []
    labels = {item['key']: item.get('label', item['key']) for item in question.get('options', [])} if keys else {}
    if qtype == 'allocation':
        total = math.fsum(math.fsum(answer.values()) for answer in cleaned)
        options = []
        for key in keys:
            allocated = math.fsum(answer[key] for answer in cleaned)
            options.append({'key': key, 'label': labels[key], 'total_points': round(allocated, 6),
                            'average_points': round(allocated / count, 4) if count else None,
                            'share_percentage': round(100 * allocated / total, 4) if total else None,
                            'nonzero_count': sum(answer[key] > 0 for answer in cleaned)})
        return {**common, 'options': options, 'total_points': round(total, 6), 'points_per_response': 100,
                'unit': 'allocation_points', 'denominator': 'valid_received_allocations',
                'share_denominator': 'total_allocated_points_across_valid_responses',
                'missing_option_policy': 'zero_for_omitted_configured_options_in_valid_100_point_answers',
                'average_formula': 'sum(option_points) / valid_received_allocations'}
    if qtype == 'ranking':
        options = []
        for key in keys:
            positions = Counter(answer.index(key) + 1 for answer in cleaned)
            rank_sum = sum(rank * amount for rank, amount in positions.items())
            options.append({'key': key, 'label': labels[key], 'rank_sum': rank_sum,
                            'mean_rank': round(rank_sum / count, 4) if count else None,
                            'first_place_count': positions[1],
                            'first_place_percentage': round(100 * positions[1] / count, 4) if count else None,
                            'borda_points': len(keys) * count - rank_sum,
                            'position_counts': [{'rank': rank, 'count': positions[rank],
                                                 'percentage': round(100 * positions[rank] / count, 4) if count else None}
                                                for rank in range(1, len(keys) + 1)]})
        options.sort(key=lambda option: option['rank_sum'])
        for option in options:
            option['summary_rank'] = 1 + sum(other['rank_sum'] < option['rank_sum'] for other in options) if count else None
        return {**common, 'options': options, 'option_count': len(keys), 'unit': 'rank_position',
                'denominator': 'valid_complete_received_rankings', 'lower_mean_rank_is_better': True,
                'ties': 'equal_unrounded_rank_sums_share_competition_rank',
                'borda_formula': 'sum(option_count - rank_position)', 'mean_rank_formula': 'sum(rank_position) / valid_complete_rankings'}
    return common
