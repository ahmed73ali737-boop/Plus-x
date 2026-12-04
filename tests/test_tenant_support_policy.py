from datetime import datetime
from uuid import uuid4

import pytest
from app.domain.errors import InvalidInput
from test_tenant_support import app, actors, space, join


def policy(**changes):
    return dict(timezone='UTC', week=[[540,1020]]*5+[None,None],
                minutes={'low':2400,'normal':480,'high':120,'urgent':60}, **changes)


def test_calendar_weekend_and_dst():
    from app.domain.tenant_support_policy import validate, deadline
    p=validate(policy())
    assert deadline(p,'2026-12-04T16:30:00+00:00','urgent')=='2026-12-07T09:30:00.000000+00:00'
    p=validate({**policy(),'timezone':'America/New_York','week':[None]*6+[[60,240]]})
    assert deadline(p,'2026-03-08T06:30:00+00:00','urgent')=='2026-03-08T07:30:00.000000+00:00'
    assert deadline(p,'2026-11-01T05:30:00+00:00','urgent')=='2026-11-01T06:30:00.000000+00:00'
    with pytest.raises(InvalidInput): validate({**policy(),'week':[None]*7})
    with pytest.raises(InvalidInput): validate({**policy(),'timezone':'Not/AZone'})


@pytest.fixture
def policy_actors(app, actors):
    from app.api.tenant_support_policy_routes import install_tenant_support_policy_routes
    from app.application.auth_service import identify_request
    from app.infrastructure.persistence.tenant_support_policy_repository import policies, operations
    policies.create(app.state.engine,checkfirst=True)
    operations.create(app.state.engine,checkfirst=True)
    count=len(app.router.routes)
    install_tenant_support_policy_routes(app,app.state.engine,identify_request)
    app.router.routes[:]=app.router.routes[count:]+app.router.routes[:count]
    return actors


def test_policy_cas_preview_apply_and_escalation(policy_actors):
    (_, _),(owner,_),(member,mid),(agent,aid)=policy_actors
    path=space(owner); join(owner,member,path); join(owner,agent,path)
    url=path+'/support-policy'
    assert member.get(url).status_code==403
    assert owner.get(url).json()['policy']['revision']==0
    body={**policy(),'revision':0,'request_key':uuid4().hex}
    saved=owner.put(url,json=body); assert saved.status_code==200,saved.text
    assert owner.put(url,json=body).json()==saved.json()
    assert owner.put(url,json={**body,'timezone':'Asia/Riyadh'}).status_code==409
    assert owner.put(url,json={**body,'request_key':uuid4().hex}).status_code==409
    ticket=member.post(path+'/support',json=dict(kind='request',subject='Calendar',body='Help',request_key=uuid4().hex)).json()['id']
    op={'policy_revision':1,'tickets':[{'id':ticket,'revision':1}]}
    preview=owner.post(url+'/preview',json=op); assert preview.status_code==200,preview.text
    due=preview.json()['tickets'][0]['due_at']
    assert owner.get(path+'/support/'+ticket).json()['ticket']['due_at'] is None
    apply={**op,'request_key':uuid4().hex}
    applied=owner.post(url+'/apply',json=apply); assert applied.status_code==200,applied.text
    assert applied.json()['tickets'][0]['due_at']==due
    assert owner.post(url+'/apply',json=apply).json()==applied.json()
    assert owner.post(url+'/apply',json={**apply,'request_key':uuid4().hex}).status_code==409
    assert owner.post(url+'/escalate',json={'policy_revision':1,'tickets':[{'id':ticket,'revision':2}],'request_key':uuid4().hex}).status_code==409
    owner.patch(path+'/support/'+ticket,json={'revision':2,'due_at':'2020-01-01T00:00:00Z','assignee_id':aid}).raise_for_status()
    owner.delete(path+'/members/'+aid).raise_for_status()
    escal={'policy_revision':1,'tickets':[{'id':ticket,'revision':3}],'request_key':uuid4().hex}
    result=owner.post(url+'/escalate',json=escal); assert result.status_code==200,result.text
    assert result.json()['tickets'][0]['priority']=='urgent'
    # No assignment field is sent to triage: membership stamps cannot revive old access.
    join(owner,agent,path)
    assert agent.get(path+'/support/'+ticket).status_code==404
    assert owner.post(url+'/escalate',json=escal).json()==result.json()
    owner.patch(path+'/support/'+ticket,json={'revision':4,'state':'closed'}).raise_for_status()
    assert owner.post(url+'/preview',json={'policy_revision':1,'tickets':[{'id':ticket,'revision':5}]}).status_code==409


def create_ticket(client,path):
    response=client.post(path+'/support',json=dict(kind='request',subject='Policy fence',body='Help',request_key=uuid4().hex))
    response.raise_for_status()
    return response.json()['id']


