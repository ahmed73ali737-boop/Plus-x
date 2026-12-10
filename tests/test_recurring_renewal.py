from concurrent.futures import ThreadPoolExecutor
import pytest
from test_tenant_billing import system
from test_tenant_renewal import prepare
from app.application import tenant_billing as billing
from app.application.tenant_renewal import run_batch
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
from app.domain.recurring_renewal import boundary


def test_original_anchor_no_drift():
    assert boundary('2027-01-31T12:30:00+00:00','month',1)=='2027-02-28T12:30:00+00:00'
    assert boundary('2027-01-31T12:30:00+00:00','month',2)=='2027-03-31T12:30:00+00:00'
    assert boundary('2028-02-29T00:00:00+00:00','year',4)=='2032-02-29T00:00:00+00:00'


def schedule(system,**changes):
    app,admin,owner,other=system
    tenant,path,body=prepare(system)
    body.update(worker_consent=True,recurrence={'consent':True,'cycles':3,'amount_cap_minor':0,'late_policy':'reject_expired'});body.update(changes)
    r=owner.post(path,json=body);assert r.status_code==200,r.text
    return path,body,r.json()['renewal']


def test_finite_series_concurrency_restart_and_cancel(system,monkeypatch):
    app,admin,owner,other=system;path,body,row=schedule(system)
    assert owner.post(path,json=body).json()['renewal']['id']==row['id']
    assert other.get(path).status_code==404
    for month in (1,2):
        monkeypatch.setattr(billing,'now',lambda:f'2027-0{month}-01T00:00:00+00:00')
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False),range(2)))
        assert sum(r['applied'] for r in results)==1,results
    saved=owner.get(path).json()['renewals'][0];assert len(saved['cycles'])==2
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==3
    assert owner.post(path+'/'+row['id']+'/cancel',json={}).status_code==200
    monkeypatch.setattr(billing,'now',lambda:'2027-03-01T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==0


@pytest.mark.parametrize('policy,count', [('reject_expired',1),('skip_expired',2)])
def test_late_policy_does_not_backbill(system,monkeypatch,policy,count):
    app,admin,owner,other=system
    path,body,row=schedule(system,recurrence={'consent':True,'cycles':3,'amount_cap_minor':0,'late_policy':policy})
    monkeypatch.setattr(billing,'now',lambda:'2027-02-15T00:00:00+00:00')
    result=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==count
    assert result['errors']==(policy=='reject_expired')


def test_bounds_consent_and_immutable_command(system):
    app,admin,owner,other=system;path,body,row=schedule(system)
    for field,value in [('cycles',25),('amount_cap_minor',-1),('late_policy',''),('consent',False)]:
        assert owner.post(path,json={**body,'recurrence':{**body['recurrence'],field:value}}).status_code==409
    assert owner.post(path,json={**body,'worker_consent':False}).status_code==409


def test_paid_series_blocks_pending_and_resumes_after_attested_settlement(system,monkeypatch):
    app,admin,owner,other=system;tenant,path,body=prepare(system)
    definition={'name':'Paid','limits':{'sites':1,'devices':1,'users':2},'features':{},'price':{'amount_minor':123,'currency':'KWD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    request={**body,'version':2,'worker_consent':True,'recurrence':{'consent':True,'cycles':2,'amount_cap_minor':245,'late_policy':'reject_expired'}}
    assert owner.post(path,json=request).status_code==409
    request['recurrence']['amount_cap_minor']=246
    response=owner.post(path,json=request);assert response.status_code==200,response.text
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
    invoice=owner.get(path.replace('/renewals','/billing')).json()['subscription']['invoice_id']
    monkeypatch.setattr(billing,'now',lambda:'2027-02-01T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['errors']==1
    invoices=owner.get(path.replace('/renewals','/billing')).json()['invoices'];assert len(invoices)==2
    assert next(i for i in invoices if i['id']==invoice)['status']=='open'
    # Use public reconciliation route, with exact amount/currency and unique reference.
    result=admin.post('/api/admin/tenants/'+tenant+'/billing/invoices/'+invoice+'/reconcile',json={'request_key':'settle','reference':'settle-ref','amount_minor':123,'currency':'KWD'})
    assert result.status_code==200,result.text
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==3


def test_first_transition_preserves_original_subscription_month_end(system,monkeypatch):
    from test_tenant_billing import setup
    app,admin,owner,other=system;tenant,bpath,body=setup(system)
    body.update(period_start='2027-01-31T12:30:00Z',period_end='2027-02-28T12:30:00Z')
    assert owner.post(bpath+'/enroll',json=body).status_code==200
    path=bpath.replace('/billing','/renewals')
    request={**body,'revision':1,'request_key':'anchored','consent':True,'worker_consent':True,'period_start':'2027-02-28T12:30:00Z','period_end':'2027-03-31T12:30:00Z','recurrence':{'consent':True,'cycles':3,'amount_cap_minor':0,'late_policy':'reject_expired'}}
    r=owner.post(path,json=request);assert r.status_code==200,r.text
    for now,expected in [('2027-02-28T12:30:00+00:00','2027-03-31T12:30:00+00:00'),('2027-03-31T12:30:00+00:00','2027-04-30T12:30:00+00:00')]:
        monkeypatch.setattr(billing,'now',lambda:now)
        result=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False);assert result['applied']==1,result
        assert owner.get(bpath).json()['subscription']['period_end']==expected


def test_new_consent_and_change_keep_inherited_anchor(system,monkeypatch):
    from test_tenant_billing import setup
    app,admin,owner,other=system;tenant,bpath,body=setup(system)
    body.update(period_start='2027-01-31T00:00:00Z',period_end='2027-02-28T00:00:00Z')
    assert owner.post(bpath+'/enroll',json=body).is_success
    path=bpath.replace('/billing','/renewals');request={**body,'revision':1,'request_key':'series1','consent':True,'worker_consent':True,'period_start':'2027-02-28T00:00:00Z','period_end':'2027-03-31T00:00:00Z','recurrence':{'consent':True,'cycles':2,'amount_cap_minor':0,'late_policy':'reject_expired'}}
    assert owner.post(path,json=request).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-02-28T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
    current=owner.get(bpath).json()['subscription']
    change={**request,'request_key':'change','revision':current['revision'],'period_start':current['period_start'],'period_end':current['period_end']}
    assert owner.post(bpath+'/preview/change',json=change).is_success
    # Complete two cycles, then a new consent must retain Jan31, not current Mar31 by chance.
    monkeypatch.setattr(billing,'now',lambda:'2027-03-31T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
    current=owner.get(bpath).json()['subscription'];assert current['cycle_anchor']=='2027-01-31T00:00:00+00:00'
    request.update(request_key='series2',revision=current['revision'],period_start='2027-04-30T00:00:00Z',period_end='2027-05-31T00:00:00Z')
    r=owner.post(path,json=request);assert r.is_success,r.text
    monkeypatch.setattr(billing,'now',lambda:'2027-04-30T00:00:00+00:00')
    assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
    assert owner.get(bpath).json()['subscription']['period_end']=='2027-05-31T00:00:00+00:00'


def test_six_successful_cycles_do_not_exhaust_retry_budget(system,monkeypatch):
    app,admin,owner,other=system
    path,body,row=schedule(system,recurrence={'consent':True,'cycles':6,'amount_cap_minor':0,'late_policy':'reject_expired'})
    for month in range(1,7):
        monkeypatch.setattr(billing,'now',lambda:f'2027-{month:02}-01T00:00:00+00:00')
        r=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False);assert r['applied']==1,r
    saved=owner.get(path).json()['renewals'][0]
    assert saved['status']=='applied' and len(saved['cycles'])==6
    assert len(saved['worker_attempts'])==6
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==7


def test_all_expired_cycles_complete_without_claiming_application(system,monkeypatch):
    app,admin,owner,other=system
    path,body,row=schedule(system,recurrence={'consent':True,'cycles':2,'amount_cap_minor':0,'late_policy':'skip_expired'})
    monkeypatch.setattr(billing,'now',lambda:'2027-04-01T00:00:00+00:00')
    preview=run_batch(app.state.engine,SqlTenantRenewals());assert preview['errors']==0
    assert owner.get(path).json()['renewals'][0]['cycles']==[]
    r=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)
    assert r['applied']==0 and r['completed_without_application']==1 and r['errors']==0
    assert len(owner.get(path.replace('/renewals','/billing')).json()['invoices'])==1
