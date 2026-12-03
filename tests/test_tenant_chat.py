"""HTTP contract, tenant isolation, polling replay and delivery lease fencing."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.server import create_app
from app.application.ports import persistence
from app.application.auth_service import identify_request
from app.api.tenant_chat_routes import install_tenant_chat_routes
from app.infrastructure.persistence.tenant_chat_repository import SqlTenantChat
from app.infrastructure.persistence.tenant_chat_tables import outbox
from tests.test_tenant_support import actors, space, join


@pytest.fixture
def app(tmp_path):
    app=create_app('sqlite:///'+str(tmp_path/'chat.sqlite'),origin='http://testserver',seed_demo=True)
    persistence.install(tenant_chat=SqlTenantChat())
    # Standalone fixture wiring until composition-root integration.
    if not any(getattr(r,'path','').endswith('/chat/rooms') for r in app.routes):
        count=len(app.router.routes)
        install_tenant_chat_routes(app,app.state.engine,identify_request)
        app.router.routes[:]=app.router.routes[count:]+app.router.routes[:count]
    return app


def room(owner, base, ids):
    body={'name':'Private room','participant_ids':ids,'request_key':uuid4().hex}
    response=owner.post(base+'/chat/rooms',json=body)
    assert response.status_code==200,response.text
    assert owner.post(base+'/chat/rooms',json=body).json()==response.json()
    assert owner.post(base+'/chat/rooms',json={**body,'name':'changed'}).status_code==409
    return base+'/chat/rooms/'+response.json()['id']


def test_chat_private_idempotent_polling_and_revocation(actors,app):
    (other,_),(owner,oid),(member,mid),(peer,pid)=actors
    base,foreign=space(owner),space(other)
    for person in (member,peer,other):
        join(owner,person,base)
    path=room(owner,base,[mid,pid])
    assert owner.get(path).status_code==404
    response=owner.get(base+'/chat/rooms')
    assert response.is_success,response.text
    assert response.json()['rooms']==[]
    assert other.get(path).status_code==404
    assert member.get(foreign+'/chat/rooms/'+path.rsplit('/',1)[1]).status_code==404
    assert member.post(base+'/chat/rooms',json={'name':'bad','participant_ids':[mid],'request_key':uuid4().hex}).status_code==403
    assert owner.put(base+'/channels/email',json={'enabled':True,'provider_ref':'mail_primary'}).is_success
    assert member.get(base+'/channels').status_code==403
    assert owner.put(base+'/channels/email',json={'enabled':True,'provider_ref':'https://secret:password@provider'}).status_code==422
    payload={'body':'First message','request_key':uuid4().hex}
    with ThreadPoolExecutor(2) as pool:
        responses=list(pool.map(lambda _: member.post(path+'/messages',json=payload),range(2)))
    assert all(x.is_success for x in responses),[x.text for x in responses]
    assert responses[0].json()==responses[1].json()
    assert member.post(path+'/messages',json={**payload,'body':'changed'}).status_code==409
    assert peer.post(path+'/messages',json={'body':'Second','request_key':uuid4().hex}).json()['sequence']==2
    first=member.get(path+'?limit=1').json()
    assert first['has_more'] and first['next_cursor']==1 and first['transport']=='polling'
    second=member.get(path+'?after=1&limit=1').json()
    assert not second['has_more'] and second['messages'][0]['sequence']==2
    assert member.get(path+'?after=2').json()['messages']==[]
    assert member.get(path+'?after=3').status_code==422
    assert member.put(path+'/read',json={'sequence':2}).json()['last_read_sequence']==2
    assert member.put(path+'/read',json={'sequence':1}).json()['last_read_sequence']==2
    assert member.put(path+'/read',json={'sequence':3}).status_code==422
    with app.state.engine.connect() as tx:
        rows=tx.execute(select(outbox)).mappings().all()
        assert len(rows)==2 and all(r['state']=='pending' for r in rows)
    assert owner.delete(path+'/participants/'+mid).is_success
    assert member.get(path).status_code==404
    assert member.post(path+'/messages',json=payload).status_code==404
    assert owner.put(path+'/participants/'+mid).is_success
    assert member.get(path).is_success
    assert owner.delete(base+'/members/'+mid).is_success
    assert member.get(path).status_code==404
    join(owner,member,base)
    assert member.get(path).status_code==404  # Rejoining never resurrects room membership.
    assert owner.put(path+'/participants/'+mid).is_success
    assert member.get(path).is_success


def test_suspension_and_channel_validation(actors):
    (_, _),(owner,oid),(member,mid),_=actors
    base=space(owner)
    join(owner,member,base)
    path=room(owner,base,[oid,mid])
    assert owner.put(base+'/channels/sms',json={'enabled':True,'provider_ref':None}).status_code==422
    assert owner.put(base+'/channels/sms',json={'enabled':True,'provider_ref':'ref','secret':'not allowed'}).status_code==422
    assert owner.post(path+'/messages',json={'body':'a'*5001,'request_key':uuid4().hex}).status_code==422
    assert owner.post(base+'/lifecycle',json={'state':'suspended','revision':1}).is_success
    assert member.post(path+'/messages',json={'body':'blocked','request_key':uuid4().hex}).status_code==403
    assert owner.put(base+'/channels/email',json={'enabled':False,'provider_ref':None}).status_code==403


def test_delivery_claim_retry_ack_fencing(actors,app):
    from app.application.tenant_channel_delivery import deliver_one
    (_, _),(owner,oid),_,_=actors
    base=space(owner)
    path=room(owner,base,[oid])
    owner.put(base+'/channels/email',json={'enabled':True,'provider_ref':'mail_primary'}).raise_for_status()
    owner.post(path+'/messages',json={'body':'queued','request_key':uuid4().hex}).raise_for_status()
    store=persistence.tenant_chat
    with app.state.engine.begin() as tx:
        ident=tx.execute(select(outbox.c.id)).scalar_one()
        assert store.claim(tx,ident,'first','2090-01-01','2090-01-02')
        assert store.claim(tx,ident,'second','2090-01-01','2090-01-02') is None
        assert not store.finish(tx,ident,'wrong','2090-01-01')
        assert store.claim(tx,ident,'second','2090-01-03','2090-01-04')
        assert not store.finish(tx,ident,'first','2090-01-03')
        assert store.finish(tx,ident,'second','2090-01-03','2090-01-05')
        assert store.claim(tx,ident,'third','2090-01-04','2090-01-06') is None
        assert store.claim(tx,ident,'third','2090-01-05','2090-01-06')
        assert store.finish(tx,ident,'third','2090-01-05')
        assert store.claim(tx,ident,'fourth','2090-01-07','2090-01-08') is None
    assert deliver_one(app.state.engine,ident)=={'status':'unconfigured_adapter'}


def test_unconfigured_and_failed_adapter_never_claim_delivery(actors,app):
    from app.application.tenant_channel_delivery import deliver_one
    (_, _),(owner,oid),_,_=actors
    base=space(owner)
    path=room(owner,base,[oid])
    config={'enabled':True,'provider_ref':'mail_primary'}
    owner.put(base+'/channels/email',json=config).raise_for_status()
    owner.post(path+'/messages',json={'body':'queued','request_key':uuid4().hex}).raise_for_status()
    with app.state.engine.connect() as tx:
        ident=tx.execute(select(outbox.c.id)).scalar_one()
    assert deliver_one(app.state.engine,ident)['status']=='unconfigured_adapter'
    class FailedAdapter:
        def deliver(self,row,idempotency_key):
            assert row['id']==idempotency_key
            raise RuntimeError('fake provider unavailable')
    owner.put(base+'/channels/email',json={**config,'enabled':False}).raise_for_status()
    assert deliver_one(app.state.engine,ident,FailedAdapter())['status']=='unavailable'
    owner.put(base+'/channels/email',json=config).raise_for_status()
    owner.post(base+'/lifecycle',json={'state':'suspended','revision':1}).raise_for_status()
    assert deliver_one(app.state.engine,ident,FailedAdapter())['status']=='unavailable'
    owner.post(base+'/lifecycle',json={'state':'active','revision':2}).raise_for_status()
    assert deliver_one(app.state.engine,ident,FailedAdapter())['status']=='retry_pending'
    with app.state.engine.connect() as tx:
        row=tx.execute(select(outbox)).mappings().one()
        assert row['state']=='pending' and row['delivered_at'] is None and row['attempts']==1