def test_policy_atomic_batches_authority_and_state_fences(policy_actors):
    (other,_),(owner,_),(member,mid),(agent,aid)=policy_actors
    path=space(owner); another=space(other); join(owner,member,path)
    url=path+'/support-policy'
    one=create_ticket(member,path); two=create_ticket(owner,path); foreign=create_ticket(other,another)
    body={'policy_revision':0,'tickets':[{'id':one,'revision':1},{'id':two,'revision':999}],'request_key':uuid4().hex}
    assert member.post(url+'/preview',json=body).status_code==403
    assert owner.post(url+'/apply',json=body,headers={'X-CSRF':'invalid'}).status_code==403
    assert owner.post(url+'/apply',json=body).status_code==409
    assert owner.get(path+'/support/'+one).json()['ticket']['revision']==1
    assert owner.post(url+'/preview',json={**body,'tickets':[{'id':foreign,'revision':1}]}).status_code==404
    for items in ([],[{'id':one,'revision':1}]*2,[{'id':str(i),'revision':1} for i in range(21)]):
        assert owner.post(url+'/preview',json={**body,'tickets':items}).status_code==422
    valid={**body,'tickets':[{'id':one,'revision':1}]}
    owner.put(url,json={**policy(),'revision':0,'request_key':uuid4().hex}).raise_for_status()
    assert owner.post(url+'/apply',json=valid).status_code==409
    valid['policy_revision']=1
    # No assignment mutation succeeds if even one target is not overdue.
    owner.patch(path+'/support/'+one,json={'revision':1,'due_at':'2020-01-01T00:00:00Z'}).raise_for_status()
    escalation={'policy_revision':1,'tickets':[{'id':one,'revision':2},{'id':two,'revision':1}], 'request_key':uuid4().hex}
    assert owner.post(url+'/escalate',json=escalation).status_code==409
    assert owner.get(path+'/support/'+one).json()['ticket']['priority']=='normal'
    escalation['tickets']=escalation['tickets'][:1]
    assert owner.post(url+'/escalate',json={**escalation,'assignee_id':aid}).status_code==404
    result=owner.post(url+'/escalate',json=escalation); result.raise_for_status()
    owner.post(path+'/closure',json={'revision':0,'retention_days':30}).raise_for_status()
    assert owner.post(url+'/escalate',json=escalation).status_code==403
    assert owner.post(url+'/preview',json=valid).status_code==403
    assert owner.put(url,json={**policy(),'revision':1,'request_key':uuid4().hex}).status_code==403


def test_policy_concurrent_retry_single_revision(policy_actors):
    from concurrent.futures import ThreadPoolExecutor
    (_, _),(owner,_),(member,mid),_=policy_actors
    path=space(owner);url=path+'/support-policy'
    body={**policy(),'revision':0,'request_key':uuid4().hex}
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:owner.put(url,json=body),range(2)))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    assert results[0].json()==results[1].json()
    assert owner.get(url).json()['policy']['revision']==1
    ticket=create_ticket(owner,path)
    apply={'policy_revision':1,'tickets':[{'id':ticket,'revision':1}],'request_key':uuid4().hex}
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:owner.post(url+'/apply',json=apply),range(2)))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    assert results[0].json()==results[1].json()
    detail=owner.get(path+'/support/'+ticket).json()
    assert detail['ticket']['revision']==2 and len(detail['recent_transitions'])==2


@pytest.mark.parametrize('change',[
    {'week':[[100,99]]+[None]*6}, {'week':[[0,True]]+[None]*6},
    {'minutes':{'low':2401,'normal':480,'high':120,'urgent':60}},
    {'minutes':{'low':1,'normal':480,'high':120,'urgent':60}},
    {'minutes':{'low':2400,'normal':480,'high':120,'urgent':True}},
])
def test_calendar_rejects_invalid_config(change):
    from app.domain.tenant_support_policy import validate
    with pytest.raises(InvalidInput): validate({**policy(),**change})


def test_old_owner_replay_denied_after_transfer_and_rejoin(policy_actors):
    (_, _),(owner,oid),(member,mid),_=policy_actors
    path=space(owner);join(owner,member,path);url=path+'/support-policy'
    body={**policy(),'revision':0,'request_key':uuid4().hex}
    owner.put(url,json=body).raise_for_status()
    offer=owner.post(path+'/ownership-transfers',json={'target_user_id':mid,'request_key':uuid4().hex}).json()['transfer']
    member.post(path+'/ownership-transfers/'+offer['id']+'/accept').raise_for_status()
    assert owner.put(url,json=body).status_code==403
    member.delete(path+'/members/'+oid).raise_for_status()
    assert owner.get(url).status_code==404
    join(member,owner,path)
    assert owner.put(url,json=body).status_code==403
    assert member.get(url).json()['policy']['revision']==1


