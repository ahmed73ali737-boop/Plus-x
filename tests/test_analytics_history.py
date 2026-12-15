"""Prepared history/threshold acceptance cases; deliberately not executed yet."""
import json

import pytest
from sqlalchemy import create_engine, insert, select, update

from app.domain import InvalidInput, metrics
from app.domain import analytics_history as history
from app.infrastructure.persistence.analytics_history_repository import SqlAnalyticsHistory
from app.infrastructure.persistence.analytics_history_tables import events, locks, rules, snapshots, handoffs
from app.infrastructure.persistence.tenant_closure_tables import closures
from app.infrastructure.persistence.tables import sites, users


def test_snapshot_allowlist_excludes_current_and_future_private_report_fields():
    rows = [{'kind': 'follow', 'site_id': 'a', 'version': 1, 'target': '', 'source': 'web',
             'visitor_id': 'PRIVATE_BROWSER', 'session_id': 'PRIVATE_SESSION', 'received_at': '2026-12-14T10:00:00Z',
             'payload': {'name': 'PRIVATE_CONTACT', 'email': 'PRIVATE_EMAIL'}}]
    report = metrics.build_metrics(rows, {}, '2026-12-14T11:00:00Z', private_site_id='a')
    report['future_private_answer_rows'] = ['PRIVATE_FUTURE']
    payload, size = history.snapshot_payload(report)
    assert 'PRIVATE_' not in payload and 'follow_requests' not in payload and 'visibility' not in payload
    assert size == len(payload.encode('utf-8')) and json.loads(payload)['counts'] == {'follow': 1}


