"""Published factual graphics keep explicit data and compatible scalar history."""
import pytest

from app.domain import DomainError
from app.domain.site_config import default_config, normalize_config, normalize_record


def fact(**values):
    return normalize_record({'kind': 'fact', 'code': 'measured', 'title': 'Measured data', **values})


def test_scalar_facts_keep_their_shape_and_typed_data_roundtrips():
    scalar = fact(value=12, unit='items', source='Approved sample', display='trend')
    assert 'series' not in scalar and 'timeline' not in scalar
    series = fact(display='comparison', series=[{'label': 'Previous', 'value': -2}, {'label': 'Current', 'value': '3.5'}])
    assert series['series'] == [{'label': 'Previous', 'value': -2.0}, {'label': 'Current', 'value': 3.5}]
    timeline = fact(display='timeline', timeline=[{'date': '2026-12-14', 'title': 'Opening', 'body': 'Approved'},
                                                {'date': '2026-12-15T12:00:00+03:00', 'title': 'Session'}])
    assert timeline['timeline'][0]['date'] == '2026-12-14'
    assert timeline['timeline'][1]['date'] == '2026-12-15T12:00:00+03:00'


@pytest.mark.parametrize('series', [[{'label': 'Missing'}], [{'label': 'Empty', 'value': ''}],
                                  [{'label': 'Not finite', 'value': float('nan')}],
                                  [{'label': '', 'value': 4}], [{'label': 'Boolean', 'value': True}],
                                  [{'label': 'Too many', 'value': 1}] * 25])
def test_invalid_series_never_silently_becomes_zero(series):
    with pytest.raises(DomainError):
        fact(series=series)


@pytest.mark.parametrize('date', ['2026-02-30', '2026-12-14T10:00:00', 'next week'])
def test_timeline_requires_a_real_date_or_aware_timestamp(date):
    with pytest.raises(DomainError):
        fact(timeline=[{'date': date, 'title': 'Invalid'}])


def test_explicit_modes_default_compatibly_and_reject_unknown_versions():
    config = default_config(title='Example', kind='event')
    normalized = normalize_config(config)
    assert normalized['cover_type'] == 'image'
    assert normalized['rating_scoring'] == 'arithmetic'
    assert normalized['public_participation_policy'] == 'archive-v1'
    for key, value in [('cover_type', 'video'), ('rating_scoring', 'weighted'), ('public_participation_policy', 'active-v1')]:
        assert normalize_config({**config, key: value})[key] == value
        with pytest.raises(DomainError):
            normalize_config({**config, key: 'unknown-future-mode'})


@pytest.mark.parametrize('format', ['spotlight', 'banner', 'visual', 'compact'])
def test_advertisement_format_is_an_explicit_published_setting(format):
    record = normalize_record({'kind': 'ad', 'code': 'offer', 'title': 'Authored advertisement', 'format': format})
    assert record['format'] == format
    assert normalize_record({'kind': 'ad', 'code': 'old-ad', 'title': 'Existing ad'})['format'] == 'spotlight'
    with pytest.raises(DomainError):
        normalize_record({'kind': 'ad', 'code': 'bad-ad', 'title': 'Invalid ad', 'format': 'invented'})
