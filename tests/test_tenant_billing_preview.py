"""Full-price quote safety; existing commands remain backwards compatible."""
from test_tenant_billing import system,setup


def change(system):
    tenant,path,body=setup(system,4150)
    owner=system[2]
    enrolled=owner.post(path+'/enroll',json=body).json()
    return path,{**body,'revision':enrolled['subscription']['revision'],'request_key':'change-preview'}


def test_preview_is_readonly_scoped_and_uses_published_price(system):
    app,admin,owner,other=system
    path,body=change(system)
    before=owner.get(path).json()
    assert other.post(path+'/preview/change',json=body).status_code==404
    assert owner.post(path+'/preview/change',json=body,headers={'X-CSRF':'bad'}).status_code==403
    quote=owner.post(path+'/preview/change',json=body)
    assert quote.status_code==200,quote.text
    q=quote.json()
    assert q['price']['amount_minor']==4150 and q['price']['minor_unit_exponent']==3
    assert q['policy']=='full_price_replacement' and q['credit_minor']==0 and q['proration'] is False
    assert q['activation']=='manual_reconciliation'
    assert owner.get(path).json()==before
    assert owner.post(path+'/preview/change',json=body).json()==q


def test_preview_changed_command_rejected_and_lost_reply_replays(system):
    app,admin,owner,other=system
    path,body=change(system)
    q=owner.post(path+'/preview/change',json=body).json()
    command={**body,'preview_token':q['preview_token']}
    assert owner.post(path+'/change',json={**command,'request_key':'changed-command'}).status_code==409
    result=owner.post(path+'/change',json=command)
    assert result.status_code==200,result.text
    assert owner.post(path+'/change',json=command).json()==result.json()
    assert len(owner.get(path).json()['invoices'])==2
    assert owner.post(path+'/change',json={**command,'request_key':'different'}).status_code==409


def test_preview_rejects_stale_usage_even_when_under_limit(system):
    app,admin,owner,other=system
    path,body=change(system)
    quote=owner.post(path+'/preview/change',json=body).json()
    tenant=path.split('/')[4]
    from app.application.ports import persistence
    with app.state.engine.begin() as tx:
        persistence.tenant_billing.reserve(tx,tenant,'sites','new-resource')
    result=owner.post(path+'/change',json={**body,'preview_token':quote['preview_token']})
    assert result.status_code==409 and 'BILLING_PREVIEW_STALE' in result.text
    updated=owner.post(path+'/preview/change',json=body).json()
    assert updated['preview_token']!=quote['preview_token']
    assert owner.post(path+'/change',json={**body,'preview_token':updated['preview_token']}).status_code==200


def test_new_catalog_version_does_not_reprice_preview(system):
    app,admin,owner,other=system
    path,body=change(system)
    q=owner.post(path+'/preview/change',json=body).json()
    definition={**q['target_plan']['definition'],'price':{'currency':q['price']['currency'],'interval':q['price']['interval'],'amount_minor':9999}}
    result=admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition})
    assert result.is_success,result.text
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    assert owner.post(path+'/preview/change',json=body).json()==q
    result=owner.post(path+'/change',json={**body,'preview_token':q['preview_token']})
    assert result.is_success,result.text
    assert result.json()['invoice']['amount_minor']==4150


import pytest
from app.application import tenant_billing as billing


@pytest.mark.parametrize('at,start,end,state,available',[
    ('2026-12-03T00:00:00+00:00','2027-01-01T00:00:00Z','2027-02-01T00:00:00Z','not_started',False),
    ('2027-01-02T00:00:00+00:00','2026-12-01T00:00:00Z','2027-01-01T00:00:00Z','expired',False),
    ('2026-12-03T00:00:00+00:00','2026-12-01T00:00:00Z','2027-01-01T00:00:00Z','active',True),
])
def test_free_preview_reports_actual_period_access(system,monkeypatch,at,start,end,state,available):
    tenant,path,body=setup(system,0)
    owner=system[2]
    body={**body,'period_start':start,'period_end':end}
    enrolled=owner.post(path+'/enroll',json=body).json()
    monkeypatch.setattr(billing,'now',lambda:at)
    command={**body,'revision':enrolled['subscription']['revision'],'request_key':'preview-boundary'}
    response=owner.post(path+'/preview/change',json=command)
    assert response.status_code==200,response.text
    q=response.json()
    assert q['activation']=='zero_price'
    assert q['effective_status']==state and q['access']['available'] is available
    assert q['service_start']==start.replace('Z','+00:00')
    result=owner.post(path+'/change',json={**command,'preview_token':q['preview_token']})
    assert result.status_code==200,result.text
    status=owner.get(path).json()
    assert status['effective_status']==q['effective_status'] and status['access']==q['access']


def test_crossing_service_boundary_requires_new_preview(system,monkeypatch):
    tenant,path,body=setup(system,0)
    owner=system[2]
    enrolled=owner.post(path+'/enroll',json=body).json()
    command={**body,'revision':enrolled['subscription']['revision'],'request_key':'boundary-stale'}
    q=owner.post(path+'/preview/change',json=command).json()
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    result=owner.post(path+'/change',json={**command,'preview_token':q['preview_token']})
    assert result.status_code==409 and 'BILLING_PREVIEW_STALE' in result.text


@pytest.mark.parametrize('amount,state,source',[(0,'grace','current'),(500,'pending_with_access','previous')])
def test_preview_preserves_grace_and_unpaid_previous_access(system,monkeypatch,amount,state,source):
    from test_subscription_access_policy import enroll,publish
    app,admin,owner,other=system
    tenant,path,body,result=enroll(system)
    publish(admin,code='target',amount=amount)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    command={**body,'plan_code':'target','revision':1,'request_key':'grace-preview'}
    response=owner.post(path+'/preview/change',json=command)
    assert response.status_code==200,response.text
    q=response.json()
    assert q['effective_status']==state and q['access']['source']==source and q['access']['available']
    result=owner.post(path+'/change',json={**command,'preview_token':q['preview_token']})
    assert result.status_code==200,result.text
    actual=owner.get(path).json()
    assert actual['effective_status']==state and actual['access']==q['access']
