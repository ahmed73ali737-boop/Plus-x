"""Acceptance cases for report privacy, denominators and historical configuration.

These tests use synthetic records only; API adapter tests live with their routes.
"""
import csv
import io
import json

import pytest

from app.application import collection_service, metrics_service
from app.application.audit_service import AuditedDenial
from app.application.ports import persistence
from app.domain import Forbidden, InvalidInput, metrics
from app.domain.metrics_export import metrics_csv
from app.domain.metrics_filters import includes, normalize_filters


def entry(kind, **values):
    return {
        'kind': kind, 'site_id': 'a', 'event_id': 'event', 'version': 1, 'target': '', 'payload': {},
        'visitor_id': 'browser', 'session_id': 'session', 'source': 'web',
        'received_at': '2026-12-14T10:00:00+00:00', **values,
    }


def question(code, qtype, **values):
    return {'kind': 'question', 'code': code, 'title': code, 'qtype': qtype,
            'form_id': 'main', 'enabled': True, 'options': [], **values}


def rating_config(*, scoring='weighted', label='Original quality', weights=(60, 40)):
    return {
        'records': [], 'rating_scoring': scoring,
        'rating_criteria': [{'key': 'quality', 'label': label, 'weight': weights[0]},
                            {'key': 'service', 'label': 'Service', 'weight': weights[1]}],
    }


def test_aggregate_never_echoes_contacts_free_text_unknown_keys_or_invalid_options():
    config = {'records': [
        question('email', 'email'), question('phone', 'phone'), question('text', 'short_text'),
        question('date', 'date'), question('number', 'number'), question('url', 'url'),
        question('choice', 'single_choice', options=[{'key': 'yes', 'label': 'Yes'}]),
    ]}
    rows = [
        entry('follow', payload={'name': 'PRIVATE_NAME', 'phone': '+967777123456',
                                 'email': 'private@example.test', 'message': 'PRIVATE_MESSAGE'}),
        entry('feedback', target='a:general', payload={'rating': 4, 'note': 'PRIVATE_NOTE'}),
        entry('survey', target='main', payload={'answers': {
            'email': 'answer@example.test', 'phone': '+967777654321', 'text': 'PRIVATE_TEXT',
            'date': '1993-01-02', 'number': 967777654321, 'url': 'https://example.test/private',
            'choice': 'invalid@example.test', 'unknown@example.test': 'PRIVATE_UNKNOWN',
        }}),
        entry('survey', target='main', payload={'answers': {'choice': 'yes'}}),
    ]
    report = metrics.build_metrics(rows, {('a', 1): config}, 'NOW')
    encoded = json.dumps(report)
    for secret in ('PRIVATE_', '@example.test', '+967777', '967777654321', '1993-01-02', '/private'):
        assert secret not in encoded
    assert report['counts'] == {'follow': 1, 'feedback': 1, 'survey': 2}
    assert report['follow_requests'] == report['feedback_notes'] == []
    assert report['questions'] == {'a / v1 / choice': {'yes': 1}}
    assert report['question_statistics']['a / v1 / choice']['response_count'] == 2
    assert report['question_statistics']['a / v1 / choice']['withheld_answer_count'] == 1
    assert report['text_answer_counts']['a / v1 / __unknown__'] == 1


def test_private_rows_are_limited_to_one_authorized_site_and_never_an_aggregate():
    rows = [
        entry('follow', payload={'email': 'a@example.test'}),
        entry('follow', site_id='b', payload={'email': 'b@example.test'}),
        entry('feedback', site_id='b', target='a:general', payload={'note': 'for a'}),
        entry('feedback', target='b:general', payload={'note': 'for b'}),
    ]
    report = metrics.build_metrics(rows, {}, 'NOW', private_site_id='a')
    assert [row['email'] for row in report['follow_requests']] == ['a@example.test']
    assert [row['note'] for row in report['feedback_notes']] == ['for a']
    aggregate = metrics.build_metrics(rows, {}, 'NOW', private_site_id='a',
                                      scope={'kind': 'event', 'aggregate': True})
    assert aggregate['follow_requests'] == aggregate['feedback_notes'] == []


def test_nps_uses_valid_answers_and_explains_missing_and_invalid_values():
    config = {'records': [question('recommend', 'nps')]}
    rows = [entry('survey', target='main', payload={'answers': {'recommend': value}})
            for value in (0, 7, 9, 10, None, 'PRIVATE_BAD_VALUE', True)]
    report = metrics.build_metrics(rows, {('a', 1): config}, 'NOW')
    result = report['nps']['a / v1 / recommend']
    assert (result['count'], result['score']) == (4, 25.0)
    assert (result['promoters'], result['passives'], result['detractors']) == (2, 1, 1)
    assert (result['missing_count'], result['invalid_count']) == (1, 2)
    assert result['eligible_count'] == 7
    assert 'PRIVATE_BAD_VALUE' not in json.dumps(report)
    empty = metrics.build_metrics(rows[4:5], {('a', 1): config}, 'NOW')['nps']['a / v1 / recommend']
    assert empty['count'] == 0 and empty['score'] is None


def test_multi_choice_denominator_counts_items_separately_from_responses():
    config = {'records': [question('choice', 'multiple_choice',
                                    options=[{'key': key, 'label': key} for key in ('one', 'two')])]}
    rows = [entry('survey', payload={'answers': {'choice': ['one', 'two']}}),
            entry('survey', payload={'answers': {'choice': ['two']}})]
    report = metrics.build_metrics(rows, {('a', 1): config}, 'NOW')
    assert report['questions']['a / v1 / choice'] == {'one': 1, 'two': 2}
    assert report['question_statistics']['a / v1 / choice']['response_count'] == 2
    assert report['question_statistics']['a / v1 / choice']['counted_item_count'] == 3


