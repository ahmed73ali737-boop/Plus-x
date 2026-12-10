from test_tenant_billing import system, setup
from app.application import tenant_billing as billing
from app.application.tenant_renewal import run_batch
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals

def test_series_new_consent_applied_change_and_simulation(system,monkeypatch):
 app,admin,owner,other=system
 tenant,bpath,body=setup(system)
 body.update(period_start='2027-01-31T00:00:00Z',period_end='2027-02-28T00:00:00Z')
 assert owner.post(bpath+'/enroll',json=body).is_success
 path=bpath.replace('/billing','/renewals')
 req={**body,'revision':1,'request_key':'series1','consent':True,'worker_consent':True,'period_start':'2027-02-28T00:00:00Z','period_end':'2027-03-31T00:00:00Z','recurrence':{'consent':True,'cycles':3,'amount_cap_minor':0,'late_policy':'reject_expired'}}
 assert owner.post(path,json=req).is_success
 for moment in ['2027-02-28','2027-03-31','2027-04-30']:
  monkeypatch.setattr(billing,'now',lambda m=moment:m+'T00:00:00+00:00')
  assert run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)['applied']==1
 current=owner.get(bpath).json()['subscription']
 assert current['period_start'].startswith('2027-04-30') and current['period_end'].startswith('2027-05-31')
 req.update(request_key='series2',revision=current['revision'],period_start=current['period_end'],period_end='2027-06-30T00:00:00Z')
 r=owner.post(path,json=req);assert r.is_success,r.text
 draft=admin.get('/api/admin/commercial/plans').json()['plans'][0]['draft']
 draft={**draft,'price':{'amount_minor':0,'currency':'KWD','interval':'month'},'proration_preview':{'enabled':True,'basis':'seconds','rounding':'half_up'}}
 assert admin.put('/api/admin/commercial/plans/target',json={'revision':0,'definition':draft}).is_success
 assert admin.post('/api/admin/commercial/plans/target/publish',json={'revision':1}).is_success
 change={**body,'request_key':'change','revision':current['revision'],'plan_code':'target','version':1,'period_start':current['period_start'],'period_end':current['period_end']}
 q=owner.post(bpath+'/preview/change',json=change);assert q.is_success,q.text
 r=owner.post(bpath+'/change',json={**change,'preview_token':q.json()['preview_token']});assert r.is_success,r.text
 current=r.json()['subscription'];assert current['cycle_anchor']=='2027-01-31T00:00:00+00:00'
 sim=owner.post(bpath+'/preview/proration',json={'request_key':'sim','revision':current['revision'],'plan_code':'target','version':1,'effective_at':'2027-05-01T00:00:00Z'})
 assert sim.is_success,sim.text
 monkeypatch.setattr(billing,'now',lambda:'2027-05-31T00:00:00+00:00')
 result=run_batch(app.state.engine,SqlTenantRenewals(),dry_run=False)
 assert result['applied']==0 and result['errors']==1
