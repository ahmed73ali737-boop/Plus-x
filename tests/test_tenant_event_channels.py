"""Business-event transport must reauthorize durable recipient generations, not replay private text."""
from uuid import uuid4
import pytest
from sqlalchemy import select, update
from tests.test_tenant_channel_operations import app, actors, relay
from tests.test_tenant_support import space, join
from tests.test_tenant_notifications import create
from app.infrastructure.persistence.tables import users

@pytest.fixture
def event_relay(relay):
    relay.event_calls=[]
    relay.event_templates=lambda tid,ch: {'relay':['support-v1','billing-v1']}
    def deliver(row,destination):
        relay.event_calls.append((dict(row),destination))
        return {'status':relay.outcome,'receipt_ref':'provider-receipt-1' if relay.outcome=='accepted' else None}
    relay.deliver_event=deliver
    return relay

def send(client,path,ident=None):
    if ident is None:
        rows=client.get(path).json()['intents']
        eligible=sorted((r for r in rows if r['state'] in ('pending','unknown','claimed')),key=lambda r:(r['created_at'],r['id']))
        ident=eligible[0]['id'] if eligible else 'no-pending-event'
    return client.post(path+'/dispatch',json={'confirm_send':True,'intent_id':ident})

def policy(revision=0,enabled=True,template='support-v1'):
    return {'revision':revision,'enabled':enabled,'provider_ref':'relay' if enabled else None,'template_ref':template if enabled else None}

def prepare(actors,app,event_relay):
    _,(owner,oid),(member,mid),_=actors
    base=space(owner);join(owner,member,base);path=base+'/channel-operations/events'
    with app.state.engine.connect() as tx:
        event_relay.verified_emails[oid]=tx.execute(select(users.c.email).where(users.c.id==oid)).scalar_one()
    assert owner.put(path+'/preferences/email',json={'enabled':True}).is_success
    response=owner.put(path+'/policies/support/email',json=policy())
    assert response.status_code==200,response.text
    return owner,member,base,path

def test_defaults_policy_validation_and_stale_edits(actors,event_relay):
    _,(owner,_),(member,_),_=actors
    base=space(owner);join(owner,member,base);path=base+'/channel-operations/events'
    response=owner.get(path)
    assert response.status_code==200,response.text
    assert response.json()['intents']==[] and all(not p['enabled'] for p in response.json()['policies'])
    assert member.get(path).status_code==403
    assert member.put(path+'/policies/support/email',json=policy()).status_code==403
    for body in ({**policy(),'revision':True},{**policy(),'enabled':'yes'},{**policy(),'url':'https://evil.invalid'},
                 {**policy(),'provider_ref':'foreign'},{**policy(),'template_ref':'unapproved'},
                 {**policy(),'provider_ref':[]},{**policy(),'template_ref':{}}, {**policy(),'revision':2147483647}):
        assert owner.put(path+'/policies/support/email',json=body).status_code==422
    assert owner.put(path+'/policies/unknown/email',json=policy()).status_code==422
    assert owner.put(path+'/policies/support/email',json=policy(),headers={'X-CSRF':'bad'}).status_code==403
    assert owner.put(path+'/policies/support/email',json=policy()).json()['policy']['revision']==1
    assert owner.put(path+'/policies/support/email',json=policy()).status_code==409
    assert owner.get(path).json()['intents']==[] and event_relay.event_calls==[]