def test_weighted_rating_requires_explicit_historical_opt_in_and_complete_numeric_criteria():
    rows = [entry('feedback', target='a:general', payload={'rating': 4, 'criteria': criteria})
            for criteria in ({'quality': 5, 'service': 1}, {'quality': 1, 'service': 5},
                             {'quality': 5}, {'quality': True, 'service': 3},
                             {'quality': '5', 'service': 3})]
    report = metrics.build_metrics(rows, {('a', 1): rating_config()}, 'NOW')
    group = report['rating_versions']['a:general / v1']
    assert group['weighted_average'] == 3.0 and group['weighted_count'] == 2
    assert group['weighted_excluded_count'] == 3
    assert report['ratings']['a:general'] == {'count': 5, 'average': 4.0}
    arithmetic = metrics.build_metrics(rows, {('a', 1): rating_config(scoring='arithmetic')}, 'NOW')
    assert arithmetic['rating_versions']['a:general / v1']['weighted_average'] is None
    assert arithmetic['rating_versions']['a:general / v1']['weighted_reason'] == 'not_configured'


@pytest.mark.parametrize('weights', [(float('nan'), 1), (float('inf'), 1), (-1, 1), (True, 1), (0, 0)])
def test_invalid_historical_weights_never_produce_a_weighted_score(weights):
    row = entry('feedback', target='a:general', payload={'criteria': {'quality': 5, 'service': 3}})
    report = metrics.build_metrics([row], {('a', 1): rating_config(weights=weights)}, 'NOW')
    group = report['rating_versions']['a:general / v1']
    assert group['weighted_average'] is None and group['weighted_reason'] == 'invalid_weights'
    json.dumps(report, allow_nan=False)


def test_rating_labels_follow_published_target_versions_and_legacy_cross_site_stays_unknown():
    config_one = rating_config(label='Original label')
    config_two = rating_config(label='Renamed label')
    rows = [
        entry('feedback', target='a:general', payload={'criteria': {'quality': 5, 'service': 1}}),
        entry('feedback', version=2, target='a:general', payload={'criteria': {'quality': 1, 'service': 5}}),
        entry('feedback', target='b:general', payload={'criteria': {'quality': 5, 'service': 1}}),
        entry('feedback', target='b:general', payload={
            'criteria': {'quality': 5, 'service': 1}, 'rating_context': {'site_id': 'b', 'version': 3}}),
    ]
    report = metrics.build_metrics(rows, {('a', 1): config_one, ('a', 2): config_two, ('b', 3): config_two}, 'NOW')
    groups = report['rating_versions']
    assert groups['a:general / v1']['criteria_labels']['quality'] == 'Original label'
    assert groups['a:general / v2']['criteria_labels']['quality'] == 'Renamed label'
    legacy = groups['b:general / legacy_target_version_unknown']
    assert legacy['version'] is None and legacy['criteria_labels'] == {} and legacy['weighted_average'] is None
    assert groups['b:general / v3']['weighted_average'] == 3.4


def test_freshness_is_latest_receipt_in_scope_and_visit_units_do_not_claim_people():
    rows = [entry('visit', received_at='2026-12-14T12:30:00+03:00'),
            entry('visit', site_id='b', source='kiosk', received_at='2026-12-14T10:00:00Z')]
    report = metrics.build_metrics(rows, {}, '2026-12-15T00:00:00+00:00')
    assert report['as_of'] == report['generated_at'] == '2026-12-15T00:00:00+00:00'
    assert report['latest_received_at'] == '2026-12-14T10:00:00+00:00'
    assert report['verified_people'] is None and report['site_visits'] == {'a': 1, 'b': 1}
    assert sum(row['page_sessions'] for row in report['site_visit_breakdown']) == report['page_sessions']
    assert report['counter_definitions']['site_visits']['not_people'] is True
    assert metrics.build_metrics([], {}, 'NOW')['latest_received_at'] is None


def test_date_filters_normalize_utc_and_use_inclusive_calendar_end_dates():
    selected = normalize_filters({'received_from': '2026-12-14', 'received_until': '2026-12-14',
                                  'kind': 'visit', 'source': 'web'})
    assert selected['received_until'] == '2026-12-15T00:00:00+00:00'
    assert includes(entry('visit', received_at='2026-12-14T03:00:00+03:00'), selected)
    assert includes(entry('visit', received_at='2026-12-14T23:59:59.999999Z'), selected)
    assert not includes(entry('visit', received_at='2026-12-15T00:00:00.000000Z'), selected)
    assert not includes(entry('visit', source='qr'), selected)
    assert not includes(entry('follow'), selected)
    assert not includes(entry('visit', received_at='not a receipt'), selected)


@pytest.mark.parametrize('filters', [
    {'received_from': '2026-12-14T10:00:00'}, {'received_from': 'bad'},
    {'received_from': '2026-12-16', 'received_until': '2026-12-14'},
    {'kind': 'unknown'}, {'source': 'unknown'}, {'include_sensitive': True},
])
def test_filters_fail_closed(filters):
    with pytest.raises(InvalidInput):
        normalize_filters(filters)


def test_aggregate_csv_uses_report_scope_and_has_no_private_rows_even_for_site_manager():
    config = {'records': [question('pick', 'single_choice', title='=formula',
                                    options=[{'key': 'one', 'label': '@formula'}])]}
    rows = [entry('follow', payload={'email': 'PRIVATE_EMAIL@example.test'}),
            entry('feedback', target='a:general', payload={'note': 'PRIVATE_NOTE'}),
            entry('survey', payload={'answers': {'pick': 'one'}})]
    selected = normalize_filters({'received_from': '2026-12-14'})
    report = metrics.build_metrics(rows, {('a', 1): config}, 'NOW', private_site_id='a',
                                   scope={'kind': 'agency', 'site_id': 'a', 'aggregate': False}, filters=selected)
    output = metrics_csv(report)
    assert 'PRIVATE_' not in output and 'follow_requests' not in output and 'feedback_notes' not in output
    parsed = list(csv.DictReader(io.StringIO(output)))
    assert {row['scope_id'] for row in parsed} == {'a'}
    assert {row['received_from'] for row in parsed} == {'2026-12-14T00:00:00+00:00'}
    assert "'=formula" in output and "'@formula" in output
    assert next(row['value'] for row in parsed if row['section'] == 'counts' and row['metric'] == 'follow') == '1'


