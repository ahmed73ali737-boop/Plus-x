"""Prepared acceptance cases; execution deferred to final S0 integration.

PX_BILLING_TEST_DATABASE_URL selects an isolated native PostgreSQL schema through
our existing fixture; absence is SQLite evidence only, never PG evidence.
"""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from app.application import tenant_billing as billing, tenant_usage as service
from app.application.ports import persistence
from app.domain import tenant_usage as rules
from app.domain.errors import DomainError
from tests.test_tenant_billing import system, setup


def configure(system,limits=None):
    app,admin,owner,other=system
    tid,path,body=setup(system)
    definition={'name':'Metered','limits':{'sites':1,'devices':1,'users':2},'features':{},
        'price':{'amount_minor':0,'currency':'KWD','interval':'month'},
        'usage_policy':{'enabled':True,'limits':limits or {'chat_messages':1,'export_jobs':1,'storage_bytes':8}}}
    saved=admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition})
    assert saved.is_success,saved.text
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    body={**body,'version':2}
    response=owner.post(path+'/enroll',json=body)
    assert response.is_success,response.text
    base=path.removesuffix('/billing')
    # Use current ownership row, not immutable creator metadata, for the fixture.
    with app.state.engine.begin() as tx:uid=persistence.tenants.lock_owner(tx,tid)['user_id']
    room=owner.post(base+'/chat/rooms',json={'name':'Quota','participant_ids':[uid],'request_key':uuid4().hex})
    assert room.is_success,room.text
    return tid,base,base+'/chat/rooms/'+room.json()['id'],body,definition


def send(owner,path,key=None):
    return owner.post(path+'/messages',json={'body':'Quota message','request_key':key or uuid4().hex})


def test_message_concurrency_replay_isolation_and_period(system,monkeypatch):
    app,admin,owner,other=system
    tid,base,path,body,_=configure(system)
    assert other.get(base+'/usage').status_code==404
    assert admin.get(base+'/usage').status_code==404
    keys=[uuid4().hex,uuid4().hex]
    with ThreadPoolExecutor(2) as pool:responses=list(pool.map(lambda k:send(owner,path,k),keys))
    assert sorted(r.status_code for r in responses)==[200,409]
    accepted=next(i for i,r in enumerate(responses) if r.is_success)
    assert send(owner,path,keys[accepted]).json()==responses[accepted].json()
    value=owner.get(base+'/usage').json()
    assert value['metrics']['chat_messages']['used']==1
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    renewal={**body,'revision':1,'request_key':'next','period_start':'2027-01-01T00:00:00Z','period_end':'2027-02-01T00:00:00Z'}
    response=owner.post(base+'/billing/renew',json=renewal)
    assert response.is_success,response.text
    assert owner.get(base+'/usage').json()['metrics']['chat_messages']['used']==0
    assert send(owner,path).is_success
    assert owner.get(base+'/usage').json()['metrics']['chat_messages']['used']==1


def test_message_business_failure_rolls_back_and_revocation(system,monkeypatch):
    app,admin,owner,other=system
    tid,base,path,_,_=configure(system)
    original=persistence.tenant_chat.send
    def fail(*args,**kwargs):raise DomainError('CONTROLLED_BUSINESS_FAILURE')
    monkeypatch.setattr(persistence.tenant_chat,'send',fail)
    assert not send(owner,path).is_success
    assert owner.get(base+'/usage').json()['metrics']['chat_messages']['used']==0
    monkeypatch.setattr(persistence.tenant_chat,'send',original)
    assert send(owner,path).is_success
    assert owner.post(base+'/billing/cancel',json={'revision':1,'request_key':'cancel'}).is_success
    assert send(owner,path).json()['detail']=='SUBSCRIPTION_INACTIVE'
    assert owner.get(path).is_success  # Restriction preserves old messages.


def test_same_period_downgrade_keeps_counts_and_snapshot(system):
    app,admin,owner,other=system
    tid,base,path,body,definition=configure(system,{'chat_messages':2,'export_jobs':1,'storage_bytes':8})
    assert send(owner,path).is_success
    definition={**definition,'usage_policy':{'enabled':True,'limits':{'chat_messages':0,'export_jobs':0,'storage_bytes':0}}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':2,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':3}).is_success
    assert owner.get(base+'/usage').json()['metrics']['chat_messages']['limit']==2
    change={**body,'version':3,'revision':1,'request_key':'lower'}
    preview=owner.post(base+'/billing/preview/change',json=change)
    assert preview.is_success,preview.text
    changed=owner.post(base+'/billing/change',json={**change,'preview_token':preview.json()['preview_token']})
    assert changed.is_success,changed.text
    result=owner.get(base+'/usage').json()
    assert result['metrics']['chat_messages']['used']==1
    assert result['metrics']['chat_messages']['over_limit']
    assert result['history'][0]['snapshot']['plan_version']==2
    assert send(owner,path).status_code==409
    assert owner.get(path).is_success


