import json
from uuid import uuid4
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import pytest
from sqlalchemy import select, update
from test_tenant_ownership import app
from tests.test_tenant_support import actors, space, join
from tests.test_tenant_chat import room
from app.application.auth_service import identify_request
from app.api.tenant_channel_routes import install_tenant_channel_routes
from app.infrastructure.persistence.tenant_channel_repository import SqlTenantChannels
from app.infrastructure.persistence.tenant_channel_tables import intents
from app.infrastructure.persistence.tables import users
from app.infrastructure.tenant_channel_relay import RelayRegistry

class FakeRelay(RelayRegistry):
    def __init__(self):
        super().__init__(); self.calls=[]; self.outcome='accepted'
    def available(self,tid,ch): return ['relay']
    def deliver(self,row,destination):
        self.calls.append((row['id'],destination)); return self.outcome

@pytest.fixture
def relay(app):
    relay=FakeRelay()
    app.router.routes[:]=[r for r in app.router.routes if not getattr(r,'path','').startswith('/api/account/tenants/{tenant_id}/channel-operations')]
    install_tenant_channel_routes(app,app.state.engine,identify_request,SqlTenantChannels(),relay)
    app.router.routes.sort(key=lambda r: getattr(r,"path","")=="/{path:path}")
    return relay

def prepare(actors, app, relay):
    _,(owner,oid),(member,mid),_=actors
    base=space(owner);join(owner,member,base);path=room(owner,base,[oid,mid])
    with app.state.engine.connect() as tx:
        relay.verified_emails[mid]=tx.execute(select(users.c.email).where(users.c.id==mid)).scalar_one()
    assert owner.put(base+'/channel-operations/configuration/email',json={'enabled':True,'provider_ref':'relay'}).is_success
    assert member.put(base+'/channel-operations/preferences/email',json={'enabled':True}).is_success
    return owner,member,mid,base,path

def send(owner,path):
    assert owner.post(path+'/messages',json={'body':'Private body must stay inside','request_key':uuid4().hex}).is_success

def test_opt_in_generation_and_revocation(actors,app,relay):
    owner,member,mid,base,path=prepare(actors,app,relay);send(owner,path)
    op=base+'/channel-operations'
    assert member.get(op).status_code==403
    assert member.post(op+'/dispatch',json={'confirm_send':True}).status_code==403
    assert owner.post(op+'/dispatch',json={}).status_code==422
    assert member.put(op+'/preferences/email',json={'enabled':False,'destination':'victim@example.com'}).status_code==422
    assert member.put(op+'/preferences/email',json={'enabled':False}).is_success
    assert member.put(op+'/preferences/email',json={'enabled':True}).is_success
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='empty'
    send(owner,path)
    assert owner.delete(path+'/participants/'+mid).is_success
    assert owner.put(path+'/participants/'+mid).is_success
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='empty'
    assert relay.calls==[]
    send(owner,path)
    result=owner.post(op+'/dispatch',json={'confirm_send':True}).json()
    assert result['status']=='accepted' and len(relay.calls)==1
    listing=owner.get(op).json()['intents']
    assert {x['state'] for x in listing}=={'accepted','cancelled'}
    assert owner.post(op+'/intents/'+result['id'],json={'action':'retry'}).status_code==409
    assert owner.get(op+'/intents/'+result['id']+'/attempts').json()['attempts'][0]['outcome']=='accepted'

def test_bounded_unknown_retry_and_tenant_isolation(actors,app,relay):
    owner,member,mid,base,path=prepare(actors,app,relay);send(owner,path)
    op=base+'/channel-operations'; relay.outcome='unknown'
    ident=owner.get(op).json()['intents'][0]['id']
    foreign=space(owner)
    assert owner.post(foreign+'/channel-operations/intents/'+ident,json={'action':'cancel'}).status_code==409
    for number in range(5):
        with app.state.engine.begin() as tx:
            tx.execute(update(intents).where(intents.c.id==ident).values(available_at='2000'))
        result=owner.post(op+'/dispatch',json={'confirm_send':True}).json()
        assert result['status']==('dead_letter' if number==4 else 'unknown')
    assert len(relay.calls)==5 and len({x[0] for x in relay.calls})==1
    assert owner.post(op+'/intents/'+ident,json={'action':'retry'}).status_code==409
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='empty'

def test_local_relay_contract(monkeypatch):
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])));received.append(payload)
            response=json.dumps({'version':1,'status':'accepted','idempotency_key':payload['idempotency_key']}).encode()
            self.send_response(202);self.end_headers();self.wfile.write(response)
        def log_message(self,*args): pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    monkeypatch.setenv('PX_TEST_RELAY_TOKEN','test-only')
    entries={'relay':{'tenant_id':'tenant','channels':['email'],'url':f'http://127.0.0.1:{server.server_port}/v1/notifications','ip':'127.0.0.1','token_env':'PX_TEST_RELAY_TOKEN'}}
    row=dict(id='stable',tenant_id='tenant',room_id='room',message_id='message',channel='email',provider_ref='relay',body='private')
    try:
        assert RelayRegistry(entries).available('tenant','email')==[]
        registry=RelayRegistry(entries,allow_local_test=True)
        assert registry.deliver(row,'verified@example.com')=='accepted'
        assert received[0]['notification']=={'tenant_id':'tenant','room_id':'room','message_id':'message'}
        assert 'private' not in json.dumps(received)
        assert registry.deliver(dict(row,tenant_id='other'),'verified@example.com')=='unconfigured'
    finally:
        server.shutdown();server.server_close();thread.join()