class ReportSites:
    def __init__(self):
        self.rows = {
            'platform': {'id': 'platform', 'kind': 'platform', 'event_id': None, 'published_version': 1},
            'event': {'id': 'event', 'kind': 'event', 'event_id': 'event', 'published_version': 1},
            'a': {'id': 'a', 'kind': 'agency', 'event_id': 'event', 'published_version': 1},
            'b': {'id': 'b', 'kind': 'agency', 'event_id': 'event', 'published_version': 1},
            'foreign': {'id': 'foreign', 'kind': 'agency', 'event_id': 'foreign-event', 'published_version': 1},
        }
        self.versions = {(site_id, 1): {'config': rating_config()} for site_id in self.rows}
        self.read_versions = []

    def get(self, tx, site_id):
        return self.rows.get(site_id)

    def list_all(self, tx):
        return list(self.rows.values())

    def get_version(self, tx, site_id, version):
        self.read_versions.append((site_id, version))
        return self.versions.get((site_id, version))


class ReportAccess:
    def resource_tenant(self, tx, kind, resource_id):
        return 'tenant-b' if resource_id == 'foreign' else ('tenant-a' if kind != 'platform' else None)

    def resource_cutover_active(self, tx):
        return False

    def tenant_resource_authority(self, tx, tenant_id, user_id=None):
        return tenant_id == 'tenant-a'

    def assignments(self, tx, user_id, site_id, roles=None):
        assigned = ((user_id == 'analyst' and site_id == 'a')
                    or (user_id == 'event-analyst' and site_id == 'event'))
        return [{'role': 'analyst', 'status': 'active'}] if assigned and (roles is None or 'analyst' in roles) else []

    def participations_for_agency_site(self, tx, site_id):
        return []

    def active_membership_org_ids(self, tx, user_id, roles):
        return []


class ReportSubmissions:
    def __init__(self, rows):
        self.rows = rows
        self.read_scopes = []
        self.read_filters = []

    def for_metrics(self, tx, site, aggregate, *, filters=None, site_ids=None):
        self.read_scopes.append(set(site_ids))
        self.read_filters.append(dict(filters or {}))
        selected = [row for row in self.rows if row['site_id'] in site_ids and includes(row, filters)]
        if aggregate and site['kind'] == 'platform':
            return selected
        if aggregate:
            return [row for row in selected if row['event_id'] == site['id']]
        return [row for row in selected if row['site_id'] == site['id']
                or (row['kind'] == 'feedback' and row['target'].startswith(site['id'] + ':'))]


class ReportAudit:
    def __init__(self):
        self.rows = []

    def add(self, tx, row):
        self.rows.append(row)


@pytest.fixture
def reports(monkeypatch):
    saved = dict(persistence._adapters)
    sites, access, audit = ReportSites(), ReportAccess(), ReportAudit()
    rows = [entry('visit'), entry('follow', payload={'email': 'PRIVATE_A@example.test'}),
            entry('feedback', target='a:general', payload={'note': 'PRIVATE_NOTE', 'rating': 5}),
            entry('follow', site_id='b', payload={'email': 'PRIVATE_B@example.test'}),
            entry('follow', site_id='foreign', event_id='foreign-event', payload={'email': 'PRIVATE_FOREIGN@example.test'})]
    submissions = ReportSubmissions(rows)
    persistence.install(sites=sites, access=access, audit=audit, submissions=submissions)
    monkeypatch.setattr(metrics_service, 'require_resource_feature', lambda *args: None)
    try:
        yield sites, submissions, audit
    finally:
        persistence._adapters.clear()
        persistence._adapters.update(saved)


def actor(user_id, role='member', scope=None, **values):
    return {'id': user_id, 'role': role, 'scope_id': scope, 'active': 1, **values}


def test_actor_scope_keeps_analysts_aggregate_only_and_managers_site_private(reports):
    _, _, audit = reports
    analyst = metrics_service.metrics_for_actor(None, actor('analyst'), 'a')
    manager = metrics_service.metrics_for_actor(None, actor('manager', 'agency', 'a'), 'a')
    assert analyst['counts'] == manager['counts']
    assert analyst['follow_requests'] == analyst['feedback_notes'] == []
    assert analyst['visibility']['raw_export_allowed'] is False
    assert manager['visibility']['raw_export_allowed'] is True
    assert manager['visibility']['raw_export_scope'] == 'a'
    assert [row['email'] for row in manager['follow_requests']] == ['PRIVATE_A@example.test']
    assert manager['visibility']['private_read_audited'] is True
    assert audit.rows[-1]['action'] == 'metrics_private_read'
    assert 'PRIVATE_' not in json.dumps(audit.rows)


@pytest.mark.parametrize('user, site_id', [
    (actor('organizer', 'organizer', 'event'), 'event'),
    (actor('event-analyst'), 'event'), (actor('platform-user', 'platform'), 'platform'),
])
def test_event_and_platform_reports_never_include_private_fields_or_other_tenant_configs(reports, user, site_id):
    sites, submissions, _ = reports
    report = metrics_service.metrics_for_actor(None, user, site_id)
    assert report['counts']['follow'] == 2
    assert report['follow_requests'] == report['feedback_notes'] == []
    assert report['visibility']['aggregate_only'] is True
    assert 'PRIVATE_' not in json.dumps(report)
    assert 'foreign' not in submissions.read_scopes[-1]
    assert all(site != 'foreign' for site, _ in sites.read_versions)


def test_actor_cannot_opt_into_sensitive_values_or_bypass_scope(reports):
    with pytest.raises(AuditedDenial):
        metrics_service.metrics_for_actor(None, actor('unassigned'), 'a')
    with pytest.raises(AuditedDenial):
        metrics_service.metrics_for_actor(None, actor('manager', 'agency', 'a', active=0), 'a')
    with pytest.raises(InvalidInput):
        metrics_service.metrics_for_actor(None, actor('analyst'), 'a', filters={'include_sensitive': True})


