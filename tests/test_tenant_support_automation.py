"""Opt-in escalation must not outlive consent or repeat a deadline."""
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_tenant_support import app, actors, space, join
from test_tenant_support_policy import create_ticket


def settings(owner,url,**changes):
    return {**dict(enabled=True,delay_minutes=0,assignee_id=None,revision=0,request_key=uuid4().hex,
                  consent_token=owner.get(url).json()['automation'].get('consent_token')),**changes}


def run(owner,url):
    revision=owner.get(url).json()['automation']['revision']
    return owner.post(url+'/run',json={'revision':revision,'request_key':uuid4().hex})


def setup(owner):
    path=space(owner)
    return path,path+'/support-policy/automation'


def overdue(owner,path):
    ident=create_ticket(owner,path)
    owner.patch(path+'/support/'+ident,json={'revision':1,'due_at':'2020-01-01T00:00:00Z'}).raise_for_status()
    return ident


def test_settings_owner_cas_retry_and_validation(actors):
    (other,_),(owner,_),(member,_),_=actors
    path,url=setup(owner);join(owner,member,path)
    result=owner.get(url)
    assert result.status_code==200,result.text
    assert result.json()['automation']['state']=='disabled'
    assert member.get(url).status_code==403
    assert other.get(url).status_code==404
    body=settings(owner,url)
    assert owner.put(url,json=body,headers={'X-CSRF':'bad'}).status_code==403
    saved=owner.put(url,json=body);assert saved.status_code==200,saved.text
    assert saved.json()['automation']['revision']==1
    assert owner.put(url,json=body).json()==saved.json()
    assert owner.put(url,json={**body,'delay_minutes':1}).status_code==409
    assert owner.put(url,json={**body,'request_key':uuid4().hex}).status_code==409
    for change in ({'enabled':1},{'delay_minutes':True},{'delay_minutes':-1},{'delay_minutes':10081},{'revision':True}):
        assert owner.put(url,json={**body,'revision':1,'request_key':uuid4().hex,**change}).status_code==422


def test_preview_execution_and_same_deadline_receipt(actors):
    _,(owner,_),_,_=actors
    path,url=setup(owner);ident=overdue(owner,path);ticket=path+'/support/'+ident
    assert run(owner,url).json()['processed']==0
    owner.put(url,json=settings(owner,url)).raise_for_status()
    preview=owner.post(url+'/preview',json={});assert preview.status_code==200,preview.text
    assert [r['id'] for r in preview.json()['tickets']]==[ident]
    assert owner.get(ticket).json()['ticket']['revision']==2
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:run(owner,url),range(2)))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    assert sum(r.json()['processed'] for r in results)==1
    detail=owner.get(ticket).json()
    assert detail['ticket']['priority']=='urgent' and detail['ticket']['revision']==3
    owner.patch(ticket,json={'revision':3,'priority':'normal'}).raise_for_status()
    assert run(owner,url).json()['processed']==0
    owner.patch(ticket,json={'revision':4,'due_at':'2020-01-02T00:00:00Z'}).raise_for_status()
    assert run(owner,url).json()['processed']==1


def test_assignee_generation_and_preserved_assignment(actors):
    _,(owner,_),(member,mid),_=actors
    path,url=setup(owner);join(owner,member,path);ident=overdue(owner,path)
    body={**settings(owner,url),'assignee_id':mid}
    owner.put(url,json=body).raise_for_status()
    owner.delete(path+'/members/'+mid).raise_for_status();join(owner,member,path)
    assert owner.get(url).json()['automation']['state']=='assignee_changed'
    assert run(owner,url).json()['processed']==0
    # Retry cannot grant a fresh membership generation.
    owner.put(url,json=body).raise_for_status()
    assert owner.get(url).json()['automation']['state']=='assignee_changed'
    owner.put(url,json={**settings(owner,url),'revision':1}).raise_for_status()
    owner.patch(path+'/support/'+ident,json={'revision':2,'assignee_id':mid}).raise_for_status()
    owner.delete(path+'/members/'+mid).raise_for_status();join(owner,member,path)
    assert run(owner,url).json()['processed']==1
    assert member.get(path+'/support/'+ident).status_code==404


