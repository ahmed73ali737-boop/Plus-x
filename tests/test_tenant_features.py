"""Published feature flags gate new work, preserving old data and security actions."""
import pytest
from sqlalchemy import insert
from test_tenant_billing import system, setup
from app.application import tenant_billing as billing, certificate_service, invitation_service
from app.application import self_certificate_access
from app.domain.errors import DomainError
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships


def test_mapped_features_actual_http_paths_and_expiry(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    principal=owner.get('/api/auth/me').json()['user']
    event=principal['scope_id']
    base='/api/admin/events/'+event
    with app.state.engine.begin() as tx:
        tx.execute(insert(resource_ownerships).values(kind='event',resource_id=event,tenant_id=tenant))
    template=owner.post(base+'/certificate-templates',json={'name':'Existing template'})
    assert template.is_success,template.text
    issue={'template_id':template.json()['id'],'request_key':'feature-issue','recipient_key':'recipient',
           'award_key':'award','data':{'participant_name':'Ahmed','course_title':'Systems','issuer_name':'Training'}}
    assert owner.post(path+'/enroll',json=body).is_success
    for endpoint,payload in (('/certificate-templates',{'name':'Denied'}),('/certificates',issue),
                             ('/certificates/import/preview',{}),('/certificates/import/commit',{}),
                             ('/invitations',{}),('/invitations/import/preview',{}),
                             ('/invitations/import/commit',{}),('/guest-lists',{'name':'Denied'})):
        denied=owner.post(base+endpoint,json=payload)
        assert denied.status_code==403,(endpoint,denied.text)
        assert denied.json()['detail']=='TENANT_FEATURE_DISABLED'
    for url in ('/api/admin/sites/'+event+'/metrics',base+'/guests/export'):
        assert owner.get(url).status_code==403
    assert owner.get(base+'/certificate-templates').is_success
    with app.state.engine.begin() as tx:
        with pytest.raises(DomainError,match='TENANT_FEATURE_DISABLED'):
            certificate_service.issue(tx,event,issue)
        with pytest.raises(DomainError,match='TENANT_FEATURE_DISABLED'):
            invitation_service._approve(tx,{'id':event},{},{})
        assert not self_certificate_access.owner_can_accept(tx,principal['id'],event)
    definition={'name':'Enabled','limits':{'sites':1,'devices':1,'users':2},
                'features':{'certificates':True,'invitations':True,'reports':True},
                'price':{'amount_minor':0,'currency':'KWD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    # Publishing alone never upgrades a pinned contract.
    assert owner.get('/api/admin/sites/'+event+'/metrics').status_code==403
    assert owner.post(path+'/change',json={**body,'request_key':'features-on','revision':1,'version':2}).is_success
    assert owner.post(base+'/certificate-templates',json={'name':'Enabled'}).is_success
    issued=owner.post(base+'/certificates',json=issue)
    assert issued.is_success,issued.text
    assert owner.post(base+'/guest-lists',json={'name':'Enabled'}).is_success
    assert owner.get('/api/admin/sites/'+event+'/metrics').is_success
    assert owner.get(base+'/guests/export').is_success
    from test_invitations import policy, accept
    with app.state.engine.begin() as tx:
        policy(tx,{'id':event})
        invite,token=invitation_service.create_invitation(tx,event,{'name':'Guest','phone':'777123456'})
        from app.application.ports import persistence
        approved=accept(tx,persistence.sites.get(tx,event),token)
        assert approved['status']=='approved'
        assert self_certificate_access.owner_can_accept(tx,principal['id'],event)
    revision=owner.get(path).json()['subscription']['revision']
    monkeypatch.setattr(billing,'now',lambda:'2027-01-01T00:00:00+00:00')
    current=owner.get(path).json()
    assert current['effective_status']=='expired' and current['subscription']['revision']==revision
    assert owner.post(base+'/certificate-templates',json={'name':'Expired'}).status_code==403
    assert owner.get('/api/admin/sites/'+event+'/metrics').status_code==403
    assert owner.get(base+'/certificates').is_success
    monkeypatch.setattr(billing,'now',lambda:'2026-12-03T00:00:00+00:00')
    assert owner.post(path+'/cancel',json={'request_key':'cancel-feature','revision':revision}).is_success
    assert owner.get(path).json()['effective_status']=='cancelled'
    assert owner.post(base+'/certificate-templates',json={'name':'Cancelled'}).status_code==403
    assert owner.get(base+'/certificate-templates').is_success
    assert owner.post(base+'/invitations/'+invite['id']+'/rotate').status_code==403
    assert owner.post(base+'/invitations/'+invite['id']+'/revoke').is_success
    assert owner.post(base+'/certificates/'+issued.json()['certificate']['id']+'/revoke',
                      json={'reason':'Security revocation remains available'}).is_success


def test_effective_status_boundary_rules():
    from app.domain.tenant_billing import effective_status
    row={'status':'active','period_start':'2026-12-01','period_end':'2027-01-01'}
    assert effective_status(None,'2026-12-03')=='unsubscribed'
    assert effective_status(row,'2026-11-30')=='not_started'
    assert effective_status(row,'2026-12-01')=='active'
    assert effective_status(row,'2027-01-01')=='expired'
    assert effective_status({**row,'status':'pending'},'2027-01-01')=='pending'