def test_aggregate_csv_authorization_and_filters_match_json(reports):
    _, _, audit = reports
    user = actor('event-analyst')
    filters = {'kind': 'follow', 'source': 'web', 'received_from': '2026-12-14', 'received_until': '2026-12-14'}
    report = metrics_service.metrics_for_actor(None, user, 'event', filters=filters)
    output = metrics_service.metrics_csv_for_actor(None, user, 'event', filters=filters)
    rows = list(csv.DictReader(io.StringIO(output)))
    count = next(row for row in rows if row['section'] == 'counts' and row['metric'] == 'follow')
    assert int(count['value']) == report['counts']['follow'] == 2
    assert {row['kind_filter'] for row in rows} == {'follow'} and 'PRIVATE_' not in output
    assert audit.rows[-1]['action'] == 'metrics_aggregate_export'


def test_feedback_context_is_chosen_by_server_not_from_client_payload(reports):
    sites, _, _ = reports
    sites.rows['b']['published_version'] = 2
    sites.versions[('b', 2)] = {'config': rating_config(label='Published target label')}
    clean = collection_service._feedback(None, sites.rows['a'], 1, 'b:general', {
        'rating': 4, 'expected_target_version': 2,
        'rating_context': {'site_id': 'foreign', 'version': 99},
    })
    assert clean['rating_context'] == {'site_id': 'b', 'version': 2}
    assert ('foreign', 99) not in sites.read_versions


def test_cross_page_feedback_rejects_republished_target_instead_of_reinterpreting_weights(reports):
    from app.domain import Conflict
    sites, _, _ = reports
    sites.rows['b']['published_version'] = 2
    sites.versions[('b', 2)] = {'config': rating_config(label='New labels')}
    with pytest.raises(Conflict, match='FEEDBACK_VERSION_CHANGED'):
        collection_service._feedback(None, sites.rows['a'], 1, 'b:general', {
            'rating': 4, 'expected_target_version': 1,
        })
    assert ('b', 2) not in sites.read_versions


def test_unstamped_legacy_cross_page_feedback_keeps_unknown_history(reports):
    sites, _, _ = reports
    sites.rows['b']['published_version'] = 2
    sites.versions[('b', 2)] = {'config': rating_config(label='Current labels')}
    clean = collection_service._feedback(None, sites.rows['a'], 1, 'b:general', {'rating': 4})
    assert 'rating_context' not in clean


@pytest.mark.parametrize('version', [True, 0, -1, '2'])
def test_feedback_target_version_must_be_a_positive_integer(reports, version):
    sites, _, _ = reports
    from app.domain import DomainError
    with pytest.raises(DomainError, match='FEEDBACK_VERSION_INVALID'):
        collection_service._feedback(None, sites.rows['a'], 1, 'b:general', {
            'rating': 4, 'expected_target_version': version,
        })


def test_feedback_cannot_use_another_tenants_config_even_with_a_matching_event_id(reports):
    sites, _, _ = reports
    sites.rows['foreign']['event_id'] = 'event'
    with pytest.raises(Forbidden, match='FEEDBACK_SCOPE'):
        collection_service._feedback(None, sites.rows['a'], 1, 'foreign:general', {'rating': 4})
    assert all(site != 'foreign' for site, _ in sites.read_versions)


def test_sql_report_scope_uses_literal_site_ids_and_normalized_receipt_instants():
    from sqlalchemy import create_engine, insert
    from app.infrastructure.persistence.submission_repository import SqlSubmissionRepository
    from app.infrastructure.persistence.tables import sites, submissions

    engine = create_engine('sqlite://')
    sites.create(engine)
    submissions.create(engine)
    repository = SqlSubmissionRepository()
    with engine.begin() as tx:
        for site_id in ('a_1', 'ax1', 'b'):
            tx.execute(insert(sites).values(id=site_id, kind='agency', slug=site_id, event_id='event',
                                           draft={}, draft_rev=1, published_version=1))
        rows = [entry('feedback', site_id='b', target='ax1:general'),
                entry('feedback', site_id='b', target='a_1:general'),
                entry('visit', site_id='a_1', received_at='2026-12-14T03:00:00+03:00'),
                entry('visit', site_id='a_1', received_at='2026-12-15T00:00:00.000000Z')]
        for index, row in enumerate(rows):
            repository.add(tx, {**row, 'id': str(index), 'fingerprint': str(index)})
        selected = repository.for_metrics(tx, {'id': 'a_1', 'kind': 'agency'}, False, site_ids={'a_1', 'b'})
        assert 'ax1:general' not in {row['target'] for row in selected}
        filters = normalize_filters({'received_from': '2026-12-14', 'received_until': '2026-12-14', 'kind': 'visit'})
        selected = repository.for_metrics(tx, {'id': 'event', 'kind': 'event'}, True,
                                           filters=filters, site_ids={'a_1'})
        assert [row['id'] for row in selected] == ['2']
    engine.dispose()


def test_both_comparison_periods_are_loaded_once_under_identical_actor_source_scope(reports):
    sites, submissions, _ = reports
    submissions.rows.extend([
        entry('visit', received_at='2026-12-13T10:00:00Z'),
        entry('visit', site_id='foreign', event_id='event', received_at='2026-12-13T10:00:00Z'),
        entry('visit', received_at='2026-12-12T23:59:59Z'),
    ])
    selected = {'received_from': '2026-12-14', 'received_until': '2026-12-14', 'comparison': 'previous_period', 'bucket': 'day'}
    report = metrics_service.metrics_for_actor(None, actor('event-analyst'), 'event', filters=selected)
    assert len(submissions.read_scopes) == 1 and 'foreign' not in submissions.read_scopes[0]
    assert submissions.read_filters[0]['received_from'] == '2026-12-13T00:00:00+00:00'
    measure = next(item for item in report['comparison']['measures'] if item['section'] == 'counts' and item['metric'] == 'visit')
    assert measure['current'] == measure['previous'] == 1
    assert all(site != 'foreign' for site, _ in sites.read_versions)
    assert 'PRIVATE_' not in json.dumps(report)


