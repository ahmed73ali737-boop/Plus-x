"""Opt-in pytest lab. Never accepts a database URL or controls an existing cluster."""
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tests'))
from test_tenant_billing import system
from test_billing_load import seed
from test_billing_checkpoint import state
from test_recurring_renewal import schedule
from app.application import tenant_billing as billing
from tools import billing_checkpoint as cp
from tools.tenant_renewal_worker import run


@pytest.fixture
def cluster(tmp_path, monkeypatch):
    binaries = Path(os.environ['PX_LAB_PGBIN']).resolve()
    data = tmp_path / 'isolated-cluster'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    subprocess.run([binaries / 'initdb', '-D', data, '-A', 'trust', '-U', 'lab'],
                   stdout=subprocess.DEVNULL, check=True)
    def control(action, mode='fast'):
        command = [binaries / 'pg_ctl', '-D', data, '-w', '-t', '30']
        if action == 'start':
            command += ['-l', tmp_path / 'isolated.log', '-o',
                        f"-p {port} -c unix_socket_directories='' -h 127.0.0.1"]
        else:
            command += ['-m', mode]
        subprocess.run([*command, action], check=True, timeout=40)
    control('start')
    try:
        monkeypatch.setenv('PX_BILLING_TEST_DATABASE_URL',
                           f'postgresql+psycopg://lab@127.0.0.1:{port}/postgres')
        yield control
    finally:
        if (data / 'postmaster.pid').exists():
            control('stop')


def test_database_crash_before_page_commit(cluster, request, monkeypatch):
    fixture = request.getfixturevalue('system')
    app, _, owner, _ = fixture
    engine = app.state.engine
    cp.schema.create_all(engine)
    path, _, row = schedule(fixture)
    seed(engine, row, 1)
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    def step():
        return run(engine, durable=True, execute=True, limit=1)
    assert step()['next_after'] == '!load-00000'
    original = cp.record
    interrupted = []
    def crash(connection, stream, previous, cursor, result):
        original(connection, stream, previous, cursor, result)
        assert result['applied'] == 1
        cluster('stop', 'immediate')
        interrupted.append(True)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(cp, 'record', crash)
            assert step()['errors'] == 1
    finally:
        if interrupted:
            cluster('start')
    assert interrupted and state(engine)['after'] == '!load-00000'
    invoices = lambda: owner.get(path.replace('/renewals', '/billing')).json()['invoices']
    assert len(invoices()) == 1
    assert step()['applied'] == 1
    assert not step()['applied'] and not step()['applied']
    assert state(engine)['receipts'] == 1 and len(invoices()) == 2
