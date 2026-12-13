"""Deferred execution: next-boundary plan selection, replacement and worker fences."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_tenant_billing import system
from test_tenant_renewal import prepare
from app.application import tenant_billing as billing, tenant_renewal as renewal
from app.application.ports import persistence
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals


def target(admin,code='next',amount=0,interval='month',limits=None):
    definition={'name':'Next plan','limits':limits or {'users':2,'sites':2,'devices':2},'features':{'reports':True},'price':{'amount_minor':amount,'currency':'KWD','interval':interval}}
    assert admin.put('/api/admin/commercial/plans/'+code,json={'revision':0,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/'+code+'/publish',json={'revision':1}).is_success
    return definition


def proposed(system,amount=0):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    target(admin,amount=amount)
    request={'plan_code':'next','version':1,'revision':1,'request_key':'plan-change','worker_consent':True,'replace_id':None}
    return tenant,path,request,body


def confirmed(owner,path,request):
    response=owner.post(path+'/plan-change/preview',json=request)
    assert response.is_success,response.text
    return {**request,'consent':True,'preview_token':response.json()['preview_token']}


def test_preview_no_early_access_and_worker_concurrent_replay(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    billing_path=path.replace('/renewals','/billing')
    before=owner.get(billing_path).json()
    command=confirmed(owner,path,request)
    result=owner.post(path+'/plan-change',json=command)
    assert result.is_success,result.text
    row=result.json()['renewal']
    assert row['kind']=='plan_change' and row['period_context']['cycle_anchor']=='2026-12-01T00:00:00+00:00'
    assert owner.get(billing_path).json()==before
    assert owner.post(path+'/plan-change',json=command).json()==result.json()
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code==409
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert renewal.run_batch(app.state.engine,SqlTenantRenewals())['outcomes'][0]['code']=='eligible'
    assert owner.get(billing_path).json()['subscription']['revision']==1
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:renewal.run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False),range(2)))
    assert sum(x['applied'] for x in results)==1
    after=owner.get(billing_path).json()
    assert len(after['invoices'])==2 and after['subscription']['plan_code']=='next'
    assert after['subscription']['features']['reports'] is True
    assert after['subscription']['cycle_index']==1
    assert owner.post(path+'/'+row['id']+'/apply',json={}).json()['renewal']['result']['subscription']==after['subscription']


def test_atomic_replacement_of_series_and_changed_preview(system):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    old=owner.post(path,json={**body,'worker_consent':True,'recurrence':{'consent':True,'cycles':2,'amount_cap_minor':0,'late_policy':'reject_expired'}}).json()['renewal']
    assert owner.post(path+'/plan-change/preview',json=request).status_code==409
    request={**request,'replace_id':old['id']}
    command=confirmed(owner,path,request)
    invalid=owner.post(path+'/plan-change',json={**command,'preview_token':'0'*64})
    assert invalid.status_code==409
    assert owner.get(path).json()['renewals'][0]['status']=='scheduled'
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:owner.post(path+'/plan-change',json=command),range(2)))
    assert all(r.is_success for r in results),[r.text for r in results]
    assert results[0].json()==results[1].json()
    new=results[0].json()['renewal']
    rows={x['id']:x for x in owner.get(path).json()['renewals']}
    assert rows[old['id']]['status']=='cancelled' and rows[old['id']]['replaced_by']==new['id']
    assert sum(r['status']=='scheduled' for r in rows.values())==1
    assert owner.post(path+'/'+new['id']+'/cancel',json={}).is_success
    assert all(r['status']=='cancelled' for r in owner.get(path).json()['renewals'])


def test_resource_changes_stale_preview_and_downgrade_rechecks_at_apply(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    command=confirmed(owner,path,request)
    with app.state.engine.begin() as tx:persistence.tenant_billing.reserve(tx,tenant,'sites','site-one')
    assert owner.post(path+'/plan-change',json=command).status_code==409
    command=confirmed(owner,path,request)
    row=owner.post(path+'/plan-change',json=command).json()['renewal']
    with app.state.engine.begin() as tx:
        persistence.tenant_billing.reserve(tx,tenant,'sites','site-two')
        persistence.tenant_billing.reserve(tx,tenant,'sites','site-three')
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    response=owner.post(path+'/'+row['id']+'/apply',json={})
    assert response.status_code==409 and response.json()['detail']=='TENANT_QUOTA_EXCEEDED'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_paid_target_version_is_fixed_without_early_capabilities(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system,amount=4500)
    row=owner.post(path+'/plan-change',json=confirmed(owner,path,request)).json()['renewal']
    draft=admin.get('/api/admin/commercial/plans').json()['plans']
    draft=next(p for p in draft if p['code']=='next')['draft']
    changed={**draft,'price':{**{k:v for k,v in draft['price'].items() if k!='minor_unit_exponent'},'amount_minor':9900}}
    assert admin.put('/api/admin/commercial/plans/next',json={'revision':1,'definition':changed}).is_success
    assert admin.post('/api/admin/commercial/plans/next/publish',json={'revision':2}).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    result=owner.post(path+'/'+row['id']+'/apply',json={}).json()['renewal']['result']
    assert result['invoice']['amount_minor']==4500 and result['invoice']['plan_version']==1
    assert result['subscription']['status']=='pending'
    assert not owner.get(path.replace('/renewals','/billing')).json()['access']['available']


def test_original_month_end_anchor_and_expired_target_period(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    with app.state.engine.begin() as tx:
        current=persistence.tenant_billing.get(tx,tenant)
        current.update(period_start='2027-01-31T00:00:00+00:00',period_end='2027-02-28T00:00:00+00:00')
        persistence.tenant_billing.save(tx,tenant,current)
    monkeypatch.setattr(billing,'now',lambda:'2027-02-01T00:00:00+00:00')
    command=confirmed(owner,path,request)
    row=owner.post(path+'/plan-change',json=command).json()['renewal']
    assert row['request']['period_end']=='2027-03-31T00:00:00+00:00'
    monkeypatch.setattr(billing,'now',lambda:'2027-03-31T00:00:00+00:00')
    response=owner.post(path+'/'+row['id']+'/apply',json={})
    assert response.status_code==409 and response.json()['detail']=='RENEWAL_PERIOD_EXPIRED'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_cancellation_and_revocation_block_plan_change(system,monkeypatch):
    from sqlalchemy import update
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    assert other.post(path+'/plan-change/preview',json=request).status_code==404
    assert owner.post(path+'/plan-change/preview',json=request,headers={'X-CSRF':'wrong'}).status_code==403
    command=confirmed(owner,path,request)
    row=owner.post(path+'/plan-change',json=command).json()['renewal']
    with app.state.engine.begin() as tx:tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(revision=99))
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert owner.post(path+'/'+row['id']+'/apply',json={}).status_code==409
    assert renewal.run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['errors']==1
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_subscription_cancellation_cancels_intent_and_interval_is_explicit(system):
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    target(admin,code='annual',interval='year')
    response=owner.post(path+'/plan-change/preview',json={**request,'plan_code':'annual'})
    assert response.status_code==409 and response.json()['detail']=='PLAN_CHANGE_INTERVAL_MISMATCH'
    row=owner.post(path+'/plan-change',json=confirmed(owner,path,request)).json()['renewal']
    assert owner.post(path.replace('/renewals','/billing')+'/cancel',json={'revision':1,'request_key':'cancel-end','timing':'period_end'}).is_success
    assert next(r for r in owner.get(path).json()['renewals'] if r['id']==row['id'])['status']=='cancelled'
    assert owner.post(path+'/plan-change/preview',json={**request,'revision':2,'replace_id':None}).status_code==409


def test_schedule_vs_due_apply_transaction_rollback(system,monkeypatch):
    from app.application import scheduled_plan_change
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    command=confirmed(owner,path,request)
    with pytest.raises(RuntimeError),app.state.engine.begin() as tx:
        actor={'id':persistence.tenants.lock_owner(tx,tenant)['user_id']}
        scheduled_plan_change.schedule(tx,actor,tenant,command)
        raise RuntimeError('rollback intent')
    assert owner.get(path).json()['renewals']==[]
    row=owner.post(path+'/plan-change',json=command).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    with pytest.raises(RuntimeError),app.state.engine.begin() as tx:
        actor={'id':persistence.tenants.lock_owner(tx,tenant)['user_id']}
        renewal.apply(tx,actor,tenant,row['id'])
        raise RuntimeError('rollback application')
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1
    assert owner.post(path+'/'+row['id']+'/apply',json={}).is_success


def test_party_snapshot_change_requires_fresh_approval(system,monkeypatch):
    from app.application import scheduled_plan_change
    app,admin,owner,other=system
    tenant,path,request,body=proposed(system)
    snapshot={'party_id':'test-party','revision':1,'data':{'name':'Original'}}
    monkeypatch.setattr(scheduled_plan_change,'invoice_snapshot',lambda tx,tid:dict(snapshot))
    command=confirmed(owner,path,request)
    snapshot['revision']=2
    assert owner.post(path+'/plan-change',json=command).status_code==409
    row=owner.post(path+'/plan-change',json=confirmed(owner,path,request)).json()['renewal']
    snapshot['revision']=3
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    response=owner.post(path+'/'+row['id']+'/apply',json={})
    assert response.status_code==409 and response.json()['detail']=='PLAN_CHANGE_PARTY_CHANGED'
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1


def test_plan_change_worker_actor_before_tenant_lock(system,monkeypatch):
    app,_,owner,_=system
    _,path,request,_=proposed(system)
    assert owner.post(path+'/plan-change',json=confirmed(owner,path,request)).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    store=SqlTenantRenewals();calls=[]
    lock_actor=store.lock_actor;lock_tenant=persistence.tenants.lock_owner
    def actor(tx,uid):
        calls.append('actor');return lock_actor(tx,uid)
    def tenant(tx,tid):
        calls.append('tenant');return lock_tenant(tx,tid)
    monkeypatch.setattr(store,'lock_actor',actor)
    monkeypatch.setattr(persistence.tenants,'lock_owner',tenant)
    result=renewal.run_batch(app.state.engine,store,dry_run=False)
    assert calls[:2]==['actor','tenant']
    assert result['applied']==1 and result['errors']==0


def test_plan_change_worker_rechecks_changed_hint(system,monkeypatch):
    app,_,owner,_=system
    tid,path,request,_=proposed(system)
    row=owner.post(path+'/plan-change',json=confirmed(owner,path,request)).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    store=SqlTenantRenewals();original=store.get;calls=0
    def get(tx,tenant_id,ident):
        nonlocal calls
        value=original(tx,tenant_id,ident);calls+=1
        if calls==1:return {**value,'fence':{**value['fence'],'owner_id':'stale-hint-owner'}}
        return value
    monkeypatch.setattr(store,'get',get)
    result=renewal.run_batch(app.state.engine,store,dry_run=False)
    assert result['applied']==0 and result['errors']==1
    assert result['outcomes'][0]['code']=='RENEWAL_AUTHORITY_CHANGED'
    with app.state.engine.begin() as tx:
        assert persistence.tenant_billing.get(tx,tid)['revision']==1
        assert original(tx,tid,row['id'])['status']=='scheduled'


def test_plan_change_worker_waits_for_actor_without_tenant_lock_postgresql(system,monkeypatch):
    import threading
    from sqlalchemy import select
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    app,_,owner,_=system
    if app.state.engine.dialect.name!='postgresql':pytest.skip('native PostgreSQL lock acceptance required')
    tid,path,request,_=proposed(system)
    row=owner.post(path+'/plan-change',json=confirmed(owner,path,request)).json()['renewal']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    store=SqlTenantRenewals();started=threading.Event();original=store.lock_actor
    def actor(tx,uid):
        started.set();return original(tx,uid)
    monkeypatch.setattr(store,'lock_actor',actor)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with app.state.engine.begin() as tx:
            persistence.billing_party.lock_users(tx,[row['fence']['owner_id']])
            future=pool.submit(renewal.run_batch,app.state.engine,store,dry_run=False)
            assert started.wait(5) and not future.done()
            assert tx.execute(select(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tid).with_for_update(nowait=True)).first()
        result=future.result(timeout=10)
        assert result['applied']==1 and result['errors']==0