def test_empty_question_group_keeps_authorized_historical_definition_without_reading_foreign_site(reports):
    sites, _, _ = reports
    sites.versions[('a', 2)] = {'config': {'records': [question('segment', 'single_choice',
                                                           options=[{'key': 'one', 'label': 'One'}])]}}
    report = metrics_service.metrics_for_actor(None, actor('analyst'), 'a', filters={
        'received_from': '2020-01-01', 'received_until': '2020-01-01',
        'group_by': 'question', 'cohort': 'a / v2 / segment',
    })
    assert report['groups']['available'] is True and report['groups']['grouped_record_count'] == 0
    with pytest.raises(InvalidInput, match='METRICS_COHORT_UNAVAILABLE'):
        metrics_service.metrics_for_actor(None, actor('analyst'), 'a', filters={
            'group_by': 'question', 'cohort': 'foreign / v1 / segment',
        })
    assert ('foreign', 1) not in sites.read_versions


def test_http_advanced_filters_and_csv_share_the_authorized_calculation(reports):
    from contextlib import nullcontext
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.site_admin_routes import install_site_admin_routes

    class Engine:
        def begin(self):
            return nullcontext(None)

    app = FastAPI()
    install_site_admin_routes(app, Engine(), 'http://testserver', lambda *args: (actor('event-analyst'), None),
                              shared_mode='off', shared_authorizer=None, canon=json.dumps)
    query = {'received_from': '2026-12-14', 'received_until': '2026-12-14', 'comparison': 'previous_period',
             'bucket': 'day', 'group_by': 'source'}
    with TestClient(app) as client:
        response = client.get('/api/admin/sites/event/metrics', params=query)
        assert response.status_code == 200, response.text
        report = response.json()
        assert report['comparison']['duration_seconds'] == 86400
        assert report['time_series']['bucket'] == 'day' and report['groups']['dimension'] == 'source'
        exported = client.get('/api/admin/sites/event/metrics.csv', params=query)
        assert exported.status_code == 200 and 'PRIVATE_' not in exported.text
        rows = list(csv.DictReader(io.StringIO(exported.text.lstrip('\ufeff'))))
        assert {row['group_filter'] for row in rows} == {'source'}
        assert any(row['section'] == 'comparison' and row['period'] == 'previous' for row in rows)
        for suffix in ('metrics', 'metrics.csv'):
            assert client.get('/api/admin/sites/event/' + suffix, params={'include_sensitive': 'true'}).status_code == 422
            assert client.get('/api/admin/sites/event/' + suffix + '?bucket=day&bucket=hour').status_code == 422
            assert client.get('/api/admin/sites/event/' + suffix, params={'comparison': 'previous_period'}).status_code == 422


@pytest.fixture
def analytics_reports(reports, tmp_path, monkeypatch):
    from threading import local
    from sqlalchemy import create_engine, insert
    from app.application import analytics_history_service as history
    from app.infrastructure.persistence.analytics_history_repository import SqlAnalyticsHistory
    from app.infrastructure.persistence.analytics_history_tables import events, locks, rules, snapshots, handoffs
    from app.infrastructure.persistence.analytics_schedule_tables import schedules
    from app.infrastructure.persistence.tenant_closure_tables import closures
    from app.infrastructure.persistence.tables import sites as site_table, users

    class Tenants:
        stamp = '2026-12-01T00:00:00Z'
        epoch = 0
        ownership_revision = 1
        state_revision = 1

        def __init__(self):
            self.trace = local()

        def membership_stamp(self, tx, tid, uid):
            return self.stamp

        def lock_owner(self, tx, tid):
            self.trace.tenant_seen = True
            return {'state': 'active', 'user_id': 'tenant-owner', 'revision': self.ownership_revision,
                    'state_revision': self.state_revision}

    engine = create_engine('sqlite:///' + str(tmp_path / 'history-application.sqlite'))
    for table in (site_table, users, closures, locks, snapshots, rules, events, handoffs, schedules):
        table.create(engine)
    with engine.begin() as tx:
        for site_id, site in reports[0].rows.items():
            tx.execute(insert(site_table).values(id=site_id, kind=site['kind'], slug=site_id, event_id=site.get('event_id'),
                                                 draft={}, draft_rev=1, published_version=1))
        for user_id in ('analyst', 'manager', 'other'):
            tx.execute(insert(users).values(id=user_id, email=user_id+'@example.test', name=user_id, role='member', password_hash='unused'))
    tenant, repository = Tenants(), SqlAnalyticsHistory()
    original_lock = repository.lock

    def lock(tx, uid, sid):
        assert getattr(tenant.trace, 'tenant_seen', False)
        tenant.trace.tenant_seen = False
        return original_lock(tx, uid, sid)

    monkeypatch.setattr(repository, 'lock', lock)
    monkeypatch.setattr(repository, 'authority_generations', lambda tx, uid, sites, orgs: [['user', uid, tenant.epoch]])
    monkeypatch.setattr(history, 'now', lambda: '2026-12-14T11:00:00+00:00')
    monkeypatch.setattr(metrics_service, 'now', history.now)
    monkeypatch.setattr(history, 'require_resource_feature', lambda *args: None)
    monkeypatch.setattr(history, '_require_new', lambda *args: None)
    monkeypatch.setattr(history.tenant_usage, 'check_retained_capacity', lambda *args, **kwargs: None, raising=False)
    persistence.install(tenants=tenant, analytics_history=repository)
    try:
        yield engine, repository, tenant, reports
    finally:
        engine.dispose()