def test_migration_replays_over_metadata_schema(policy_actors,app):
    from pathlib import Path
    from sqlalchemy import inspect
    from app.infrastructure.persistence.tenant_support_policy_repository import policies,operations
    script=Path('ops/044_tenant_support_policy.sql').read_text()
    with app.state.engine.begin() as tx:
        for _ in range(2):
            for statement in script.split(';'):
                if statement.strip():tx.exec_driver_sql(statement)
        inspector=inspect(tx)
        for table in (policies,operations):
            actual=inspector.get_columns(table.name)
            assert [(c['name'],str(c['type']),c['nullable']) for c in actual]==[
                (c.name,str(c.type),c.nullable) for c in table.columns]


def advanced_policy(**changes):
    return {**policy(), 'calendar_version':2,
            'week':[[[540,720],[780,1020]] for _ in range(5)]+[[],[]],
            'exceptions':{}, **changes}


def test_split_shift_deadline_skips_lunch_and_holiday():
    from app.domain.tenant_support_policy import validate, deadline
    p=validate(advanced_policy(exceptions={'2026-12-07':[]}))
    assert deadline(p,'2026-12-04T11:30:00Z','urgent')=='2026-12-04T13:30:00.000000+00:00'
    assert deadline(p,'2026-12-04T16:30:01Z','urgent')=='2026-12-08T09:31:00.000000+00:00'


def test_date_override_uses_local_date_and_can_open_weekend():
    from app.domain.tenant_support_policy import validate, deadline
    p=validate(advanced_policy(timezone='Asia/Riyadh',exceptions={'2026-12-05':[[0,60]]}))
    assert deadline(p,'2026-12-04T21:00:00Z','urgent')=='2026-12-04T22:00:00.000000+00:00'


def test_date_override_observes_dst_fold_and_gap():
    from app.domain.tenant_support_policy import validate, deadline
    p=validate(advanced_policy(timezone='America/New_York',exceptions={
        '2026-03-08':[[60,240]],'2026-11-01':[[60,240]]}))
    assert deadline(p,'2026-03-08T06:30:00Z','urgent')=='2026-03-08T07:30:00.000000+00:00'
    assert deadline(p,'2026-11-01T05:30:00Z','urgent')=='2026-11-01T06:30:00.000000+00:00'


@pytest.mark.parametrize('changes',[
    {'calendar_version':True},{'calendar_version':3},
    {'exceptions':{'20261205':[]}},{'exceptions':{'2026-02-30':[]}},
    {'exceptions':{'2026-12-05':[[0,90],[60,120]]}},
    {'exceptions':{'2026-12-05':[[60,120],[0,60]]}},
    {'exceptions':{'2026-12-05':[[False,60]]}},
    {'exceptions':{'2026-12-05':[[0,60]]*5}},
    {'exceptions':None}, {'week':[[[0,90],[60,120]]]*7},
])
def test_advanced_calendar_rejects_invalid_config(changes):
    from app.domain.tenant_support_policy import validate
    with pytest.raises(InvalidInput): validate(advanced_policy(**changes))


def test_calendar_exception_bound_and_adjacent_shifts():
    from datetime import date,timedelta
    from app.domain.tenant_support_policy import validate
    exceptions={(date(2026,1,1)+timedelta(days=i)).isoformat():[] for i in range(60)}
    p=validate(advanced_policy(exceptions=exceptions,week=[[[0,30],[30,60]]]+[[]]*6))
    assert len(p['exceptions'])==60
    exceptions['2027-01-01']=[]
    with pytest.raises(InvalidInput): validate(advanced_policy(exceptions=exceptions))


def test_advanced_policy_persists_and_blocks_legacy_downgrade(policy_actors):
    (_, _),(owner,_),_,_=policy_actors
    path=space(owner);url=path+'/support-policy'
    legacy={**policy(),'revision':0,'request_key':uuid4().hex}
    first=owner.put(url,json=legacy);first.raise_for_status()
    advanced={**advanced_policy(exceptions={'2026-12-25':[]}), 'revision':1,'request_key':uuid4().hex}
    saved=owner.put(url,json=advanced);assert saved.status_code==200,saved.text
    assert owner.put(url,json=advanced).json()==saved.json()
    assert owner.get(url).json()['policy']['exceptions']=={'2026-12-25':[]}
    rejected=owner.put(url,json={**legacy,'revision':2,'request_key':uuid4().hex})
    assert rejected.status_code==409,rejected.text
    assert 'SUPPORT_POLICY_CALENDAR_VERSION_REQUIRED' in rejected.text
    assert owner.get(url).json()==saved.json()
    assert owner.put(url,json=legacy).json()==first.json()  # Receipt never rewrites current settings.
    assert owner.get(url).json()==saved.json()