def test_export_reservation_release_consumption_and_cursor(system):
    app,admin,owner,other=system
    tid,base,_,_,_=configure(system)
    def reserve(ident):
        with app.state.engine.begin() as tx:return service.record(tx,tid,'export_jobs',ident,reserved=True)
    with ThreadPoolExecutor(2) as pool:
        def attempt(ident):
            try:reserve(ident);return ident
            except DomainError:return None
        ids=list(pool.map(attempt,['job-one','job-two']))
    winner=next(x for x in ids if x)
    assert len([x for x in ids if x])==1
    reserve(winner)  # Replay cannot consume twice.
    with app.state.engine.begin() as tx:service.finish_export(tx,tid,winner,completed=False)
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==0
    reserve('replacement')
    with app.state.engine.begin() as tx:service.finish_export(tx,tid,'replacement',completed=True)
    with app.state.engine.begin() as tx:service.finish_export(tx,tid,'replacement',completed=False)
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1
    first=owner.get(base+'/usage?limit=1').json()
    second=owner.get(base+'/usage',params={'limit':1,'after':first['next_after']}).json()
    assert first['history'][0]['operation_key']!=second['history'][0]['operation_key']
    assert owner.get(base+'/usage?after=bad').status_code==409


def test_retained_storage_gauge_includes_existing_and_failed_upload(system):
    app,admin,owner,other=system
    tid,base,path,_,_=configure(system)
    message=send(owner,path).json()['id']
    from app.application import tenant_chat_files
    class Artifacts:
        def write(self,data):raise OSError('controlled storage failure')
    with app.state.engine.begin() as tx:
        uid=persistence.tenants.lock_owner(tx,tid)['user_id']
    with pytest.raises(OSError),app.state.engine.begin() as tx:
        tenant_chat_files.upload(tx,{'id':tid},uid,path.rsplit('/',1)[1],message,'a.txt','text/plain',uuid4().hex,b'1234',Artifacts())
    assert owner.get(base+'/usage').json()['metrics']['storage_bytes']['used']==0
    assert owner.get(base+'/usage').json()['history'][-1]['metric']=='chat_messages'
    # Gauge is independent of ledger/period: pre-existing registered files count.
    # Insert metadata from before metering without inventing a usage event.
    with app.state.engine.begin() as tx:
        persistence.tenant_chat_files.add(tx,dict(
            id=uuid4().hex,tenant_id=tid,room_id=path.rsplit('/',1)[1],message_id=message,
            author_id=uid,filename='existing.txt',media_type='text/plain',size=9,sha256='a'*64,
            request_key=uuid4().hex,created_at=billing.now(),storage_key=uuid4().hex+'.blob'))
    with pytest.raises(DomainError,match='STORAGE_BYTES_EXCEEDED'),app.state.engine.begin() as tx:
        service.record(tx,tid,'storage_bytes','new-file',1)
    gauge=owner.get(base+'/usage').json()['metrics']['storage_bytes']
    assert gauge['over_limit'] and gauge['committed']==9 and gauge['reserved']==0 and gauge['remaining']==0


@pytest.mark.parametrize('invalid',[True,-1,1.5,'1',2**53])
def test_usage_policy_rejects_non_integer_and_out_of_range(invalid):
    with pytest.raises(DomainError):rules.policy({'enabled':True,'limits':{'chat_messages':invalid,'export_jobs':None,'storage_bytes':None}})


def test_period_key_ignores_plan_revision_but_not_dates():
    source={'period_start':'2026-12-01T00:00:00+00:00','period_end':'2027-01-01T00:00:00+00:00','version':1}
    assert rules.period(source)==rules.period({**source,'version':99,'revision':101})
    assert rules.period(source)!=rules.period({**source,'period_start':'2027-01-01T00:00:00+00:00','period_end':'2027-02-01T00:00:00+00:00'})