def test_history_scope_and_saved_access_survive_source_iteration_order_changes(analytics_reports, monkeypatch):
    from app.application import analytics_history_service as history
    engine, _, _, _ = analytics_reports
    original, reverse = history._source_sites, False

    def reordered(tx, user, site):
        nonlocal reverse
        rows = list(original(tx, user, site).items())
        assert len(rows) > 1
        reverse = not reverse
        return dict(reversed(rows) if reverse else rows)

    monkeypatch.setattr(history, '_source_sites', reordered)
    user = actor('analyst')
    body = {'title': 'Stable scope', 'request_key': 'ordered-scope'}
    with engine.begin() as tx:
        assert history._context(tx, user, 'a')['scope_hash'] == history._context(tx, user, 'a')['scope_hash']
        saved = history.create_snapshot(tx, user, 'a', body)['snapshot']
        assert history.read_snapshot(tx, user, 'a', saved['id'])['snapshot']['id'] == saved['id']
        assert history.create_snapshot(tx, user, 'a', body)['replayed'] is True


def test_history_current_tenant_lifecycle_is_fenced_but_old_retained_tenants_are_lock_only(analytics_reports, monkeypatch):
    from app.application import analytics_history_service as history
    engine, repository, tenant, _ = analytics_reports
    original, old_revision = tenant.lock_owner, {'value': 1}

    def lock(tx, ident):
        owner = original(tx, ident)
        return {**owner, 'state_revision': old_revision['value']} if ident == 'old-tenant' else owner

    monkeypatch.setattr(tenant, 'lock_owner', lock)
    monkeypatch.setattr(repository, 'snapshot_tenant_ids', lambda *args: ['old-tenant'])
    with engine.begin() as tx:
        first = history._context(tx, actor('analyst'), 'a')['scope_hash']
        old_revision['value'] += 2
        assert history._context(tx, actor('analyst'), 'a')['scope_hash'] == first
        tenant.state_revision += 2
        assert history._context(tx, actor('analyst'), 'a')['scope_hash'] != first


@pytest.mark.parametrize('tenant_id', [None, '', 't' * 65, 'tenant\n', 'private@example.test', True, {}, []])
def test_history_audit_tenant_projection_omits_absent_or_malformed_identifiers(tenant_id):
    from app.application.analytics_history_service import _audit_tenant
    assert _audit_tenant({'tenant_id': tenant_id}) == {}
    assert _audit_tenant({'tenant_id': 't' * 64}) == {'tenant_id': 't' * 64}


@pytest.mark.parametrize('site_id,role,scope_id,tenant_id', [
    ('a', 'agency', 'a', 'tenant-a'), ('platform', 'platform', 'platform', None),
])
def test_history_audit_actions_include_only_explicit_metadata_and_concrete_root_tenant(
        analytics_reports, site_id, role, scope_id, tenant_id):
    from app.application import analytics_history_service as history
    engine, _, _, reports = analytics_reports
    audit, user = reports[2], actor('manager', role, scope_id)
    expected = {
        'metrics_snapshot_created': {'snapshot_id', 'size_bytes', 'expires_at', 'sensitive_fields_included'},
        'metrics_snapshot_export': {'snapshot_id', 'sensitive_fields_included'},
        'metrics_snapshot_deleted': {'snapshot_id'},
        'metrics_local_rule_created': {'rule_id', 'delivery'},
        'metrics_local_rule_updated': {'rule_id', 'revision'},
        'metrics_local_rule_deleted': {'rule_id'},
        'metrics_local_rule_evaluated': {'rule_id', 'status', 'delivery'},
    }
    with engine.begin() as tx:
        saved = history.create_snapshot(tx, user, site_id, {
            'title': 'PRIVATE_AUDIT_SNAPSHOT_TITLE', 'request_key': 'audit-snapshot'})['snapshot']
        history.snapshot_csv(tx, user, site_id, saved['id'])
        history.delete_snapshot(tx, user, site_id, saved['id'])
        report = metrics_service.metrics_for_actor(tx, user, site_id, aggregate_only=True)
        measure = next(item for item in report['local_alert_options'] if item['section'] == 'counts' and item['metric'] == 'visit')
        rule = history.create_rule(tx, user, site_id, {
            'title': 'PRIVATE_AUDIT_RULE_TITLE', 'metric_id': measure['id'], 'threshold': 1,
            'request_key': 'audit-rule'})['rule']
        history.update_rule(tx, user, site_id, rule['id'], {'revision': rule['revision'], 'enabled': False})
        evaluated = history.evaluate_rule(tx, user, site_id, rule['id'])['rule']
        history.delete_rule(tx, user, site_id, rule['id'], {'revision': evaluated['revision']})
    rows = [row for row in audit.rows if row['action'] in expected]
    assert len(rows) == len(expected)
    assert {row['action'] for row in rows} == set(expected)
    for row in rows:
        assert row['site_id'] == site_id
        assert set(row['details']) == expected[row['action']] | ({'tenant_id'} if tenant_id else set())
        if tenant_id:
            assert row['details']['tenant_id'] == tenant_id
    assert 'PRIVATE_' not in json.dumps(rows)


def test_saved_report_is_aggregate_only_immutable_idempotent_and_owner_scoped(analytics_reports):
    from app.application import analytics_history_service as history
    from app.domain import NotFound
    engine, repository, _, reports = analytics_reports
    owner = actor('manager', 'agency', 'a')
    body = {'title': 'Saved report', 'filters': {}, 'request_key': 'snapshot-one'}
    with engine.begin() as tx:
        first = history.create_snapshot(tx, owner, 'a', body)
        repeated = history.create_snapshot(tx, owner, 'a', body)
        assert repeated['replayed'] is True and first['snapshot']['id'] == repeated['snapshot']['id']
        ident = first['snapshot']['id']
        saved = history.read_snapshot(tx, owner, 'a', ident)
        assert 'PRIVATE_' not in json.dumps(saved)
        assert 'feedback_notes' not in saved['report'] and 'follow_requests' not in saved['report']
        assert saved['snapshot']['filters']['received_until'] == '2026-12-14T11:00:00+00:00'
        assert repository.snapshot(tx, 'other', 'a', ident) is None
        with pytest.raises(NotFound):
            history.read_snapshot(tx, actor('other', 'agency', 'a'), 'a', ident)
        reports[1].rows.append(entry('visit'))
        assert history.read_snapshot(tx, owner, 'a', ident)['report']['counts']['visit'] == 1
        assert 'PRIVATE_' not in history.snapshot_csv(tx, owner, 'a', ident)