def test_owner_roundtrip_invalidates_consent(actors):
    _,(owner,oid),(member,mid),_=actors
    path,url=setup(owner);join(owner,member,path);overdue(owner,path)
    body=settings(owner,url);owner.put(url,json=body).raise_for_status()
    for source,target,uid in ((owner,member,mid),(member,owner,oid)):
        offer=source.post(path+'/ownership-transfers',json={'target_user_id':uid,'request_key':uuid4().hex}).json()['transfer']
        target.post(path+'/ownership-transfers/'+offer['id']+'/accept').raise_for_status()
    assert owner.get(url).json()['automation']['state']=='authority_changed'
    owner.put(url,json=body).raise_for_status()
    assert run(owner,url).json()['processed']==0
    owner.put(url,json={**settings(owner,url),'revision':1}).raise_for_status()
    assert run(owner,url).json()['processed']==1


def test_worker_is_finite_fair_and_rotates_stale_consent(actors,app):
    from app.application import tenant_support_automation as service
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation
    assert callable(getattr(service,'run_batch',None)), 'Finite batch entry point is missing'
    _,(owner,_),_,_=actors
    paths=[setup(owner) for _ in range(3)]
    for path,url in paths:
        overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    store=SqlTenantSupportAutomation()
    for _ in range(3):
        result=service.run_batch(app.state.engine,store,tenant_limit=1)
        assert result=={'checked':1,'processed':1,'errors':0}
    assert service.run_batch(app.state.engine,store)['processed']==0
    for limit in (0,101,True,'1'):
        with pytest.raises(Exception,match='SUPPORT_AUTOMATION_LIMIT_INVALID'):
            service.run_batch(app.state.engine,store,tenant_limit=limit)


def test_delay_boundary_closed_urgent_and_no_deadline(actors,app,monkeypatch):
    from app.application import tenant_support_automation as service
    _,(owner,_),_,_=actors
    path,url=setup(owner)
    ident=overdue(owner,path)
    no_due=create_ticket(owner,path)
    closed=overdue(owner,path);urgent=overdue(owner,path)
    owner.patch(path+'/support/'+closed,json={'revision':2,'state':'closed'}).raise_for_status()
    owner.patch(path+'/support/'+urgent,json={'revision':2,'priority':'urgent'}).raise_for_status()
    owner.put(url,json={**settings(owner,url),'delay_minutes':60}).raise_for_status()
    monkeypatch.setattr(service,'utc_timestamp',lambda:'2020-01-01T01:00:00.000000+00:00')
    assert owner.post(url+'/preview',json={}).json()['tickets']==[]
    monkeypatch.setattr(service,'utc_timestamp',lambda:'2020-01-01T01:00:00.000001+00:00')
    assert [t['id'] for t in owner.post(url+'/preview',json={}).json()['tickets']]==[ident]
    assert owner.get(path+'/support/'+no_due).json()['ticket']['due_at'] is None


def test_transaction_rolls_back_triage_and_receipts_on_storage_error(actors,app,monkeypatch):
    from app.application import tenant_support_automation as service
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation,receipts
    from sqlalchemy import select,func
    _,(owner,_),_,_=actors
    path,url=setup(owner);ident=overdue(owner,path)
    owner.put(url,json=settings(owner,url)).raise_for_status()
    store=SqlTenantSupportAutomation()
    def broken(*args,**kwargs):raise RuntimeError('simulated receipt write failure')
    monkeypatch.setattr(store,'escalated',broken)
    with pytest.raises(RuntimeError,match='receipt write'):
        with app.state.engine.begin() as tx:service.check(tx,store,path.split('/')[-1])
    detail=owner.get(path+'/support/'+ident).json()
    assert detail['ticket']['priority']=='normal' and len(detail['recent_transitions'])==2
    with app.state.engine.begin() as tx:
        assert tx.execute(select(func.count()).select_from(receipts)).scalar_one()==0
    assert owner.get(url).json()['automation']['last_checked_at'] is None


