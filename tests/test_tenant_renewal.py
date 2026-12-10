"""Owner-consented, single renewal; runs on SQLite or PX_BILLING_TEST_DATABASE_URL."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_tenant_billing import system, setup
from app.application import tenant_billing as billing


def prepare(system):
    from app.api.tenant_renewal_routes import install_tenant_renewal_routes
    from app.infrastructure.persistence.tenant_renewal_tables import renewals
    from app.application.auth_service import identify_request
    app,admin,owner,other=system
    renewals.create(app.state.engine,checkfirst=True)
    if not any(getattr(r,'path',None)=='/api/account/tenants/{tenant_id}/renewals' for r in app.routes):
        fallback=app.routes.pop()
        install_tenant_renewal_routes(app,app.state.engine,identify_request)
        app.routes.append(fallback)
    tenant,path,body=setup(system)
    assert owner.post(path+'/enroll',json=body).is_success
    return tenant,path.replace('/billing','/renewals'),dict(body,revision=1,request_key='schedule',consent=True,period_start='2027-01-01T00:00:00Z',period_end='2027-02-01T00:00:00Z')


def test_due_replay_preserves_contract_and_concurrent_apply(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    assert owner.post(path,json={**body,'consent':False}).status_code==409
    first=owner.post(path,json=body)
    assert first.status_code==200,first.text
    row=first.json()['renewal']
    assert owner.post(path,json=body).json()==first.json()
    assert owner.post(path,json={**body,'request_key':'second'}).status_code==409
    assert owner.get(path.replace('/renewals','/billing')).json()['subscription']['revision']==1
    assert other.get(path).status_code==404
    apply=path+'/'+row['id']+'/apply'
    assert owner.post(apply,json={}).status_code==409
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:owner.post(apply,json={}),range(2)))
    assert all(r.is_success for r in results),[r.text for r in results]
    assert results[0].json()==results[1].json()
    assert results[0].json()['renewal']['result']['subscription']['status']=='active'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==2


@pytest.mark.parametrize('fence',['billing','ownership','membership','lifecycle','closure'])
def test_changed_authority_or_state_fails_closed(system,monkeypatch,fence):
    from sqlalchemy import update
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships,tenant_memberships
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json=body).json()['renewal']
    with app.state.engine.begin() as tx:
        if fence=='billing':
            current=persistence.tenant_billing.get(tx,tenant)
            persistence.tenant_billing.save(tx,tenant,{**current,'revision':2})
        elif fence=='ownership':
            tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(revision=3))
        elif fence=='lifecycle':
            tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(state_revision=3))
        elif fence=='membership':
            tx.execute(update(tenant_memberships).where(tenant_memberships.c.tenant_id==tenant).values(joined_at='2026-12-04T00:00:00+00:00'))
        else:
            persistence.tenant_closure.save(tx,tenant,dict(revision=1,closed_at='2026-12-04T00:00:00+00:00',retain_until='2027-01-04T00:00:00+00:00',retention_days=31,legal_hold=0),False)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code in (403,409)
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_cancel_is_repeat_safe_and_paid_plan_stays_pending(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    first=owner.post(path,json=body).json()['renewal']
    cancel=path+'/'+first['id']+'/cancel'
    assert owner.post(cancel,json={}).json()==owner.post(cancel,json={}).json()
    assert owner.post(path+'/'+first['id']+'/apply',json={}).status_code==409
    definition={'name':'Paid','limits':{'sites':1,'devices':1,'users':2},'features':{},'price':{'amount_minor':123,'currency':'KWD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    row=owner.post(path,json={**body,'request_key':'paid','version':2}).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    applied=owner.post(path+'/'+row['id']+'/apply',json={}).json()['renewal']['result']
    assert applied['subscription']['status']=='pending'
    assert applied['invoice']['amount_minor']==123
    assert applied['invoice']['settlement'] is None


def test_published_choice_and_csrf_and_expired_period(system):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    choice=path+'/plans/pilot/1'
    assert owner.get(choice).json()['plan']['definition']['price']['amount_minor']==0
    assert other.get(choice).status_code==404
    assert owner.get(path+'/plans/pilot/999').status_code==404
    assert owner.post(path,json=body,headers={'X-CSRF':'bad'}).status_code==403
    assert owner.post(path,json={**body,'period_end':'2027-03-01T00:00:00Z'}).status_code==409


def test_forged_billing_receipt_cannot_override_newer_subscription(system,monkeypatch):
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json=body).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    direct=owner.post(path.replace('/renewals','/billing')+'/renew',json={**body,'request_key':'scheduled-renewal:'+row['id']})
    assert direct.is_success
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code==409


def test_closed_then_reopened_tenant_and_cross_tenant_ids(system,monkeypatch):
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json=body).json()['renewal']
    with app.state.engine.begin() as tx:
        persistence.tenant_closure.save(tx,tenant,dict(revision=2,closed_at=None,retain_until=None,retention_days=30,legal_hold=0),False)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code==409
    from uuid import uuid4
    second=owner.post('/api/account/tenants',json={'name':'second','request_key':uuid4().hex}).json()['id']
    assert owner.post('/api/account/tenants/'+second+'/renewals/'+row['id']+'/cancel',json={}).status_code==404


def test_cancel_apply_race_and_transaction_rollback(system,monkeypatch):
    from app.application import tenant_renewal as renewals
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json=body).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    with pytest.raises(RuntimeError),app.state.engine.begin() as tx:
        actor={'id':persistence.tenants.lock_owner(tx,tenant)['user_id']}
        renewals.apply(tx,actor,tenant,row['id'])
        raise RuntimeError('rollback after billing mutation')
    assert owner.get(path).json()['renewals'][0]['status']=='scheduled'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda action:owner.post(path+'/'+row['id']+'/'+action,json={}),['cancel','apply']))
    assert sorted(r.status_code for r in results)==[200,409]
    winner=next(r.json()['renewal']['status'] for r in results if r.status_code==200)
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==(2 if winner=='applied' else 1)


def test_due_boundary_and_concurrent_schedule(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:owner.post(path,json=body),range(2)))
    assert all(r.is_success for r in results)
    assert results[0].json()==results[1].json()
    row=results[0].json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2026-12-31T23:59:59.999999+00:00')
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code==409
    assert owner.post(path,json={**body,'period_end':'2027-03-01T00:00:00Z'}).status_code==409


def test_bounded_history_always_includes_pending_intention(system):
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    current=owner.post(path,json=body).json()['renewal']
    with app.state.engine.begin() as tx:
        for i in range(101):
            SqlTenantRenewals().add(tx,{**current,'id':'z-history-'+str(i),'status':'cancelled','request':{**current['request'],'request_key':'history-'+str(i)}})
    rows=owner.get(path).json()['renewals']
    assert len(rows)==100
    assert rows[0]['id']==current['id']


def test_single_worker_consent_dryrun_concurrency_restart(system,monkeypatch):
    from app.application.tenant_renewal import run_batch
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json={**body,'worker_consent':True}).json()['renewal']
    assert owner.post(path,json=body).status_code==409
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    store=SqlTenantRenewals()
    import json
    from sqlalchemy import select
    from app.infrastructure.persistence.tables import audit
    from app.infrastructure.persistence.tenant_billing_tables import billing_receipts,invoices,subscriptions
    from app.infrastructure.persistence.tenant_notification_tables import notifications,counters
    from app.infrastructure.persistence.tenant_renewal_tables import renewals
    def persisted_effects():
        with app.state.engine.begin() as tx:
            return {table.name:sorted(json.dumps(dict(r),sort_keys=True) for r in tx.execute(select(table)).mappings())
                    for table in (audit,billing_receipts,invoices,subscriptions,notifications,counters,renewals)}
    before=persisted_effects()
    assert run_batch(app.state.engine,store)['outcomes'][0]['code']=='eligible'
    # Full billing preview must leave receipts, audit, notification sequence and
    # command history unchanged, not merely avoid a visible invoice.
    assert persisted_effects()==before
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:run_batch(app.state.engine,store,dry_run=False),range(2)))
    assert sum(r['applied'] for r in results)==1,results
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==0
    saved=owner.get(path).json()['renewals'][0]
    assert saved['request']['period_start']=='2027-01-01T00:00:00+00:00'
    assert len(saved['worker_attempts'])==1
    after=persisted_effects()
    for table in (audit,billing_receipts,notifications):
        assert len(after[table.name])>len(before[table.name])
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==2


@pytest.mark.parametrize('worker,late',[(False,False),(True,True)])
def test_worker_never_infers_consent_or_moves_expired_period(system,monkeypatch,worker,late):
    from app.application.tenant_renewal import run_batch
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    owner.post(path,json={**body,'worker_consent':worker})
    monkeypatch.setattr(billing,'now',lambda:'2027-02-01T00:00:00+00:00' if late else '2027-01-01T00:00:00+00:00')
    result=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)
    assert result['applied']==0
    if late:assert result['outcomes'][0]['code']=='RENEWAL_PERIOD_EXPIRED'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_worker_rolls_back_partial_bill_and_caps_attempts(system,monkeypatch):
    from app.application.tenant_renewal import run_batch
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    owner.post(path,json={**body,'worker_consent':True})
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    original=billing.mutate
    def partial(*args,**kwargs):
        original(*args,**kwargs)
        raise RuntimeError('synthetic interruption after billing writes')
    monkeypatch.setattr(billing,'mutate',partial)
    for _ in range(6):assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==0
    saved=owner.get(path).json()['renewals'][0]
    assert len(saved['worker_attempts'])==5
    assert saved['status']=='scheduled'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


@pytest.mark.parametrize('change',['inactive','owner','closure'])
def test_worker_rechecks_live_authority(system,monkeypatch,change):
    from app.application.tenant_renewal import run_batch
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    from app.infrastructure.persistence.tables import users
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    from app.application.ports import persistence
    from sqlalchemy import update
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    row=owner.post(path,json={**body,'worker_consent':True}).json()['renewal']
    with app.state.engine.begin() as tx:
        if change=='inactive':tx.execute(update(users).where(users.c.id==row['fence']['owner_id']).values(active=0))
        elif change=='owner':tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(revision=99))
        else:persistence.tenant_closure.save(tx,tenant,dict(revision=1,closed_at='2026-12-04T00:00:00+00:00',retain_until='2027-01-04T00:00:00+00:00',retention_days=31,legal_hold=0),False)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    result=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)
    assert result['applied']==0 and result['errors']==1
    with app.state.engine.begin() as tx:assert len(persistence.tenant_billing.invoices(tx,tenant))==1


def test_worker_cli_process_restart_preserves_one_effect(system,monkeypatch):
    import calendar,json,os,subprocess,sys
    from datetime import datetime,timezone,timedelta
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    start=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(seconds=10)
    month=start.month%12+1;year=start.year+(start.month==12)
    end=start.replace(year=year,month=month,day=min(start.day,calendar.monthrange(year,month)[1]))
    with app.state.engine.begin() as tx:
        current=persistence.tenant_billing.get(tx,tenant)
        persistence.tenant_billing.save(tx,tenant,{**current,'period_end':start.isoformat()})
    monkeypatch.setattr(billing,'now',lambda:(start-timedelta(days=1)).isoformat())
    response=owner.post(path,json={**body,'worker_consent':True,'period_start':start.isoformat(),'period_end':end.isoformat()})
    assert response.is_success,response.text
    env={**os.environ,'DATABASE_URL':app.state.engine.url.render_as_string(hide_password=False)}
    command=[sys.executable,'tools/tenant_renewal_worker.py']
    preview=subprocess.run(command,env=env,capture_output=True,text=True,timeout=30)
    assert preview.returncode==0,preview.stderr
    assert json.loads(preview.stdout)['outcomes'][0]['code']=='eligible'
    results=[subprocess.run(command+['--execute'],env=env,capture_output=True,text=True,timeout=30) for _ in range(2)]
    assert all(p.returncode==0 for p in results),[(p.stdout,p.stderr) for p in results]
    assert [json.loads(p.stdout)['applied'] for p in results]==[1,0]
    with app.state.engine.begin() as tx:assert len(persistence.tenant_billing.invoices(tx,tenant))==2


def test_worker_attempt_save_failure_does_not_report_committed_success(system,monkeypatch):
    from app.application.tenant_renewal import run_batch
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    from app.application.ports import persistence
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    owner.post(path,json={**body,'worker_consent':True})
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    class BrokenStore(SqlTenantRenewals):
        def save(self,tx,row):
            if row.get('worker_attempts'):raise RuntimeError('synthetic history storage failure')
            super().save(tx,row)
    result=run_batch(app.state.engine,BrokenStore(),dry_run=False)
    assert result['applied']==0 and result['errors']==1
    assert result['outcomes']==[{'id':owner.get(path).json()['renewals'][0]['id'],'code':'RENEWAL_WORKER_STORAGE_FAILED'}]
    with app.state.engine.begin() as tx:assert len(persistence.tenant_billing.invoices(tx,tenant))==1
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