def test_current_configuration_and_member_generation(actors,app,relay):
    owner,member,mid,base,path=prepare(actors,app,relay);op=base+'/channel-operations'
    send(owner,path)
    assert owner.put(op+'/configuration/email',json={'enabled':False,'provider_ref':None}).is_success
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='cancelled'
    assert relay.calls==[]
    assert owner.put(op+'/configuration/email',json={'enabled':True,'provider_ref':'relay'}).is_success
    send(owner,path)
    assert owner.delete(base+'/members/'+mid).is_success
    join(owner,member,base)
    assert member.get(op+'/preferences').json()['preferences']==[]
    assert owner.put(path+'/participants/'+mid).is_success
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='cancelled'
    send(owner,path)
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='empty'
    assert relay.calls==[]

@pytest.mark.parametrize('channel',['sms','whatsapp'])
def test_phone_binding_requires_matching_completed_verification(actors,app,relay,channel):
    from sqlalchemy import insert, delete
    from app.infrastructure.persistence.tables import user_phones, phone_verifications
    owner,member,mid,base,path=prepare(actors,app,relay);op=base+'/channel-operations'
    assert owner.put(op+'/configuration/email',json={'enabled':False,'provider_ref':None}).is_success
    assert owner.put(op+'/configuration/'+channel,json={'enabled':True,'provider_ref':'relay'}).is_success
    assert member.put(op+'/preferences/'+channel,json={'enabled':True}).is_success
    phone='+966500000123'
    with app.state.engine.begin() as tx:
        tx.execute(insert(user_phones).values(user_id=mid,phone=phone,created_at='2026-12-03'))
    send(owner,path)
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='cancelled'
    with app.state.engine.begin() as tx:
        tx.execute(insert(phone_verifications).values(id='incomplete',user_id=mid,phone=phone,verification_id='test',created_at='2026-12-03',verified_at=None))
        tx.execute(insert(phone_verifications).values(id='different-phone',user_id=mid,phone='+966500000124',verification_id='test2',created_at='2026-12-03',verified_at='2026-12-03'))
    send(owner,path)
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='cancelled'
    assert relay.calls==[]
    with app.state.engine.begin() as tx:
        tx.execute(update(phone_verifications).where(phone_verifications.c.id=='incomplete').values(verified_at='2026-12-03'))
    send(owner,path)
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='accepted'
    assert relay.calls[-1][1]==phone
    send(owner,path)
    with app.state.engine.begin() as tx:
        tx.execute(delete(phone_verifications).where(phone_verifications.c.id=='incomplete'))
    assert owner.post(op+'/dispatch',json={'confirm_send':True}).json()['status']=='cancelled'
    assert len(relay.calls)==1


def test_expired_and_replaced_claim_cannot_authorize_transport(actors,app,relay):
    owner,member,mid,base,path=prepare(actors,app,relay);send(owner,path)
    store=SqlTenantChannels();tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        row=store.claim(tx,tid)
    with app.state.engine.begin() as tx:
        assert store.authorized_destination(tx,row,relay)==relay.verified_emails[mid]
        tx.execute(update(intents).where(intents.c.id==row['id']).values(lease_until='2000'))
        assert store.authorized_destination(tx,row,relay) is None
        assert store.finish(tx,row,'accepted')=='lease_lost'
    with app.state.engine.begin() as tx:
        replacement=store.claim(tx,tid)
        assert replacement['lease_token']!=row['lease_token']
        assert store.authorized_destination(tx,row,relay) is None
        assert store.authorized_destination(tx,replacement,relay)==relay.verified_emails[mid]
    assert relay.calls==[]
    if app.state.engine.dialect.name=='postgresql':
        assert_postgresql_transport_lock_order(app,relay,tid,mid,replacement)


def assert_postgresql_transport_lock_order(app, relay, tid, uid, row):
    """Exercise actual blocking on native PG; called by the portable lease test."""
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from time import monotonic, sleep
    from app.application.ports import persistence
    store=SqlTenantChannels(); pids=Queue()

    def contender(action):
        with app.state.engine.begin() as tx:
            tx.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            pids.put(tx.exec_driver_sql('SELECT pg_backend_pid()').scalar_one())
            if action=='claim':
                return store.claim(tx,tid)
            # The same owner lock acquired by the consent endpoint's access check.
            persistence.tenants.lock_owner(tx,tid)
            store.consent(tx,tid,uid,'email',False)
            return 'revoked'

    with ThreadPoolExecutor(2) as pool:
        futures=[]
        try:
            with app.state.engine.begin() as transport:
                assert store.authorized_destination(transport,row,relay)==relay.verified_emails[uid]
                # The authorized transaction remains open for the bounded transport.
                futures=[pool.submit(contender,action) for action in ('claim','consent')]
                backend_ids=[pids.get(timeout=2) for _ in futures]
                deadline=monotonic()+3
                blocked=set()
                while monotonic()<deadline:
                    with app.state.engine.connect() as inspect:
                        blocked={r[0] for r in inspect.exec_driver_sql(
                            'SELECT pid FROM pg_stat_activity WHERE pid IN (%s,%s) AND wait_event_type = %s',
                            (*backend_ids,'Lock'))}
                    if blocked==set(backend_ids): break
                    sleep(.01)
                assert blocked==set(backend_ids), 'claim and consent must both wait for active transport owner lock'
                assert all(not f.done() for f in futures)
                assert store.finish(transport,row,'accepted')=='accepted'
            assert futures[0].result(timeout=5) is None
            assert futures[1].result(timeout=5)=='revoked'
            with app.state.engine.connect() as tx:
                assert store.preferences(tx,tid,uid)==[{'channel':'email','enabled':False}]
                assert tx.execute(select(intents.c.state).where(intents.c.id==row['id'])).scalar_one()=='accepted'
        finally:
            # The enclosing transaction always releases locks before executor teardown.
            for future in futures:
                future.result(timeout=6)