def test_worker_rechecks_closure_and_inactive_owner(actors,app):
    from app.application import tenant_support_automation as service
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation
    from app.infrastructure.persistence.tables import users
    from sqlalchemy import update
    _,(owner,oid),_,_=actors
    path,url=setup(owner);overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    owner.post(path+'/closure',json={'revision':0,'retention_days':30}).raise_for_status()
    store=SqlTenantSupportAutomation()
    with app.state.engine.begin() as tx:
        result=service.check(tx,store,path.split('/')[-1])
        assert result['state']=='tenant_inactive' and result['processed']==0
    other,other_url=setup(owner);overdue(owner,other);owner.put(other_url,json=settings(owner,other_url)).raise_for_status()
    with app.state.engine.begin() as tx:tx.execute(update(users).where(users.c.id==oid).values(active=0))
    with app.state.engine.begin() as tx:
        result=service.check(tx,store,other.split('/')[-1])
        assert result['state']=='authority_changed' and result['processed']==0


def test_automation_migration_replay_and_metadata(actors,app):
    from pathlib import Path
    from sqlalchemy import inspect
    from app.infrastructure.persistence.tenant_support_automation_repository import configs,receipts
    # Populated pre-047 schema, not a no-op over metadata-created new tables.
    space(actors[1][0])
    with app.state.engine.begin() as tx:
        receipts.drop(tx);configs.drop(tx)
        for _ in range(2):
            for statement in Path('ops/047_tenant_support_automation.sql').read_text().split(';'):
                if statement.strip():tx.exec_driver_sql(statement)
        for table in (configs,receipts):
            assert [(c['name'],str(c['type']),c['nullable']) for c in inspect(tx).get_columns(table.name)]==[
                (c.name,str(c.type),c.nullable) for c in table.columns]


def test_failed_tenant_does_not_starve_queue_or_claim_success(actors,app,monkeypatch):
    from app.application import tenant_support_automation as service
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation
    _,(owner,_),_,_=actors
    paths=[setup(owner) for _ in range(2)]
    for path,url in paths:
        overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    store=SqlTenantSupportAutomation()
    with app.state.engine.begin() as tx:first=store.pending(tx,1)[0]
    original=store.escalated
    def fail_one(tx,tenant_id,*args):
        if tenant_id==first:raise RuntimeError('simulated unavailable receipt write')
        return original(tx,tenant_id,*args)
    monkeypatch.setattr(store,'escalated',fail_one)
    assert service.run_batch(app.state.engine,store,1)=={'checked':0,'processed':0,'errors':1}
    assert service.run_batch(app.state.engine,store,1)=={'checked':1,'processed':1,'errors':0}
    result=owner.get('/api/account/tenants/'+first+'/support-policy/automation').json()['automation']
    assert result['last_checked_at'] is None and result['last_error'] is True


def test_batch_caps_twenty_and_configured_assignee_receives_access(actors,app):
    _,(owner,_),(member,mid),_=actors
    path,url=setup(owner);join(owner,member,path)
    ids=[overdue(owner,path) for _ in range(21)]
    owner.put(url,json={**settings(owner,url),'assignee_id':mid}).raise_for_status()
    assert len(owner.post(url+'/preview',json={}).json()['tickets'])==20
    assert run(owner,url).json()['processed']==20
    assert run(owner,url).json()['processed']==1
    detail=member.get(path+'/support/'+ids[0]);assert detail.status_code==200,detail.text
    assert detail.json()['ticket']['assignee_id']==mid


def test_delayed_first_save_cannot_approve_unseen_owner_or_member_generation(actors):
    _,(owner,oid),(member,mid),_=actors
    path,url=setup(owner);join(owner,member,path)
    stale={**settings(owner,url),'assignee_id':mid,'consent_token':owner.get(url).json()['automation'].get('consent_token')}
    for source,target,uid in ((owner,member,mid),(member,owner,oid)):
        offer=source.post(path+'/ownership-transfers',json={'target_user_id':uid,'request_key':uuid4().hex}).json()['transfer']
        target.post(path+'/ownership-transfers/'+offer['id']+'/accept').raise_for_status()
    assert owner.put(url,json=stale).status_code==409
    stale['consent_token']=owner.get(url).json()['automation'].get('consent_token')
    owner.delete(path+'/members/'+mid).raise_for_status();join(owner,member,path)
    assert owner.put(url,json=stale).status_code==409


