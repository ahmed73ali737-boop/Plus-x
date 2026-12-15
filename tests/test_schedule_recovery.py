"""Controlled time, actual HTTP authorization, isolated SQLite or PostgreSQL schemas."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from contextlib import contextmanager

from app.application import analytics_schedule_worker as worker, analytics_schedule_service as service
from app.application import analytics_history_service as history, tenant_billing as billing
from app.application.ports import persistence
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
from app.application.tenant_renewal import run_batch
from test_tenant_billing import system
from test_recurring_renewal import schedule
from tools.tenant_renewal_worker import scan


def test_failed_page_preserves_cursor_and_prior_results():
    def fetch(cursor):
        if cursor:
            raise RuntimeError('PRIVATE_DB_DETAILS')
        return dict(next_after='a', applied=1, checked=1, errors=0, outcomes=[dict(id='a')])
    partial = scan(fetch, '', 2)
    assert partial['pages'] == partial['applied'] == partial['errors'] == 1
    assert partial['next_after'] == 'a' and not partial['scan_complete']
    assert 'PRIVATE' not in str(partial)
    assert scan(fetch, '', 1)['errors'] == 0


def test_expired_series_progress_is_derived_without_charging(system, monkeypatch):
    app, _, owner, other = system
    path, _, row = schedule(system, recurrence=dict(consent=True, cycles=3, amount_cap_minor=0,
                                                     late_policy='skip_expired'))
    def progress():
        return owner.get(path).json()['renewals'][0]['progress']
    assert not progress()['due'] and progress()['attempts_remaining'] == 5
    assert other.get(path).status_code == 404
    monkeypatch.setattr(billing, 'now', lambda: '2027-04-01T00:00:00+00:00')
    assert progress()['due']
    def fetch(cursor):
        return run_batch(app.state.engine, SqlTenantRenewals(), limit=1, after=cursor, dry_run=False)
    result = scan(fetch, '', 2)
    assert result['pages'] == 1 and result['scan_complete'] and result['completed_without_application'] == 1
    assert scan(fetch, '', 1)['applied'] == 0
    final = progress()
    assert final['completed_without_invoice'] and final['skipped_cycles'] == 3
    assert not final['due'] and final['attempts_remaining'] is None and not final['issued_cycles']
    assert len(owner.get(path.replace('/renewals', '/billing')).json()['invoices']) == 1


def test_two_workers_share_real_schedule_locks_then_resume(system, monkeypatch):
    app, admin, _, _ = system
    clock = ['2026-12-15T10:00:00+00:00']
    for module in (worker, service, history):
        monkeypatch.setattr(module, 'now', lambda: clock[0])
    api = '/api/admin/sites/platform/metrics'
    options = admin.get(api).json()['local_alert_options']
    counter = next(o for o in options if o['section'] == 'counts' and o['metric'] == 'visit')
    api += '/history'
    for index in range(3):
        created = admin.post(api + '/rules', json=dict(title='Rule '+str(index), metric_id=counter['id'],
            threshold=0, operator='gte', cooldown_minutes=60, request_key='new-'+str(index)))
        assert created.is_success, created.text
        rule = created.json()['rule']
        enabled = admin.put(api+'/rules/'+rule['id']+'/schedule', json=dict(mode='enable', revision=0,
            rule_revision=rule['revision'], interval_minutes=15, consent=True, consent_version=1,
            request_key='enable-'+str(index)))
        assert enabled.is_success, enabled.text
    engine = app.state.engine
    clock[0] = '2026-12-15T10:15:00+00:00'
    preview = worker.run_batch(engine, limit=2)
    assert preview['more_due_possible'] and preview['selected'] == 2
    barrier = Barrier(2, timeout=20)
    # Synchronize after releasing both read transactions. SQLite serializes
    # reads on the app engine, so waiting inside the first read would deadlock.
    read = persistence.transactions.read
    @contextmanager
    def synchronized(db):
        with read(db) as tx:
            yield tx
        barrier.wait()
    with monkeypatch.context() as patch:
        patch.setattr(persistence.transactions, 'read', synchronized)
        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = list(pool.map(lambda _: worker.run_batch(engine, limit=2, dry_run=False), range(2)))
    assert sum(r['triggered'] for r in runs) == sum(r['skipped'] for r in runs) == 2, runs
    engine.dispose()
    assert worker.run_batch(engine, limit=2, dry_run=False)['triggered'] == 1
    assert worker.run_batch(engine, dry_run=False)['selected'] == 0
    clock[0] = '2026-12-15T10:30:00+00:00'
    second = worker.run_batch(engine, dry_run=False)
    assert second['evaluated'] == 3 and second['triggered'] == 0
    assert len(admin.get(api).json()['events']) == 3


def test_storage_failure_isolated_in_cancellation_pass(system, monkeypatch):
    from test_subscription_cancellation import enrolled, schedule as cancel
    from app.application.subscription_cancellation import run_batch as materialize
    app, _, owner, _ = system
    _, path, _, _ = enrolled(system)
    assert cancel(owner, path, 1).is_success
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    def fail(*args):
        raise RuntimeError('PRIVATE_FAILURE')
    with monkeypatch.context() as patch:
        patch.setattr(persistence.tenant_billing, 'add_receipt', fail)
        failed = materialize(app.state.engine, dry_run=False, limit=1)
    assert failed['next_after'] is None and failed['errors'] == 1 and not failed['applied']
    assert failed['outcomes'][0]['code'] == 'CANCELLATION_STORAGE_FAILED'
    assert 'PRIVATE' not in str(failed)
    assert owner.get(path).json()['subscription']['status'] == 'active'
    assert materialize(app.state.engine, dry_run=False)['applied'] == 1
    assert materialize(app.state.engine, dry_run=False)['checked'] == 0


def test_cursor_crosses_non_consented_rows_and_restores_from_next_page(system, monkeypatch):
    app, _, owner, _ = system
    path, _, row = schedule(system)
    store = SqlTenantRenewals()
    with app.state.engine.begin() as tx:
        # Older independent rows with no worker consent must not block a later due command.
        for ident in ('!a', '!b'):
            store.add(tx, {**row, 'id':ident, 'worker_consent':False,
                           'request':{**row['request'], 'request_key':ident}})
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    def fetch(cursor):
        return run_batch(app.state.engine, store, limit=1, after=cursor, dry_run=False)
    first = scan(fetch, '', 1)
    assert first['next_after'] == '!a' and not first['applied']
    app.state.engine.dispose()
    resumed = scan(fetch, first['next_after'], 2)
    assert resumed['pages'] == 2 and resumed['applied'] == 1 and resumed['scan_complete']
    assert not scan(fetch, '', 3)['applied']
    assert len(owner.get(path.replace('/renewals', '/billing')).json()['invoices']) == 2
