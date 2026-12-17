"""Tenant-private support, retry safety and independent membership revocation."""
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from app.server import create_app

BASE='/api/account/tenants'


@pytest.fixture
def app(tmp_path):
    url='sqlite:///'+str(tmp_path/'support.sqlite')
    native=os.getenv('PX_SUPPORT_TEST_DATABASE_URL')
    admin=None
    if native:
        admin=create_engine(native)
        schema='px_support_qa_'+uuid4().hex
        with admin.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA '+schema)
        parsed=make_url(native)
        url=parsed.set(query={**parsed.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    try:
        yield create_app(url,origin='http://testserver',seed_demo=True)
    finally:
        if admin is not None:
            with admin.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
            admin.dispose()


@pytest.fixture
def actors(app):
    with ExitStack() as stack:
        signed=[]
        for cred in app.state.seed_credentials[:4]:
            client=stack.enter_context(TestClient(app))
            login=client.post('/api/auth/login',json=cred)
            login.raise_for_status()
            client.headers['X-CSRF']=login.json()['csrf']
            signed.append((client,login.json()['user']['id']))
        assert len(signed)==4
        yield signed


def space(owner):
    response=owner.post(BASE,json={'name':'Test space','request_key':uuid4().hex})
    response.raise_for_status()
    return BASE+'/'+response.json()['id']


def join(owner, member, path):
    invite=owner.post(path+'/invitations',json={})
    invite.raise_for_status()
    member.post(BASE+'/invitations/accept',json={'token':invite.json()['token']}).raise_for_status()


def test_support_visibility_retries_triage_and_revocation(actors):
    (other,_),(owner,_),(requester,requester_id),(agent,agent_id)=actors
    a,b=space(owner),space(other)
    for person in (requester,agent,other):
        join(owner,person,a)
    join(other,owner,b)
    base=a+'/support'
    payload={'kind':'complaint','subject':'موضوع تجريبي','body':'Private request','request_key':uuid4().hex}
    assert requester.post(base,json=payload,headers={'X-CSRF':'wrong'}).status_code==403
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:requester.post(base,json=payload),range(2)))
    assert all(r.is_success for r in results) and results[0].json()==results[1].json()
    ident=results[0].json()['id']
    assert requester.post(base,json={**payload,'body':'changed'}).status_code==409
    ticket=base+'/'+ident
    assert len(owner.get(base).json()['tickets'])==1
    assert agent.get(base).json()['tickets']==[]
    assert other.get(ticket).status_code==404
    assert owner.get(b+'/support/'+ident).status_code==404
    assert agent.post(ticket+'/messages',json={'body':'hidden','request_key':uuid4().hex}).status_code==404
    assert requester.patch(ticket,json={'revision':1,'state':'closed'}).status_code==403
    assert owner.patch(ticket,json={'revision':1,'assignee_id':'unavailable'}).status_code==404
    assert owner.patch(ticket,json={'revision':1,'assignee_id':agent_id,'state':'pending'}).json()['ticket']['revision']==2
    assert len(agent.get(base).json()['tickets'])==1
    assert owner.patch(ticket,json={'revision':1,'state':'closed'}).status_code==409
    message={'body':'Follow up','request_key':uuid4().hex}
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:agent.post(ticket+'/messages',json=message),range(2)))
    assert all(r.is_success for r in results) and results[0].json()==results[1].json()
    assert agent.post(ticket+'/messages',json={**message,'body':'modified'}).status_code==409
    assert owner.patch(ticket,json={'revision':2,'state':'closed'}).is_success
    assert agent.post(ticket+'/messages',json=message).is_success
    assert requester.post(ticket+'/messages',json={'body':'Closed','request_key':uuid4().hex}).status_code==409
    assert owner.patch(ticket,json={'revision':3,'state':'open'}).is_success
    assert [r['body'] for r in requester.get(ticket).json()['messages']]==['Private request','Follow up']
    assert [r['to_state'] for r in owner.get(ticket).json()['recent_transitions']]==['open','pending','closed','open']
    assert owner.delete(a+'/members/'+agent_id).is_success
    assert agent.get(ticket).status_code==404 and agent.post(ticket+'/messages',json=message).status_code==404
    join(owner,agent,a)
    assert agent.get(ticket).status_code==404 and agent.get(base).json()['tickets']==[]
    # Rejoining a space requires an explicit new assignment to this conversation.
    assert owner.patch(ticket,json={'revision':4,'assignee_id':agent_id}).is_success
    assert agent.get(ticket).is_success
    assert owner.delete(a+'/members/'+requester_id).is_success
    assert requester.get(ticket).status_code==404 and requester.post(base,json=payload).status_code==404
    assert owner.get(ticket).is_success


