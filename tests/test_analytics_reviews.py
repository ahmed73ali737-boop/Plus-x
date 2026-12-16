"""Private, time-controlled alert review against the real SQL adapter."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier

import pytest
from sqlalchemy import create_engine

from app.application import analytics_history_service as history
from app.domain import Conflict, InvalidInput, NotFound
from app.infrastructure.persistence.analytics_history_tables import ensure_sqlite_reviews
from test_analytics_schedules import scheduled
from test_metrics_reporting_privacy import actor, analytics_reports, reports


@pytest.fixture
def alert(scheduled):
    with scheduled['engine'].begin() as tx:
        user = scheduled['owner']
        history.evaluate_rule(tx, user, 'a', scheduled['rule']['id'])
        event = history.history_for_actor(tx, user, 'a')['events'][0]
    assert event['review'] == {'revision': 0, 'state': 'open', 'updated_at': None, 'remind_at': None}
    return scheduled, event


def save(alert, **command):
    state, event = alert
    with state['engine'].begin() as tx:
        return history.review_event(tx, state['owner'], 'a', event['id'], command)


def test_review_concurrent_replay_and_due_boundary(alert):
    state, event = alert
    command = {'state': 'snoozed', 'minutes': 10, 'revision': 0}
    barrier = Barrier(2)
    def write():
        barrier.wait()
        return save(alert, **command)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(write) for _ in range(2)]
        replies = [job.result() for job in futures]
    assert sorted(r['changed'] for r in replies) == [False, True]
    assert replies[0]['review'] == replies[1]['review']
    assert replies[0]['review']['remind_at'] == '2026-12-14T11:10:00+00:00'
    with pytest.raises(Conflict):
        save(alert, **{**command, 'minutes': 11})
    state['clock']['at'] = '2026-12-14T11:09:59+00:00'
    assert save(alert, **command)['review'] == replies[0]['review']
    state['clock']['at'] = '2026-12-14T11:10:00+00:00'
    assert save(alert, **command)['review']['state'] == 'open'
    assert save(alert, state='acknowledged', revision=1)['changed']
    assert not save(alert, state='acknowledged', revision=1)['changed']
    with pytest.raises(Conflict):
        save(alert, **command)
    assert save(alert, state='open', revision=2)['review']['revision'] == 3
    with state['engine'].begin() as tx:
        saved = history.history_for_actor(tx, state['owner'], 'a')['events']
        assert len(saved) == 1 and saved[0]['evaluation'] == event['evaluation']
        assert saved[0]['created_at'] == event['created_at']
    audits = [r for r in state['audit'].rows if r['action'] == 'metrics_local_event_reviewed']
    assert [r['details']['revision'] for r in audits] == [1, 2, 3]
    assert event['id'] not in json.dumps(audits) and 'PRIVATE_' not in json.dumps(audits)


def test_review_scope_and_retention(alert):
    state, event = alert
    command = {'state': 'acknowledged', 'revision': 0}
    with state['engine'].begin() as tx, pytest.raises(NotFound):
        history.review_event(tx, actor('analyst'), 'a', event['id'], command)
    state['tenant'].epoch += 1
    with pytest.raises(NotFound):
        save(alert, **command)
    state['tenant'].epoch -= 1
    state['clock']['at'] = '2027-01-13T10:59:00+00:00'
    with pytest.raises(InvalidInput, match='ANALYTICS_REVIEW_EXPIRES'):
        save(alert, state='snoozed', revision=0, minutes=5)
    state['clock']['at'] = '2027-01-13T11:00:01+00:00'
    with pytest.raises(NotFound):
        save(alert, **command)


@pytest.mark.parametrize('extra', [
    {'state': 'external'}, {'owner_id': 'other'}, {'state': 'acknowledged', 'minutes': 5},
    {'revision': False}, {'minutes': 4}, {'minutes': 10081}, {'minutes': '60'},
])
def test_review_strict_command(alert, extra):
    with pytest.raises(InvalidInput):
        save(alert, **{'state': 'snoozed', 'revision': 0, 'minutes': 5, **extra})


def test_sqlite_upgrade_of_previous_event_is_repeatable():
    engine = create_engine('sqlite://')
    with engine.begin() as tx:
        tx.exec_driver_sql('CREATE TABLE px_analytics_events (id TEXT PRIMARY KEY)')
        tx.exec_driver_sql("INSERT INTO px_analytics_events VALUES ('original')")
    ensure_sqlite_reviews(engine)
    ensure_sqlite_reviews(engine)
    with engine.connect() as tx:
        assert tx.exec_driver_sql('SELECT * FROM px_analytics_events').one() == ('original', 0, 'open', None, None)
    engine.dispose()


def test_events_export_reauthorizes_current_scope_and_hides_rule_data(alert):
    state, event = alert
    def report():
        with state['engine'].begin() as tx:
            return history.events_csv(tx, state['owner'], 'a', [('review', 'open')])
    first = report()
    assert event['id'] in first and 'PRIVATE_' not in first and event['rule_id'] not in first
    assert 'denominator' not in first and 'evaluation' not in first
    state['tenant'].epoch += 1
    assert event['id'] not in report()
    state['tenant'].epoch -= 1
    state['clock']['at'] = '2027-01-13T11:00:01+00:00'
    assert event['id'] not in report()
    audits = [r for r in state['audit'].rows if r['action'] == 'metrics_local_events_export']
    assert [r['details']['rows'] for r in audits] == [1, 0, 0]
    assert event['id'] not in json.dumps(audits)
