"""Period-end cancellation: contract cutoff, reversible intent, bounded materialization."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from test_tenant_billing import system,setup
from app.application import tenant_billing as billing
from app.application.subscription_cancellation import run_batch
from app.application.ports import persistence


def enrolled(system,amount=0):
    tenant,path,body=setup(system,amount)
    app,admin,owner,other=system
    response=owner.post(path+'/enroll',json=body).json()
    if amount:
        invoice=response['invoice']['id']
        response=admin.post('/api/admin/tenants/'+tenant+'/billing/invoices/'+invoice+'/reconcile',json={'request_key':'settle','reference':'bank','amount_minor':amount,'currency':'KWD'}).json()
    return tenant,path,response['subscription'],body


def schedule(owner,path,revision,key='cancel-later'):
    return owner.post(path+'/cancel',json={'revision':revision,'request_key':key,'timing':'period_end'})


def test_cutoff_grace_late_worker_invoice_preservation_and_restart(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system,4200)
    with app.state.engine.begin() as tx:
        current['access_policy']={'grace_days':7}
        persistence.tenant_billing.save(tx,tenant,current)
    invoices=owner.get(path).json()['invoices']
    result=schedule(owner,path,current['revision'])
    assert result.is_success,result.text
    assert schedule(owner,path,current['revision']).json()==result.json()
    assert owner.post(path+'/cancel',json={'revision':current['revision'],'request_key':'cancel-later','timing':'immediate'}).status_code==409
    assert owner.get(path).json()['access']['available']
    assert other.get(path).status_code==404
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    state=owner.get(path).json()
    assert state['effective_status']=='cancelled' and not state['access']['available']
    assert owner.post(path+'/withdraw_cancel',json={'revision':current['revision']+1,'request_key':'late'}).status_code==409
    assert run_batch(app.state.engine)['applied']==1
    assert owner.get(path).json()['subscription'].get('cancellation')
    monkeypatch.setattr(billing,'now',lambda:'2027-01-09T00:00:00+00:00')
    assert run_batch(app.state.engine,dry_run=False)['applied']==1
    assert run_batch(app.state.engine,dry_run=False)['applied']==0
    final=owner.get(path).json()
    assert final['subscription']['status']=='cancelled'
    assert final['subscription']['cancelled_at']=='2027-01-01T00:00:00+00:00'
    assert final['invoices']==invoices
    assert len(owner.get(path+'/history').json()['items'])==4


def test_withdraw_requires_fresh_renewal_consent_and_blocks_plan_change(system,monkeypatch):
    from test_tenant_renewal import prepare
    app,admin,owner,other=system
    tenant,renewal_path,body=prepare(system)
    path='/api/account/tenants/'+tenant+'/billing'
    renewal=owner.post(renewal_path,json={**body,'worker_consent':True})
    assert renewal.is_success,renewal.text
    assert schedule(owner,path,1).is_success
    assert owner.get(renewal_path).json()['renewals'][0]['status']=='cancelled'
    assert owner.post(path+'/change',json={**body,'revision':2,'request_key':'change','period_start':'2026-12-01T00:00:00Z','period_end':'2027-01-01T00:00:00Z'}).status_code==409
    withdraw={'revision':2,'request_key':'withdraw'}
    result=owner.post(path+'/withdraw_cancel',json=withdraw)
    assert result.is_success,result.text
    assert owner.post(path+'/withdraw_cancel',json=withdraw).json()==result.json()
    assert owner.get(renewal_path).json()['renewals'][0]['status']=='cancelled'
    fresh=owner.post(renewal_path,json={**body,'revision':3,'request_key':'fresh','worker_consent':True})
    assert fresh.is_success,fresh.text
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    from app.application.tenant_renewal import run_batch as renew
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    assert renew(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1


def test_schedule_conflict_concurrent_and_withdraw_concurrent(system):
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda n:schedule(owner,path,1,str(n)),range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda n:owner.post(path+'/withdraw_cancel',json={'revision':2,'request_key':'withdraw-'+str(n)}),range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    assert not owner.get(path).json()['subscription'].get('cancellation')


def test_active_period_only_and_default_immediate_unchanged(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system,200)
    assert owner.post(path+'/enroll',json=body).is_success
    assert schedule(owner,path,1).status_code==409
    response=owner.post(path+'/cancel',json={'revision':1,'request_key':'immediate'})
    assert response.is_success and response.json()['subscription']['status']=='cancelled'
    assert owner.get(path).json()['invoices'][0]['status']=='void'


def test_concurrent_workers_apply_once(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    assert schedule(owner,path,1).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:run_batch(app.state.engine,dry_run=False),range(2)))
    assert sum(r['applied'] for r in results)==1
    assert owner.get(path).json()['subscription']['revision']==3


def test_contract_cutoff_survives_owner_revision_and_actor_revocation(system,monkeypatch):
    from sqlalchemy import update
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    from app.infrastructure.persistence.tables import users
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    assert schedule(owner,path,1).is_success
    with app.state.engine.begin() as tx:
        intent=persistence.tenant_billing.get(tx,tenant)['cancellation']
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(revision=99))
        tx.execute(update(users).where(users.c.id==intent['requested_by']).values(active=0))
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    with app.state.engine.begin() as tx:
        assert billing.rules.access_contract(persistence.tenant_billing.get(tx,tenant),billing.now()) is None
    assert run_batch(app.state.engine,dry_run=False)['applied']==1
    with app.state.engine.begin() as tx:
        assert persistence.tenant_billing.get(tx,tenant)['status']=='cancelled'


def test_cancel_and_renew_schedule_race(system):
    from test_tenant_renewal import prepare
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    billing_path=path.replace('/renewals','/billing')
    with ThreadPoolExecutor(2) as pool:
        renewal=pool.submit(lambda:owner.post(path,json={**body,'worker_consent':True}))
        cancelled=pool.submit(lambda:schedule(owner,billing_path,1))
        assert cancelled.result().is_success
        assert renewal.result().status_code in (200,409)
    assert all(row['status']=='cancelled' for row in owner.get(path).json()['renewals'])


def test_worker_cli_dry_run_execute_restart(system,monkeypatch):
    import subprocess,os,sys
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    assert schedule(owner,path,1).is_success
    # Persist a due cutoff without changing host time; production worker uses real UTC.
    with app.state.engine.begin() as tx:
        value=persistence.tenant_billing.get(tx,tenant)
        value['cancellation']['effective_at']='2020-01-01T00:00:00+00:00'
        persistence.tenant_billing.save(tx,tenant,value)
    env={**os.environ,'DATABASE_URL':app.state.engine.url.render_as_string(hide_password=False)}
    import json
    command=[sys.executable,'tools/tenant_renewal_worker.py','--cancellations','--limit','1']
    def invoke(*flags):
        result=subprocess.run(command+list(flags),env=env,text=True,capture_output=True,timeout=30)
        assert result.returncode==0,result.stderr
        return json.loads(result.stdout)
    assert invoke()['applied']==1
    assert owner.get(path).json()['subscription']['status']=='active'
    assert invoke('--execute')['applied']==1
    assert invoke('--execute')['applied']==0


def test_new_owner_can_withdraw_accepted_cutoff_old_owner_cannot(system):
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    tenant_path=path.removesuffix('/billing')
    token=owner.post(tenant_path+'/invitations').json()['token']
    assert other.post('/api/account/tenants/invitations/accept',json={'token':token}).is_success
    with app.state.engine.begin() as tx:
        from sqlalchemy import select
        from app.infrastructure.persistence.tenant_tables import tenant_memberships,tenant_ownerships
        old_id=tx.execute(select(tenant_ownerships.c.user_id).where(tenant_ownerships.c.tenant_id==tenant)).scalar_one()
        target=tx.execute(select(tenant_memberships.c.user_id).where(tenant_memberships.c.tenant_id==tenant,tenant_memberships.c.user_id!=old_id)).scalar_one()
    assert schedule(owner,path,1).is_success
    offer_response=owner.post(tenant_path+'/ownership-transfers',json={'target_user_id':target,'request_key':uuid4().hex})
    assert offer_response.is_success,offer_response.text
    offer=offer_response.json()['transfer']
    assert other.post(tenant_path+'/ownership-transfers/'+offer['id']+'/accept').is_success
    assert other.get(path).json()['subscription']['cancellation']['effective_at']==current['period_end']
    assert owner.post(path+'/withdraw_cancel',json={'revision':2,'request_key':'old-owner'}).status_code==403
    result=other.post(path+'/withdraw_cancel',json={'revision':2,'request_key':'new-owner'})
    assert result.is_success,result.text
    assert not result.json()['subscription'].get('cancellation')


def test_worker_failure_rolls_back_and_retry_preserves_single_receipt(system,monkeypatch):
    from app.domain.errors import Conflict
    app,admin,owner,other=system
    tenant,path,current,body=enrolled(system)
    assert schedule(owner,path,1).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    store=persistence.tenant_billing
    original=store.add_receipt
    def fail_receipt(*args,**kwargs):raise Conflict('TEST_RECEIPT_FAILURE')
    monkeypatch.setattr(store,'add_receipt',fail_receipt)
    result=run_batch(app.state.engine,dry_run=False)
    assert result['errors']==1 and result['applied']==0
    assert owner.get(path).json()['subscription']['status']=='active'
    monkeypatch.setattr(store,'add_receipt',original)
    assert run_batch(app.state.engine,dry_run=False)['applied']==1
    assert run_batch(app.state.engine,dry_run=False)['applied']==0
    assert len(owner.get(path+'/history').json()['items'])==3
