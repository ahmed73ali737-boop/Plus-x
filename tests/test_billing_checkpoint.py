"""Only isolated schemas and synthetic owner-approved free plans."""
from hashlib import sha256
import os
import subprocess
import sys

import pytest
from sqlalchemy import select
from app.application import tenant_billing as billing
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
from test_tenant_billing import system
from test_recurring_renewal import schedule
from test_subscription_cancellation import enrolled, schedule as cancel
from tools import billing_checkpoint as cp
from tools.tenant_renewal_worker import run


def state(engine, stream='renewals/execute'):
    with engine.connect() as conn:
        return conn.execute(select(cp.states.c.snapshot).where(cp.states.c.stream == stream)).scalar()


def invoke(engine, *args):
    return subprocess.run([sys.executable, 'tools/tenant_renewal_worker.py', *args],
                          env={**os.environ, 'DATABASE_URL': engine.url.render_as_string(hide_password=False)},
                          capture_output=True, text=True, timeout=25)


def test_crash_after_application_before_checkpoint(system, monkeypatch):
    app, _, owner, _ = system
    engine = app.state.engine
    cp.schema.create_all(engine)
    path, _, row = schedule(system)
    with engine.begin() as tx:
        SqlTenantRenewals().add(tx, {**row, 'id': '!a', 'worker_consent': False,
                                    'request': {**row['request'], 'request_key': '!a'}})
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    def execute():
        return run(engine, durable=True, execute=True, limit=1, pages=2)
    original = cp.record
    def crash(conn, stream, previous, cursor, result):
        if result['applied']:
            raise SystemExit
        return original(conn, stream, previous, cursor, result)
    with monkeypatch.context() as patch:
        patch.setattr(cp, 'record', crash)
        with pytest.raises(SystemExit):
            execute()
    engine.dispose()
    assert state(engine)['after'] == '!a'
    assert not owner.get(path).json()['renewals'][0]['worker_attempts']
    assert run(engine, durable=True, limit=1)['next_after'] == '!a'
    assert run(engine, durable=True, cancellations=True)['scan_complete']
    assert run(engine, durable=True, cancellations=True, execute=True)['scan_complete']
    assert execute()['applied'] == 1
    saved = state(engine)
    assert saved['after'] == '' and saved['cycles'] == 1
    assert state(engine, 'renewals/preview')['after'] == '!a'
    assert state(engine, 'cancellations/preview')['cycles'] == 1
    assert state(engine, 'cancellations/execute')['cycles'] == 1
    assert saved['recent'][0]['outcomes'][0]['receipt'] == sha256(
        ('series-renewal:' + row['id'] + ':0').encode()).hexdigest()
    assert execute()['applied'] == 0
    assert len(owner.get(path.replace('/renewals', '/billing')).json()['invoices']) == 2


def test_cancel_preview_receipt_and_duplicate(system, monkeypatch):
    app, _, owner, _ = system
    engine = app.state.engine
    cp.schema.create_all(engine)
    _, path, _, _ = enrolled(system)
    assert cancel(owner, path, 1).is_success
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    assert run(engine, durable=True, cancellations=True)['outcomes'][0]['status'] == 'would_apply'
    assert owner.get(path).json()['subscription']['status'] == 'active'
    assert run(engine, durable=True, cancellations=True, execute=True)['applied'] == 1
    assert run(engine, durable=True, cancellations=True, execute=True)['applied'] == 0
    saved = state(engine, 'cancellations/execute')
    assert len(saved['recent'][1]['outcomes'][0]['receipt']) == 64
    assert owner.get(path).json()['subscription']['status'] == 'cancelled'


def test_cli_competition_restart_and_read_only_dashboard(system):
    engine = system[0].state.engine
    assert invoke(engine, '--init-state').returncode == 0
    with cp.exclusive(engine):
        busy = invoke(engine, '--resume')
        assert busy.returncode == 75 and 'BILLING_SCAN_BUSY' in busy.stdout
    assert invoke(engine, '--resume').returncode == 0
    assert invoke(engine, '--resume').returncode == 0
    view = invoke(engine, '--dashboard')
    assert view.returncode == 0 and 'المسوح المكتملة <b>2</b>' in view.stdout
    assert state(engine) is None
    assert invoke(engine, '--resume', '--after', 'x').returncode == 2


def test_storage_error_alert_and_retry(system, monkeypatch):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    def fail(*args):
        raise RuntimeError('PRIVATE')
    with monkeypatch.context() as patch:
        patch.setattr(SqlTenantRenewals, 'candidates', fail)
        result = run(engine, durable=True)
    assert result['errors'] == 1 and not result['scan_complete']
    view = cp.dashboard(engine, 30)
    assert 'تنبيه' in view and 'BILLING_SCAN_STORAGE_FAILED' in view and 'PRIVATE' not in view
    assert run(engine, durable=True)['scan_complete']
    assert state(engine, 'renewals/preview')['errors'] == 1


def test_hard_exit_releases_lock_and_rolls_back_page(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    script = """
import os
from tools import billing_checkpoint as cp
from tools.tenant_renewal_worker import run, make_engine
original = cp.record
def stop(*args):
    original(*args)
    os._exit(42)
cp.record = stop
run(make_engine(os.environ['DATABASE_URL']), durable=True)
"""
    process = subprocess.run([sys.executable, '-c', script], timeout=25,
                             env={**os.environ, 'DATABASE_URL': engine.url.render_as_string(hide_password=False)})
    assert process.returncode == 42
    assert state(engine, 'renewals/preview') is None
    assert run(engine, durable=True)['scan_complete']
    assert state(engine, 'renewals/preview')['cycles'] == 1


def test_windows_lock_uses_same_byte_and_propagates_io_failure(tmp_path):
    import errno
    import pytest
    class Runtime:
        LK_NBLCK = 2
        failure = None

        def locking(self, fd, mode, count):
            assert os.lseek(fd, 0, os.SEEK_CUR)==0 and mode==self.LK_NBLCK and count==1
            if self.failure:
                raise OSError(self.failure, 'test')
    runtime=Runtime()
    with (tmp_path/'lock').open('a+b') as handle:
        handle.write(b'x')
        cp._windows_lock(handle,runtime)
        runtime.failure=errno.EACCES
        with pytest.raises(cp.Busy):
            cp._windows_lock(handle,runtime)
        runtime.failure=errno.EIO
        with pytest.raises(OSError):
            cp._windows_lock(handle,runtime)