def test_support_cross_tenant_assignee_and_concurrent_revision(actors):
    (foreign,foreign_id),(owner,_),(requester,_),_=actors
    a,b=space(owner),space(foreign)
    join(owner,requester,a)
    join(foreign,owner,b)
    base=a+'/support'
    ident=requester.post(base,json={'kind':'suggestion','subject':'Topic','body':'Text','request_key':uuid4().hex}).json()['id']
    ticket=base+'/'+ident
    assert owner.patch(ticket,json={'revision':1,'assignee_id':foreign_id}).status_code==404
    assert foreign.get(ticket).status_code==404 and owner.get(b+'/support').json()['tickets']==[]
    with ThreadPoolExecutor(2) as pool:
        replies=list(pool.map(lambda state:owner.patch(ticket,json={'revision':1,'state':state}),('closed','pending')))
    assert sorted(r.status_code for r in replies)==[200,409]
    assert len(owner.get(ticket).json()['recent_transitions'])==2


def test_owner_sets_utc_deadlines_and_filters_only_visible_tickets(actors):
    (foreign,_),(owner,_),(member,_),(hidden,_)=actors
    a,b=space(owner),space(foreign)
    join(owner,member,a); join(owner,hidden,a)
    base=a+'/support'
    def make(client,path,kind):
        result=client.post(path,json={'kind':kind,'subject':'Topic','body':'Private','request_key':uuid4().hex})
        result.raise_for_status()
        return result.json()['id']
    ids=[make(member,base,'complaint') for _ in range(2)]
    future=make(owner,base,'request')
    unassigned=make(owner,base,'suggestion')
    for ident in ids:
        dest=base+'/'+ident
        assert owner.get(dest).json()['ticket']['priority']=='normal'
        assert member.patch(dest,json={'revision':1,'priority':'high'}).status_code==403
        assert hidden.patch(dest,json={'revision':1,'priority':'high'}).status_code==404
        assert foreign.patch(b+'/support/'+ident,json={'revision':1,'priority':'high'}).status_code==404
        for bad in [{'priority':'critical'},{'priority':None},{'due_at':'2020-01-01T00:00'},
                    {'due_at':'2020-99-99T10:00:00Z'},{'due_at':0},{'due_at':'9999-12-31T23:59:59-10:00'}]:
            assert owner.patch(dest,json={'revision':1,**bad}).status_code==422
        changed=owner.patch(dest,json={'revision':1,'priority':'urgent','due_at':'2020-01-02T01:00:00+01:00'})
        assert changed.status_code==200,changed.text
        row=changed.json()['ticket']
        assert row['overdue'] is True
        assert row['revision']==2 and row['due_at']=='2020-01-02T00:00:00.000000+00:00'
        assert owner.patch(dest,json={'revision':1,'due_at':None}).status_code==409
        assert owner.patch(dest,json={'revision':2,'due_at':'2020-01-02T00:00:00Z'}).json()['ticket']['revision']==2
        event=owner.get(dest).json()['recent_transitions'][-1]
        assert (event['from_priority'],event['to_priority'],event['from_due_at'],event['to_due_at'])==('normal','urgent',None,row['due_at'])
    assert owner.patch(base+'/'+future,json={'revision':1,'due_at':'2099-01-01T00:00Z'}).is_success
    filters={'priority':'urgent','state':'open','kind':'complaint','overdue':'true','limit':1}
    first=member.get(base,params=filters).json()
    second=member.get(base,params={**filters,'offset':1}).json()
    assert first['has_more'] and not second['has_more']
    assert {r['id'] for r in first['tickets']+second['tickets']}==set(ids)
    assert hidden.get(base,params=filters).json()['tickets']==[]
    assert foreign.get(b+'/support',params=filters).json()['tickets']==[]
    for query in [{'priority':'1'},{'state':'done'},{'kind':'none'},{'overdue':'yesterday'}]:
        assert owner.get(base,params=query).status_code==422
    assert owner.patch(base+'/'+ids[0],json={'revision':2,'state':'closed'}).is_success
    assert owner.patch(base+'/'+ids[1],json={'revision':2,'due_at':None}).is_success
    assert owner.get(base,params={'overdue':'true'}).json()['tickets']==[]
    assert {r['id'] for r in owner.get(base,params={'overdue':'false'}).json()['tickets']}=={*ids,future,unassigned}


