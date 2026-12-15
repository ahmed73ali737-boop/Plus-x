"""HTTP authorization and transactional billing invariants, SQLite or isolated PG schema."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from app.server import create_app
from app.api.tenant_billing_routes import install_tenant_billing_routes
from app.application.auth_service import identify_request
from app.application import tenant_billing as billing, tenant_billing_ports as ports
from app.infrastructure.persistence.tenant_billing_repository import SqlTenantBilling
from app.domain.errors import DomainError


@pytest.fixture
def system(tmp_path,monkeypatch):
    monkeypatch.setattr(billing,'now',lambda: '2026-12-03T00:00:00+00:00')
    native=os.environ.get('PX_BILLING_TEST_DATABASE_URL') or os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    admin=None
    url='sqlite:///'+str(tmp_path/'billing.sqlite')
    if native:
        admin=create_engine(native, pool_pre_ping=True)
        schema='px_billing_qa_'+uuid4().hex
        with admin.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA '+schema)
        parsed=make_url(native)
        url=parsed.set(query={**parsed.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    from app.application.ports import persistence
    persistence.install(tenant_billing=SqlTenantBilling())
    app=create_app(url,origin='http://testserver',seed_demo=True)
    if not any(getattr(route,'path',None)=='/api/account/tenants/{tenant_id}/billing' for route in app.routes):
        fallback=next(route for route in app.routes if getattr(route,'path',None)=='/{path:path}')
        app.routes.remove(fallback)
        install_tenant_billing_routes(app,app.state.engine,identify_request)
        app.routes.append(fallback)
    clients=[]
    for index in range(3):
        client=TestClient(app)
        response=client.post('/api/auth/login',json=app.state.seed_credentials[index])
        assert response.is_success,response.text
        client.headers['X-CSRF']=response.json()['csrf']
        clients.append(client)
    try:
        yield app,*clients
    finally:
        for client in clients:
            client.close()
        app.state.engine.dispose()
        if admin:
            with admin.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
            admin.dispose()


def setup(system,amount=0,limits=None):
    app,admin,owner,other=system
    definition={'name':'Pilot','limits':limits or {'sites':1,'devices':1,'users':2},'features':{},
                'price':{'amount_minor':amount,'currency':'KWD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':0,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':1}).is_success
    tenant=owner.post('/api/account/tenants',json={'name':'Billing','request_key':uuid4().hex}).json()['id']
    body={'request_key':'enrollment','revision':0,'plan_code':'pilot','version':1,
          'period_start':'2026-12-01T00:00:00Z','period_end':'2027-01-01T00:00:00Z'}
    return tenant,'/api/account/tenants/'+tenant+'/billing',body


def test_paid_contract_auth_manual_reconciliation_and_immutable_price(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=setup(system,4150)
    assert other.get(path).status_code==404
    assert admin.get(path).status_code==404
    assert owner.post(path+'/enroll',json=body,headers={'X-CSRF':'bad'}).status_code==403
    enrolled=owner.post(path+'/enroll',json=body)
    assert enrolled.is_success,enrolled.text
    value=enrolled.json()
    assert value['subscription']['status']=='pending'
    assert value['invoice']['amount_minor']==4150 and value['invoice']['minor_unit_exponent']==3
    assert owner.post(path+'/enroll',json=body).json()==value
    assert owner.post(path+'/enroll',json={**body,'version':2}).status_code==409
    with pytest.raises(DomainError,match='SUBSCRIPTION_INACTIVE'),app.state.engine.begin() as tx:
        billing.reserve(tx,tenant,'sites','event')
    invoice=value['invoice']['id']
    reconcile='/api/admin/tenants/'+tenant+'/billing/invoices/'+invoice+'/reconcile'
    payment={'request_key':'receipt-1','reference':'bank-statement-1','amount_minor':4150,'currency':'KWD'}
    assert owner.post(reconcile,json=payment).status_code==403
    assert admin.post(reconcile,json={**payment,'amount_minor':1}).status_code==409
    settled=admin.post(reconcile,json=payment)
    assert settled.is_success,settled.text
    assert settled.json()['subscription']['revision']==2
    assert settled.json()['invoice']['settlement']=='manual_platform_attestation'
    assert admin.post(reconcile,json=payment).json()==settled.json()
    assert admin.post(reconcile,json={**payment,'request_key':'different'}).status_code==409
    assert owner.get(path).json()['payments']=={'provider':'unconfigured','checkout':False,'webhooks':False}
    assert owner.post(path+'/cancel',json={'revision':1,'request_key':'stale'}).status_code==409
    cancelled=owner.post(path+'/cancel',json={'revision':2,'request_key':'cancel'})
    assert cancelled.json()['subscription']['status']=='cancelled'
    assert owner.post(path+'/cancel',json={'revision':2,'request_key':'cancel'}).json()==cancelled.json()
    assert owner.post(path+'/renew',json={**body,'revision':3,'request_key':'renew'}).status_code==409
    early=owner.post(path+'/renew',json={**body,'revision':3,'request_key':'early',
        'period_start':'2027-01-01T00:00:00Z','period_end':'2027-02-01T00:00:00Z'})
    assert early.status_code==409 and early.json()['detail']=='BILLING_RENEWAL_NOT_DUE'
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    renewed=owner.post(path+'/renew',json={**body,'revision':3,'request_key':'renew',
        'period_start':'2027-01-01T00:00:00Z','period_end':'2027-02-01T00:00:00Z'})
    assert renewed.is_success,renewed.text


def test_quota_atomic_concurrency_retry_release_and_rollback(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    assert owner.post(path+'/enroll',json=body).is_success
    assert owner.get(path).json()['usage']['users']==1
    def reserve(key):
        try:
            with app.state.engine.begin() as tx:
                billing.reserve(tx,tenant,'sites',key)
            return 'ok'
        except DomainError as error:
            return error.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(reserve,['one','two']))
    assert sorted(results)==['TENANT_QUOTA_EXCEEDED','ok']
    winner=['one','two'][results.index('ok')]
    assert reserve(winner)=='ok'
    with app.state.engine.begin() as tx:
        billing.release(tx,tenant,'sites',winner)
        billing.release(tx,tenant,'sites',winner)
    with pytest.raises(RuntimeError),app.state.engine.begin() as tx:
        billing.reserve(tx,tenant,'sites','rolled-back')
        raise RuntimeError('actual creation failed')
    assert owner.get(path).json()['usage']['sites']==0
    assert reserve('replacement')=='ok'
    cancelled=owner.post(path+'/cancel',json={'revision':1,'request_key':'cancel'})
    assert cancelled.is_success
    assert reserve('new')=='SUBSCRIPTION_INACTIVE'


def test_dates_baseline_downgrade_void_invoices_and_tenant_scope(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system,100)
    for dates in ({'period_end':'2019-01-01T00:00:00Z'}, {'period_start':'2020-01-01'}, {'period_end':'invalid'}):
        assert owner.post(path+'/enroll',json={**body,**dates}).status_code in (409,422)
    first=owner.post(path+'/enroll',json=body).json()
    changed=owner.post(path+'/change',json={**body,'revision':1,'request_key':'change'})
    assert changed.is_success,changed.text
    assert owner.get(path).json()['invoices'][0]['status'] in ('open','void')
    reconcile='/api/admin/tenants/'+tenant+'/billing/invoices/'+first['invoice']['id']+'/reconcile'
    assert admin.post(reconcile,json={'request_key':'old','reference':'bank','amount_minor':100,'currency':'KWD'}).status_code==409
    with pytest.raises(DomainError,match='PAYMENT_PROVIDER_DISABLED'):
        ports.payments.verify(b'untrusted','fake')
    anonymous=TestClient(app)
    assert anonymous.get(path).status_code==401
    anonymous.close()


def test_period_bound_and_global_settlement_reference(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system,10)
    too_long=owner.post(path+'/enroll',json={**body,'period_end':'2126-12-01T00:00:00Z'})
    assert too_long.status_code==409
    assert too_long.json()['detail']=='BILLING_PERIOD_INTERVAL_MISMATCH'
    first=owner.post(path+'/enroll',json=body).json()
    second_tenant=other.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    second_path='/api/account/tenants/'+second_tenant+'/billing'
    second=other.post(second_path+'/enroll',json=body).json()
    payment={'request_key':'settle','reference':'globally-unique-bank-entry','amount_minor':10,'currency':'KWD'}
    def settle(tid,invoice):
        return admin.post('/api/admin/tenants/'+tid+'/billing/invoices/'+invoice+'/reconcile',json=payment)
    wrong='/api/admin/tenants/'+second_tenant+'/billing/invoices/'+first['invoice']['id']+'/reconcile'
    assert admin.post(wrong,json=payment).status_code==404
    with ThreadPoolExecutor(max_workers=2) as pool:
        settlements=list(pool.map(lambda entry:settle(*entry),[(tenant,first['invoice']['id']),(second_tenant,second['invoice']['id'])]))
    assert sorted(response.status_code for response in settlements)==[200,409]
    rejected=next(response for response in settlements if response.status_code==409)
    assert rejected.json()['detail']=='PAYMENT_REFERENCE_ALREADY_USED'
    states=[owner.get(path).json()['subscription']['status'],other.get(second_path).json()['subscription']['status']]
    assert sorted(states)==['active','pending']
    # Neither invoices nor an existing contract follow a newly edited draft.
    definition={'name':'Changed','limits':{'sites':9,'devices':9,'users':9},'features':{},
                'price':{'amount_minor':999,'currency':'USD','interval':'year'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    viewed=owner.get(path).json()
    assert viewed['subscription']['limits']['sites']==1
    assert viewed['invoices'][0]['amount_minor']==10
    assert viewed['invoices'][0]['currency']=='KWD'


def test_concurrent_enroll_and_baseline_rejects_under_limit(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system,limits={'sites':1,'devices':1,'users':0})
    rejected=owner.post(path+'/enroll',json=body)
    assert rejected.status_code==409 and rejected.json()['detail']=='TENANT_QUOTA_EXCEEDED'
    assert owner.get(path).json()['subscription'] is None
    assert owner.get(path).json()['usage']['users']==0  # failed enrollment rolls back seeding
    definition={'name':'Enough','limits':{'sites':1,'devices':1,'users':1},'features':{},
                'price':{'amount_minor':0,'currency':'KWD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:owner.post(path+'/enroll',json={**body,'version':2}),range(2)))
    assert all(response.is_success for response in responses)
    assert responses[0].json()==responses[1].json()
    assert len(owner.get(path).json()['invoices'])==1


def test_billing_keys_reject_unsafe_text_before_persistence(system):
    import json
    app,admin,owner,other=system
    tenant,path,body=setup(system,10)
    invalid=['\x00','a\nkey','a\x7fkey','\ud800','\udfff','   ','\u2003']
    def post(client,url,value):
        return client.post(url,content=json.dumps(value),headers={'Content-Type':'application/json'})
    for value in invalid:
        response=post(owner,path+'/enroll',{**body,'request_key':value})
        assert response.status_code==409 and response.json()['detail']=='BILLING_KEY_INVALID'
        assert owner.get(path).json()['subscription'] is None
    enrolled=post(owner,path+'/enroll',body).json()
    invoice=enrolled['invoice']['id']
    url='/api/admin/tenants/'+tenant+'/billing/invoices/'+invoice+'/reconcile'
    payment={'request_key':'settle','reference':'bank-entry','amount_minor':10,'currency':'KWD'}
    for field in ('request_key','reference'):
        for value in invalid:
            response=post(admin,url,{**payment,field:value})
            assert response.status_code==409 and response.json()['detail']=='BILLING_KEY_INVALID'
            viewed=owner.get(path).json()
            assert viewed['subscription']['status']=='pending'
            assert viewed['invoices'][0]['status']=='open'
    # Valid opaque Unicode and surrounding spaces remain exact identity bytes.
    payment.update(request_key=' طلب ١ ',reference=' كشف / ١ ')
    response=post(admin,url,payment)
    assert response.is_success,response.text
    assert response.json()['invoice']['reference']==payment['reference']
    assert post(admin,url,payment).json()==response.json()
    assert len(owner.get(path).json()['invoices'])==1


def test_tax_draft_binds_invoice_without_mutating_or_exposing_payment(system):
    _, admin, owner, other = system
    tid, path, body = setup(system, 1050)
    invoice = owner.post(path+'/enroll', json=body).json()['invoice']
    url = path.removesuffix('/billing')+'/service-settings/tax-drafts'
    inputs = dict(jurisdiction='KW', effective_on='2026-12-01', currency='KWD', amount_minor=1050,
                  mode='inclusive', rate_bps=500, rounding='half_up', exemption_ref=None)
    command = dict(inputs=inputs, invoice_id=invoice['id'], request_key=uuid4().hex, revision=0)
    foreign = other.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert other.post(url.replace(tid,foreign),json=command).status_code == 409
    for change in [dict(amount_minor=999), dict(currency='USD')]:
        assert owner.post(url,json={**command,'inputs':{**inputs,**change}}).status_code == 409
    saved = owner.post(url,json=command)
    assert saved.is_success, saved.text
    item = saved.json()['item']
    assert item['tax_minor'] == 50 and item['invoice']['id'] == invoice['id']
    assert item['invoice']['plan_version'] == 1 and 'subscriber_party' not in item['invoice']
    assert owner.post(url,json={**command,'invoice_id':None}).status_code == 409
    assert owner.get(path).json()['invoices'] == [invoice]
    reconcile = '/api/admin/tenants/'+tid+'/billing/invoices/'+invoice['id']+'/reconcile'
    payment = dict(request_key='settle', reference='statement-42', amount_minor=1050, currency='KWD')
    assert admin.post(reconcile,json=payment).is_success
    assert owner.get(url).json()['items'] == [item]
    assert owner.post(url,json=command).json() == dict(item=item,replayed=True)
    correction = dict(command, revision=1, request_key=uuid4().hex, inputs={**inputs, 'rate_bps':0},
                      correction=dict(source_revision=1, reason_code='rate_review'))
    assert owner.post(url,json={**correction, 'invoice_id':None}).status_code == 409
    before = owner.get(path).json()['invoices']
    updated = owner.post(url,json=correction).json()['item']
    assert updated['invoice'] == item['invoice']
    assert updated['correction']['delta']['tax_minor'] == -50
    assert owner.get(path).json()['invoices'] == before


def sandbox_case(system):
    tid, path, body = setup(system, 1050)
    owner = system[2]
    invoice = owner.post(path+'/enroll',json=body).json()['invoice']
    return path, path+'/payment-trials', dict(invoice_id=invoice['id'], request_key=uuid4().hex,
        amount_minor=1050, currency='KWD', scenario='refund', refund_minor=550)


def test_trial_replay_scope_concurrency_and_retention(system):
    _, admin, owner, other = system
    path, url, command = sandbox_case(system)
    before = owner.get(path).json()
    assert before['payments']['webhooks'] is False
    for denied in (other, admin):
        assert denied.get(url).status_code in (403,404)
        assert denied.post(url,json=command).status_code in (403,404)
    assert owner.post(url,json=command,headers={'X-CSRF':'bad'}).status_code == 403
    foreign = other.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert other.post('/api/account/tenants/'+foreign+'/billing/payment-trials',json=command).status_code == 409
    for patch in (dict(currency='SAR'),dict(amount_minor=1051),dict(refund_minor=2000),
                  dict(refund_minor=True),dict(scenario='paid'),dict(payment_token='rejected')):
        assert owner.post(url,json={**command,**patch}).status_code in (400,409,422)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _:owner.post(url,json=command), range(2)))
    assert all(r.is_success for r in replies), [r.text for r in replies]
    assert sorted(r.json()['replayed'] for r in replies)==[False,True]
    item = replies[0].json()['item']
    assert owner.get(url).json()['items'] == [item] == [replies[1].json()['item']]
    assert item['net_minor']==500 and item['refunded_minor']==550 and item['outcome']=='partial_refund'
    assert item['financial_effect']=='none' and item['events'][-1]['decision']=='duplicate'
    assert owner.post(url,json={**command,'refund_minor':555}).status_code==409
    assert owner.get(path).json()==before
    base=path.removesuffix('/billing')
    events=[r for r in owner.get(base+'/audit').json()['events'] if r['action']=='tenant_payment_trial_saved']
    assert len(events)==1 and set(events[0]['details'])=={'tenant_id','revision'}
    rows=owner.get(base+'/closure/retention-preview').json()['inventory']['categories']
    assert next(row for row in rows if row['category']=='payment_trials')['records']==1
    payment=dict(request_key='manual',reference='receipt-02',currency='KWD',amount_minor=1050)
    assert admin.post('/api/admin/tenants/'+base.split('/')[-1]+'/billing/invoices/'+command['invoice_id']+'/reconcile',json=payment).is_success
    assert owner.post(url,json=command).json()==dict(item=item,replayed=True)
    assert owner.post(url,json={**command,'request_key':uuid4().hex}).status_code==409


def test_trial_rollback_and_keyset(system,monkeypatch):
    from app.application import payment_trials
    _, _, owner, _ = system
    path, url, command = sandbox_case(system)
    def interrupted(*args):
        raise RuntimeError('simulated interruption')
    with monkeypatch.context() as patch:
        patch.setattr(payment_trials,'write_audit',interrupted)
        with pytest.raises(RuntimeError,match='simulated interruption'):
            owner.post(url,json=command)
    assert owner.get(url).json()['items']==[]
    for _ in range(12):
        assert owner.post(url,json={**command,'request_key':uuid4().hex}).is_success
    page=owner.get(url).json()
    assert page['next_before']==3 and len(page['items'])==10
    assert [r['revision'] for r in owner.get(url+'?before=3').json()['items']]==[2,1]


@pytest.mark.parametrize('scenario,outcome,net',[
    ('paid','paid',1200),('retry','paid',1200),('failed','failed',0),
    ('refund','refunded',0),('reordered','paid',1200),('mismatch','pending',0)])
def test_trial_reducer(scenario,outcome,net):
    from app.domain.payment_trials import project,scenario_events
    checkout=dict(checkout_id='test',tenant_id='t',invoice_id='i',amount_minor=1200,currency='SAR')
    result=project(checkout,scenario_events(checkout,scenario,1200))
    assert (result['outcome'],result['net_minor'])==(outcome,net)
    assert result['review_required']==(scenario=='mismatch')
    if scenario=='reordered':
        assert [r['decision'] for r in result['events']]==['applied','late','duplicate']


def test_trial_integrity_and_no_double_capture():
    from app.domain.payment_trials import project,scenario_events,TrialVerifier
    checkout=dict(checkout_id='test',tenant_id='t',invoice_id='i',amount_minor=1200,currency='SAR')
    event=scenario_events(checkout,'paid',0)[0]
    with pytest.raises(DomainError,match='SIGNATURE_INVALID'):
        TrialVerifier(b'local-fixture').verify(b'{}','invalid')
    for patch in [dict(amount_minor=100),dict(tenant_id='other'),dict(currency='KWD'),dict(invoice_id='else')]:
        with pytest.raises(DomainError,match='TRIAL_CONFLICT'):
            project(checkout,[event,{**event,**patch}])
    second=dict(event,event_id='second',sequence=2)
    assert project(checkout,[event,second])['events'][-1]['decision']=='already_captured'
    assert project(checkout,[dict(second,kind='refund')])['review_required']
