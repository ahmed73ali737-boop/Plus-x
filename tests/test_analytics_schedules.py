"""Local scheduling acceptance using a controlled clock and synthetic data."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.application import analytics_history_service as history
from app.application import analytics_schedule_service as service
from app.application import analytics_schedule_worker as worker
from app.application import metrics_service
from app.application.ports import persistence
from app.domain import InvalidInput
from app.domain import analytics_schedule as rules
from app.infrastructure.persistence.analytics_history_tables import events, locks
from app.infrastructure.persistence.transactions import SqlTransactions
from test_metrics_reporting_privacy import actor, analytics_reports, reports


@pytest.fixture
def scheduled(analytics_reports, monkeypatch):
    engine, repository, tenant, original = analytics_reports
    owner = {**actor('manager', 'agency', 'a'), 'password_hash': 'PRIVATE_CREDENTIAL_ONE', 'must_change_password': 0}

    class Identity:
        current = dict(owner)

        def user(self, tx, ident, *, for_update=False):
            assert ident == owner['id'] and for_update is True
            return dict(self.current)

    identity, clock = Identity(), {'at': '2026-12-14T11:00:00+00:00'}
    for module in (history, service, worker, metrics_service):
        monkeypatch.setattr(module, 'now', lambda: clock['at'])
    persistence.install(identity=identity, transactions=SqlTransactions())
    with engine.begin() as tx:
        report = metrics_service.metrics_for_actor(tx, owner, 'a', aggregate_only=True)
        measure = next(row for row in report['local_alert_options'] if row['section'] == 'counts' and row['metric'] == 'visit')
        rule = history.create_rule(tx, owner, 'a', {'title': 'PRIVATE_RULE_LABEL', 'metric_id': measure['id'],
            'threshold': 1, 'cooldown_minutes': 60, 'request_key': 'schedule-rule'})['rule']
    return {'engine': engine, 'repository': repository, 'tenant': tenant, 'owner': owner, 'identity': identity,
            'clock': clock, 'rule': rule, 'audit': original[2]}


def consent(state, tx, *, interval=15, key=None):
    repository, owner, rule_id = state['repository'], state['owner'], state['rule']['id']
    saved = repository.schedule(tx, owner['id'], 'a', rule_id)
    rule = repository.rule(tx, owner['id'], 'a', rule_id)
    return {'mode': 'enable', 'revision': saved['revision'] if saved else 0, 'rule_revision': rule['revision'],
            'interval_minutes': interval, 'consent': True, 'consent_version': rules.CONSENT_VERSION,
            'request_key': key or uuid4().hex}


def enable(state):
    with state['engine'].begin() as tx:
        return service.change(tx, state['owner'], 'a', state['rule']['id'], consent(state, tx))


def due(state, at='2026-12-14T11:15:00+00:00'):
    state['clock']['at'] = at


@pytest.mark.parametrize('patch', [{'consent': False}, {'consent': 1}, {'consent_version': 2},
    {'interval_minutes': None}, {'interval_minutes': ''}, {'interval_minutes': 14}, {'interval_minutes': 10081},
    {'interval_minutes': True}, {'owner_id': 'other'}, {'deliver_email': True}])
def test_schedule_requires_explicit_current_consent_and_chosen_bounded_interval(patch):
    with pytest.raises(InvalidInput):
        rules.request({'mode': 'enable', 'revision': 0, 'rule_revision': 1, 'interval_minutes': 15,
                       'consent': True, 'consent_version': 1, 'request_key': 'choice', **patch})


def test_existing_rules_remain_manual_and_opt_in_replay_never_resets_due_time(scheduled):
    state = scheduled
    with state['engine'].begin() as tx:
        assert history.history_for_actor(tx, state['owner'], 'a')['rules'][0]['schedule']['state'] == 'unconfigured'
        body = consent(state, tx)
        first = service.change(tx, state['owner'], 'a', state['rule']['id'], body)
        state['clock']['at'] = '2026-12-14T11:01:00+00:00'
        replay = service.change(tx, state['owner'], 'a', state['rule']['id'], body)
        assert replay['replayed'] is True and replay['schedule']['next_due_at'] == first['schedule']['next_due_at']
        assert first['schedule']['next_due_at'] == '2026-12-14T11:15:00+00:00'
        assert 'PRIVATE_' not in json.dumps(first)
        assert not {'scope_hash', 'credential_hash', 'definition_hash', 'request_hash'} & set(first['schedule'])


def test_default_preview_does_not_evaluate_write_locks_or_return_labels_values(scheduled):
    state = scheduled
    enable(state)
    due(state)
    with state['engine'].connect() as tx:
        before = state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])
        sequence = tx.execute(select(locks.c.revision)).scalar_one()
    audit_count = len(state['audit'].rows)
    preview = worker.run_batch(state['engine'])
    assert preview['dry_run'] is True and preview['selected'] == 1 and preview['evaluated'] == 0
    assert preview['outcomes'][0]['code'] == 'due_unverified'
    assert 'PRIVATE_' not in json.dumps(preview) and 'value' not in json.dumps(preview)
    with state['engine'].connect() as tx:
        assert state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id']) == before
        assert tx.execute(select(locks.c.revision)).scalar_one() == sequence
        assert list(tx.execute(select(events.c.id)).scalars()) == []
    assert len(state['audit'].rows) == audit_count


def test_manual_and_scheduled_evaluation_share_persisted_cooldown(scheduled):
    state = scheduled
    enable(state)
    due(state)
    barrier = Barrier(2)

    def manual():
        barrier.wait()
        with state['engine'].begin() as tx:
            return history.evaluate_rule(tx, state['owner'], 'a', state['rule']['id'])['evaluation']['status']

    def periodic():
        barrier.wait()
        return worker.run_batch(state['engine'], dry_run=False)

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.submit(manual), pool.submit(periodic)
        manual_status, batch = one.result(), two.result()
    assert batch['evaluated'] == 1
    assert sorted([manual_status, batch['outcomes'][0]['code']]) == ['cooldown', 'triggered']
    with state['engine'].connect() as tx:
        assert len(list(tx.execute(select(events.c.id)).scalars())) == 1
    assert worker.run_batch(state['engine'], dry_run=False)['selected'] == 0


def test_two_workers_with_same_due_revision_commit_only_one_evaluation(scheduled):
    state = scheduled
    enable(state)
    due(state)
    with state['engine'].connect() as tx:
        hint = state['repository'].due_schedules(tx, state['clock']['at'], 1)[0]
    barrier = Barrier(2)

    def execute():
        barrier.wait()
        with state['engine'].begin() as tx:
            return worker._execute(tx, hint)['result']

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(execute) for _ in range(2)]
        assert sorted(future.result() for future in futures) == ['evaluated', 'skipped']
    with state['engine'].connect() as tx:
        assert len(list(tx.execute(select(events.c.id)).scalars())) == 1


def test_late_pass_skips_missed_intervals_and_sets_next_due_from_completion(scheduled):
    state = scheduled
    enable(state)
    due(state, '2026-12-14T15:02:00+00:00')
    result = worker.run_batch(state['engine'], dry_run=False)
    assert result['evaluated'] == result['triggered'] == 1
    with state['engine'].connect() as tx:
        saved = state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])
        assert saved['next_due_at'] == '2026-12-14T15:17:00+00:00' and saved['skipped_intervals'] == 15
        assert len(list(tx.execute(select(events.c.id)).scalars())) == 1
    assert worker.run_batch(state['engine'], dry_run=False)['selected'] == 0


@pytest.mark.parametrize('change,reason', [('password', 'owner_credentials_changed'), ('inactive', 'owner_unavailable'),
    ('password_setup', 'owner_unavailable'), ('authority_cycle', 'authority_changed'), ('tenant_cycle', 'authority_changed')])
def test_changed_credentials_or_authority_blocks_once_without_private_diagnostics(scheduled, change, reason):
    state = scheduled
    enable(state)
    due(state)
    if change == 'password':
        state['identity'].current['password_hash'] = 'PRIVATE_CREDENTIAL_TWO'
    elif change == 'inactive':
        state['identity'].current['active'] = 0
    elif change == 'password_setup':
        state['identity'].current['must_change_password'] = 1
    elif change == 'authority_cycle':
        state['tenant'].epoch += 2
    else:
        state['tenant'].state_revision += 2
    result = worker.run_batch(state['engine'], dry_run=False)
    assert result['blocked'] == 1 and result['outcomes'][0]['code'] == reason
    assert 'PRIVATE_' not in json.dumps(result)
    with state['engine'].connect() as tx:
        saved = state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])
        assert saved['state'] == 'blocked' and saved['next_due_at'] is None
        assert list(tx.execute(select(events.c.id)).scalars()) == []
    assert worker.run_batch(state['engine'], dry_run=False)['selected'] == 0


def test_password_change_needs_new_consent_and_resumes_at_a_future_due_time(scheduled):
    state = scheduled
    enable(state)
    due(state)
    state['identity'].current['password_hash'] = 'PRIVATE_CREDENTIAL_TWO'
    assert worker.run_batch(state['engine'], dry_run=False)['blocked'] == 1
    with state['engine'].begin() as tx:
        summary = history.history_for_actor(tx, state['owner'], 'a')['schedule_monitor']
        assert summary['counts']['blocked'] == 1 and summary['oldest_due_at'] is None
        renewed = service.change(tx, state['owner'], 'a', state['rule']['id'], consent(state, tx, interval=30))
        assert renewed['schedule']['state'] == 'active'
        assert renewed['schedule']['next_due_at'] == '2026-12-14T11:45:00+00:00'
        assert renewed['schedule']['last_error_code'] is None
    assert worker.run_batch(state['engine'], dry_run=False)['selected'] == 0


def test_old_scope_exposes_only_cancellation_revision_and_no_schedule_configuration(scheduled):
    state = scheduled
    enable(state)
    state['tenant'].state_revision += 2
    with state['engine'].begin() as tx:
        current = history.history_for_actor(tx, state['owner'], 'a')
        assert current['rules'] == []
        unavailable = current['unavailable_rules'][0]
        assert set(unavailable) == {'id', 'revision', 'schedule_revision'}
        cancelled = service.change(tx, state['owner'], 'a', unavailable['id'], {
            'mode': 'cancel', 'revision': unavailable['schedule_revision'], 'request_key': 'cancel-old-scope'})
        assert set(cancelled['schedule']) == {'revision', 'state', 'status', 'next_due_at'}
        assert 'PRIVATE_' not in json.dumps(cancelled)


def test_pause_cancel_remain_available_when_new_use_admission_is_denied(scheduled, monkeypatch):
    from app.domain import fail
    state = scheduled
    enabled = enable(state)['schedule']
    monkeypatch.setattr(history, '_require_new', lambda *args: fail('TEST_REPORTS_ADMISSION_BLOCKED'))
    with state['engine'].begin() as tx:
        paused = service.change(tx, state['owner'], 'a', state['rule']['id'], {
            'mode': 'pause', 'revision': enabled['revision'], 'request_key': 'pause-admission'})['schedule']
        with pytest.raises(InvalidInput, match='TEST_REPORTS_ADMISSION_BLOCKED'):
            service.change(tx, state['owner'], 'a', state['rule']['id'], consent(state, tx))
        cancelled = service.change(tx, state['owner'], 'a', state['rule']['id'], {
            'mode': 'cancel', 'revision': paused['revision'], 'request_key': 'cancel-admission'})
        assert cancelled['schedule']['state'] == 'cancelled'


def test_schedule_http_uses_existing_csrf_and_rejects_stale_revision_or_owner_override(scheduled):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.analytics_history_routes import install_analytics_history_routes
    from app.api.errors import install_error_handlers
    from app.domain import Forbidden, fail
    state, app = scheduled, FastAPI()
    install_error_handlers(app)

    def identify(request, tx, mutate=False):
        if mutate and request.headers.get('X-CSRF') != 'synthetic-csrf':
            fail('CSRF_INVALID', Forbidden)
        return state['owner'], None

    install_analytics_history_routes(app, state['engine'], identify)
    with state['engine'].connect() as tx:
        body = consent(state, tx)
    path = '/api/admin/sites/a/metrics/history/rules/' + state['rule']['id'] + '/schedule'
    with TestClient(app) as client:
        assert client.put(path, json=body).status_code == 403
        headers = {'X-CSRF': 'synthetic-csrf'}
        assert client.put(path, json={**body, 'owner_id': 'other'}, headers=headers).status_code == 422
        assert client.put(path, json=body, headers=headers).status_code == 200
        assert client.put(path, json=body, headers=headers).json()['replayed'] is True
        changed = {**body, 'interval_minutes': 30, 'request_key': 'new-stale-choice'}
        assert client.put(path, json=changed, headers=headers).status_code == 409


def test_rule_edits_disable_and_cancel_fence_old_due_hints_without_silent_resume(scheduled):
    state = scheduled
    enable(state)
    due(state)
    with state['engine'].begin() as tx:
        hint = state['repository'].due_schedules(tx, state['clock']['at'], 1)[0]
        changed = history.update_rule(tx, state['owner'], 'a', state['rule']['id'], {'revision': 1, 'threshold': 2})['rule']
        assert state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])['state'] == 'paused'
        assert worker._execute(tx, hint)['result'] == 'skipped'
        service.change(tx, state['owner'], 'a', state['rule']['id'], consent(state, tx))
        disabled = history.update_rule(tx, state['owner'], 'a', state['rule']['id'], {'revision': changed['revision'], 'enabled': False})['rule']
        assert state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])['next_due_at'] is None
        current = history.update_rule(tx, state['owner'], 'a', state['rule']['id'], {'revision': disabled['revision'], 'enabled': True})['rule']
        saved = state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])
        assert saved['state'] == 'paused'
        cancelled = service.change(tx, state['owner'], 'a', state['rule']['id'], {
            'mode': 'cancel', 'revision': saved['revision'], 'request_key': 'cancel-schedule'})
        assert cancelled['schedule']['state'] == 'cancelled'
        history.delete_rule(tx, state['owner'], 'a', state['rule']['id'], {'revision': current['revision']})
        assert state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id']) is None


def test_failed_evaluation_rolls_back_event_and_cooldown_then_stops_retrying(scheduled, monkeypatch):
    state = scheduled
    enable(state)
    due(state)
    original = history._evaluate_locked

    def broken(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('PRIVATE_EXCEPTION_LABEL_AND_VALUE')

    monkeypatch.setattr(history, '_evaluate_locked', broken)
    result = worker.run_batch(state['engine'], dry_run=False)
    assert result['failed'] == 1 and result['outcomes'][0]['code'] == 'evaluation_failed'
    assert 'PRIVATE_' not in json.dumps(result)
    with state['engine'].connect() as tx:
        assert list(tx.execute(select(events.c.id)).scalars()) == []
        rule = state['repository'].rule(tx, state['owner']['id'], 'a', state['rule']['id'])
        assert rule['last_triggered_at'] is None and rule['revision'] == 1
        saved = state['repository'].schedule(tx, state['owner']['id'], 'a', state['rule']['id'])
        assert saved['state'] == 'error' and saved['next_due_at'] is None
    with state['engine'].begin() as tx:
        summary = history.history_for_actor(tx, state['owner'], 'a')['schedule_monitor']
        assert summary['counts']['error'] == 1 and summary['next_future_at'] is None
        assert 'PRIVATE_' not in json.dumps(summary)
    assert worker.run_batch(state['engine'], dry_run=False)['selected'] == 0


@pytest.mark.parametrize('limit', [0, 101, True])
def test_one_shot_batch_bound_is_checked_before_database_access(limit):
    with pytest.raises(InvalidInput, match='ANALYTICS_SCHEDULE_BATCH_INVALID'):
        worker.run_batch(None, limit=limit)


def test_monitor_tracks_due_lag_and_bounded_resume_without_cross_scope_details(scheduled):
    state = scheduled
    engine, owner = state['engine'], state['owner']

    def current():
        with engine.begin() as tx:
            return history.history_for_actor(tx, owner, 'a')['schedule_monitor']

    assert current()['counts']['unconfigured'] == 1
    enable(state)
    with engine.begin() as tx:
        other = history.create_rule(tx, owner, 'a', {'title': 'second', 'metric_id': state['rule']['metric_id'],
            'threshold': 1, 'cooldown_minutes': 60, 'request_key': 'schedule-rule-2'})['rule']
        service.change(tx, owner, 'a', other['id'], consent({**state, 'rule': other}, tx, interval=30))
    assert current()['next_future_at'] == '2026-12-14T11:15:00+00:00'
    due(state)
    summary = current()
    assert summary['counts']['due'] == summary['counts']['scheduled'] == 1
    assert summary['oldest_due_lag_seconds'] == 0
    assert summary['next_future_at'] == '2026-12-14T11:30:00+00:00'
    due(state, '2026-12-14T11:32:01.500000+00:00')
    preview = worker.run_batch(engine, limit=1)
    assert preview['more_due_possible'] and preview['oldest_due_lag_seconds'] == 1021
    assert current()['counts']['due'] == 2 and current()['last_attempted_at'] is None
    first = worker.run_batch(engine, limit=1, dry_run=False)
    assert first['evaluated'] == 1 and first['more_due_possible']
    summary = current()
    assert summary['oldest_due_lag_seconds'] == 121
    assert summary['last_attempted_at'] == state['clock']['at']
    second = worker.run_batch(engine, limit=1, dry_run=False)
    assert second['evaluated'] == 1 and not second['more_due_possible']
    assert current()['counts']['scheduled'] == 2 and current()['oldest_due_at'] is None
    assert worker.run_batch(engine, limit=1)['oldest_due_lag_seconds'] is None
    state['tenant'].state_revision += 1
    restricted = current()
    assert sum(restricted['counts'].values()) == 0
    assert restricted['last_attempted_at'] is restricted['next_future_at'] is None


def test_one_event_handoff_requires_fresh_scope_and_distinct_consent(scheduled):
    from app.domain.errors import DomainError
    state=scheduled
    enable(state)
    due(state)
    assert worker.run_batch(state['engine'], dry_run=False)['triggered']==1
    consent_body={'consent':True,'purpose':'rule_trigger_v1'}
    with state['engine'].begin() as tx:
        ident=tx.execute(select(events.c.id)).scalar_one()
        for invalid in ({}, dict(consent_body,consent=1),dict(consent_body,destination='other')):
            with pytest.raises(DomainError):
                history.authorize_delivery(tx,state['owner'],'a',ident,invalid)
        with pytest.raises(DomainError):
            history.authorize_delivery(tx,state['owner'],'a','other',consent_body)
        envelope=history.authorize_delivery(tx,state['owner'],'a',ident,consent_body)
    assert 'PRIVATE_' not in json.dumps(envelope)
    assert history.handoff(envelope,None)['status']=='unconfigured'
    keys=[]
    class Recipient:
        def deliver(self, payload, idempotency_key):
            keys.append(idempotency_key)
            if len(keys)==1:
                raise TimeoutError()
            return True
    adapter=Recipient()
    assert history.handoff(envelope,adapter)['status']=='retry_required'
    assert history.handoff(envelope,adapter)['status']=='accepted'
    assert keys==['metrics:'+ident]*2


def test_bounded_selection_among_ten_thousand_synthetic_due_rows(scheduled):
    from app.infrastructure.persistence.analytics_schedule_tables import schedules
    enable(scheduled)
    due(scheduled)
    with scheduled['engine'].begin() as tx:
        row = dict(tx.execute(select(schedules)).mappings().one())
        tx.execute(schedules.insert(), [dict(row, rule_id=f'!load{i:05d}') for i in range(10000)])
    result = worker.run_batch(scheduled['engine'], limit=100)
    assert result['more_due_possible'] and result['selected'] == 100
    assert [o['rule_id'] for o in result['outcomes']] == [f'!load{i:05d}' for i in range(100)]
    assert result['evaluated'] == 0


def test_multiple_pages_advance_past_ties_and_failed_storage(scheduled,monkeypatch):
    from app.infrastructure.persistence.analytics_schedule_tables import schedules
    enable(scheduled)
    due(scheduled)
    with scheduled['engine'].begin() as tx:
        row = dict(tx.execute(select(schedules)).mappings().one())
        tx.execute(schedules.insert(), [dict(row,rule_id=f'!batch{i:05d}') for i in range(12)])
    summary=worker.run_window(scheduled['engine'],limit=3,pages=3)
    assert summary['selected']==9 and summary['more_due_possible'] and 'outcomes' not in summary
    visited=[]
    def capture(tx,hint):
        visited.append(hint['rule_id'])
        if len(visited)==1:
            raise RuntimeError('simulated storage failure')
        return dict(result='skipped',code='changed_or_not_due')
    monkeypatch.setattr(worker,'_execute',capture)
    summary=worker.run_window(scheduled['engine'],limit=3,pages=8,dry_run=False)
    assert len(set(visited))==len(visited)==13 and summary['failed']==1
    assert summary['skipped']==12 and summary['pages']==5 and not summary['more_due_possible']
    assert summary['review_required'] and row['owner_id'] not in str(summary)