def test_support_event_atomic_deduplication_and_receipt(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay)
    ticket,body=create(member,base)
    assert member.post(base+'/support',json=body).is_success
    listing=owner.get(path);items=listing.json()['intents']
    assert len(items)==1 and items[0]['kind']=='support_created' and items[0]['state']=='pending'
    assert 'Private' not in listing.text and event_relay.event_calls==[]
    assert owner.post(path+'/dispatch',json={}).status_code==422
    sent=send(owner,path).json()
    assert sent['status']=='accepted' and sent['id']==items[0]['id']
    history=owner.get(path+'/intents/'+sent['id']+'/attempts').json()['attempts']
    assert len(history)==1 and history[0]['outcome']=='accepted' and history[0]['receipt_ref']=='provider-receipt-1'
    assert send(owner,path).json()['status']=='empty'
    assert owner.post(path+'/intents/'+sent['id'],json={'action':'retry'}).status_code==409
    assert len(event_relay.event_calls)==1
    row,destination=event_relay.event_calls[0]
    assert row['target_id']==ticket and row['template_ref']=='support-v1' and 'Private' not in str(row)
    foreign=space(owner)
    assert owner.post(foreign+'/channel-operations/events/intents/'+sent['id'],json={'action':'cancel'}).status_code==409
    assert owner.get(foreign+'/channel-operations/events/intents/'+sent['id']+'/attempts').json()['attempts']==[]

@pytest.mark.parametrize('revoke',['consent','preference','policy'])
def test_revocation_and_reenable_never_resurrects_intents(actors,app,event_relay,revoke):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    if revoke=='consent':
        for enabled in (False,True):
            assert owner.put(path+'/preferences/email',json={'enabled':enabled}).is_success
    elif revoke=='preference':
        for revision,enabled in enumerate((False,True)):
            assert owner.put(base+'/notifications/preferences/support',json={'enabled':enabled,'revision':revision}).is_success
    else:
        assert owner.put(path+'/policies/support/email',json=policy(1,False)).is_success
        assert owner.put(path+'/policies/support/email',json=policy(2)).is_success
    assert send(owner,path).json()['status'] in ('empty','cancelled')
    assert event_relay.event_calls==[]
    create(member,base)
    assert send(owner,path).json()['status']=='accepted'
    assert len(event_relay.event_calls)==1