def test_upgrade_from_027_preserves_ticket_and_history(tmp_path):
    """Raw legacy rows exercise the SQLite startup migration and PostgreSQL 028 DDL."""
    from pathlib import Path
    from sqlalchemy import text
    from tools.migrate_postgres import execute_script
    from app.infrastructure.persistence.tenant_support_tables import ensure_sqlite_triage_schema
    root=Path(__file__).resolve().parents[1]
    native=os.getenv('PX_SUPPORT_TEST_DATABASE_URL')
    engine=create_engine(native or 'sqlite:///'+str(tmp_path/'old-support.sqlite'))
    schema='px_upgrade_qa_'+uuid4().hex
    try:
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('CREATE SCHEMA '+schema)
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            tx.exec_driver_sql('CREATE TABLE px_users (id VARCHAR(64) PRIMARY KEY)')
            tx.exec_driver_sql('CREATE TABLE px_tenants (id VARCHAR(64) PRIMARY KEY)')
            tx.exec_driver_sql("INSERT INTO px_users VALUES ('owner')")
            tx.exec_driver_sql("INSERT INTO px_tenants VALUES ('space')")
            execute_script(tx,(root/'ops/027_tenant_support.sql').read_text())
            tx.exec_driver_sql("""INSERT INTO px_tenant_support_tickets
                (id,tenant_id,requester_id,kind,subject,state,revision,request_key,request_hash,created_at,updated_at)
                VALUES ('t','space','owner','request','Legacy','open',1,'key','hash','old','old')""")
            tx.exec_driver_sql("""INSERT INTO px_tenant_support_events
                (id,tenant_id,ticket_id,actor_id,revision,to_state,at) VALUES ('e','space','t','owner',1,'open','old')""")
            if native:
                for _ in range(2):
                    execute_script(tx,(root/'ops/028_tenant_support_triage.sql').read_text())
        if not native:
            for _ in range(2):
                ensure_sqlite_triage_schema(engine)
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            for _ in range(2):
                execute_script(tx,(root/'ops/029_tenant_support_ratings.sql').read_text())
            assert tx.execute(text('SELECT count(*) FROM px_tenant_support_ratings')).scalar_one()==0
            assert tx.execute(text("SELECT subject,priority,due_at FROM px_tenant_support_tickets")).one()==('Legacy','normal',None)
            assert tx.execute(text("SELECT to_state,to_priority,to_due_at FROM px_tenant_support_events")).one()==('open',None,None)
    finally:
        if native:
            with engine.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA IF EXISTS '+schema+' CASCADE')
        engine.dispose()


