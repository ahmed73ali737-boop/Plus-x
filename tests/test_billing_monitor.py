"""Independent preview monitoring on isolated databases only."""
from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import sys

from test_tenant_billing import system
from test_billing_checkpoint import invoke, state
from tools import billing_checkpoint as cp
from tools.tenant_renewal_worker import run, scan


def test_missing_recovery_and_private_health(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False),
               PX_PYTHON=sys.executable)

    def check():
        if os.name == "nt":
            return invoke(engine, "--health", "preview")
        return subprocess.run(['sh', 'deploy/billing/health.sh'], env=env,
                              capture_output=True, text=True, timeout=20)

    missing = check()
    assert missing.returncode == 3
    assert json.loads(missing.stdout)['queues']['renewals']['alerts'] == ['missing']
    assert state(engine, 'renewals/preview') is None
    run(engine, durable=True)
    run(engine, durable=True, cancellations=True)
    healthy = check()
    assert healthy.returncode == 0 and json.loads(healthy.stdout)['healthy']
    assert 'after' not in healthy.stdout and 'outcomes' not in healthy.stdout
    assert invoke(engine, '--health', 'execute').returncode == 3
    assert invoke(engine, '--health', 'preview', '--execute').returncode == 2
    assert invoke(engine, '--exec').returncode == 2
    assert state(engine) is None