def test_owner_transfer_roundtrip_invalidates_old_event(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    oid=owner.get('/api/auth/me').json()['user']['id'];mid=member.get('/api/auth/me').json()['user']['id']
    for source,target,uid in ((owner,member,mid),(member,owner,oid)):
        offer=source.post(base+'/ownership-transfers',json={'target_user_id':uid,'request_key':uuid4().hex})
        assert offer.is_success,offer.text
        assert target.post(base+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept').is_success
    assert send(owner,path).json()['status']=='cancelled'
    assert event_relay.event_calls==[]

def test_disabled_defaults_and_category_optout_do_not_enqueue(actors,app,event_relay):
    _,(owner,_),(member,_),_=actors;base=space(owner);join(owner,member,base);path=base+'/channel-operations/events'
    create(member,base)
    response=owner.get(path);assert response.status_code==200,response.text
    assert response.json()['intents']==[]
    assert owner.put(path+'/policies/support/email',json=policy()).is_success
    create(member,base);assert owner.get(path).json()['intents']==[]
    assert owner.put(path+'/preferences/email',json={'enabled':True}).is_success
    assert owner.put(base+'/notifications/preferences/support',json={'enabled':False,'revision':0}).is_success
    create(member,base);assert owner.get(path).json()['intents']==[]

def test_failed_enqueue_rolls_back_business_event(actors,app,event_relay,monkeypatch):
    owner,member,base,path=prepare(actors,app,event_relay)
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    original=SqlTenantEventChannels.enqueue_notice
    def broken(self,*args):
        original(self,*args)
        raise RuntimeError('event enqueue rollback')
    with monkeypatch.context() as patch:
        patch.setattr(SqlTenantEventChannels,'enqueue_notice',broken)
        with pytest.raises(RuntimeError,match='event enqueue rollback'):create(member,base,'event-rollback-key')
    assert owner.get(base+'/support').json()['tickets']==[]
    assert owner.get(base+'/notifications').json()['notifications']==[]
    assert owner.get(path).json()['intents']==[]
    create(member,base,'event-rollback-key');assert len(owner.get(path).json()['intents'])==1

def test_v2_relay_is_explicit_private_and_ack_fenced(monkeypatch):
    import json
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from threading import Thread
    from app.infrastructure.tenant_channel_relay import RelayRegistry
    received=[];answer={'version':2,'status':'accepted','idempotency_key':'stable-event','receipt_ref':'receipt-001'}
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path,json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(202);self.end_headers();self.wfile.write(json.dumps(answer).encode())
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    monkeypatch.setenv('PX_EVENT_TEST_TOKEN','synthetic-only')
    entries={'event-relay':{'tenant_id':'tenant','channels':['email'],'url':f'http://127.0.0.1:{server.server_port}/v2/notifications',
        'version':2,'ip':'127.0.0.1','token_env':'PX_EVENT_TEST_TOKEN','event_templates':['support-v1']}}
    row=dict(id='stable-event',tenant_id='tenant',notification_id='notice',category='support',kind='support_created',target_id='ticket',
        channel='email',provider_ref='event-relay',template_ref='support-v1',body='Never send private content')
    try:
        registry=RelayRegistry(entries,allow_local_test=True)
        assert hasattr(registry,'event_templates'),'Explicit event relay capability missing'
        assert RelayRegistry(entries).event_templates('tenant','email')=={}
        assert registry.available('tenant','email')==[]
        assert registry.event_templates('foreign','email')=={}
        assert registry.event_templates('tenant','email')=={'event-relay':['support-v1']}
        result=registry.deliver_event(row,'verified@example.com')
        assert result=={'status':'accepted','receipt_ref':'receipt-001'}
        assert received==[('/v2/notifications',{'version':2,'idempotency_key':'stable-event','channel':'email','recipient':'verified@example.com',
            'notification':{'tenant_id':'tenant','notification_id':'notice','category':'support','kind':'support_created','target_id':'ticket','template_ref':'support-v1'}})]
        assert 'private' not in json.dumps(received) and 'synthetic-only' not in json.dumps(received)
        assert registry.deliver_event(dict(row,template_ref='unapproved'),'verified@example.com')['status']=='unconfigured'
        for mutation in ({'version':1},{'idempotency_key':'wrong'},{'receipt_ref':None},{'receipt_ref':'x'*161},{'receipt_ref':'<script>'}):
            original=dict(answer);answer.update(mutation)
            assert registry.deliver_event(row,'verified@example.com')['status']=='unknown'
            answer.clear();answer.update(original)
        answer['status']='delivered'
        assert registry.receipt_event(row,'receipt-001')=={'status':'delivered','receipt_ref':'receipt-001'}
        assert received[-1][1]['operation']=='receipt' and received[-1][1]['receipt_ref']=='receipt-001'
        answer['receipt_ref']='wrong'
        assert registry.receipt_event(row,'receipt-001')['status']=='unknown'
    finally:
        server.shutdown();server.server_close();thread.join()

def test_policy_change_has_scoped_audit(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay)
    result=owner.get(base+'/audit?action=tenant_event_channel_policy_saved')
    assert result.status_code==200,result.text
    assert len(result.json()['events'])==1
    assert result.json()['events'][0]['details']=={'tenant_id':base.rsplit('/',1)[1],'revision':1,'category':'support','channel':'email'}
    assert member.get(base+'/audit?action=tenant_event_channel_policy_saved').status_code==403


def test_malformed_provisioned_capabilities_fail_closed(monkeypatch):
    from app.infrastructure.tenant_channel_relay import RelayRegistry
    monkeypatch.setenv('PX_EVENT_TEST_TOKEN','synthetic-only')
    good={'tenant_id':'t','channels':['email'],'url':'https://relay.example/v2/notifications','version':2,
          'ip':'8.8.8.8','token_env':'PX_EVENT_TEST_TOKEN','event_templates':['support-v1']}
    for mutation in ({'channels':None},{'channels':'email'},{'event_templates':{}},{'event_templates':[{}]},
                     {'event_templates':['x'*65]},{'version':True},{'url':'http://relay.example/v2/notifications'}):
        registry=RelayRegistry({'r':{**good,**mutation}})
        assert registry.event_templates('t','email')=={}
        assert registry.available('t','email')==[]


def test_billing_event_enqueues_once_and_invalid_receipt_remains_unknown(actors,app,event_relay):
    (admin,_),(owner,oid),_,_=actors;base=space(owner);path=base+'/channel-operations/events'
    with app.state.engine.connect() as tx:event_relay.verified_emails[oid]=tx.execute(select(users.c.email).where(users.c.id==oid)).scalar_one()
    assert owner.put(path+'/preferences/email',json={'enabled':True}).is_success
    assert owner.put(path+'/policies/billing/email',json=policy(template='billing-v1')).is_success
    definition={'name':'Events','limits':{'users':2,'sites':1,'devices':1},'features':{},'price':{'amount_minor':0,'currency':'SAR','interval':'month'}}
    assert admin.put('/api/admin/commercial/plans/events',json={'revision':0,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/events/publish',json={'revision':1}).is_success
    body={'revision':0,'request_key':'billing-event','plan_code':'events','version':1,'period_start':'2026-12-01T00:00:00Z','period_end':'2027-01-01T00:00:00Z'}
    for _ in range(2):assert owner.post(base+'/billing/enroll',json=body).is_success
    items=owner.get(path).json()['intents'];assert len(items)==1 and items[0]['kind']=='billing_enroll'
    event_relay.deliver_event=lambda *args:{'status':'accepted','receipt_ref':'<unsafe>'}
    assert send(owner,path).json()['status']=='unknown'
    history=owner.get(path+'/intents/'+items[0]['id']+'/attempts').json()['attempts']
    assert history[0]['outcome']=='unknown' and history[0]['receipt_ref'] is None


def test_event_lease_fencing_retry_cap_and_suspend(actors,app,event_relay):
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    from app.infrastructure.persistence.tenant_event_channel_tables import intents
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    store=SqlTenantEventChannels();tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        old=store.claim(tx,tid)
        assert store.authorized_destination(tx,old,event_relay)
        tx.execute(update(intents).where(intents.c.id==old['id']).values(lease_until='2000'))
        assert store.authorized_destination(tx,old,event_relay) is None
        assert store.finish_event(tx,old,'accepted','stale-receipt')=='lease_lost'
        current=store.claim(tx,tid)
        assert store.authorized_destination(tx,old,event_relay) is None
        assert store.authorized_destination(tx,current,event_relay)
        assert store.finish_event(tx,current,'unknown',None)=='unknown'
    event_relay.outcome='unknown'
    for i in range(3):
        with app.state.engine.begin() as tx:tx.execute(update(intents).where(intents.c.id==old['id']).values(available_at='2000'))
        assert send(owner,path).json()['status']==('dead_letter' if i==2 else 'unknown')
    assert owner.post(path+'/intents/'+old['id'],json={'action':'retry'}).status_code==409
    assert send(owner,path).json()['status']=='empty'
    history=owner.get(path+'/intents/'+old['id']+'/attempts').json()['attempts']
    assert len(history)==5 and all(x['receipt_ref'] is None for x in history)
    create(member,base)
    from tests.test_tenant_lifecycle import change
    assert change(owner,base).is_success
    assert send(owner,path).status_code==403
    with app.state.engine.begin() as tx:
        row=store.claim(tx,tid);assert store.authorized_destination(tx,row,event_relay) is None


def test_assignee_regrant_and_membership_rejoin_never_authorize_old_events(actors,app,event_relay):
    _,(owner,_),(member,_),(agent,aid)=actors
    owner,member,base,path=prepare(actors,app,event_relay);join(owner,agent,base)
    assert owner.put(path+'/preferences/email',json={'enabled':False}).is_success
    assert agent.put(path+'/preferences/email',json={'enabled':True}).is_success
    with app.state.engine.connect() as tx:event_relay.verified_emails[aid]=tx.execute(select(users.c.email).where(users.c.id==aid)).scalar_one()
    ticket,_=create(member,base);endpoint=base+'/support/'+ticket
    for revision,assignee in ((1,aid),(2,None),(3,aid)):
        assert owner.patch(endpoint,json={'revision':revision,'assignee_id':assignee}).is_success
    items=owner.get(path).json()['intents'];assert len(items)==2
    outcomes=[send(owner,path).json()['status'] for _ in range(2)]
    assert outcomes.count('cancelled')==1 and outcomes.count('accepted')==1
    assert owner.post(endpoint+'/messages',json={'body':'hidden','request_key':uuid4().hex}).is_success
    assert owner.delete(base+'/members/'+aid).is_success
    join(owner,agent,base)
    assert agent.put(path+'/preferences/email',json={'enabled':True}).is_success
    assert send(owner,path).json()['status']=='empty'
    assert sum(x['state']=='cancelled' for x in owner.get(path).json()['intents'])==2
    assert len(event_relay.event_calls)==1

def test_delivery_receipt_requires_explicit_matching_provider_proof(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    accepted=send(owner,path).json();ident=accepted['id'];receipt_path=path+'/intents/'+ident+'/receipt'
    queries=[]
    def receipt(row,ref):
        queries.append((row['id'],ref));return {'status':'delivered','receipt_ref':ref}
    event_relay.receipt_event=receipt
    assert owner.get(path).json()['intents'][0]['state']=='accepted' and queries==[]
    assert member.post(receipt_path,json={'confirm_query':True}).status_code==403
    assert owner.post(receipt_path,json={}).status_code==422
    result=owner.post(receipt_path,json={'confirm_query':True})
    assert result.status_code==200,result.text
    assert result.json()['status']=='delivered' and queries==[(ident,'provider-receipt-1')]
    assert owner.post(receipt_path,json={'confirm_query':True}).json()['status']=='delivered'
    assert len(queries)==1
    detail=owner.get(path+'/intents/'+ident+'/attempts').json()
    assert detail['receipts'][0]['outcome']=='delivered' and detail['receipts'][0]['receipt_ref']=='provider-receipt-1'
    assert owner.get(path).json()['intents'][0]['state']=='delivered'
    assert owner.post(path+'/intents/'+ident,json={'action':'retry'}).status_code==409


def test_receipt_query_unknown_proof_and_revocation_do_not_mark_delivered(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    ident=send(owner,path).json()['id'];endpoint=path+'/intents/'+ident+'/receipt'
    event_relay.receipt_event=lambda row,ref:{'status':'delivered','receipt_ref':'wrong-receipt'}
    result=owner.post(endpoint,json={'confirm_query':True});assert result.status_code==200,result.text
    assert result.json()['status']=='unknown'
    assert owner.get(path).json()['intents'][0]['state']=='accepted'
    assert owner.put(path+'/preferences/email',json={'enabled':False}).is_success
    assert owner.post(endpoint,json={'confirm_query':True}).status_code==409
    assert len(owner.get(path+'/intents/'+ident+'/attempts').json()['receipts'])==1

def test_receipt_queries_are_bounded_and_terminal_rejection_never_resends(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    ident=send(owner,path).json()['id'];endpoint=path+'/intents/'+ident+'/receipt'
    queries=[]
    def pending(row,ref):queries.append(row['id']);return {'status':'pending','receipt_ref':ref}
    event_relay.receipt_event=pending
    for _ in range(20):assert owner.post(endpoint,json={'confirm_query':True}).json()['status']=='pending'
    assert owner.post(endpoint,json={'confirm_query':True}).status_code==409 and len(queries)==20
    assert owner.get(path).json()['intents'][0]['state']=='accepted'
    create(member,base);ident2=send(owner,path).json()['id']
    event_relay.receipt_event=lambda row,ref:{'status':'undeliverable','receipt_ref':ref}
    assert owner.post(path+'/intents/'+ident2+'/receipt',json={'confirm_query':True}).json()['status']=='undeliverable'
    assert owner.post(path+'/intents/'+ident2,json={'action':'retry'}).status_code==409
    assert len(event_relay.event_calls)==2


def test_concurrent_business_replay_creates_single_event_and_receipt_query(actors,app,event_relay):
    from concurrent.futures import ThreadPoolExecutor
    owner,member,base,path=prepare(actors,app,event_relay)
    with ThreadPoolExecutor(2) as pool:list(pool.map(lambda _:create(member,base,'event-concurrent-key'),range(2)))
    items=owner.get(path).json()['intents'];assert len(items)==1
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:send(owner,path).json()['status'],range(2)))
    assert sorted(results)==['accepted','empty'] and len(event_relay.event_calls)==1
    queries=[]
    def delivered(row,ref):queries.append(row['id']);return {'status':'delivered','receipt_ref':ref}
    event_relay.receipt_event=delivered
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:owner.post(path+'/intents/'+items[0]['id']+'/receipt',json={'confirm_query':True}).json()['status'],range(2)))
    assert results==['delivered','delivered'] and len(queries)==1


@pytest.mark.parametrize('channel',['sms','whatsapp'])
def test_event_phone_destination_needs_matching_completed_proof(actors,app,event_relay,channel):
    from sqlalchemy import insert
    from app.infrastructure.persistence.tables import user_phones,phone_verifications
    owner,member,base,path=prepare(actors,app,event_relay);oid=owner.get('/api/auth/me').json()['user']['id']
    assert owner.put(path+'/policies/support/email',json=policy(1,False)).is_success
    assert owner.put(path+'/policies/support/'+channel,json=policy()).is_success
    assert owner.put(path+'/preferences/'+channel,json={'enabled':True}).is_success
    with app.state.engine.begin() as tx:
        tx.execute(insert(user_phones).values(user_id=oid,phone='+966500000123',created_at='2026-12-05'))
        tx.execute(insert(phone_verifications).values(id='event-phone',user_id=oid,phone='+966500000123',verification_id='event-phone',created_at='2026-12-05',verified_at=None))
    create(member,base);assert send(owner,path).json()['status']=='cancelled'
    with app.state.engine.begin() as tx:tx.execute(update(phone_verifications).where(phone_verifications.c.id=='event-phone').values(verified_at='2026-12-05'))
    create(member,base);assert send(owner,path).json()['status']=='accepted'
    assert event_relay.event_calls[0][1]=='+966500000123'

@pytest.mark.parametrize('save',['policy','consent'])
@pytest.mark.parametrize('state',['pending','accepted'])
def test_unchanged_save_preserves_pending_and_accepted_event(actors,app,event_relay,save,state):
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    ident=owner.get(path).json()['intents'][0]['id']
    if state=='accepted':assert send(owner,path).json()['status']=='accepted'
    if save=='policy':assert owner.put(path+'/policies/support/email',json=policy(1)).is_success
    else:assert owner.put(path+'/preferences/email',json={'enabled':True}).is_success
    assert owner.get(path).json()['intents'][0]['state']==state
    if state=='pending':assert send(owner,path).json()['status']=='accepted'
    else:
        event_relay.receipt_event=lambda row,ref:{'status':'delivered','receipt_ref':ref}
        assert owner.post(path+'/intents/'+ident+'/receipt',json={'confirm_query':True}).json()['status']=='delivered'


def test_existing_chat_consent_does_not_authorize_new_event_scope(actors,app,event_relay):
    _,(owner,oid),(member,mid),_=actors;base=space(owner);join(owner,member,base);path=base+'/channel-operations/events'
    assert owner.put(base+'/channel-operations/preferences/email',json={'enabled':True}).is_success
    assert owner.put(path+'/policies/support/email',json=policy()).is_success
    create(member,base)
    assert owner.get(path).json()['intents']==[]
    assert owner.get(path+'/preferences').json()['preferences']==[]
    assert owner.put(path+'/preferences/email',json={'enabled':True}).is_success
    create(member,base);assert len(owner.get(path).json()['intents'])==1
    assert owner.put(path+'/preferences/email',json={'enabled':False}).is_success
    assert owner.get(base+'/channel-operations/preferences').json()['preferences'][0]['enabled'] is True
    from tests.test_tenant_chat import room
    chat=room(owner,base,[oid,mid])
    assert owner.put(base+'/channel-operations/configuration/email',json={'enabled':True,'provider_ref':'relay'}).is_success
    assert member.post(chat+'/messages',json={'body':'chat only','request_key':uuid4().hex}).is_success
    assert len(owner.get(base+'/channel-operations').json()['intents'])==1
    assert owner.get(path).json()['intents'][0]['state']=='cancelled'


def test_claim_authorizes_before_mutating_attempts(actors,app,event_relay):
    from app.application.tenant_event_channels import dispatch
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    from app.domain.errors import Forbidden
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base)
    def denied(tx):raise Forbidden('OWNER_CHANGED')
    with pytest.raises(Forbidden):dispatch(app.state.engine,SqlTenantEventChannels(),event_relay,base.rsplit('/',1)[1],denied)
    item=owner.get(path).json()['intents'][0]
    assert item['attempts']==0 and item['state']=='pending'


def test_bad_provider_entry_does_not_hide_healthy_event_provider(monkeypatch):
    from app.infrastructure.tenant_channel_relay import RelayRegistry
    monkeypatch.setenv('PX_EVENT_TEST_TOKEN','synthetic-only')
    good={'tenant_id':'t','channels':['email'],'url':'https://relay.example/v2/notifications','version':2,
          'ip':'8.8.8.8','token_env':'PX_EVENT_TEST_TOKEN','event_templates':['support-v1']}
    for mutation in ({'url':42},{'url':'https://relay.example:bad/v2/notifications'},
                     {'channels':['email',{}]},{'ip':1234},{'version':2.0}):
        registry=RelayRegistry({'good':good,'bad':{**good,**mutation}})
        assert registry.event_templates('t','email')=={'good':['support-v1']}

@pytest.mark.parametrize('cancel',['expired_fifth','policy','consent'])
def test_abandoned_claim_has_finished_unknown_attempt(actors,app,event_relay,cancel):
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    from app.infrastructure.persistence.tenant_event_channel_tables import intents
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base);store=SqlTenantEventChannels();tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        if cancel=='expired_fifth':tx.execute(update(intents).where(intents.c.tenant_id==tid).values(attempts=4))
        row=store.claim(tx,tid)
    if cancel=='policy':assert owner.put(path+'/policies/support/email',json=policy(1,False)).is_success
    elif cancel=='consent':assert owner.put(path+'/preferences/email',json={'enabled':False}).is_success
    else:
        with app.state.engine.begin() as tx:
            tx.execute(update(intents).where(intents.c.id==row['id']).values(lease_until='2000'))
            assert store.claim(tx,tid) is None
    attempt=owner.get(path+'/intents/'+row['id']+'/attempts').json()['attempts'][-1]
    assert attempt['outcome']=='unknown' and attempt['finished_at']


def test_postgres_user_deactivation_waits_for_authorized_transport(actors,app,event_relay):
    if app.state.engine.dialect.name!='postgresql':pytest.skip('requires disposable PostgreSQL test database')
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from time import monotonic,sleep
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    owner,member,base,path=prepare(actors,app,event_relay);create(member,base);store=SqlTenantEventChannels();tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:row=store.claim(tx,tid)
    pid=Queue()
    def deactivate():
        with app.state.engine.begin() as tx:
            tx.exec_driver_sql("SET LOCAL lock_timeout='5s'");pid.put(tx.exec_driver_sql('SELECT pg_backend_pid()').scalar_one())
            tx.execute(update(users).where(users.c.id==row['user_id']).values(active=0))
    with ThreadPoolExecutor(1) as pool:
        with app.state.engine.begin() as transport:
            assert store.authorized_destination(transport,row,event_relay)
            future=pool.submit(deactivate);backend=pid.get(timeout=2);blocked=False;until=monotonic()+2
            while monotonic()<until:
                with app.state.engine.connect() as observer:
                    blocked=observer.exec_driver_sql("SELECT wait_event_type='Lock' FROM pg_stat_activity WHERE pid=%s",(backend,)).scalar_one_or_none()
                if blocked:break
                sleep(.02)
            assert blocked and not future.done(),'deactivation overtook authorized transport'
        future.result(timeout=5)
    with app.state.engine.begin() as tx:assert store.authorized_destination(tx,row,event_relay) is None


def test_replaying_targeted_dispatch_cannot_send_next_intent(actors,app,event_relay):
    owner,member,base,path=prepare(actors,app,event_relay)
    for _ in range(2):create(member,base)
    ident=owner.get(path).json()['intents'][0]['id']
    assert send(owner,path,ident).json()['status']=='accepted'
    assert send(owner,path,ident).json()['status']=='empty'
    assert len(event_relay.event_calls)==1
    assert sorted(r['state'] for r in owner.get(path).json()['intents'])==['accepted','pending']

@pytest.mark.parametrize('target',['actor','recipient'])
def test_postgres_dispatch_holds_actor_and_recipient_locks(actors,app,event_relay,target):
    if app.state.engine.dialect.name!='postgresql':pytest.skip('requires disposable PostgreSQL test database')
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from threading import Event
    from time import monotonic,sleep
    owner,member,base,path=prepare(actors,app,event_relay)
    oid=owner.get('/api/auth/me').json()['user']['id'];mid=member.get('/api/auth/me').json()['user']['id']
    assert owner.put(path+'/preferences/email',json={'enabled':False}).is_success
    assert member.put(path+'/preferences/email',json={'enabled':True}).is_success
    with app.state.engine.connect() as tx:event_relay.verified_emails[mid]=tx.execute(select(users.c.email).where(users.c.id==mid)).scalar_one()
    ticket,_=create(member,base)
    assert owner.post(base+'/support/'+ticket+'/messages',json={'body':'private','request_key':uuid4().hex}).is_success
    ident=owner.get(path).json()['intents'][0]['id'];entered=Event();release=Event();pid=Queue()
    def transport(row,destination):
        entered.set();assert release.wait(4);return {'status':'accepted','receipt_ref':'locked-proof'}
    event_relay.deliver_event=transport
    def deactivate():
        with app.state.engine.begin() as tx:
            tx.exec_driver_sql("SET LOCAL lock_timeout='5s'");pid.put(tx.exec_driver_sql('SELECT pg_backend_pid()').scalar_one())
            tx.execute(update(users).where(users.c.id==(oid if target=='actor' else mid)).values(active=0))
    with ThreadPoolExecutor(2) as pool:
        delivery=pool.submit(send,owner,path,ident)
        try:
            assert entered.wait(3)
            change=pool.submit(deactivate);backend=pid.get(timeout=2);blocked=False;until=monotonic()+2
            while monotonic()<until:
                with app.state.engine.connect() as observer:
                    blocked=observer.exec_driver_sql("SELECT wait_event_type='Lock' FROM pg_stat_activity WHERE pid=%s",(backend,)).scalar_one_or_none()
                if blocked:break
                sleep(.02)
            assert blocked and not change.done()
        finally:release.set()
        assert delivery.result(timeout=5).json()['status']=='accepted'
        change.result(timeout=5)
