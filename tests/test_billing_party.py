"""Declared party, immutable snapshots and delegated access. Written; final batch executes."""
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from test_tenant_billing import system,setup

PROFILE=dict(kind='organization',legal_name='Example Company',registration_number='REG-1',tax_number='',country='KW',billing_address='Office 1',contact_name='Billing desk',billing_email='billing@example.test',phone='')

def save(owner,path,revision=0,**data):
    return owner.put(path,json={'request_key':uuid4().hex,'revision':revision,'profile':{**PROFILE,**data}})

def member(owner,other,tenant):
    base='/api/account/tenants/'+tenant
    token=owner.post(base+'/invitations').json()['token']
    assert other.post('/api/account/tenants/invitations/accept',json={'token':token}).is_success
    return next(m['user_id'] for m in owner.get(base).json()['members'] if m['role']!='owner')

def grant(owner,path,user_id,revision=0,enabled=True):
    return owner.post(path+'/delegations',json={'request_key':uuid4().hex,'user_id':user_id,'revision':revision,'enabled':enabled})

def test_party_explicit_snapshot_and_preview_staleness(system):
    app,admin,owner,other=system
    tenant,billing,body=setup(system)
    path=billing.removesuffix('/billing')+'/billing-party'
    assert owner.get(path).json()['profile'] is None
    original=owner.post(billing+'/enroll',json=body).json()
    assert 'subscriber_party' not in original['invoice']
    assert save(owner,path).is_success
    change={**body,'revision':1,'request_key':'replace'}
    quote=owner.post(billing+'/preview/change',json=change).json()
    assert quote['subscriber_party']['data']['legal_name']=='Example Company'
    assert save(owner,path,1,legal_name='Updated Company').is_success
    assert owner.post(billing+'/change',json={**change,'preview_token':quote['preview_token']}).json()['detail']=='BILLING_PREVIEW_STALE'
    quote=owner.post(billing+'/preview/change',json=change).json()
    changed=owner.post(billing+'/change',json={**change,'preview_token':quote['preview_token']})
    assert changed.is_success,changed.text
    assert changed.json()['invoice']['subscriber_party']['revision']==2
    assert save(owner,path,2,legal_name='Third Company').is_success
    invoices=owner.get(billing).json()['invoices']
    assert next(i for i in invoices if i['id']==changed.json()['invoice']['id'])['subscriber_party']['data']['legal_name']=='Updated Company'
    assert 'subscriber_party' not in next(i for i in invoices if i['id']==original['invoice']['id'])

def test_delegate_read_only_revocable_and_membership_fenced(system):
    app,admin,owner,other=system
    tenant,billing,body=setup(system)
    path=billing.removesuffix('/billing')+'/billing-party'
    uid=member(owner,other,tenant)
    assert owner.post(billing+'/enroll',json=body).is_success
    assert save(owner,path).is_success
    assert other.get(billing).status_code==403
    assert grant(owner,path,uid).is_success
    assert other.get(billing).json()['billing_permissions']=={'read':True,'manage':False,'source':'delegated'}
    assert other.get(billing+'/history').is_success
    assert other.get(path).json()['delegations']==[]
    assert save(other,path,1).status_code==403
    assert grant(other,path,uid,1).status_code==403
    assert other.get(path+'/delegations/'+uid).status_code==403
    assert other.post(billing+'/cancel',json={'revision':1,'request_key':'denied'}).status_code==403
    assert other.post(billing+'/preview/change',json={**body,'revision':1}).status_code==403
    assert grant(owner,path,uid,1,False).is_success
    assert other.get(billing).status_code==403
    assert grant(owner,path,uid,2).is_success
    assert owner.delete('/api/account/tenants/'+tenant+'/members/'+uid).is_success
    assert other.get(billing).status_code==404
    assert member(owner,other,tenant)==uid
    assert other.get(billing).status_code==403
    assert grant(owner,path,uid,3).is_success
    assert other.get(billing).is_success

