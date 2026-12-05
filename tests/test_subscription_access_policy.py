"""Published policy, exact entitlement boundaries and unpaid replacement isolation."""
from uuid import uuid4
import pytest
from app.domain import commercial_plans as plans,tenant_billing as rules
from app.domain.errors import DomainError
from app.application import tenant_billing as billing
from test_tenant_billing import system


def definition(days=7,pending='previous_contract',amount=0,**changes):
    return {'name':'Continuity','limits':{'sites':3,'devices':3,'users':3},
            'features':{'certificates':True,'invitations':False,'reports':True},
            'price':{'amount_minor':amount,'currency':'SAR','interval':'month'},
            'access_policy':{'grace_days':days,'pending_access':pending},**changes}


def contract(**changes):
    d=definition()
    return dict(status='active',revision=1,plan_code='continuity',version=1,
                period_start='2026-12-01T00:00:00+00:00',period_end='2027-01-01T00:00:00+00:00',
                limits=d['limits'],features=d['features'],access_policy=d['access_policy'],**changes)


def publish(admin,code='continuity',revision=0,**options):
    result=admin.put('/api/admin/commercial/plans/'+code,json={'revision':revision,'definition':definition(**options)})
    assert result.status_code==200,result.text
    result=admin.post('/api/admin/commercial/plans/'+code+'/publish',json={'revision':revision+1})
    assert result.status_code==200,result.text
    return result.json()


def enroll(system,**options):
    app,admin,owner,_=system
    publish(admin,**options)
    tid=owner.post('/api/account/tenants',json={'name':'Continuity','request_key':uuid4().hex}).json()['id']
    path='/api/account/tenants/'+tid+'/billing'
    body={'request_key':uuid4().hex,'revision':0,'plan_code':'continuity','version':1,
          'period_start':'2026-12-01T00:00:00Z','period_end':'2027-01-01T00:00:00Z'}
    result=owner.post(path+'/enroll',json=body);assert result.status_code==200,result.text
    return tid,path,body,result.json()


def test_policy_validation_and_legacy_shape():
    value=plans.definition(definition())
    assert value['access_policy']=={'grace_days':7,'pending_access':'previous_contract'}
    legacy=definition();legacy.pop('access_policy')
    assert 'access_policy' not in plans.definition(legacy)
    for policy in (None,{}, {'grace_days':True,'pending_access':'deny'},
                   {'grace_days':-1,'pending_access':'deny'},{'grace_days':366,'pending_access':'deny'},
                   {'grace_days':1.5,'pending_access':'deny'},{'grace_days':1,'pending_access':'always'},
                   {'grace_days':1,'pending_access':'deny','extra':True}):
        with pytest.raises(DomainError):plans.definition({**definition(),'access_policy':policy})


def test_grace_exact_instants_offsets_and_no_early_or_unpaid_access():
    row=contract()
    assert rules.effective_status(row,'2027-01-01T00:00:00+00:00')=='grace'
    assert rules.effective_status(row,'2027-01-08T00:00:00+00:00')=='expired'
    assert rules.effective_status(row,'2027-01-07T23:59:59.999999+00:00')=='grace'
    assert rules.effective_status(row,'2027-01-08T03:00:00+03:00')=='expired'
    assert rules.effective_status(row,'2026-11-30T23:59:59+00:00')=='not_started'
    for state in ('pending','cancelled'):
        denied={**row,'status':state}
        assert rules.effective_status(denied,'2027-01-02T00:00:00+00:00')==state
        with pytest.raises(DomainError):rules.require_feature(denied,'reports','2027-01-02T00:00:00+00:00')
    legacy={k:v for k,v in row.items() if k!='access_policy'}
    assert rules.effective_status(legacy,'2027-01-01T00:00:00+00:00')=='expired'
    extreme={**row,'period_end':'9999-12-31T23:59:59+00:00'}
    with pytest.raises(DomainError,match='BILLING_ACCESS_PERIOD_INVALID'):rules.access_deadline(extreme)


