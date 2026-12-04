from uuid import uuid4
from sqlalchemy import insert
from test_tenant_support import app, actors, space, join


def test_owner_overview_aggregates_only_own_tenant(app,actors):
    (admin,_),(owner,_),(member,_),_=actors
    path=space(owner);other=space(admin);join(owner,member,path)
    for target,who in ((path,owner),(other,admin)):
        r=who.post(target+'/support',json={'kind':'request','subject':'Private subject','body':'Private message','request_key':uuid4().hex});r.raise_for_status()
        who.patch(target+'/support/'+r.json()['id'],json={'revision':1,'due_at':'2020-01-01T00:00:00Z'}).raise_for_status()
    from app.infrastructure.persistence.tenant_billing_tables import invoices
    with app.state.engine.begin() as tx:
        for tid,currency,state in ((path.split('/')[-1],'SAR','open'),(path.split('/')[-1],'KWD','settled'),(other.split('/')[-1],'SAR','open')):
            tx.execute(insert(invoices).values(id=uuid4().hex,tenant_id=tid,value={'currency':currency,'status':state,'amount_minor':999,'reference':'private'}))
    r=owner.get(path+'/overview');assert r.status_code==200,r.text
    data=r.json()
    assert data['members']=={'active':2,'inactive':0}
    assert data['support']=={'open':1,'pending':0,'closed':0,'overdue':1}
    assert data['invoice_counts']==[{'currency':'KWD','status':'settled','count':1},{'currency':'SAR','status':'open','count':1}]
    assert data['effective_status']=='unsubscribed'
    assert 'Private' not in r.text and 'reference' not in r.text and 'amount_minor' not in r.text
    assert r.headers['cache-control'].find('no-store')>=0
    assert member.get(path+'/overview').status_code==403
    assert admin.get(path+'/overview').status_code==404  # Platform role is not tenant ownership.
    assert owner.get(other+'/overview').status_code==404


def test_overview_remains_readable_when_closed_without_reopening(actors):
    _,(owner,_),_,_=actors
    path=space(owner)
    owner.post(path+'/closure',json={'revision':0,'retention_days':30}).raise_for_status()
    r=owner.get(path+'/overview');assert r.status_code==200,r.text
    assert r.json()['closure']['closed_at']
    assert r.json()['tenant']['state']=='suspended'
    assert owner.get(path).json()['closure']==r.json()['closure']


def test_admin_directory_is_bounded_filtered_and_not_a_membership_grant(actors):
    (admin,_),(owner,_),(member,_),_=actors
    ids=[]
    for name in ('Alpha % literal','Alpha other','Beta'):
        r=owner.post('/api/account/tenants',json={'name':name,'request_key':uuid4().hex});r.raise_for_status();ids.append(r.json()['id'])
    url='/api/admin/tenants'
    assert owner.get(url).status_code==403
    first=admin.get(url+'?limit=2');assert first.status_code==200,first.text
    data=first.json();assert len(data['tenants'])==2 and data['has_more']
    second=admin.get(url,params={'limit':2,'after':data['next_after']}).json()
    assert {x['id'] for x in data['tenants']+second['tenants']}==set(ids)
    assert not second['has_more'] and second['next_after'] is None
    assert len(admin.get(url,params={'q':'%'}).json()['tenants'])==1
    owner.post('/api/account/tenants/'+ids[0]+'/closure',json={'revision':0,'retention_days':30}).raise_for_status()
    assert [x['id'] for x in admin.get(url+'?state=closed').json()['tenants']]==[ids[0]]
    assert len(admin.get(url+'?state=active').json()['tenants'])==2
    assert admin.get(url+'?state=suspended').json()['tenants']==[]
    for query in ('limit=0','limit=101','state=invalid'):
        assert admin.get(url+'?'+query).status_code==422
    assert admin.get('/api/account/tenants/'+ids[0]+'/overview').status_code==404
    assert first.headers['cache-control'].find('no-store')>=0


def test_overview_distinguishes_reservations_resources_and_revoked_owner(app,actors):
    (_, _),(owner,oid),(member,mid),_=actors
    path=space(owner);join(owner,member,path);tid=path.split('/')[-1]
    from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
    from app.infrastructure.persistence.tenant_billing_tables import quota_reservations,subscriptions
    from app.infrastructure.persistence.tables import users
    from sqlalchemy import update
    with app.state.engine.begin() as tx:
        tx.execute(insert(resource_ownerships),[{'tenant_id':tid,'kind':kind,'resource_id':uuid4().hex} for kind in ('event','agency','organization')])
        tx.execute(insert(quota_reservations).values(tenant_id=tid,resource='sites',resource_key=uuid4().hex))
        tx.execute(insert(subscriptions).values(tenant_id=tid,value={'status':'active','period_start':'2020-01-01T00:00:00+00:00','period_end':'2020-02-01T00:00:00+00:00','limits':{'sites':5,'devices':0,'users':5}}))
        tx.execute(update(users).where(users.c.id==mid).values(active=0))
    d=owner.get(path+'/overview').json()
    assert d['resources']=={'event':1,'agency':1,'organization':1}
    assert d['quota_usage']['sites']==1 and d['members']=={'active':1,'inactive':1}
    assert d['effective_status']=='expired'
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==mid).values(active=1))
    offer=owner.post(path+'/ownership-transfers',json={'target_user_id':mid,'request_key':uuid4().hex});offer.raise_for_status()
    member.post(path+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept',json={}).raise_for_status()
    assert owner.get(path+'/overview').status_code==403
    assert member.get(path+'/overview').status_code==200
    member.delete(path+'/members/'+oid).raise_for_status()
    assert owner.get(path+'/overview').status_code==404


def test_overview_device_counts_follow_binding_and_status(app,actors):
    (admin,_),(owner,_),_,_=actors
    path=space(owner);foreign=space(admin);tid=path.split('/')[-1]
    from app.infrastructure.persistence.tables import devices,sites
    from app.infrastructure.persistence.device_tenant_tables import device_tenant_bindings
    from sqlalchemy import select
    with app.state.engine.begin() as tx:
        site=tx.execute(select(sites.c.id).limit(1)).scalar_one()
        for tenant,state in ((tid,'active'),(tid,'revoked'),(foreign.split('/')[-1],'active')):
            did=uuid4().hex
            tx.execute(insert(devices).values(id=did,site_id=site,name='Private device',device_type='tablet',token_hash=uuid4().hex,status=state,metadata_json={},created_at='2026-01-01T00:00:00+00:00'))
            tx.execute(insert(device_tenant_bindings).values(device_id=did,tenant_id=tenant))
    response=owner.get(path+'/overview')
    assert response.json()['devices']=={'active':1,'revoked':1}
    assert 'Private device' not in response.text and 'token_hash' not in response.text