def test_party_revision_idempotence_scope_and_concurrent_write(system):
    app,admin,owner,other=system
    tenant,billing,_=setup(system)
    path=billing.removesuffix('/billing')+'/billing-party'
    payload={'request_key':'party-once','revision':0,'profile':PROFILE}
    first=owner.put(path,json=payload)
    assert first.is_success,first.text
    assert owner.put(path,json=payload).json()==first.json()
    assert owner.put(path,json={**payload,'profile':{**PROFILE,'legal_name':'conflicting'}}).status_code==409
    assert owner.put(path,json=payload,headers={'X-CSRF':'bad'}).status_code==403
    assert other.get(path).status_code==404
    assert admin.get(path).status_code==404
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda n:save(owner,path,1,legal_name='Company '+str(n)),range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    assert owner.get(path+'?limit=101').status_code==409

def test_transfer_invalidates_old_grants_and_deactivation_denies(system):
    from sqlalchemy import update
    from app.infrastructure.persistence.tables import users
    app,admin,owner,other=system
    tenant,billing,_=setup(system,limits={'sites':1,'devices':1,'users':3})
    base=billing.removesuffix('/billing');path=base+'/billing-party'
    uid=member(owner,other,tenant)
    token=owner.post(base+'/invitations').json()['token']
    assert admin.post('/api/account/tenants/invitations/accept',json={'token':token}).is_success
    rows=owner.get(base).json()['members'];target=next(m['user_id'] for m in rows if m['role']!='owner' and m['user_id']!=uid)
    assert grant(owner,path,uid).is_success
    offer=owner.post(base+'/ownership-transfers',json={'target_user_id':target,'request_key':uuid4().hex}).json()['transfer']
    assert admin.post(base+'/ownership-transfers/'+offer['id']+'/accept').is_success
    assert other.get(billing).status_code==403
    assert grant(admin,path,uid,1).is_success
    assert other.get(billing).is_success
    with app.state.engine.begin() as tx:tx.execute(update(users).where(users.c.id==uid).values(active=0))
    assert other.get(billing).status_code in (401,403,404)


def test_waiting_delegated_read_rechecks_revocation_postgresql(system,monkeypatch):
    """Real row-lock fence; only native PostgreSQL can establish this evidence."""
    import threading
    import pytest
    from app.application import billing_party
    from app.application.ports import persistence
    app,admin,owner,other=system
    if app.state.engine.dialect.name!='postgresql':pytest.skip('native PostgreSQL row-lock acceptance required')
    tenant,billing,_=setup(system)
    path=billing.removesuffix('/billing')+'/billing-party'
    uid=member(owner,other,tenant)
    assert grant(owner,path,uid).is_success
    owner_id=next(m['user_id'] for m in owner.get(billing.removesuffix('/billing')).json()['members'] if m['role']=='owner')
    actor={'id':owner_id,'role':'staff'}
    # Take the same ordered user-before-tenant locks as the command. The reader
    # starts while revoke is uncommitted and must reauthorize after the wait.
    started=threading.Event();original=persistence.billing_party.lock_users
    def observed(tx,ids):
        if ids==[uid]:started.set()
        return original(tx,ids)
    monkeypatch.setattr(persistence.billing_party,'lock_users',observed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with app.state.engine.begin() as tx:
            billing_party._owner(tx,actor,tenant,uid)
            future=pool.submit(other.get,billing)
            assert started.wait(5)
            assert not future.done()
            billing_party.delegate(tx,actor,tenant,{'user_id':uid,'revision':1,'request_key':'revoke-wait','enabled':False})
        assert future.result(timeout=10).status_code==403


def test_read_delegation_never_grants_payment_trial_or_tax_access(system):
    _, _, owner, reader = system
    tenant, billing, body = setup(system, amount=1000)
    base = billing.removesuffix('/billing')
    actor = member(owner, reader, tenant)
    invoice = owner.post(billing+'/enroll',json=body).json()['invoice']
    assert grant(owner,base+'/billing-party',actor).is_success
    assert reader.get(billing).json()['billing_permissions']['source']=='delegated'
    trial = dict(invoice_id=invoice['id'], amount_minor=1000, currency='KWD', scenario='paid', request_key=uuid4().hex)
    url = billing+'/payment-trials'
    assert owner.post(url,json=trial).is_success
    assert reader.get(url).status_code==403
    assert reader.post(url,json=trial).status_code==403
    assert reader.get(base+'/service-settings/tax-drafts').status_code==403
    assert owner.post(base+'/closure',json={'revision':0,'retention_days':10}).is_success
    assert owner.post(url,json=trial).status_code==403
    assert len(owner.get(url).json()['items'])==1