def test_duplicate_timer_does_not_advance_or_mask_missing_queue(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    assert run(engine, durable=True, minimum_interval=240)['scan_complete']
    before = state(engine, 'renewals/preview')
    repeat = run(engine, durable=True, minimum_interval=240)
    assert repeat['deferred'] and repeat['pages'] == 0 and not repeat['scan_complete']
    assert before == state(engine, 'renewals/preview')
    assert not cp.health(engine, 'preview', 30, 120)['healthy']
    assert run(engine, durable=True, cancellations=True, minimum_interval=240)['scan_complete']
    assert cp.health(engine, 'preview', 30, 120)['healthy']


def test_early_error_survives_history_rotation_then_clean_sweep(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    stream = 'renewals/preview'

    def fetch(db, after):
        i = int(after or '0') + 1
        return dict(checked=1, errors=int(i == 1), outcomes=[], next_after=str(i) if i < 23 else None)

    for _ in range(3):
        cp.resume(engine, stream, fetch, scan, 10)
    saved = state(engine, stream)
    assert len(saved['recent']) == 20 and not any(e['errors'] for e in saved['recent'])
    assert cp.health(engine, 'preview', 30, 120)['queues']['renewals']['alerts'] == ['errors']
    run(engine, durable=True)
    assert not cp.health(engine, 'preview', 30, 120)['queues']['renewals']['alerts']
    assert state(engine, stream)['errors'] == 1


def test_stuck_cursor_rolls_back_without_reporting_complete(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    stream = 'renewals/preview'
    def stuck(db, after):
        return dict(checked=1, errors=0, outcomes=[], next_after='private-id')
    result = cp.resume(engine, stream, stuck, scan, 2)
    assert result['pages'] == result['errors'] == 1
    saved = state(engine, stream)
    assert saved['after'] == 'private-id' and not saved['cycles']
    assert 'private-id' not in json.dumps(cp.health(engine, 'preview', 30, 120))
    assert run(engine, durable=True)['scan_complete']


def test_slow_sweep_clock_and_legacy_state():
    now = datetime.now(timezone.utc)
    old = dict(recent=[dict(at=now.isoformat(), errors=0)], pages=1, cycles=0, after='x')
    assert cp.assess(old, now, 30, 60)['alerts'] == ['unknown']
    old.update(last_sweep_errors=0, sweep_started=(now - timedelta(hours=2)).isoformat())
    assert cp.assess(old, now, 30, 60)['alerts'] == ['incomplete']
    assert 'clock' in cp.assess(old, now - timedelta(minutes=5), 30, 60)['alerts']


def test_lost_connection_stops_before_next_page(system, monkeypatch):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    original = cp.record
    pending = []
    def observe(connection, *args):
        pending.append(connection)
        return original(connection, *args)
    monkeypatch.setattr(cp, 'record', observe)
    def disconnect(step, after, pages):
        step(after)
        pending[0].invalidate()
        return scan(step, 'a', 1)
    def fetch(db, after):
        return dict(checked=1, errors=0, outcomes=[], next_after='a' if not after else None)
    result = cp.resume(engine, 'renewals/preview', fetch, disconnect, 2)
    assert result['errors'] == 1 and len(pending) == 1
    assert state(engine, 'renewals/preview')['after'] == 'a'
    assert run(engine, durable=True)['scan_complete']


def test_invalid_saved_cursor_is_not_a_fresh_start(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    run(engine, durable=True)
    saved = state(engine, 'renewals/preview')
    del saved['after']
    with engine.begin() as tx:
        tx.execute(cp.states.update().values(snapshot=saved))
    refused = invoke(engine, '--resume')
    assert refused.returncode == 1 and 'BILLING_SCAN_STORAGE_FAILED' in refused.stdout
    assert saved == state(engine, 'renewals/preview')


def test_missing_checkpoint_write_rolls_back_page(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    run(engine, durable=True)

    def delete_during_page(db, after):
        with db.begin() as tx:
            tx.execute(cp.states.delete())
        return dict(checked=1, errors=0, outcomes=[], next_after='must-not-commit')

    result = cp.resume(engine, 'renewals/preview', delete_during_page, scan, 1)
    assert result['errors'] == 1 and result['pages'] == 0
    saved = state(engine, 'renewals/preview')
    assert saved['after'] == '' and saved['pages'] == 1 and saved['errors'] == 1


def test_cadence_counts_runs_not_pages_and_ignores_deferrals(system):
    engine=system[0].state.engine
    cp.schema.create_all(engine)
    def fetch(db, after):
        return dict(checked=1, errors=0, outcomes=[], next_after=None if after else 'private-cursor')
    for queue in ('renewals','cancellations'):
        cp.resume(engine,queue+'/preview',fetch,scan,4)
        assert cp.resume(engine,queue+'/preview',fetch,scan,4,240)['deferred']
    first=cp.health(engine,'preview',30,120,window=2)
    assert not first['healthy'] and first['queues']['renewals']['alerts']==['samples']
    assert first['queues']['renewals']['cadence']['observed']==1
    for queue in ('renewals','cancellations'):
        cp.resume(engine,queue+'/preview',fetch,scan,4)
    result=invoke(engine,'--health','preview','--cadence-runs','2','--max-gap-seconds','420')
    assert result.returncode==0 and 'private-cursor' not in result.stdout
    q=json.loads(result.stdout)['queues']['renewals']
    assert q['pages']==4 and q['cadence']['observed']==2 and q['cadence']['unsuccessful']==0
    assert invoke(engine,'--cadence-runs','2','--resume').returncode==2
    assert invoke(engine,'--health','preview','--cadence-runs','21').returncode==2
    assert invoke(engine,'--health','preview','--max-gap-seconds','20').returncode==2
    rows=cp.read_states(engine)
    html=cp.render_dashboard(rows,datetime.now(timezone.utc),30,120,'preview',2,420)
    assert html.count('تشغيلات العينة 2 من 2')==2 and 'private-cursor' not in html


def test_cadence_reports_gap_interruption_and_legacy_without_fabricating_runs():
    now=datetime.now(timezone.utc)
    def item(age,finished=True):
        return dict(started=(now-timedelta(seconds=age)).isoformat(),
                    at=(now-timedelta(seconds=age-1)).isoformat(),finished=finished,
                    pages=1,checked=1,errors=0)
    data,alerts=cp.cadence(dict(runs=[item(5),item(700,False)]),now,2,420)
    assert data['max_gap_seconds']==695 and data['unsuccessful']==1
    assert alerts==['gap','interrupted']
    assert cp.cadence({},now,2,420)[1]==['samples']
