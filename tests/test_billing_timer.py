"""Exercise the service entrypoint without installing or starting a timer."""
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys

from test_tenant_billing import system
from tools import billing_checkpoint as cp
from sqlalchemy import select


def test_both_previews_and_stale_warning(system):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False),
               PX_PYTHON=sys.executable, PX_PAGES='1', PX_LIMIT='3')
    result = subprocess.run(['sh', 'deploy/billing/preview.sh'], env=env, timeout=30,
                            capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.count('"dry_run": true') == 2
    with engine.begin() as tx:
        rows = dict(tx.execute(select(cp.states)).all())
        assert set(rows) == {'renewals/preview', 'cancellations/preview'}
        snapshot = rows['renewals/preview']
        snapshot['recent'][0]['at'] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        tx.execute(cp.states.update().where(cp.states.c.stream == 'renewals/preview').values(snapshot=snapshot))
    assert cp.dashboard(engine, 30).count('تأخر التشغيل') == 1


def test_slow_renewal_still_allows_cancellation_preview(system, tmp_path):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    wrapper = tmp_path / 'slow-renewal'
    wrapper.write_text("""#!/bin/sh
case " $* " in
    *" --cancellations "*) exec "$REAL_PYTHON" "$@" ;;
    *) exec sleep 12 ;;
esac
""")
    wrapper.chmod(0o700)
    env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False),
               PX_PYTHON=str(wrapper), REAL_PYTHON=sys.executable, PX_QUEUE_SECONDS='2')
    result = subprocess.run(['sh', 'deploy/billing/preview.sh'], env=env, timeout=10,
                            capture_output=True, text=True)
    assert result.returncode == 124 and '"queue":"renewals"' in result.stdout
    with engine.connect() as tx:
        assert list(tx.execute(select(cp.states.c.stream)).scalars()) == ['cancellations/preview']
    assert cp.health(engine, 'preview', 30, 120)['queues']['renewals']['alerts'] == ['missing']


def test_timer_rejects_unbounded_or_invalid_intervals():
    for budget in ['0', '-1', '106', '1d', '1000', '--execute']:
        result = subprocess.run(['sh', 'deploy/billing/preview.sh'],
                                env=dict(os.environ, PX_QUEUE_SECONDS=budget),
                                capture_output=True, text=True, timeout=3)
        assert result.returncode == 2 and 'INVALID_QUEUE_TIMEOUT' in result.stdout