def test_export_job_hooks_failure_retry_and_stale_worker(system,tmp_path):
    import os
    if os.name!='posix':pytest.skip('Real private artifacts require POSIX')
    from app.application import tenant_audit_exports as exports
    from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts
    app,admin,owner,other=system
    tid,base,_,_,_=configure(system)
    with app.state.engine.begin() as tx:
        uid=persistence.tenants.lock_owner(tx,tid)['user_id']
        user=persistence.identity.user(tx,uid)
        first=exports.request(tx,user,tid,{'request_key':'export-one'})
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1
    with pytest.raises(DomainError,match='EXPORT_JOBS_EXCEEDED'),app.state.engine.begin() as tx:
        exports.request(tx,user,tid,{'request_key':'export-two'})
    old=exports.claim(app.state.engine)
    with app.state.engine.begin() as tx:exports.change(tx,user,tid,first['id'],'cancel')
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==0
    with app.state.engine.begin() as tx:exports.change(tx,user,tid,first['id'],'retry')
    live=exports.claim(app.state.engine)
    artifacts=PrivateAuditArtifacts(tmp_path/'usage-artifacts')
    try:
        assert not exports.build(app.state.engine,artifacts,old,heartbeat=False)
        assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1
        class Failure:
            def create(self,job):raise OSError('controlled build failure')
        assert not exports.build(app.state.engine,Failure(),live,heartbeat=False)
        assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==0
        with app.state.engine.begin() as tx:exports.change(tx,user,tid,first['id'],'retry')
        retry=exports.claim(app.state.engine)
        assert exports.build(app.state.engine,artifacts,retry,heartbeat=False)
        value=owner.get(base+'/usage').json()
        assert value['metrics']['export_jobs']['used']==1
        assert next(row for row in value['history'] if row['metric']=='export_jobs')['state']=='consumed'
    finally:artifacts.close()


def test_native_export_claim_and_billing_reader_share_actor_first_lock_order(system,monkeypatch):
    """Force the formerly inverted user/tenant wait; native locks are essential."""
    from threading import Event,local
    from app.application import tenant_audit_exports as exports
    app,admin,owner,other=system
    if app.state.engine.dialect.name!='postgresql':pytest.skip('Native PostgreSQL lock-order evidence required')
    tid,base,_,_,_=configure(system)
    with app.state.engine.begin() as tx:
        uid=persistence.tenants.lock_owner(tx,tid)['user_id']
        user=persistence.identity.user(tx,uid)
        exports.request(tx,user,tid,{'request_key':'lock-order'})
    actor_held,export_attempt=Event(),Event();thread=local()
    lock_users=persistence.billing_party.lock_users;get_user=persistence.identity.user
    def reader_lock(tx,user_ids):
        result=lock_users(tx,user_ids)
        if getattr(thread,'role',None)=='reader':
            actor_held.set()
            assert export_attempt.wait(5),'Export did not reach actor lock'
        return result
    def export_user(tx,user_id,for_update=False):
        if getattr(thread,'role',None)=='export' and for_update:export_attempt.set()
        return get_user(tx,user_id,for_update=for_update)
    monkeypatch.setattr(persistence.billing_party,'lock_users',reader_lock)
    monkeypatch.setattr(persistence.identity,'user',export_user)
    def read():
        thread.role='reader'
        with app.state.engine.begin() as tx:
            tx.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            return billing.status(tx,user,tid)
    def claim():
        thread.role='export'
        return exports.claim(app.state.engine)
    with ThreadPoolExecutor(2) as pool:
        reader=pool.submit(read)
        assert actor_held.wait(5),'Billing reader did not acquire actor'
        worker=pool.submit(claim)
        assert reader.result(timeout=10)['billing_permissions']['manage']
        assert worker.result(timeout=10)['state']=='running'
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1


def test_competing_export_claims_recheck_candidate_under_scope_locks(system):
    from app.application import tenant_audit_exports as exports
    app,admin,owner,other=system
    tid,base,_,_,_=configure(system)
    with app.state.engine.begin() as tx:
        uid=persistence.tenants.lock_owner(tx,tid)['user_id']
        user=persistence.identity.user(tx,uid)
        exports.request(tx,user,tid,{'request_key':'parallel-claim'})
    with ThreadPoolExecutor(2) as pool:claims=list(pool.map(lambda _:exports.claim(app.state.engine),range(2)))
    winners=[job for job in claims if job]
    assert len(winners)==1
    assert winners[0]['attempt']==1
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1


def test_inactive_usage_keeps_last_period_counts_without_allowance(system,monkeypatch):
    app,admin,owner,other=system
    tid,base,path,_,_=configure(system)
    assert send(owner,path).is_success
    with app.state.engine.begin() as tx:service.record(tx,tid,'export_jobs','pending-expiry',reserved=True)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    data=owner.get(base+'/usage').json()
    assert data['service_status']=='expired'
    assert data['service_available'] is False and data['allowance_available'] is False
    assert data['period_source']=='historical'
    assert data['metrics']['chat_messages']['used']==1
    assert data['metrics']['export_jobs']['used']==1
    assert data['metrics']['chat_messages']['limit']==1
    assert data['metrics']['chat_messages']['remaining'] is None
    assert data['metrics']['chat_messages']['reset_at'] is None
    assert send(owner,path).json()['detail']=='SUBSCRIPTION_INACTIVE'