def test_policy_pinned_and_old_editor_cannot_drop_it(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,result=enroll(system)
    assert result['subscription']['access_policy']==definition()['access_policy']
    legacy=definition();legacy.pop('access_policy')
    response=admin.put('/api/admin/commercial/plans/continuity',json={'revision':1,'definition':legacy})
    assert response.status_code==409,response.text
    publish(admin,revision=1,days=30)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-05T00:00:00+00:00')
    current=owner.get(path).json()
    assert current['effective_status']=='grace'
    assert current['access']['until']=='2027-01-08T00:00:00+00:00'
    assert current['subscription']['version']==1
    # Owner-supplied policy cannot replace the pinned published policy.
    other=owner.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    result=owner.post('/api/account/tenants/'+other+'/billing/enroll',json={**body,'access_policy':{'grace_days':365,'pending_access':'previous_contract'}})
    assert result.status_code==200,result.text
    assert result.json()['subscription']['access_policy']['grace_days']==7


def renew_body(current,**changes):
    return {'request_key':uuid4().hex,'revision':current['revision'],'plan_code':'paid','version':1,
            'period_start':'2027-01-01T00:00:00Z','period_end':'2027-02-01T00:00:00Z',**changes}


def test_pending_renewal_preserves_only_old_features_and_both_quota_limits(system,monkeypatch):
    from sqlalchemy import insert
    from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
    app,admin,owner,other=system
    tid,path,body,initial=enroll(system)
    event=owner.get('/api/auth/me').json()['user']['scope_id']
    with app.state.engine.begin() as tx:tx.execute(insert(resource_ownerships).values(kind='event',resource_id=event,tenant_id=tid))
    publish(admin,code='paid',amount=1000,days=30,limits={'sites':2,'devices':2,'users':2},
            features={'certificates':False,'invitations':True,'reports':False})
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    request=renew_body(initial['subscription'])
    result=owner.post(path+'/renew',json=request);assert result.status_code==200,result.text
    assert owner.post(path+'/renew',json=request).json()==result.json()
    current=owner.get(path).json()
    assert current['effective_status']=='pending_with_access'
    assert current['subscription']['status']=='pending' and result.json()['invoice']['status']=='open'
    assert current['access']['source']=='previous' and current['access']['plan_code']=='continuity'
    assert current['access']['until']=='2027-01-08T00:00:00+00:00'
    assert current['access']['limits']['users']==2
    assert owner.post('/api/admin/events/'+event+'/certificate-templates',json={'name':'Grace template'}).status_code==200
    assert owner.post('/api/admin/events/'+event+'/guest-lists',json={'name':'Not paid yet'}).status_code==403
    with app.state.engine.begin() as tx:
        billing.require_feature(tx,tid,'reports')
        with pytest.raises(DomainError,match='TENANT_FEATURE_DISABLED'):billing.require_feature(tx,tid,'invitations')
        rules.require_capacity(current['subscription'],'users',1,billing.now())
        with pytest.raises(DomainError,match='TENANT_QUOTA_EXCEEDED'):rules.require_capacity(current['subscription'],'users',2,billing.now())
    invoice=result.json()['invoice']
    settlement=admin.post('/api/admin/tenants/'+tid+'/billing/invoices/'+invoice['id']+'/reconcile',json={
        'request_key':uuid4().hex,'reference':uuid4().hex,'amount_minor':1000,'currency':'SAR'})
    assert settlement.status_code==200,settlement.text
    current=owner.get(path).json()
    assert current['effective_status']=='active' and current['access']['source']=='current'
    assert current['access']['plan_code']=='paid'
    assert owner.post('/api/admin/events/'+event+'/certificate-templates',json={'name':'Old feature denied'}).status_code==403
    assert owner.post('/api/admin/events/'+event+'/guest-lists',json={'name':'Paid feature'}).status_code==200


def test_repeated_pending_replacement_never_extends_or_chains_old_access(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    publish(admin,code='paid',amount=1000,days=365)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    first=owner.post(path+'/renew',json=renew_body(initial['subscription']));first.raise_for_status()
    publish(admin,code='paid',revision=1,amount=2000,days=365)
    next_body=renew_body(first.json()['subscription'],version=2)
    changed=owner.post(path+'/change',json=next_body);changed.raise_for_status()
    row=changed.json()['subscription']
    assert row['previous_access']['plan_code']=='continuity'
    assert 'previous_access' not in row['previous_access']
    assert owner.get(path).json()['access']['until']=='2027-01-08T00:00:00+00:00'
    monkeypatch.setattr(billing,'now',lambda:'2027-01-08T00:00:00+00:00')
    assert owner.get(path).json()['effective_status']=='pending'
    with app.state.engine.begin() as tx:
        with pytest.raises(DomainError,match='SUBSCRIPTION_INACTIVE'):billing.require_feature(tx,tid,'reports')
    again=owner.post(path+'/change',json=renew_body(row,version=1));again.raise_for_status()
    assert 'previous_access' not in again.json()['subscription']


def test_initial_unpaid_and_explicit_deny_never_gain_access(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system,amount=1000,days=365)
    assert owner.get(path).json()['access']['source']=='none'
    with app.state.engine.begin() as tx:
        with pytest.raises(DomainError,match='SUBSCRIPTION_INACTIVE'):billing.reserve(tx,tid,'devices','unpaid')
    # A separately activated prior contract can explicitly prohibit pending continuity.
    publish(admin,code='free-deny',pending='deny')
    active=owner.post(path+'/change',json={**body,'revision':1,'plan_code':'free-deny','request_key':uuid4().hex});active.raise_for_status()
    publish(admin,code='paid',amount=2000)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    assert owner.get(path).json()['effective_status']=='grace'
    changed=owner.post(path+'/renew',json=renew_body(active.json()['subscription']));changed.raise_for_status()
    assert owner.get(path).json()['effective_status']=='pending'
    assert 'previous_access' not in changed.json()['subscription']


def test_reconciliation_rechecks_quota_and_keeps_reference_retryable(system,monkeypatch):
    from app.application.ports import persistence
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    publish(admin,code='paid',amount=1000,limits={'sites':1,'devices':1,'users':1})
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    pending=owner.post(path+'/renew',json=renew_body(initial['subscription']));pending.raise_for_status()
    # Simulate resources imported by another internal integration before settlement.
    with app.state.engine.begin() as tx:persistence.tenant_billing.reserve(tx,tid,'users','imported-member')
    url='/api/admin/tenants/'+tid+'/billing/invoices/'+pending.json()['invoice']['id']+'/reconcile'
    request={'request_key':uuid4().hex,'reference':uuid4().hex,'amount_minor':1000,'currency':'SAR'}
    response=admin.post(url,json=request)
    assert response.status_code==409,response.text
    assert response.json()['detail']=='TENANT_QUOTA_EXCEEDED'
    assert owner.get(path).json()['subscription']['status']=='pending'
    with app.state.engine.begin() as tx:persistence.tenant_billing.release(tx,tid,'users','imported-member')
    success=admin.post(url,json=request);assert success.status_code==200,success.text
    assert admin.post(url,json=request).json()==success.json()


def test_cancel_and_closure_override_grace_and_pending_continuity(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    publish(admin,code='paid',amount=1000)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    pending=owner.post(path+'/renew',json=renew_body(initial['subscription']));pending.raise_for_status()
    assert owner.get(path).json()['access']['source']=='previous'
    closed=owner.post(path.removesuffix('/billing')+'/closure',json={'revision':0,'retention_days':30});closed.raise_for_status()
    assert owner.get(path).json()['access']['available'] is False
    assert owner.get(path).json()['access']['blocked_by']=='tenant_inactive'
    with app.state.engine.begin() as tx:
        with pytest.raises(DomainError,match='TENANT_SUSPENDED'):billing.require_feature(tx,tid,'reports')
    # Pure cancellation must invalidate a carried snapshot even if one is retained historically.
    cancelled={**pending.json()['subscription'],'status':'cancelled'}
    assert rules.access_contract(cancelled,billing.now()) is None
    assert rules.effective_status(cancelled,billing.now())=='cancelled'


def test_unsubscribed_access_view_preserves_explicit_compatibility():
    view=rules.access_view(None,'2027-01-02T00:00:00+00:00')
    assert view['available'] is True and view['source']=='unsubscribed'
    assert rules.access_view(None,'2027-01-02T00:00:00+00:00',False)['available'] is False


@pytest.mark.parametrize('start,deadline',[('2027-01-05','2027-01-05'),('2027-01-10','2027-01-08')])
def test_settling_future_renewal_does_not_cut_off_unexpired_previous_access(system,monkeypatch,start,deadline):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    publish(admin,code='paid',amount=1000)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    pending=owner.post(path+'/renew',json=renew_body(initial['subscription'],
        period_start=start+'T00:00:00Z',period_end=start.replace('2027-01','2027-02')+'T00:00:00Z'));pending.raise_for_status()
    invoice=pending.json()['invoice']
    paid=admin.post('/api/admin/tenants/'+tid+'/billing/invoices/'+invoice['id']+'/reconcile',json={
        'request_key':uuid4().hex,'reference':uuid4().hex,'amount_minor':1000,'currency':'SAR'});paid.raise_for_status()
    assert owner.get(path).json()['access']['source']=='previous'
    assert owner.get(path).json()['effective_status']=='scheduled_with_access'
    assert owner.get(path).json()['access']['until']==deadline+'T00:00:00+00:00'
    from app.application import tenant_overview
    monkeypatch.setattr(tenant_overview,'now',billing.now)
    overview=owner.get(path.removesuffix('/billing')+'/overview')
    assert overview.status_code==200,overview.text
    assert overview.json()['access']['until']==deadline+'T00:00:00+00:00'
    monkeypatch.setattr(billing,'now',lambda:start+'T00:00:00+00:00')
    assert owner.get(path).json()['access']['source']=='current'


def test_larger_pending_target_never_relaxes_previous_quota_or_deadline():
    old=contract()
    pending={**old,'status':'pending','limits':{'users':100,'sites':None,'devices':100},
             'access_policy':{'grace_days':365,'pending_access':'previous_contract'},'previous_access':old}
    assert rules.capacity_limits(pending,'2027-01-02T00:00:00Z')==old['limits']
    assert rules.access_view(pending,'2027-01-02T00:00:00Z')['until']=='2027-01-08T00:00:00+00:00'
    with pytest.raises(DomainError,match='TENANT_QUOTA_EXCEEDED'):
        rules.require_capacity(pending,'users',3,'2027-01-02T00:00:00Z')


def test_unrepresentable_grace_end_rolls_back_enrollment(system):
    app,admin,owner,_=system
    publish(admin,days=365)
    tid=owner.post('/api/account/tenants',json={'name':'Boundary','request_key':uuid4().hex}).json()['id']
    path='/api/account/tenants/'+tid+'/billing'
    response=owner.post(path+'/enroll',json={'revision':0,'request_key':uuid4().hex,'plan_code':'continuity','version':1,
        'period_start':'9999-11-01T00:00:00Z','period_end':'9999-12-01T00:00:00Z'})
    assert response.status_code==422,response.text
    assert response.json()['detail']=='BILLING_ACCESS_PERIOD_INVALID'
    assert owner.get(path).json()['subscription'] is None
    assert owner.get(path).json()['invoices']==[]


@pytest.mark.parametrize('bad',['9999-12-31T23:59:59-01:00','0001-01-01T00:00:00+01:00'])
@pytest.mark.parametrize('action',['enroll','change','renew','schedule'])
def test_out_of_range_utc_offsets_fail_without_writes(system,action,bad):
    app,admin,owner,_=system
    if action=='schedule':
        from test_tenant_renewal import prepare
        tid,url,body=prepare(system)
        billing_path=url.replace('/renewals','/billing')
    else:
        tid,billing_path,body,initial=enroll(system)
        if action=='enroll':
            tid=owner.post('/api/account/tenants',json={'name':'Range','request_key':uuid4().hex}).json()['id']
            billing_path='/api/account/tenants/'+tid+'/billing'
        else:body={**body,'revision':initial['subscription']['revision']}
        url=billing_path+'/'+action
    before=owner.get(billing_path).json()
    response=owner.post(url,json={**body,'request_key':uuid4().hex,'period_start':bad})
    assert response.status_code==422,response.text
    assert response.json()['detail']=='BILLING_PERIOD_INVALID'
    after=owner.get(billing_path).json()
    assert after['subscription']==before['subscription'] and after['invoices']==before['invoices']
    if action=='schedule':assert owner.get(url).json()['renewals']==[]


def test_schedule_rejects_unrepresentable_published_grace_without_consuming_slot(system):
    from test_tenant_renewal import prepare
    app,admin,owner,_=system
    tid,url,body=prepare(system)
    publish(admin,days=365)
    response=owner.post(url,json={**body,'plan_code':'continuity','period_start':'9999-11-01T00:00:00Z','period_end':'9999-12-01T00:00:00Z'})
    assert response.status_code==422,response.text
    assert response.json()['detail']=='BILLING_ACCESS_PERIOD_INVALID'
    assert owner.get(url).json()['renewals']==[]
    assert owner.post(url,json=body).status_code==200


def test_unpaid_changes_retain_upcoming_activated_source_without_early_access(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    # An activated future period with no other still-usable predecessor.
    monkeypatch.setattr(billing,'now',lambda:'2027-01-09T00:00:00+00:00')
    future=owner.post(path+'/renew',json=renew_body(initial['subscription'],plan_code='continuity',
        period_start='2027-01-10T00:00:00Z',period_end='2027-02-10T00:00:00Z'));future.raise_for_status()
    publish(admin,code='paid',amount=1000,features={'invitations':True,'reports':False,'certificates':False})
    request=renew_body(future.json()['subscription'],period_start='2027-01-10T00:00:00Z',period_end='2027-02-10T00:00:00Z')
    changed=owner.post(path+'/change',json=request);changed.raise_for_status()
    assert changed.json()['subscription'].get('previous_access',{}).get('plan_code')=='continuity'
    assert owner.get(path).json()['access']['available'] is False
    again=owner.post(path+'/change',json={**request,'revision':changed.json()['subscription']['revision'],'request_key':uuid4().hex});again.raise_for_status()
    assert again.json()['subscription']['previous_access']==changed.json()['subscription']['previous_access']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-10T00:00:00+00:00')
    current=owner.get(path).json()['access']
    assert current['available'] is True and current['source']=='previous'
    assert current['features']['reports'] is True and current['features']['invitations'] is False
    assert current['until']=='2027-02-17T00:00:00+00:00'


@pytest.mark.parametrize('amount',[0,1000])
def test_paid_change_cannot_discard_one_of_two_activated_periods(system,monkeypatch,amount):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    future=owner.post(path+'/renew',json=renew_body(initial['subscription'],plan_code='continuity',period_start='2027-01-05T00:00:00Z',period_end='2027-02-05T00:00:00Z'));future.raise_for_status()
    assert owner.get(path).json()['access']['source']=='previous'
    publish(admin,code='paid',amount=amount)
    before=owner.get(path).json()
    change=owner.post(path+'/change',json=renew_body(future.json()['subscription'],period_start='2027-01-05T00:00:00Z',period_end='2027-02-05T00:00:00Z'))
    assert change.status_code==409,change.text
    assert change.json()['detail']=='BILLING_FUTURE_REPLACEMENT_CONFLICT'
    assert owner.get(path).json()['subscription']==before['subscription']
    assert owner.get(path).json()['invoices']==before['invoices']


def test_admin_and_owner_access_views_match_and_respect_suspension(system,monkeypatch):
    app,admin,owner,_=system
    tid,path,body,initial=enroll(system)
    publish(admin,code='paid',amount=1000)
    monkeypatch.setattr(billing,'now',lambda:'2027-01-02T00:00:00+00:00')
    changed=owner.post(path+'/renew',json=renew_body(initial['subscription']));changed.raise_for_status()
    for closed in (False,True):
        if closed:owner.post(path.removesuffix('/billing')+'/closure',json={'revision':0,'retention_days':30}).raise_for_status()
        expected=owner.get(path).json()['access']
        actual=admin.get('/api/admin/tenants/'+tid+'/billing')
        assert actual.status_code==200,actual.text
        assert actual.json().get('access')==expected
    assert admin.get('/api/admin/tenants/missing/billing').status_code==404
