"""Integrated cutover, real resource quotas and closed operational boundaries."""
from uuid import uuid4
from test_resource_ownership import app,prepare,apply
from test_tenant_ownership import login,PREFIX


def publish(admin,limits):
    definition={'name':'Integrated','limits':limits,'features':{},'price':{'amount_minor':0,'currency':'USD','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/integrated',json={'revision':0,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/integrated/publish',json={'revision':1}).is_success


def enroll(owner,tenant):
    from datetime import datetime,timezone
    start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    end=start.replace(year=start.year+(start.month==12),month=start.month%12+1)
    return owner.post(PREFIX+'/'+tenant+'/billing/enroll',json={'request_key':uuid4().hex,'revision':0,
        'plan_code':'integrated','version':1,'period_start':start.isoformat(),'period_end':end.isoformat()})


def test_cutover_resource_device_member_quotas_and_closure(app):
    owner,uid,platform,pid,tenant,rows,digest=prepare(app)
    sites=sum(r['kind'] in ('event','agency') for r in rows)
    publish(platform,{'sites':sites,'devices':1,'users':2})
    with app.state.engine.begin() as tx: apply(tx,rows,digest)
    assert enroll(owner,tenant).is_success
    billing=PREFIX+'/'+tenant+'/billing'
    assert owner.get(billing).json()['usage']['sites']==sites
    event=next(r['id'] for r in rows if r['kind']=='event')
    assert owner.post('/api/admin/sites',json={'kind':'agency','parent_id':event,'title':'Over','slug':'over-limit'}).status_code==409
    invitation=owner.post(PREFIX+'/'+tenant+'/invitations').json()['token']
    assert platform.post(PREFIX+'/invitations/accept',json={'token':invitation}).is_success
    third,tid=login(app,2)
    token=owner.post(PREFIX+'/'+tenant+'/invitations').json()['token']
    assert third.post(PREFIX+'/invitations/accept',json={'token':token}).status_code==409
    assert owner.delete(PREFIX+'/'+tenant+'/members/'+pid).is_success
    assert third.post(PREFIX+'/invitations/accept',json={'token':token}).is_success
    devices='/api/admin/sites/'+event+'/devices'
    first=owner.post(devices,json={'name':'First','device_type':'operator'});assert first.is_success,first.text
    assert owner.post(devices,json={'name':'Second','device_type':'operator'}).status_code==409
    assert owner.patch(devices+'/'+first.json()['id'],json={'status':'disabled'}).is_success
    second=owner.post(devices,json={'name':'Second','device_type':'operator'});assert second.is_success,second.text
    assert owner.patch(devices+'/'+first.json()['id'],json={'status':'active'}).status_code==409
    assert owner.get(billing).json()['usage']['devices']==1
    assert owner.post(PREFIX+'/'+tenant+'/closure',json={'revision':0,'retention_days':7}).is_success
    assert owner.get('/api/admin/sites/'+event).status_code==403
    assert owner.post(devices,json={'name':'Closed','device_type':'operator'}).status_code==403
    assert owner.get(billing).is_success


def test_cutover_overquota_rolls_back_mapping_and_device_bindings(app):
    from sqlalchemy import select
    from app.infrastructure.persistence.resource_ownership_tables import resource_cutover,resource_ownerships
    from app.domain.errors import DomainError
    import pytest
    owner,uid,platform,pid,tenant,rows,digest=prepare(app)
    publish(platform,{'sites':1,'devices':1,'users':2})
    assert enroll(owner,tenant).is_success
    with pytest.raises(DomainError):
        with app.state.engine.begin() as tx: apply(tx,rows,digest)
    with app.state.engine.connect() as tx:
        assert tx.execute(select(resource_cutover)).first() is None
        assert tx.execute(select(resource_ownerships)).first() is None
    assert owner.get(PREFIX+'/'+tenant+'/billing').json()['usage']['sites']==0