def test_retry_keeps_original_terms_and_appends_new_admission_snapshot(system):
    app,admin,owner,other=system
    tid,base,path,body,definition=configure(system)
    with app.state.engine.begin() as tx:
        first=service.record(tx,tid,'export_jobs','history-job',reserved=True)
        service.finish_export(tx,tid,'history-job',completed=False)
    definition={**definition,'usage_policy':{'enabled':True,'limits':{'chat_messages':2,'export_jobs':3,'storage_bytes':16}}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':2,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':3}).is_success
    change={**body,'version':3,'revision':1,'request_key':'reservation-plan-change'}
    preview=owner.post(base+'/billing/preview/change',json=change)
    assert preview.is_success,preview.text
    assert owner.post(base+'/billing/change',json={**change,'preview_token':preview.json()['preview_token']}).is_success
    with app.state.engine.begin() as tx:
        retry=service.record(tx,tid,'export_jobs','history-job',reserved=True)
        service.finish_export(tx,tid,'history-job',completed=True)
    snapshot=retry['snapshot']
    assert snapshot['plan_version']==first['snapshot']['plan_version']==2
    assert snapshot['limit']==1
    assert snapshot['latest_reservation']['plan_version']==3
    assert snapshot['latest_reservation']['limit']==3
    assert [r['plan_version'] for r in snapshot['reservation_history']]==[2,3]
    with app.state.engine.begin() as tx:replay=service.record(tx,tid,'export_jobs','history-job',reserved=True)
    assert replay['state']=='consumed' and replay['snapshot']==snapshot
    assert owner.get(base+'/usage').json()['metrics']['export_jobs']['used']==1


def test_summary_uses_a_single_instant_and_does_not_reset_expiring_reservations(system,monkeypatch):
    app,_,owner,other=system
    tid,base,path,_,_=configure(system)
    assert send(owner,path).is_success
    with app.state.engine.begin() as tx:
        service.record(tx,tid,'export_jobs','boundary',reserved=True)
    before='2026-12-31T23:59:59.999999+00:00'
    after='2027-01-01T00:00:00+00:00'
    instants=iter([before,after])
    monkeypatch.setattr(billing,'now',lambda:next(instants))
    active=owner.get(base+'/usage').json()
    assert active['as_of']==before and active['service_available'] and active['allowance_available']
    assert active['metrics']['chat_messages']['committed']==1
    assert active['metrics']['export_jobs']['reserved']==1
    assert active['metrics']['export_jobs']['remaining']==0
    expired=owner.get(base+'/usage').json()
    assert expired['as_of']==after and not expired['allowance_available']
    assert expired['metrics']['export_jobs']['reserved']==1
    assert expired['metrics']['export_jobs']['remaining'] is None
    denied=other.get(base+'/usage')
    assert denied.status_code in (403,404) and 'metrics' not in denied.json()


def test_admitted_download_counters_are_separate_from_billing(system):
    engine=system[0].state.engine
    tid,_,_=setup(system)
    with engine.begin() as tx:
        for size in (10,20):
            service.admit_download(tx,tid,'chat',size)
        service.admit_download(tx,tid,'audit_export',55)
        rows=persistence.tenant_usage.download_summary(tx,tid,billing.now()[:10])
        assert [(r['source'],r['bytes_admitted'],r['requests']) for r in rows]==[
            ('audit_export',55,1),('chat',30,2)]
        assert not persistence.tenant_usage.download_summary(tx,'another',billing.now()[:10])


def test_download_interruption_only_counts_accepted_chunks(monkeypatch):
    import asyncio
    import pytest
    from app.api import download_meter as meter
    observed=[]
    monkeypatch.setattr(meter,'finish_download',lambda *args:observed.append(args))
    async def deliver():
        async def chunks():
            yield b'abc'
            yield b'def'
        async def send(msg):
            if msg.get('body')==b'def':
                raise OSError('stream closed')
        response=meter.ExportDownload(None,'ticket',chunks())
        with pytest.raises(Exception) as failure:
            await response({'type':'http','asgi':{'spec_version':'2.4'}},None,send)
        assert type(failure.value).__name__ in ('ClientDisconnect','OSError')
    asyncio.run(deliver())
    assert observed==[(None,'ticket',3,False)]


def test_usage_status_reports_utilization_thresholds():
    from app.domain.tenant_usage import utilization
    assert utilization(False,True,100,0)==('unmetered',None,False)
    assert utilization(True,False,100,50)==('inactive',None,False)
    assert utilization(True,True,None,50)==('unlimited',None,False)
    assert utilization(True,True,100,79)==('ok',79,False)
    assert utilization(True,True,100,80)==('near_limit',80,False)
    assert utilization(True,True,100,100)==('exhausted',100,False)
    assert utilization(True,True,100,125)==('over_limit',125,True)
    assert utilization(True,True,0,0)==('exhausted',100,False)
    assert utilization(True,True,0,1)==('over_limit',100,True)
