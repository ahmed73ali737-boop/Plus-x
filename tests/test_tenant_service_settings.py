"""Owner intent is durable; it never activates payment or rewrites billing."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from test_tenant_ownership import app, setup_space
from app.application.ports import persistence
from app.application.auth_service import identify_request
from app.api.tenant_service_settings_routes import install_tenant_service_settings_routes
from app.infrastructure.persistence.tenant_service_settings_repository import SqlTenantServiceSettings
from app.infrastructure.persistence.tenant_service_settings_tables import service_settings, service_settings_receipts


@pytest.fixture
def configured(app):
    persistence.install(tenant_service_settings=SqlTenantServiceSettings())
    for table in (service_settings,service_settings_receipts):
        table.create(app.state.engine,checkfirst=True)
    if not any(getattr(r,'path',None)=='/api/account/tenants/{tenant_id}/service-settings' for r in app.routes):
        fallback=next(r for r in app.routes if getattr(r,'path',None)=='/{path:path}')
        app.routes.remove(fallback)
        install_tenant_service_settings_routes(app,app.state.engine,identify_request)
        app.routes.append(fallback)
    return app


def payload(**changes):
    return dict(revision=0,request_key=uuid4().hex,payment_mode='external_draft',provider_id='merchant',
        credential_ref='secret://merchant-production',desired_currency='KWD',default_retention_days=30,**changes)


def test_owner_scope_durable_replay_and_safe_readiness(configured):
    owner,oid,member,mid,other,xid,path,_=setup_space(configured)
    endpoint=path+'/service-settings'
    initial=owner.get(endpoint).json()
    assert initial['settings']['default_retention_days'] is None
    assert initial['settings']['desired_currency'] is None
    body=payload()
    assert member.get(endpoint).status_code==403
    assert member.put(endpoint,json=body).status_code==403
    created=owner.put(endpoint,json=body)
    assert created.is_success,created.text
    assert created.json()['settings']['revision']==1
    assert created.json()['readiness']['external_payment']=='not_verified_or_active'
    again=owner.put(endpoint,json=body).json()
    assert again['replayed'] and again['applied_revision']==1
    assert owner.put(endpoint,json={**body,'desired_currency':'USD'}).status_code==409
    assert owner.put(endpoint,json={**body,'request_key':'stale'}).status_code==409
    next_body={**body,'request_key':'next','revision':1,'desired_currency':'USD'}
    assert owner.put(endpoint,json=next_body).is_success
    assert owner.put(endpoint,json=body).json()['settings']['revision']==2
    assert owner.get(endpoint).json()['settings']['desired_currency']=='USD'
    new_path='/api/account/tenants/'+member.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert owner.get(new_path+'/service-settings').status_code in (403,404)
    # The global platform administrator (owner above) has no tenant bypass.
    assert owner.put(new_path+'/service-settings',json=body).status_code in (403,404)
    audit_response=owner.get(path+'/audit')
    recorded=[event for event in audit_response.json()['events'] if event['action']=='tenant_service_settings_updated']
    assert recorded and all(set(event['details'])=={'tenant_id','revision'} for event in recorded)
    audit=audit_response.text
    assert 'merchant-production' not in audit and 'secret://' not in audit
    assert owner.get(path+'/billing').json()['invoices']==[]


@pytest.mark.parametrize('change',[
    {'default_retention_days':True},{'default_retention_days':0},{'default_retention_days':36501},
    {'desired_currency':'usd'},{'desired_currency':'ZZZ'},{'provider_id':'https://example.com'},
    {'credential_ref':'raw-token'},{'credential_ref':'secret://bad/path'},
    {'payment_mode':'active'},{'api_key':'secret'},{'revision':True},
])
def test_invalid_configuration(configured,change):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    assert owner.put(path+'/service-settings',json={**payload(),**change}).status_code==422
    assert owner.get(path+'/service-settings').json()['settings']['revision']==0


def test_lifecycle_and_closed_write_block_even_replay(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    body=payload()
    assert owner.put(path+'/service-settings',json=body).is_success
    tenant=owner.get(path).json()['tenant']
    assert owner.post(path+'/lifecycle',json={'state':'suspended','revision':tenant['state_revision']}).is_success
    assert owner.put(path+'/service-settings',json=body).status_code==403
    assert owner.get(path+'/service-settings').json()['writable'] is False
    assert owner.post(path+'/closure',json={'revision':0,'retention_days':30}).is_success
    assert owner.put(path+'/service-settings',json=body).status_code in (403,409)
    assert owner.get(path+'/service-settings').json()['settings']['revision']==1


def test_concurrent_revision_one_winner(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    bodies=[payload(),{**payload(),'desired_currency':'USD'}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda b:owner.put(path+'/service-settings',json=b),bodies))
    assert sorted(r.status_code for r in responses)==[200,409]
    assert owner.get(path+'/service-settings').json()['settings']['revision']==1
