"""Exercise the service entrypoint without installing or starting a timer."""
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys

from test_tenant_billing import system
from tools import billing_checkpoint as cp
from sqlalchemy import select


import pytest


@pytest.mark.parametrize('command', [[sys.executable, 'tools/billing_preview.py']] +
                         ([['sh','deploy/billing/preview.sh']] if os.name=='posix' else []))
def test_both_previews_and_stale_warning(system, command):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False),
               PX_PYTHON=sys.executable, PX_PAGES='1', PX_LIMIT='3')
    result = subprocess.run(command, env=env, timeout=30,
                            capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.count('"dry_run": true') == 2
    with engine.begin() as tx:
        rows = dict(tx.execute(select(cp.states)).all())
        assert set(rows) == {'renewals/preview', 'cancellations/preview'}
        snapshot = rows['renewals/preview']
        snapshot['recent'][0]['at'] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        tx.execute(cp.states.update().where(cp.states.c.stream == 'renewals/preview').values(snapshot=snapshot))
    assert cp.dashboard(engine, 30).count('تأخر التشغيل') == 1


@pytest.mark.parametrize('portable',[True,False] if os.name=='posix' else [True])
def test_slow_renewal_still_allows_cancellation_preview(system, tmp_path, portable, capsys):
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
    if portable:
        from tools.billing_preview import preview
        def execute(args, **kwargs):
            if '--cancellations' not in args:
                raise subprocess.TimeoutExpired(args, kwargs['timeout'])
            return subprocess.run(args, **kwargs)
        env['PX_QUEUE_SECONDS']='20'
        assert preview(env, execute)==124 and 'renewals' in capsys.readouterr().out
    else:
        result = subprocess.run(['sh', 'deploy/billing/preview.sh'], env=env, timeout=10,
                                capture_output=True, text=True)
        assert result.returncode == 124 and '"queue":"renewals"' in result.stdout
    with engine.connect() as tx:
        assert list(tx.execute(select(cp.states.c.stream)).scalars()) == ['cancellations/preview']
    assert cp.health(engine, 'preview', 30, 120)['queues']['renewals']['alerts'] == ['missing']


@pytest.mark.parametrize('command', [[sys.executable, 'tools/billing_preview.py']] +
                         ([['sh','deploy/billing/preview.sh']] if os.name=='posix' else []))
def test_timer_rejects_unbounded_or_invalid_intervals(command):
    for budget in ['0', '-1', '106', '1d', '1000', '--execute']:
        result = subprocess.run(command,
                                env=dict(os.environ, PX_QUEUE_SECONDS=budget),
                                capture_output=True, text=True, timeout=3)
        assert result.returncode == 2 and 'INVALID_QUEUE_TIMEOUT' in result.stdout


def test_opt_in_schedule_separates_preview_and_execution(system):
    engine=system[0].state.engine
    cp.schema.create_all(engine)
    env=dict(os.environ,DATABASE_URL=engine.url.render_as_string(hide_password=False),
             PX_APPROVED_SCHEDULE='billing',PX_LIMIT='3',PX_PAGES='1')
    command=[sys.executable,'tools/local_schedule.py','--execute','billing']
    for index in range(2):
        result=subprocess.run(command,env=env,timeout=40,capture_output=True,text=True)
        assert result.returncode==0,result.stdout
        assert result.stdout.count('"dry_run": false')==2 and 'outcomes' not in result.stdout
        if index:
            assert result.stdout.count('"deferred": true')==2
    with engine.begin() as tx:
        assert set(dict(tx.execute(select(cp.states)).all()))=={'renewals/execute','cancellations/execute'}


def test_opt_in_queue_scope_and_timeout(capsys):
    from tools.local_schedule import launch
    visited=[]
    def runner(command,**kwargs):
        visited.append(command)
        if len(visited)==1:
            raise subprocess.TimeoutExpired(command,1)
        return subprocess.CompletedProcess(command,0)
    env=dict(DATABASE_URL='local',PX_APPROVED_SCHEDULE='billing')
    assert launch(env,'analytics',runner)==2
    assert launch(dict(env,PX_PAGES='11'),'billing',runner)==2
    assert not visited
    assert launch(env,'billing',runner)==124
    assert len(visited)==2 and '--cancellations' in visited[1]
    assert launch(dict(env,PX_APPROVED_SCHEDULE='analytics'),'analytics',runner)==0
    assert '--summary' in visited[-1] and '--execute' in visited[-1]
    assert launch(env,'workflows',runner)==2
    assert launch(dict(env,PX_APPROVED_SCHEDULE='workflows',PX_PAGES='11'),'workflows',runner)==2
    assert launch(dict(env,PX_APPROVED_SCHEDULE='workflows',PX_PAGES='2',PX_LIMIT='15'),'workflows',runner)==0
    assert any('metadata_workflow_escalation_worker.py' in part for part in visited[-1])
    assert '--execute' in visited[-1] and '--limit=15' in visited[-1] and '--pages=2' in visited[-1]


def test_workflows_escalation_cli_bounds_and_schedule(system):
    import json
    engine = system[0].state.engine
    db_url = engine.url.render_as_string(hide_password=False)
    for bad_args in (['--tenant-limit', '0'], ['--tenant-limit', '101'], ['--pages', '11']):
        bad = subprocess.run(
            [sys.executable, 'tools/metadata_workflow_escalation_worker.py', *bad_args],
            env=dict(os.environ, DATABASE_URL=db_url),
            capture_output=True, text=True, timeout=15,
        )
        assert bad.returncode == 2
    no_db = dict(os.environ)
    no_db.pop('DATABASE_URL', None)
    missing = subprocess.run(
        [sys.executable, 'tools/metadata_workflow_escalation_worker.py'],
        env=no_db, capture_output=True, text=True, timeout=15,
    )
    assert missing.returncode == 2
    preview_run = subprocess.run(
        [sys.executable, 'tools/metadata_workflow_escalation_worker.py', '--limit', '10'],
        env=dict(os.environ, DATABASE_URL=db_url),
        capture_output=True, text=True, timeout=25,
    )
    assert preview_run.returncode == 0, preview_run.stderr
    assert json.loads(preview_run.stdout)['mode'] == 'dry_run'
    scheduled = subprocess.run(
        [sys.executable, 'tools/local_schedule.py', '--execute', 'workflows'],
        env=dict(os.environ, DATABASE_URL=db_url, PX_APPROVED_SCHEDULE='workflows', PX_LIMIT='10', PX_PAGES='1'),
        capture_output=True, text=True, timeout=25,
    )
    assert scheduled.returncode == 0, scheduled.stderr
    assert json.loads(scheduled.stdout)['mode'] == 'execute'

