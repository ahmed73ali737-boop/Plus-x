"""Private health export, storage faults, and per-stream fault isolation."""
import os
import json
import stat
import pytest

from test_tenant_billing import system
from test_billing_checkpoint import invoke, state
from tools.tenant_renewal_worker import run
from tools import billing_checkpoint as cp


def test_private_atomic_report_and_unhealthy_queue(system, tmp_path, monkeypatch):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    private = tmp_path / 'monitor'
    private.mkdir(mode=0o700)
    report = private / 'billing-health.html'
    first = invoke(engine, '--health', 'preview', '--report-dir', str(private))
    if os.name == 'nt':
        assert first.returncode == 1 and not report.exists()
        assert invoke(engine, '--health', 'preview').returncode == 3
        for cancel in (False, True):
            assert run(engine, durable=True, cancellations=cancel)['scan_complete']
        assert invoke(engine, '--health', 'preview').returncode == 0
        assert invoke(engine, '--dashboard').stdout.count('لا تنبيهات حالية') == 2
        return
    assert first.returncode == 3 and not json.loads(first.stdout)['healthy']
    assert report.read_text().count('لم يُسجّل تشغيل') == 4
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
    run(engine, durable=True)
    run(engine, durable=True, cancellations=True)
    assert cp.health(engine, 'preview', 30, 120, private)['healthy']
    good = report.read_text()
    assert good.count('لا تنبيهات حالية') == 2
    def fail(*args):
        raise OSError('simulated full storage')
    with monkeypatch.context() as patch:
        patch.setattr(cp.os, 'replace', fail)
        with pytest.raises(OSError):
            cp.publish_report(private, 'incomplete')
    assert report.read_text() == good and list(private.iterdir()) == [report]
    private.chmod(0o755)
    with pytest.raises(ValueError):
        cp.publish_report(private, 'unsafe')
    assert report.read_text() == good


def test_one_damaged_queue_preserves_other_health(system, tmp_path):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    run(engine, durable=True)
    run(engine, durable=True, cancellations=True)
    saved = state(engine, 'renewals/preview')
    saved['recent'][0]['at'] = 'MALFORMED_CLOCK'
    with engine.begin() as tx:
        tx.execute(cp.states.update().where(cp.states.c.stream == 'renewals/preview').values(snapshot=saved))
    health = cp.health(engine, 'preview', 30, 120)
    assert not health['healthy'] and health['queues']['renewals']['alerts'] == ['invalid']
    assert not health['queues']['cancellations']['alerts']
    page = cp.dashboard(engine, 30)
    assert 'تعذّر التحقق' in page and 'MALFORMED_CLOCK' not in page
    assert 'لا تنبيهات حالية' in page
    assert invoke(engine, '--resume').returncode == 1
    assert invoke(engine, '--report-dir', str(tmp_path)).returncode == 2


def test_health_service_entrypoint_publishes_from_same_snapshot(system, tmp_path):
    import os
    import subprocess
    import sys

    engine = system[0].state.engine
    cp.schema.create_all(engine)
    private = tmp_path / 'billing'
    private.mkdir(mode=0o700)
    env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False),
               STATE_DIRECTORY=str(private), PX_PYTHON=sys.executable)
    def monitor():
        if os.name == 'nt':
            return invoke(engine, '--health', 'preview')
        return subprocess.run(['sh', 'deploy/billing/health.sh'], env=env, timeout=25,
                              capture_output=True, text=True)
    report = private / 'billing-health.html'
    def content():
        return invoke(engine, '--dashboard').stdout if os.name == 'nt' else report.read_text(encoding='utf-8')
    assert monitor().returncode == 3
    assert content().count('لم يُسجّل تشغيل') == 4
    for cancellations in (False, True):
        assert run(engine, durable=True, cancellations=cancellations)['scan_complete']
    healthy = monitor()
    assert healthy.returncode == 0 and json.loads(healthy.stdout)['healthy']
    assert content().count('المسوح المكتملة <b>1</b>') == 2
    assert state(engine) is None and state(engine, 'cancellations/execute') is None