def test_saved_history_cannot_revive_after_authority_epoch_or_membership_generation_changes(analytics_reports):
    from app.application import analytics_history_service as history
    from app.domain import NotFound
    engine, _, tenant, _ = analytics_reports
    user = actor('analyst')
    with engine.begin() as tx:
        ident = history.create_snapshot(tx, user, 'a', {'title': 'Original grant', 'request_key': 'snapshot-generation'})['snapshot']['id']
        tenant.epoch = 2  # suspend/restore leaves visible grant fields unchanged
        with pytest.raises(NotFound):
            history.read_snapshot(tx, user, 'a', ident)
        tenant.epoch = 0
        tenant.stamp = '2026-12-14T10:59:00Z'
        with pytest.raises(NotFound):
            history.read_snapshot(tx, user, 'a', ident)
        assert history.history_for_actor(tx, user, 'a')['snapshots'] == []
        assert history.delete_snapshot(tx, user, 'a', ident) == {'deleted': True}


def test_snapshot_quota_failure_rolls_back_new_snapshot_and_oldest_eviction(analytics_reports, monkeypatch):
    from app.application import analytics_history_service as history
    from app.domain import fail
    from app.infrastructure.persistence.analytics_history_tables import snapshots
    from sqlalchemy import select
    engine, _, _, _ = analytics_reports
    user = actor('analyst')
    with engine.begin() as tx:
        for index in range(20):
            history.create_snapshot(tx, user, 'a', {'title': 'Report '+str(index), 'request_key': 'keep-'+str(index)})
        before = set(tx.execute(select(snapshots.c.id)).scalars())
    def deny(*args, **kwargs):
        fail('TEST_REGISTERED_STORAGE_LIMIT')
    monkeypatch.setattr(history.tenant_usage, 'check_retained_capacity', deny)
    with pytest.raises(InvalidInput, match='TEST_REGISTERED_STORAGE_LIMIT'):
        with engine.begin() as tx:
            history.create_snapshot(tx, user, 'a', {'title': 'Over quota', 'request_key': 'over-quota'})
    with engine.connect() as tx:
        assert set(tx.execute(select(snapshots.c.id)).scalars()) == before


def test_snapshot_hold_blocks_deletion_and_creation_at_cap_without_reviving_expired_reads(analytics_reports, monkeypatch):
    from sqlalchemy import insert, update
    from app.application import analytics_history_service as history
    from app.domain import Conflict, Gone
    from app.infrastructure.persistence.tenant_closure_tables import closures
    engine, repository, _, _ = analytics_reports
    user = actor('analyst')
    with engine.begin() as tx:
        created = [history.create_snapshot(tx, user, 'a', {'title': 'Report '+str(index), 'request_key': 'held-'+str(index)})['snapshot']
                   for index in range(20)]
        tx.execute(insert(closures).values(tenant_id='tenant-a', revision=1, legal_hold=1))
        listing = history.history_for_actor(tx, user, 'a')
        assert listing['snapshot_retention']['creation_blocked'] is True
        assert listing['snapshot_retention']['held_count'] == 20
        assert all(row['legal_hold'] for row in listing['snapshots'])
        assert history.create_snapshot(tx, user, 'a', {'title': 'Report 0', 'request_key': 'held-0'})['replayed'] is True
        with pytest.raises(Conflict, match='ANALYTICS_SNAPSHOT_LEGAL_HOLD'):
            history.delete_snapshot(tx, user, 'a', created[0]['id'])
        with pytest.raises(Conflict, match='ANALYTICS_SNAPSHOT_HOLD_CAPACITY'):
            history.create_snapshot(tx, user, 'a', {'title': 'Held cap', 'request_key': 'held-cap'})
        monkeypatch.setattr(history, 'now', lambda: '2027-01-14T11:00:00+00:00')
        assert history.history_for_actor(tx, user, 'a')['snapshots'] == []
        assert repository.snapshot_retention(tx, user['id'], 'a', 'tenant-a')['retained_count'] == 20
        with pytest.raises(Gone, match='ANALYTICS_SNAPSHOT_EXPIRED'):
            history.read_snapshot(tx, user, 'a', created[0]['id'])
        tx.execute(update(closures).where(closures.c.tenant_id == 'tenant-a').values(legal_hold=0, revision=2))
        assert history.history_for_actor(tx, user, 'a')['snapshot_retention']['retained_count'] == 0


def test_concurrent_explicit_evaluations_emit_one_local_alert_and_persist_cooldown(analytics_reports):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.application import analytics_history_service as history
    from app.domain.analytics_history import metric_catalog
    from app.infrastructure.persistence.analytics_history_tables import events
    from sqlalchemy import select
    engine, _, _, _ = analytics_reports
    user = actor('analyst')
    with engine.begin() as tx:
        report = metrics_service.metrics_for_actor(tx, user, 'a')
        selected = next(row for row in metric_catalog(report) if row['section'] == 'counts' and row['metric'] == 'visit')
        rule = history.create_rule(tx, user, 'a', {'title': 'Visit threshold', 'metric_id': selected['id'], 'threshold': 1,
            'operator': 'gte', 'request_key': 'rule-one', 'cooldown_minutes': 60})['rule']
    barrier = Barrier(2)
    def evaluate():
        barrier.wait()
        with engine.begin() as tx:
            return history.evaluate_rule(tx, user, 'a', rule['id'])['evaluation']['status']
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(evaluate) for _ in range(2)]
        results = [future.result() for future in futures]
    assert sorted(results) == ['cooldown', 'triggered']
    with engine.begin() as tx:
        saved = history.history_for_actor(tx, user, 'a')
        assert len(saved['events']) == 1 and saved['events'][0]['evaluation']['delivery'] == 'in_app_only'
        current = saved['rules'][0]
        changed = history.update_rule(tx, user, 'a', rule['id'], {'revision': current['revision'], 'threshold': 0})['rule']
        assert changed['last_triggered_at'] == current['last_triggered_at']
        assert history.evaluate_rule(tx, user, 'a', rule['id'])['evaluation']['status'] == 'cooldown'
        assert len(list(tx.execute(select(events.c.id)).scalars())) == 1


