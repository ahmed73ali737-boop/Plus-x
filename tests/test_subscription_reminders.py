"""Written acceptance coverage; defer execution until combined integration checkpoint."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select, func, update
from test_tenant_billing import system, setup
from app.application import tenant_billing as billing, subscription_reminders as reminders
from app.application.ports import persistence
from app.domain import subscription_reminders as rules
from app.infrastructure.persistence.subscription_reminder_repository import SqlSubscriptionReminders
from app.infrastructure.persistence.subscription_reminder_tables import settings, settings_receipts, events, attempts
from app.infrastructure.persistence.tenant_notification_tables import notifications


def prepare(system, **options):
    from app.api.subscription_reminder_routes import install_subscription_reminder_routes
    from app.application.auth_service import identify_request
    app, admin, owner, other = system
    for table in (settings, settings_receipts, events, attempts):
        table.create(app.state.engine, checkfirst=True)
    if not any(getattr(r, 'path', '') == '/api/account/tenants/{tenant_id}/subscription-reminders' for r in app.routes):
        fallback = next(r for r in app.routes if getattr(r, 'path', '') == '/{path:path}')
        app.routes.remove(fallback)
        install_subscription_reminder_routes(app, app.state.engine, identify_request)
        app.routes.append(fallback)
    tenant, billing_path, body = setup(system)
    assert owner.post(billing_path+'/enroll', json=body).is_success
    path = billing_path.replace('/billing', '/subscription-reminders')
    policy = {**rules.DEFAULT, 'enabled':True, 'renewal_days_before':[1], 'end_days_after':[], 'grace_days_before':[],
              'revision':0, 'request_key':'consent', **options}
    return tenant, path, policy


def run(system, **kwargs):
    return reminders.run_batch(system[0].state.engine, SqlSubscriptionReminders(), **kwargs)


def count(system, table):
    with system[0].state.engine.begin() as tx:
        return tx.scalar(select(func.count()).select_from(table))


def test_settings_owner_csrf_revision_and_lost_ack(system):
    _, _, owner, other = system
    tenant, path, body = prepare(system)
    assert owner.get(path).json()['settings']['enabled'] is False
    assert other.get(path).status_code == 404
    assert other.put(path, json=body).status_code == 404
    assert owner.put(path, json=body, headers={'X-CSRF':'invalid'}).status_code == 403
    assert owner.put(path, json=body).json()['settings']['revision'] == 1
    assert owner.put(path, json=body).json()['replayed'] is True
    assert owner.put(path, json={**body,'request_key':'stale'}).status_code == 409
    assert owner.put(path, json={**body,'revision':1,'request_key':'next','enabled':False}).is_success
    replay = owner.put(path, json=body).json()
    assert replay['applied_revision'] == 1 and replay['settings']['revision'] == 2
    assert not replay['settings']['enabled']
    assert not run(system, dry_run=False)['checked']


def test_dry_run_parallel_retry_settings_revision_do_not_replay(system, monkeypatch):
    app, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path, json=body).is_success
    before = owner.get(path.replace('/subscription-reminders','/billing')).json()
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    notice_count = count(system, notifications)
    assert run(system)['generated'] == 1
    assert count(system, events) == count(system, attempts) == 0
    assert count(system, notifications) == notice_count
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(system, dry_run=False), range(2)))
    assert sum(row['generated'] for row in results) == 1
    assert all(row['errors'] == 0 for row in results)
    assert run(system, dry_run=False)['generated'] == 0
    assert owner.put(path, json={**body,'revision':1,'request_key':'revision2'}).is_success
    assert run(system, dry_run=False)['generated'] == 0
    history = owner.get(path).json()
    assert len(history['events']) == 1 and history['events'][0]['notification_id']
    assert count(system, notifications) == notice_count+1
    after = owner.get(path.replace('/subscription-reminders','/billing')).json()
    for key in ('subscription','invoices'):
        assert after[key] == before[key]


def test_partial_failure_rolls_back_notice_source_and_retries_once(system, monkeypatch):
    _, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path, json=body).is_success
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    original = SqlSubscriptionReminders.add_event
    def fail(*args): raise RuntimeError('injected after inbox insert')
    baseline = count(system, notifications)
    monkeypatch.setattr(SqlSubscriptionReminders,'add_event',fail)
    assert run(system, dry_run=False)['errors'] == 1
    assert count(system, events) == 0 and count(system, notifications) == baseline
    assert owner.get(path).json()['attempts'][0]['code'] == 'REMINDER_GENERATION_FAILED'
    monkeypatch.setattr(SqlSubscriptionReminders,'add_event',original)
    assert run(system, dry_run=False)['generated'] == 1
    assert run(system, dry_run=False)['generated'] == 0


@pytest.mark.parametrize('changed',['ownership','state','membership','inactive'])
def test_live_authority_fence_requires_reconfirmation(system, monkeypatch, changed):
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships, tenant_memberships
    from app.infrastructure.persistence.tables import users
    app, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path,json=body).is_success
    with app.state.engine.begin() as tx:
        uid = SqlSubscriptionReminders().get(tx,tenant)['fence']['owner_id']
        if changed in ('ownership','state'):
            column = 'revision' if changed=='ownership' else 'state_revision'
            tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(**{column:3}))
        elif changed=='membership':
            tx.execute(update(tenant_memberships).where(tenant_memberships.c.tenant_id==tenant).values(joined_at='2026-12-04T00:00:00+00:00'))
        else:
            tx.execute(update(users).where(users.c.id==uid).values(active=0))
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    assert run(system,dry_run=False)['errors'] == 1
    assert count(system,events) == 0
    if changed!='inactive':
        assert owner.get(path).json()['reconfirmation_required']
        assert owner.put(path,json={**body,'revision':1,'request_key':'new-authority'}).is_success
        assert run(system,dry_run=False)['generated'] == 1


def test_personal_optout_is_terminal_and_channels_default_off(system, monkeypatch):
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    app, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path,json=body).is_success
    called=[]
    monkeypatch.setattr(SqlTenantEventChannels,'enqueue_notice',lambda *args:called.append(True))
    pref=path.replace('/subscription-reminders','/notifications/preferences/billing')
    assert owner.put(pref,json={'revision':0,'enabled':False}).is_success
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    assert run(system,dry_run=False)['suppressed_preference'] == 1
    assert owner.put(pref,json={'revision':1,'enabled':True}).is_success
    assert run(system,dry_run=False)['generated'] == 0
    assert not called
    assert owner.put(path,json={**body,'revision':1,'request_key':'second-offset','renewal_days_before':[0,1]}).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert run(system,dry_run=False)['generated'] == 1
    assert not called
    first=owner.get(path+'?limit=1').json()
    second=owner.get(path+'?limit=1&after='+first['next_after']).json()
    assert first['events'][0]['event_key'] != second['events'][0]['event_key']


def test_utc_leap_boundaries_late_policy_and_cancellation():
    contract=dict(status='active',invoice_id='invoice',plan_code='plan',version=1,
                  period_start='2028-02-01T00:00:00Z',period_end='2028-03-01T00:00:00Z',access_policy={'grace_days':3})
    policy={**rules.DEFAULT,'renewal_days_before':[1],'end_days_after':[0],'grace_days_before':[0,1]}
    leap=rules.events(contract,policy,'2028-02-29T00:00:00Z')
    assert len(leap)==1 and leap[0]['due_at']=='2028-02-29T00:00:00+00:00'
    late=rules.events(contract,policy,'2028-03-01T00:00:00Z')
    assert {e['kind']:e['outcome'] for e in late}=={'renewal':'skipped_late','ended':'due'}
    wide=rules.events(contract,{**policy,'max_lateness_hours':48},'2028-03-01T00:00:00Z')
    assert all(e['outcome']=='due' for e in wide)
    assert rules.events(contract,{**policy,'late_policy':'skip','max_lateness_hours':48},'2028-03-01T00:00:00Z')[0]['outcome']=='skipped_late'
    cancelled=rules.events({**contract,'cancellation':{'effective_at':'2028-03-01T00:00:00Z'}},policy,'2028-03-04T00:00:00Z')
    assert {e['kind'] for e in cancelled}=={'ended'}
    assert rules.events({**contract,'status':'pending'},policy,'2028-03-04T00:00:00Z')==[]


def test_worker_process_restart_persists_once(system):
    import json, os, subprocess, sys
    from datetime import datetime, timezone, timedelta
    app, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path,json={**body,'renewal_days_before':[],'end_days_after':[0]}).is_success
    due=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(seconds=10)
    with app.state.engine.begin() as tx:
        current=persistence.tenant_billing.get(tx,tenant)
        persistence.tenant_billing.save(tx,tenant,{**current,'period_start':(due-timedelta(days=31)).isoformat(),'period_end':due.isoformat()})
    env={**os.environ,'DATABASE_URL':app.state.engine.url.render_as_string(hide_password=False)}
    command=[sys.executable,'tools/subscription_reminder_worker.py']
    preview=subprocess.run(command,env=env,capture_output=True,text=True,timeout=30)
    assert preview.returncode==0,preview.stderr
    assert json.loads(preview.stdout)['generated']==1 and count(system,events)==0
    results=[subprocess.run(command+['--execute'],env=env,capture_output=True,text=True,timeout=30) for _ in range(2)]
    assert all(p.returncode==0 for p in results),[(p.stdout,p.stderr) for p in results]
    assert [json.loads(p.stdout)['generated'] for p in results]==[1,0]


def test_explicit_channel_queue_uses_existing_outbox_port_once(system, monkeypatch):
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    _, _, owner, _ = system
    tenant, path, body = prepare(system, queue_channels=True)
    assert owner.put(path,json=body).is_success
    calls=[]
    monkeypatch.setattr(SqlTenantEventChannels,'enqueue_notice',lambda self,tx,notice:calls.append(notice['event_key']))
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    assert run(system,dry_run=False)['generated']==1
    assert run(system,dry_run=False)['generated']==0
    assert len(calls)==1


def test_attempt_storage_failure_rolls_back_effects_and_reports_no_success(system, monkeypatch):
    _, _, owner, _ = system
    tenant, path, body = prepare(system)
    assert owner.put(path,json=body).is_success
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T00:00:00+00:00')
    def fail(*args): raise RuntimeError('attempt write rejected')
    monkeypatch.setattr(SqlSubscriptionReminders,'add_attempt',fail)
    baseline=count(system,notifications)
    result=run(system,dry_run=False)
    assert result['errors']==1 and result['generated']==0
    assert result['outcomes'][0]['code']=='REMINDER_STORAGE_FAILED'
    assert count(system,events)==0 and count(system,notifications)==baseline


def test_runner_locks_actor_before_tenant(system,monkeypatch):
    _,_,owner,_=system
    _,path,body=prepare(system)
    assert owner.put(path,json=body).is_success
    calls=[]
    store=SqlSubscriptionReminders()
    actor_lock=store.lock_actor
    tenant_lock=persistence.tenants.lock_owner
    def actor(tx,uid):
        calls.append('actor')
        return actor_lock(tx,uid)
    def tenant(tx,tid):
        calls.append('tenant')
        return tenant_lock(tx,tid)
    monkeypatch.setattr(store,'lock_actor',actor)
    monkeypatch.setattr(persistence.tenants,'lock_owner',tenant)
    result=reminders.run_batch(system[0].state.engine,store,dry_run=False)
    assert result['errors']==0
    assert calls[:2]==['actor','tenant']


def test_runner_waiting_for_actor_does_not_hold_tenant_postgresql(system,monkeypatch):
    """Owner billing uses actor->tenant; runner must not invert that order."""
    import threading
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    app,_,owner,_=system
    if app.state.engine.dialect.name!='postgresql':pytest.skip('native PostgreSQL lock-order acceptance required')
    tid,path,body=prepare(system)
    assert owner.put(path,json=body).is_success
    store=SqlSubscriptionReminders();started=threading.Event();original=store.lock_actor
    def actor(tx,uid):
        started.set()
        return original(tx,uid)
    monkeypatch.setattr(store,'lock_actor',actor)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with app.state.engine.begin() as tx:
            uid=store.get(tx,tid)['fence']['owner_id']
            persistence.billing_party.lock_users(tx,[uid])
            future=pool.submit(reminders.run_batch,app.state.engine,store,dry_run=False)
            assert started.wait(5)
            assert not future.done()
            # NOWAIT fails if the blocked worker has already locked this tenant.
            assert tx.execute(select(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tid).with_for_update(nowait=True)).first()
        assert future.result(timeout=10)['errors']==0