def test_requester_rating_is_private_immutable_retry_safe_and_retained(actors):
    (other,_),(owner,_),(requester,requester_id),(agent,agent_id)=actors
    path=space(owner)
    for person in (requester,agent):
        join(owner,person,path)
    ticket=path+'/support/'+requester.post(path+'/support',json={
        'kind':'request','subject':'Rating','body':'Help','request_key':uuid4().hex}).json()['id']
    payload={'revision':1,'score':5,'comment':'Helpful'}
    assert requester.post(ticket+'/rating',json=payload).status_code==409
    assert owner.patch(ticket,json={'revision':1,'state':'closed','assignee_id':agent_id}).is_success
    payload['revision']=2
    for person in (owner,agent):
        assert person.post(ticket+'/rating',json=payload).status_code==403
    assert other.post(ticket+'/rating',json=payload).status_code==404
    assert requester.post(ticket+'/rating',json=payload,headers={'X-CSRF':'wrong'}).status_code==403
    assert requester.post(ticket+'/rating',json={**payload,'revision':1}).status_code==409
    for invalid in (0,6,True,3.5,'5',None):
        assert requester.post(ticket+'/rating',json={**payload,'score':invalid}).status_code==422
    assert requester.post(ticket+'/rating',json={**payload,'comment':'x'*1001}).status_code==422
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:requester.post(ticket+'/rating',json=payload),range(2)))
    assert all(r.is_success for r in results) and results[0].json()==results[1].json()
    rating=results[0].json()['rating']
    assert rating['score']==5 and rating['author_id']==requester_id and rating['ticket_revision']==2
    assert agent.get(ticket).json()['rating']==rating
    assert requester.post(ticket+'/rating',json={**payload,'score':4}).status_code==409
    other_space=space(other)
    join(other,requester,other_space)
    assert requester.post(other_space+'/support/'+ticket.rsplit('/',1)[-1]+'/rating',json=payload).status_code==404
    assert owner.patch(ticket,json={'revision':2,'state':'open'}).is_success
    assert requester.post(ticket+'/rating',json=payload).json()['rating']==rating
    assert requester.get(ticket).json()['rating']==rating
    assert owner.delete(path+'/members/'+requester_id).is_success
    assert requester.get(ticket).status_code==404
    assert requester.post(ticket+'/rating',json=payload).status_code==404
    assert owner.get(ticket).json()['rating']==rating


def test_guest_loss_owner_intake_and_replay_without_identity_access(actors):
    (other,_),(owner,_),(member,mid),_=actors
    a,b=space(owner),space(other)
    join(owner,member,a)
    endpoint=a+'/support/guest-loss'
    reference='GL1-0000-0000-0000-0001-01'
    command=dict(reference=reference,confirm_review_only=True)
    assert member.post(endpoint,json=command).status_code==403
    assert other.post(endpoint,json=command).status_code in (403,404)
    assert owner.post(endpoint,json=command,headers={'X-CSRF':'wrong'}).status_code==403
    for extra in [dict(reference=reference[:-1]+'2'),dict(confirm_review_only=False),
                  dict(confirm_review_only=1),dict(reference='123'),dict(phone='not-allowed')]:
        assert owner.post(endpoint,json={**command,**extra}).status_code==422
    assert owner.get(a+'/support').json()['tickets']==[]
    with ThreadPoolExecutor(2) as pool:
        replies=list(pool.map(lambda _:owner.post(endpoint,json=command),range(2)))
    assert all(r.is_success for r in replies) and replies[0].json()==replies[1].json()
    assert set(replies[0].json())=={'id'}
    ident=replies[0].json()['id']
    ticket=a+'/support/'+ident
    copy=other.post(b+'/support/guest-loss',json=command).json()
    assert copy['id']!=ident and other.get(ticket).status_code in (403,404)
    assert member.get(ticket).status_code==404
    detail=owner.get(ticket).json()
    assert detail['ticket']['guest_loss_review'] and len(detail['messages'])==1
    assert 'request_key' not in detail['ticket'] and 'request_hash' not in detail['ticket']
    assert owner.post(a+'/support',json=dict(request_key='guest-loss:0000000000000001',kind='request',
                                             subject='ordinary',body='ordinary')).status_code==422
    assert owner.patch(ticket,json=dict(revision=1,state='pending',assignee_id=mid)).is_success
    assert member.get(ticket).json()['ticket']['guest_loss_review']
    assert owner.patch(ticket,json=dict(revision=2,state='closed')).is_success
    assert owner.post(endpoint,json=command).json()=={'id':ident}
    assert owner.get(ticket).json()['ticket']['state']=='closed'
    events=owner.get(a+'/audit').json()['events']
    assert len([e for e in events if e['action']=='tenant_support_created'])==1
    assert reference not in str(events)
    assert owner.post(a+'/closure',json=dict(revision=0,retention_days=10)).is_success
    assert owner.post(endpoint,json=command).status_code==403