def test_history_http_mutations_require_csrf_and_do_not_accept_owner_or_delivery_override(analytics_reports):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.analytics_history_routes import install_analytics_history_routes
    from app.api.errors import install_error_handlers
    from app.domain import fail
    engine, _, _, _ = analytics_reports
    app = FastAPI()
    install_error_handlers(app)
    def identify(request, tx, mutation=False):
        if mutation and request.headers.get('X-CSRF') != 'approved':
            fail('CSRF_REQUIRED', Forbidden)
        return actor('analyst'), None
    install_analytics_history_routes(app, engine, identify)
    base = '/api/admin/sites/a/metrics/history'
    with TestClient(app) as client:
        assert client.post(base+'/snapshots', json={'title': 'Report', 'request_key': 'csrf'}).status_code == 403
        assert client.put(base+'/events/sample/review', json={'state':'open','revision':0}).status_code == 403
        assert client.get(base).json()['snapshots'] == []
        client.headers['X-CSRF'] = 'approved'
        assert client.post(base+'/snapshots', json={'title': 'Report', 'request_key': 'owner', 'owner_id': 'other'}).status_code == 422
        created = client.post(base+'/snapshots', json={'title': 'Report', 'request_key': 'saved'})
        assert created.status_code == 200, created.text
        ident = created.json()['snapshot']['id']
        assert 'PRIVATE_' not in client.get(base+'/snapshots/'+ident).text
        assert client.get(base+'/snapshots/'+ident+'.csv').status_code == 200


def test_new_use_policy_blocks_creation_rule_edits_and_evaluation_but_preserves_history_cleanup(analytics_reports, monkeypatch):
    from app.application import analytics_history_service as history
    from app.domain import fail
    from app.domain.analytics_history import metric_catalog
    engine, _, _, _ = analytics_reports
    user = actor('analyst')
    admissions = []
    monkeypatch.setattr(history, '_require_new', lambda tx, context, operations: admissions.append(operations))
    snapshot_body = {'title': 'Before grace ended', 'request_key': 'before-grace'}
    with engine.begin() as tx:
        saved = history.create_snapshot(tx, user, 'a', snapshot_body)['snapshot']
        catalog = metric_catalog(metrics_service.metrics_for_actor(tx, user, 'a'))
        metric = next(row for row in catalog if row['section'] == 'counts' and row['metric'] == 'visit')
        rule = history.create_rule(tx, user, 'a', {'title': 'Rule', 'request_key': 'rule-before-grace',
                                                  'metric_id': metric['id'], 'threshold': 1})['rule']
        assert admissions == [('export_jobs', 'storage_bytes'), ('reports',)]
        def deny(*args):
            fail('UNSUBSCRIBED_GRACE_ENDED', Forbidden)
        monkeypatch.setattr(history, '_require_new', deny)
        assert history.create_snapshot(tx, user, 'a', snapshot_body)['replayed'] is True
        assert history.read_snapshot(tx, user, 'a', saved['id'])['report']['counts']['visit'] == 1
        assert history.history_for_actor(tx, user, 'a')['snapshots']
        with pytest.raises(Forbidden, match='UNSUBSCRIBED_GRACE_ENDED'):
            history.create_snapshot(tx, user, 'a', {**snapshot_body, 'request_key': 'new-after-grace'})
        with pytest.raises(Forbidden, match='UNSUBSCRIBED_GRACE_ENDED'):
            history.update_rule(tx, user, 'a', rule['id'], {'revision': rule['revision'], 'threshold': 2})
        with pytest.raises(Forbidden, match='UNSUBSCRIBED_GRACE_ENDED'):
            history.evaluate_rule(tx, user, 'a', rule['id'])
        paused = history.update_rule(tx, user, 'a', rule['id'], {'revision': rule['revision'], 'enabled': False})['rule']
        assert paused['enabled'] is False
        assert history.delete_rule(tx, user, 'a', rule['id'], {'revision': paused['revision']}) == {'deleted': True}
        assert history.delete_snapshot(tx, user, 'a', saved['id']) == {'deleted': True}


def test_visible_snapshot_inventory_respects_scope_changes_and_recorded_ownership(analytics_reports):
    from app.application import analytics_history_service as history
    from app.infrastructure.persistence.analytics_history_tables import snapshots
    from sqlalchemy import update
    engine, _, tenant, _ = analytics_reports
    user = actor('analyst')
    with engine.begin() as tx:
        saved = history.create_snapshot(tx, user, 'a', {'title': 'Storage', 'request_key': 'visible-storage'})['snapshot']
        size = saved['size_bytes']
        assert history.history_for_actor(tx, user, 'a')['visible_storage'] == {
            'bytes': size, 'unmapped_count': 0, 'unmapped_bytes': 0}
        tx.execute(update(snapshots).where(snapshots.c.id == saved['id']).values(tenant_id=None))
        assert history.history_for_actor(tx, user, 'a')['visible_storage'] == {
            'bytes': size, 'unmapped_count': 1, 'unmapped_bytes': size}
        tenant.epoch += 1
        assert history.history_for_actor(tx, user, 'a')['visible_storage'] == {
            'bytes': 0, 'unmapped_count': 0, 'unmapped_bytes': 0}