def test_manual_check_receipt_and_revision_prevent_hidden_second_batch(actors):
    _,(owner,_),_,_=actors
    path,url=setup(owner)
    for _ in range(21):overdue(owner,path)
    owner.put(url,json=settings(owner,url)).raise_for_status()
    request={'revision':1,'request_key':uuid4().hex}
    first=owner.post(url+'/run',json=request);first.raise_for_status()
    assert first.json()['processed']==20
    assert owner.post(url+'/run',json=request).json()==first.json()
    assert len(owner.post(url+'/preview',json={}).json()['tickets'])==1
    owner.put(url,json={**settings(owner,url),'revision':1,'delay_minutes':1}).raise_for_status()
    assert owner.post(url+'/run',json={'revision':1,'request_key':uuid4().hex}).status_code==409


def test_manual_failure_is_visible_and_rolls_back(actors,app,monkeypatch):
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation
    _,(owner,_),_,_=actors
    path,url=setup(owner);ident=overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    def broken(*args,**kwargs):raise RuntimeError('simulated write failure')
    monkeypatch.setattr(SqlTenantSupportAutomation,'escalated',broken)
    # TestClient raises unhandled exceptions; public failure must be a stable safe response.
    response=owner.post(url+'/run',json={'revision':1,'request_key':uuid4().hex})
    assert response.status_code==503,response.text
    assert owner.get(url).json()['automation']['last_error'] is True
    assert owner.get(path+'/support/'+ident).json()['ticket']['revision']==2


@pytest.mark.parametrize('following', ['save','check'])
def test_failure_marker_cannot_overwrite_a_following_save_or_check(actors,app,monkeypatch,following):
    from threading import Event
    from app.application import tenant_support_automation as service
    from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation
    _,(owner,_),_,_=actors
    path,url=setup(owner);overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    store=SqlTenantSupportAutomation();entered=Event();release=Event()
    original=store.failed
    def broken(*args,**kwargs):raise RuntimeError('simulated receipt write failure')
    def marker(*args,**kwargs):
        entered.set()
        assert release.wait(10)
        original(*args,**kwargs)
    monkeypatch.setattr(store,'escalated',broken);monkeypatch.setattr(store,'failed',marker)
    body=settings(owner,url,revision=1,enabled=False)
    with ThreadPoolExecutor(2) as pool:
        failed=pool.submit(service.run_batch,app.state.engine,store,1)
        assert entered.wait(10)
        next_result=pool.submit(lambda:owner.put(url,json=body) if following=='save' else run(owner,url))
        release.set()
        assert failed.result(timeout=10)=={'checked':0,'processed':0,'errors':1}
        response=next_result.result(timeout=10);response.raise_for_status()
    current=owner.get(url).json()['automation']
    assert current['last_error'] is False
    if following=='save':assert current['enabled'] is False and current['last_checked_at'] is None
    else:assert current['last_processed']==1


def test_cli_finite_execution_and_argument_bounds(actors,app):
    import os,subprocess,sys,json
    _,(owner,_),_,_=actors
    path,url=setup(owner);overdue(owner,path);owner.put(url,json=settings(owner,url)).raise_for_status()
    env={**os.environ,'DATABASE_URL':app.state.engine.url.render_as_string(hide_password=False)}
    cmd=[sys.executable,'tools/tenant_support_automation_worker.py']
    result=subprocess.run(cmd+['--tenant-limit','1'],env=env,capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)=={'checked':1,'processed':1,'errors':0}
    for args in (['--tenant-limit','0'],['--tenant-limit','101'],['--loop']):
        result=subprocess.run(cmd+args,env=env,capture_output=True,text=True,timeout=20)
        assert result.returncode==2
