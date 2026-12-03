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