def test_snapshot_byte_limit_uses_utf8_bytes_and_never_silently_truncates():
    report = {'schema_version': 2, 'notes': ['ع' * (history.SNAPSHOT_MAX_BYTES // 2)]}
    with pytest.raises(InvalidInput, match='ANALYTICS_SNAPSHOT_TOO_LARGE'):
        history.snapshot_payload(report)


@pytest.mark.parametrize('patch', [
    {'threshold': True}, {'threshold': float('inf')}, {'threshold': float('nan')},
    {'cooldown_minutes': 0}, {'window_hours': 721}, {'minimum_count': 4},
    {'enabled': 'true'}, {'filters': {'visitor_id': 'PRIVATE'}}, {'metric_id': 'counts.visit'},
    {'deliver_email': True},
])
def test_rule_definition_fails_closed_for_invalid_values_and_delivery_options(patch):
    body = {'title': 'Local count rule', 'metric_id': 'a' * 64, 'threshold': 0, 'request_key': 'request-1', **patch}
    with pytest.raises(InvalidInput):
        history.rule_request(body)


def rule(**values):
    return {'enabled': True, 'threshold': 1, 'operator': 'gte', 'window_hours': 24, 'cooldown_minutes': 60,
            'minimum_count': 5, 'filters': {'kind': None, 'source': None}, 'definition': {'unit': 'received_records'},
            'last_triggered_at': None, **values}


def test_persisted_cooldown_uses_utc_instants_and_allows_exact_next_boundary():
    definition = rule(last_triggered_at='2026-12-14T13:00:00+03:00')
    measure = {'value': 2, 'denominator': None, 'requires_sample': False}
    early = history.evaluate(definition, measure, '2026-12-14T10:59:59.999999Z')
    assert early['status'] == 'cooldown' and early['next_eligible_at'] == '2026-12-14T11:00:00+00:00'
    exact = history.evaluate(definition, measure, '2026-12-14T11:00:00Z')
    assert exact['status'] == 'triggered' and exact['delivery'] == 'in_app_only'
    assert exact['received_from'] == '2026-12-13T11:00:00+00:00'


def test_count_zero_can_trigger_but_small_score_samples_and_unavailable_scores_cannot():
    at = '2026-12-14T11:00:00Z'
    assert history.evaluate(rule(operator='lt', threshold=1), {'value': 0, 'denominator': None, 'requires_sample': False}, at)['status'] == 'triggered'
    assert history.evaluate(rule(), {'value': 100, 'denominator': 4, 'requires_sample': True}, at)['status'] == 'insufficient_data'
    assert history.evaluate(rule(), {'value': 100, 'denominator': 5, 'requires_sample': True}, at)['status'] == 'triggered'
    assert history.evaluate(rule(), None, at)['status'] == 'metric_unavailable'
    assert history.evaluate(rule(enabled=False), None, at)['status'] == 'disabled'


@pytest.fixture
def sql_history(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'analytics-history.sqlite'))
    for table in (sites, users, closures, locks, snapshots, rules, events, handoffs):
        table.create(engine)
    with engine.begin() as tx:
        for site_id in ('a', 'b'):
            tx.execute(insert(sites).values(id=site_id, kind='agency', slug=site_id, draft={}, draft_rev=1, published_version=1))
        for uid in ('owner', 'other'):
            tx.execute(insert(users).values(id=uid, email=uid+'@example.test', name=uid, role='agency', scope_id='a', password_hash='unused'))
    try:
        yield engine, SqlAnalyticsHistory()
    finally:
        engine.dispose()


def snapshot(index, sequence, **values):
    payload = '{"schema_version":2}'
    return {'id': 'snapshot-' + str(index), 'owner_id': 'owner', 'site_id': 'a', 'tenant_id': 'tenant-a',
            'scope_hash': 'a' * 64, 'title': 'Report', 'filters': {}, 'schema_version': 2,
            'payload': payload, 'size_bytes': len(payload), 'sequence': sequence,
            'created_at': '2026-12-14T10:00:00+00:00', 'expires_at': '2027-01-13T10:00:00+00:00',
            'request_key': 'request-' + str(index), 'request_hash': 'b' * 64, **values}


def test_sql_retention_is_sequence_ordered_at_tied_times_and_scoped_by_actor_and_site(sql_history):
    engine, repository = sql_history
    with engine.begin() as tx:
        for index in range(22):
            sequence = repository.lock(tx, 'owner', 'a')
            repository.add_snapshot(tx, snapshot(index, sequence))
        repository.add_snapshot(tx, snapshot('other', repository.lock(tx, 'other', 'a'), owner_id='other'))
        repository.prune(tx, 'owner', 'a', '2026-12-14T11:00:00+00:00', '2026-11-14T11:00:00+00:00', 20, 100)
        rows = repository.snapshots(tx, 'owner', 'a', 'a' * 64, '2026-12-14T11:00:00+00:00', 20)
        assert [row['id'] for row in rows] == ['snapshot-' + str(index) for index in reversed(range(2, 22))]
        assert repository.snapshot(tx, 'other', 'a', 'snapshot-21') is None
        assert repository.snapshot(tx, 'owner', 'b', 'snapshot-21') is None
        assert repository.snapshot(tx, 'other', 'a', 'snapshot-other') is not None
        assert repository.snapshots(tx, 'owner', 'a', 'changed-scope', '2026-12-14T11:00:00+00:00', 20) == []


def test_sql_expiry_removes_artifact_bytes_without_touching_other_owner(sql_history):
    engine, repository = sql_history
    with engine.begin() as tx:
        repository.add_snapshot(tx, snapshot(1, repository.lock(tx, 'owner', 'a'), expires_at='2026-12-14T10:00:00+00:00'))
        repository.add_snapshot(tx, snapshot(2, repository.lock(tx, 'other', 'a'), owner_id='other'))
        repository.prune(tx, 'owner', 'a', '2026-12-14T10:00:00+00:00', '2026-11-14T10:00:00+00:00', 20, 100)
        remaining = tx.execute(select(snapshots.c.owner_id, snapshots.c.size_bytes)).all()
        assert remaining == [('other', len('{"schema_version":2}'))]


def test_snapshot_hold_preserves_original_tenant_bytes_but_not_expired_access(sql_history):
    engine, repository = sql_history
    at, cutoff = '2026-12-14T11:00:00+00:00', '2026-11-14T11:00:00+00:00'
    with engine.begin() as tx:
        tx.execute(insert(closures).values(tenant_id='tenant-a', revision=1, legal_hold=1))
        for index in range(22):
            repository.add_snapshot(tx, snapshot(index, repository.lock(tx, 'owner', 'a'), expires_at=at))
        # A platform artifact remains ephemeral, even alongside mapped held rows.
        repository.add_snapshot(tx, snapshot('platform', repository.lock(tx, 'owner', 'a'), tenant_id=None, expires_at=at))
        repository.prune(tx, 'owner', 'a', at, cutoff, 20, 100)
        state = repository.snapshot_retention(tx, 'owner', 'a', 'different-current-tenant')
        assert state == {'retained_count': 22, 'held_count': 22, 'current_tenant_held': False, 'legal_hold': True}
        assert repository.snapshot_tenant_ids(tx, 'owner', 'a') == ['tenant-a']
        assert repository.snapshots(tx, 'owner', 'a', 'a' * 64, at, 20) == []
        assert not repository.delete_snapshot(tx, 'owner', 'a', 'snapshot-0')
        assert repository.snapshot(tx, 'owner', 'a', 'snapshot-0')['legal_hold'] is True
        assert repository.snapshot(tx, 'owner', 'a', 'snapshot-platform') is None
        tx.execute(update(closures).where(closures.c.tenant_id == 'tenant-a').values(legal_hold=0, revision=2))
        repository.prune(tx, 'owner', 'a', at, cutoff, 20, 100)
        assert repository.snapshot_retention(tx, 'owner', 'a', 'different-current-tenant')['retained_count'] == 0


def test_sql_rule_revision_fences_stale_updates_and_actor_deletes(sql_history):
    engine, repository = sql_history
    row = {'id': 'rule-1', 'owner_id': 'owner', 'site_id': 'a', 'tenant_id': 'tenant-a', 'scope_hash': 'a' * 64,
           'title': 'Threshold', 'definition': {'unit': 'received_records'}, 'metric_id': 'b' * 64,
           'operator': 'gte', 'threshold': 1, 'filters': {}, 'window_hours': 24, 'cooldown_minutes': 60,
           'minimum_count': 5, 'enabled': True, 'revision': 1, 'created_at': '2026-12-14T10:00:00Z',
           'updated_at': '2026-12-14T10:00:00Z', 'last_triggered_at': None, 'last_evaluation': None,
           'request_key': 'request-1', 'request_hash': 'c' * 64}
    with engine.begin() as tx:
        repository.lock(tx, 'owner', 'a')
        repository.add_rule(tx, row)
        assert repository.update_rule(tx, 'owner', 'a', 'rule-1', 1, {'last_triggered_at': '2026-12-14T11:00:00Z'})
        assert not repository.update_rule(tx, 'owner', 'a', 'rule-1', 1, {'last_triggered_at': None})
        assert not repository.delete_rule(tx, 'other', 'a', 'rule-1', 2)
        assert repository.rule(tx, 'owner', 'a', 'rule-1')['last_triggered_at'] == '2026-12-14T11:00:00Z'


def test_sql_scope_generations_include_absent_membership_subject_and_participation_cycles(sql_history):
    # SQL062 is part of the final integrated batch; no dynamic schema probing or
    # fallback is used by production when that migration is absent.
    from app.infrastructure.persistence.authority_epochs import bump, epochs, membership_subject
    from app.infrastructure.persistence.tables import assignments, event_participations, organizations
    engine, repository = sql_history
    for table in (organizations, assignments, event_participations, epochs):
        table.create(engine)
    with engine.begin() as tx:
        tx.execute(insert(organizations).values(id='org', slug='org', name='Organization', profile={}, status='active', created_at='NOW'))
        tx.execute(insert(event_participations).values(id='participation', event_id='a', organization_id='org', agency_site_id='a',
                                                       participation_type='exhibitor', status='active', services=[], created_at='NOW'))
        first = repository.authority_generations(tx, 'owner', ['a'], [])
        membership = membership_subject('org', 'owner')
        assert ['membership', membership, 0] in first
        bump(tx, 'membership', membership)
        bump(tx, 'membership', membership)
        bump(tx, 'participation', 'participation')
        bump(tx, 'participation', 'participation')
        later = repository.authority_generations(tx, 'owner', ['a'], [])
        assert ['membership', membership, 2] in later and ['participation', 'participation', 2] in later
        assert history.fingerprint(first) != history.fingerprint(later)


def test_held_alert_receipts_do_not_extend_history(sql_history):
    engine,repo=sql_history
    from app.infrastructure.persistence.tenant_tables import tenants
    tenants.create(engine)
    at='2026-12-15T10:00:00+00:00'
    with engine.begin() as tx:
        tx.exec_driver_sql('PRAGMA foreign_keys=ON')
        tx.execute(insert(tenants).values(id="tenant-a",owner_user_id="owner",request_key="test",name="Example",created_at=at))
        tx.execute(insert(closures).values(tenant_id='tenant-a',revision=1,legal_hold=1))
        for seq in range(1,4):
            tx.execute(insert(events).values(id=str(seq),owner_id='owner',site_id='a',tenant_id='tenant-a',
                scope_hash='s',rule_id='r',sequence=seq,title='held',definition={},evaluation={},created_at=at))
        assert repo.reserve_handoff(tx,'1',at,'2026-12-15T09:55:00+00:00')==('sending',1)
        assert repo.reserve_handoff(tx,'1',at,'2026-12-15T09:59:00+00:00')==('sending',None)
        assert repo.reserve_handoff(tx,'1','2026-12-15T10:06:00+00:00',at)==('sending',2)
        assert not repo.finish_handoff(tx,'1',1,'retry_required',at)
        assert repo.finish_handoff(tx,'1',2,'accepted',at)
        repo.prune(tx,'owner','a',at,at,20,2)
        assert [e['id'] for e in repo.events(tx,'owner','a','s',at,2)]==['3','2']
        later='2027-03-01T10:00:00+00:00'
        repo.prune(tx,'owner','a',later,later,20,2)
        assert not repo.events(tx,'owner','a','s',later,2)
        assert len(tx.execute(select(events)).all())==3
        assert tx.execute(select(handoffs.c.state)).scalar_one()=='accepted'
        tx.execute(update(closures).values(legal_hold=0))
        repo.prune(tx,'owner','a',later,later,20,2)
        assert not tx.execute(select(events)).first()
        assert not tx.execute(select(handoffs)).first()
