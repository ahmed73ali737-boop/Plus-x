"""Tenant owner audit projection, cursor isolation and transactional retry safety."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select
from sqlalchemy.engine import make_url
from app.server import create_app
from app.infrastructure.persistence.tables import audit

BASE='/api/account/tenants'


@pytest.fixture
def app(tmp_path):
    native=os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    url='sqlite:///'+str(tmp_path/'audit.sqlite')
    admin=None
    if native:
        admin=create_engine(native)
        schema='px_tenant_audit_qa_'+uuid4().hex
        with admin.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA '+schema)
        parsed=make_url(native)
        url=parsed.set(query={**parsed.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    application=create_app(url,origin='http://testserver',seed_demo=True)
    try:
        yield application
    finally:
        application.state.engine.dispose()
        if admin is not None:
            with admin.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
            admin.dispose()


@pytest.fixture
def actors(app):
    with ExitStack() as stack:
        result=[]
        for credentials in app.state.seed_credentials[:3]:
            client=stack.enter_context(TestClient(app))
            auth=client.post('/api/auth/login',json=credentials)
            auth.raise_for_status()
            client.headers['X-CSRF']=auth.json()['csrf']
            result.append((client,auth.json()['user']['id']))
        yield result


def space(owner):
    response=owner.post(BASE,json={'name':'Private audit','request_key':uuid4().hex})
    response.raise_for_status()
    return BASE+'/'+response.json()['id']


def test_owner_only_scoping_projection_filters_and_stable_cursor(app,actors):
    (admin,_),(owner,uid),(member,mid)=actors
    path=space(owner); foreign=space(member)
    tid=path.rsplit('/',1)[1]
    invitation=owner.post(path+'/invitations',json={}).json()
    assert member.post(BASE+'/invitations/accept',json={'token':invitation['token']}).is_success
    assert member.get(path+'/audit').status_code==403
    assert admin.get(path+'/audit').status_code==404
    assert owner.get(foreign+'/audit').status_code==404
    with app.state.engine.begin() as tx:
        for i in range(5):
            tx.execute(insert(audit).values(id='test-'+str(i),user_id=uid,site_id=None,action='tenant_support_created',
                at='2099-01-01T00:00:00+00:00',details={'tenant_id':tid,'ticket_id':'ticket-1','kind':'request',
                'revision':1,'body':'SECRET_BODY','comment':'SECRET_COMMENT','subject':'SECRET_SUBJECT','token':invitation['token']}))
        for i,details in enumerate([None,[],{'tenant_id':foreign.rsplit('/',1)[1]}, {'tenant_id':[tid]},'secret']):
            tx.execute(insert(audit).values(id='malformed-'+str(i),user_id=uid,action='tenant_created',at='2100',details=details))
        tx.execute(insert(audit).values(id='global',user_id=uid,action='login',at='2100',details={'tenant_id':tid}))
        tx.execute(insert(audit).values(id='site',user_id=uid,site_id='other',action='tenant_created',at='2100',details={'tenant_id':tid}))
    params={'limit':2,'action':'tenant_support_created','actor_id':uid}
    first=owner.get(path+'/audit',params=params).json()
    assert [e['id'] for e in first['events']]==['test-4','test-3']
    assert first['events'][0]['details']=={'tenant_id':tid,'ticket_id':'ticket-1','kind':'request','revision':1}
    second=owner.get(path+'/audit',params={**params,**first['next_cursor']}).json()
    assert [e['id'] for e in second['events']]==['test-2','test-1']
    third=owner.get(path+'/audit',params={**params,**second['next_cursor']}).json()
    assert [e['id'] for e in third['events']]==['test-0'] and third['next_cursor'] is None
    response=owner.get(path+'/audit')
    assert len(response.json()['events'])==8
    for secret in ['SECRET_',invitation['token'],'malformed','global','"site"']:
        assert secret not in response.text
    assert owner.get(path+'/audit',params={'actor_id':mid}).json()['events'][0]['action']=='tenant_invitation_accepted'
    assert owner.get(path+'/audit',params={'action':'login'}).status_code==422
    for params in [{'limit':0},{'limit':101},{'before_at':'x'}]:
        assert owner.get(path+'/audit',params=params).status_code==422
    assert owner.delete(path+'/members/'+mid).is_success
    assert member.get(path+'/audit').status_code==404


def test_support_audits_are_secret_free_and_replay_safe(app,actors):
    (_, _),(owner,uid),(member,_)=actors
    path=space(owner); endpoint=path+'/support'
    payload={'kind':'request','subject':'SECRET_SUBJECT','body':'SECRET_BODY','request_key':uuid4().hex}
    first=owner.post(endpoint,json=payload); first.raise_for_status()
    assert owner.post(endpoint,json=payload).json()==first.json()
    ticket=endpoint+'/'+first.json()['id']
    message={'body':'SECRET_REPLY','request_key':uuid4().hex}
    reply=owner.post(ticket+'/messages',json=message); reply.raise_for_status()
    assert owner.post(ticket+'/messages',json=message).json()==reply.json()
    assert owner.patch(ticket,json={'revision':1,'state':'closed'}).is_success
    assert owner.patch(ticket,json={'revision':1,'state':'closed'}).status_code==409
    assert owner.patch(ticket,json={'revision':2,'state':'closed'}).is_success
    rating={'revision':2,'score':4,'comment':'SECRET_COMMENT'}
    with ThreadPoolExecutor(2) as pool:
        rated=list(pool.map(lambda _:owner.post(ticket+'/rating',json=rating),range(2)))
    assert all(r.is_success for r in rated)
    assert rated[0].json()==rated[1].json()
    events=owner.get(path+'/audit').json()['events']
    assert sorted(e['action'] for e in events)==sorted(['tenant_created','tenant_support_created','tenant_support_replied','tenant_support_triaged','tenant_support_rated'])
    assert all('SECRET_' not in str(e) for e in events)
    with app.state.engine.connect() as tx:
        stored=tx.execute(select(audit.c.details).where(audit.c.action.like('tenant_support_%'))).scalars().all()
    assert len(stored)==4 and all('SECRET_' not in str(r) for r in stored)


def test_failed_audit_rolls_back_support_mutation(app,actors,monkeypatch):
    from app.application.ports import persistence
    from app.infrastructure.persistence.tenant_support_tables import tickets
    (_, _),(owner,_),_=actors
    path=space(owner)
    def fail(*args):
        raise RuntimeError('audit unavailable')
    monkeypatch.setattr(persistence.audit,'add',fail)
    with pytest.raises(RuntimeError,match='audit unavailable'):
        owner.post(path+'/support',json={'kind':'request','subject':'test','body':'private','request_key':uuid4().hex})
    with app.state.engine.connect() as tx:
        assert tx.execute(select(tickets.c.id)).all()==[]


def test_malformed_detail_values_are_not_public_payloads():
    from app.domain.tenant_audit import safe_details
    assert safe_details('tenant_support_created', {'tenant_id':{'secret':'x'}, 'ticket_id':['secret'],
        'kind':{'secret':'x'}, 'revision':True, 'comment':'secret'})=={}
    assert safe_details('tenant_support_rated', {'score':6, 'revision':0})=={}
    assert safe_details('tenant_created', ['secret'])=={}


def test_redacted_bank_and_continuation_counts():
    from app.domain.tenant_audit import safe_details
    action='tenant_payment_statement_compared'
    assert safe_details(action,dict(rows=3,complete=False,account='private'))==dict(rows=3,complete=False)
    assert safe_details(action,dict(rows=True,complete='no'))=={}
    assert safe_details('tenant_chat_event_continued',dict(archive_revision=2,source_room_id='hidden',
                        target_room_id='private'))==dict(archive_revision=2)


def test_operational_actions_drop_free_text_and_match_catalog():
    import json
    import re
    import subprocess
    from pathlib import Path
    from app.domain.tenant_audit import DETAILS, safe_details
    assert safe_details('tenant_invoice_manually_reconciled', dict(
        tenant_id='t1', invoice_id='inv_1', reference='private note', amount_minor=500, currency='SAR'
    )) == dict(tenant_id='t1', invoice_id='inv_1')
    assert safe_details('tenant_support_automation_saved', dict(tenant_id='t1', revision=2, enabled=True)) == dict(
        tenant_id='t1', revision=2, enabled=True)
    assert safe_details('tenant_support_automation_saved', dict(enabled='yes', revision=0)) == {}
    assert safe_details('tenant_support_auto_escalated', dict(
        tenant_id='t1', ticket_id='tk_1', config_revision=3, due_at='2026-01-01T00:00:00'
    )) == dict(tenant_id='t1', ticket_id='tk_1', config_revision=3)
    assert 'tenant_context_selected' not in DETAILS and 'tenant_chat_reported' not in DETAILS
    root = Path(__file__).resolve().parents[1]
    script = "import('./web/tenant-audit-catalog.mjs').then(m=>console.log(JSON.stringify(Object.keys(m.tenantAuditActions))))"
    out = subprocess.run(['node', '-e', script], cwd=root, capture_output=True, text=True, check=True).stdout
    labels = set(json.loads(out))
    assert labels == set(DETAILS), sorted(labels ^ set(DETAILS))
    assert all(re.fullmatch('[a-z_]+', key) for key in labels)
