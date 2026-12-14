"""Synthetic cost evidence is tenant scoped; it never charges or sends."""
import copy
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from sqlalchemy import select
from tests.test_tenant_event_channels import app,actors,relay,event_relay,prepare,send
from tests.test_tenant_notifications import create
from tests.test_tenant_support import space
from app.infrastructure.persistence.tenant_event_channel_tables import attempts

def rate(**kw):
    return dict(provider_ref='relay',channel='email',currency='KWD',price_minor=15,per_units=10,expected_version=0,**kw)

def setup(actors,app,event_relay):
    owner,member,base,events=prepare(actors,app,event_relay);path=base+'/channel-operations/costs'
    published=owner.post(path+'/rates',json=rate());assert published.status_code==200,published.text
    create(member,base);ident=send(owner,events).json()['id']
    with app.state.engine.connect() as tx:aid=tx.execute(select(attempts.c.id).where(attempts.c.intent_id==ident)).scalar_one()
    body=dict(kind='event',attempt_id=aid,rate_id=published.json()['rate']['id'],units=3,external_ref='provider-receipt-1')
    response=owner.post(path+'/usage',json=body);assert response.status_code==200,response.text
    return owner,member,base,path,body,response.json()['usage']

def invoice(usage_id=None,**kw):
    return dict(provider_ref='relay',currency='KWD',invoice_ref='INV-1',total_minor=5,
                lines=[dict(line_ref='L1',external_ref='provider-receipt-1',channel='email',usage_id=usage_id,units=3,amount_minor=5)],**kw)

def commit(owner,path,body):
    preview=owner.post(path+'/invoices/preview',json=body);assert preview.status_code==200,preview.text
    return owner.post(path+'/invoices',json=dict(invoice=body,preview_token=preview.json()['preview_token'],confirm_import=True))

def test_rates_usage_rounding_history_and_scope(actors,app,event_relay):
    owner,member,base,path,body,usage=setup(actors,app,event_relay)
    assert usage['expected_minor']==5 and usage['minor_unit_exponent']==3 and usage['revision']==1
    assert member.get(path).status_code==403
    assert member.post(path+'/rates',json=rate()).status_code==403
    assert owner.post(path+'/rates',json=rate(),headers={'X-CSRF':'bad'}).status_code==403
    assert owner.post(path+'/rates',json=rate()).status_code==409
    new=rate();new.update(expected_version=1,price_minor=90)
    assert owner.post(path+'/rates',json=new).json()['rate']['version']==2
    assert owner.get(path+'?section=usage').json()['items'][0]['expected_minor']==5
    assert owner.post(path+'/usage',json=body).json()['usage']['id']==usage['id']
    assert owner.post(path+'/usage',json={**body,'units':4}).status_code==409
    other=space(owner)+'/channel-operations/costs'
    assert owner.post(other+'/usage',json=body).status_code==404
    assert owner.get(other+'/usage/'+usage['id']+'/history').status_code==404
    assert 'Private' not in owner.get(path+'?section=sources').text
    assert event_relay.event_calls and len(event_relay.event_calls)==1

def test_invoice_idempotency_stale_preview_and_immutable_input(actors,app,event_relay):
    owner,_,_,path,_,usage=setup(actors,app,event_relay);body=invoice(usage['id'])
    preview=owner.post(path+'/invoices/preview',json=body).json()
    assert preview['comparison']['lines'][0]['issues']==[]
    change=dict(revision=1,units=4,reason='correct source units')
    changed=owner.post(path+'/usage/'+usage['id']+'/corrections',json=change)
    assert changed.status_code==200,changed.text
    assert changed.json()['usage']['expected_minor']==6
    assert owner.post(path+'/usage/'+usage['id']+'/corrections',json=change).status_code==409
    payload=dict(invoice=body,preview_token=preview['preview_token'],confirm_import=True)
    assert owner.post(path+'/invoices',json=payload).status_code==409
    imported=commit(owner,path,body);assert imported.status_code==200,imported.text
    ident=imported.json()['invoice']['id']
    # Lost response retry is safe even though the preview no longer represents current state.
    assert owner.post(path+'/invoices',json=payload).json()['invoice']['id']==ident
    altered=copy.deepcopy(body);altered['lines'][0]['amount_minor']=8;altered['total_minor']=8
    assert commit(owner,path,altered).status_code==409
    report=owner.get(path+'/invoices/'+ident).json()
    assert report['invoice']['total_minor']==5
    assert set(report['comparison']['lines'][0]['issues'])=={'units_mismatch','amount_mismatch'}
    assert report['comparison']['lines'][0]['difference_minor']==-1
    assert owner.post(path+'/usage/'+usage['id']+'/corrections',json=dict(revision=2,units=3,reason='corrected evidence')).is_success
    assert owner.get(path+'/invoices/'+ident).json()['comparison']['lines'][0]['issues']==[]
    history=owner.get(path+'/usage/'+usage['id']+'/history').json()['history']
    assert [h['revision'] for h in history]==[1,2,3] and [h['units'] for h in history]==[3,4,3]

def test_duplicate_claims_missing_usage_currency_and_missing_invoice(actors,app,event_relay):
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    assert owner.get(path+'?section=usage').json()['items'][0]['invoice_claims']==0
    first=commit(owner,path,invoice(usage['id'])).json()['invoice']['id']
    body=invoice(usage['id']);body['invoice_ref']='INV-2';body['currency']='JPY'
    second=commit(owner,path,body).json()['invoice']['id']
    for ident in (first,second):
        report=owner.get(path+'/invoices/'+ident).json()['comparison']
        assert 'duplicate_claim' in report['lines'][0]['issues']
    report=owner.get(path+'/invoices/'+second).json()['comparison']['lines'][0]
    assert 'currency_mismatch' in report['issues'] and report['difference_minor'] is None
    body=invoice();body['invoice_ref']='INV-3';body['lines'][0]['external_ref']='unknown'
    assert commit(owner,path,body).is_success
    data=owner.post(path+'/invoices/preview',json={**body,'invoice_ref':'INV-4'}).json()
    assert 'usage_missing' in data['comparison']['lines'][0]['issues']
    assert owner.get(path+'?section=usage').json()['items'][0]['invoice_claims']==2

@pytest.mark.parametrize('field,value',[('price_minor',True),('price_minor',1.2),('price_minor',10**10),('per_units',0),('per_units',10**7),('currency','XYZ'),('provider_ref',[]),('expected_version',-1),('channel','ftp')])
def test_rate_validation(actors,event_relay,field,value):
    owner=actors[1][0];path=space(owner)+'/channel-operations/costs';body=rate();body[field]=value
    assert owner.post(path+'/rates',json=body).status_code==422

@pytest.mark.parametrize('mutation',['total','boolean','duplicate_line','too_many','extra','unsafe_reference'])
def test_invoice_validation(actors,event_relay,mutation):
    owner=actors[1][0];path=space(owner)+'/channel-operations/costs';body=invoice()
    if mutation=='total':body['total_minor']=4
    elif mutation=='boolean':body['lines'][0]['units']=True
    elif mutation=='duplicate_line':body['lines']*=2;body['total_minor']=10
    elif mutation=='too_many':body['lines']*=201
    elif mutation=='extra':body['destination']='secret'
    else:body['lines'][0]['external_ref']='<script>'
    assert owner.post(path+'/invoices/preview',json=body).status_code==422

def test_usage_source_and_amount_bounds(actors,app,event_relay):
    owner,_,_,path,body,_=setup(actors,app,event_relay)
    for change in ({'units':True},{'units':0},{'units':10**7},{'kind':'other'},{'destination':'private'}):
        assert owner.post(path+'/usage',json={**body,**change}).status_code==422
    assert owner.post(path+'/usage',json={**body,'attempt_id':'missing'}).status_code==404
    assert owner.get(path+'?limit=101').status_code==422
    assert owner.get(path+'?section=unknown').status_code==422
    assert owner.get(path+'?section=rates&limit=1').json()['items']

def test_concurrent_invoice_import_is_one_record(actors,app,event_relay):
    owner,_,_,path,_,_=setup(actors,app,event_relay);body=invoice()
    preview=owner.post(path+'/invoices/preview',json=body).json()
    payload=dict(invoice=body,preview_token=preview['preview_token'],confirm_import=True)
    with ThreadPoolExecutor(max_workers=2) as pool:responses=list(pool.map(lambda _:owner.post(path+'/invoices',json=payload),range(2)))
    assert [r.status_code for r in responses]==[200,200]
    assert len({r.json()['invoice']['id'] for r in responses})==1
    assert len(owner.get(path+'?section=invoices').json()['items'])==1

def test_history_bounds_suspension_and_transfer_preview(actors,app,event_relay):
    owner,member,base,path,_,usage=setup(actors,app,event_relay)
    assert owner.get(path+'/usage/'+usage['id']+'/history?limit=0').status_code==422
    assert owner.get(path+'?offset=9999999999999999999999').status_code==422
    preview=owner.post(path+'/invoices/preview',json=invoice()).json()
    mid=member.get('/api/auth/me').json()['user']['id']
    offer=owner.post(base+'/ownership-transfers',json={'target_user_id':mid,'request_key':uuid4().hex}).json()['transfer']
    assert member.post(base+'/ownership-transfers/'+offer['id']+'/accept').is_success
    payload=dict(invoice=invoice(),preview_token=preview['preview_token'],confirm_import=True)
    assert owner.post(path+'/invoices',json=payload).status_code==403
    assert member.post(path+'/invoices',json=payload).status_code==409
    assert commit(member,path,invoice()).is_success
    assert member.post(base+'/lifecycle',json={'state':'suspended','revision':1}).is_success
    assert member.post(path+'/rates',json=rate()).status_code==403
    assert member.get(path+'?section=invoices').status_code==200

def test_nonaccepted_source_and_foreign_rate_never_record(actors,app,event_relay):
    owner,member,base,events=prepare(actors,app,event_relay);path=base+'/channel-operations/costs'
    rid=owner.post(path+'/rates',json=rate()).json()['rate']['id']
    event_relay.outcome='unknown';create(member,base);ident=send(owner,events).json()['id']
    with app.state.engine.connect() as tx:aid=tx.execute(select(attempts.c.id).where(attempts.c.intent_id==ident)).scalar_one()
    assert owner.post(path+'/usage',json=dict(kind='event',attempt_id=aid,rate_id=rid,units=1,external_ref='x')).status_code==404
    assert owner.get(path+'?section=sources').json()['items']==[]

def test_rate_correction_retains_original_version_and_audit(actors,app,event_relay):
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    body=rate();body.update(expected_version=1,price_minor=100)
    rid=owner.post(path+'/rates',json=body).json()['rate']['id']
    result=owner.post(path+'/usage/'+usage['id']+'/corrections',json=dict(revision=1,units=3,rate_id=rid,reason='new evidence'))
    assert result.json()['usage']['expected_minor']==30
    history=owner.get(path+'/usage/'+usage['id']+'/history').json()['history']
    assert [h['expected_minor'] for h in history]==[5,30]
    assert owner.post(path+'/invoices',json=dict(invoice=invoice(),preview_token='x',confirm_import=False)).status_code==422

def test_chat_reference_correction_and_event_receipt_binding(actors,app,event_relay):
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    corrected=owner.post(path+'/usage/'+usage['id']+'/corrections',json=dict(revision=1,units=3,external_ref='billing-reference',reason='provider billing evidence'))
    assert corrected.status_code==200,corrected.text
    assert corrected.json()['usage']['transport_receipt_ref']=='provider-receipt-1'
    from tests.test_tenant_channel_operations import prepare as prepare_chat,send as chat_message
    owner,member,_,base,room=prepare_chat(actors,app,event_relay);path=base+'/channel-operations/costs'
    rid=owner.post(path+'/rates',json=rate()).json()['rate']['id']
    chat_message(owner,room);assert owner.post(base+'/channel-operations/dispatch',json={'confirm_send':True}).is_success
    source=owner.get(path+'?section=sources').json()['items'][0]
    row=owner.post(path+'/usage',json=dict(kind='chat',attempt_id=source['attempt_id'],rate_id=rid,units=1,external_ref='typo')).json()['usage']
    result=owner.post(path+'/usage/'+row['id']+'/corrections',json=dict(revision=1,units=1,external_ref='correct',reason='provider statement'))
    assert result.status_code==200,result.text
    records=owner.get(path+'/usage/'+row['id']+'/history').json()['history']
    assert [r['external_ref'] for r in records]==['typo','correct']

def test_repeated_transport_receipts_require_explicit_usage_mapping(actors,app,event_relay):
    owner,member,base,path,body,first=setup(actors,app,event_relay)
    create(member,base);send(owner,base+'/channel-operations/events')
    source=owner.get(path+'?section=sources').json()['items'][0]
    second=owner.post(path+'/usage',json={**body,'attempt_id':source['attempt_id']})
    assert second.status_code==200,second.text
    second=second.json()['usage']
    assert first['id']!=second['id'] and second['transport_receipt_ref']=='provider-receipt-1'
    body=invoice();body['lines'][0].update(channel='email',usage_id=None)
    result=owner.post(path+'/invoices/preview',json=body);assert result.status_code==200,result.text
    assert 'usage_missing' in result.json()['comparison']['lines'][0]['issues']
    body['lines'][0]['usage_id']=second['id']
    body['lines'][0]['channel']='sms'
    assert 'channel_mismatch' in owner.post(path+'/invoices/preview',json=body).json()['comparison']['lines'][0]['issues']
    body['lines'][0]['channel']='email'
    assert commit(owner,path,body).is_success
    rows=owner.get(path+'?section=usage').json()['items']
    assert {r['id']:r['invoice_claims'] for r in rows}=={first['id']:0,second['id']:1}

def test_unlinked_invoice_can_be_mapped_with_revision_history(actors,app,event_relay):
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    body=invoice();body['lines'][0].update(channel='email',usage_id=None)
    result=commit(owner,path,body);assert result.status_code==200,result.text
    ident=result.json()['invoice']['id'];route=path+'/invoices/'+ident+'/mapping'
    assert owner.post(route,json=dict(line_ref='L1',revision=1,usage_id=usage['id'],reason='matched source evidence')).status_code==200
    report=owner.get(path+'/invoices/'+ident).json()
    assert report['lines'][0]['usage_id'] is None # immutable original invoice input
    assert report['comparison']['lines'][0]['usage_id']==usage['id'] and not report['comparison']['lines'][0]['issues']
    assert owner.post(route,json=dict(line_ref='L1',revision=1,usage_id=None,reason='stale edit')).status_code==409
    history=owner.get(route+'?line_ref=L1').json()['history']
    assert [r['usage_id'] for r in history]==[None,usage['id']]

@pytest.mark.parametrize('reason',['bad\x00reason','bad\ud800reason'])
def test_unstoreable_correction_text_rejected(actors,app,event_relay,reason):
    import json
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    response=owner.post(path+'/usage/'+usage['id']+'/corrections',content=json.dumps(dict(revision=1,units=4,reason=reason)),headers={'Content-Type':'application/json'})
    assert response.status_code==422,response.text

def test_large_preview_uses_bounded_database_queries(actors,app,event_relay):
    from contextvars import ContextVar
    from sqlalchemy import event
    owner,_,_,path,_,usage=setup(actors,app,event_relay)
    body=invoice();body['lines']=[dict(line_ref='L'+str(i),external_ref='provider-receipt-1',channel='email',usage_id=usage['id'],units=3,amount_minor=5) for i in range(200)];body['total_minor']=1000
    # TestClient propagates context to the request, unlike the independent
    # certificate workers sharing this engine. Count every SELECT in that context.
    measuring = ContextVar('invoice_preview', default=False)
    statements = []
    def count(conn, cursor, statement, parameters, context, many):
        if measuring.get() and statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    def independent_read():
        with app.state.engine.connect() as connection:
            return connection.execute(select(1)).scalar_one()

    event.listen(app.state.engine, 'before_cursor_execute', count)
    token = measuring.set(True)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(independent_read).result(timeout=10) == 1
        assert not statements
        result = owner.post(path + '/invoices/preview', json=body)
    finally:
        measuring.reset(token)
        event.remove(app.state.engine, 'before_cursor_execute', count)
    assert result.status_code == 200, result.text
    assert any('px_channel_cost_usage' in sql.lower() for sql in statements)
    assert len(statements)<20,len(statements)

def _wait_lock(engine,pid,future):
    from time import monotonic,sleep
    deadline=monotonic()+3
    while monotonic()<deadline:
        with engine.connect() as tx:
            waiting=tx.exec_driver_sql("SELECT wait_event_type='Lock' FROM pg_stat_activity WHERE pid=%s",(pid,)).scalar_one_or_none()
        if waiting:
            assert not future.done();return
        sleep(.02)
    raise AssertionError('Expected a real PostgreSQL ownership-lock wait')

def test_postgres_waiting_cost_write_rechecks_transferred_owner(actors,app,event_relay,monkeypatch):
    if app.state.engine.dialect.name!='postgresql':pytest.skip('requires disposable PostgreSQL test database')
    from queue import Queue
    from app.application.ports import persistence
    from app.application.tenants import accept_transfer
    owner,member,base,path,_,usage=setup(actors,app,event_relay);tid=base.rsplit('/',1)[1]
    user=member.get('/api/auth/me').json()['user'];offer=owner.post(base+'/ownership-transfers',json=dict(target_user_id=user['id'],request_key=uuid4().hex)).json()['transfer']
    pids=Queue();original=persistence.tenants.lock_owner
    def tracked(tx,tenant):
        pids.put(tx.exec_driver_sql('SELECT pg_backend_pid()').scalar_one());return original(tx,tenant)
    with ThreadPoolExecutor(1) as pool:
        with app.state.engine.begin() as tx:
            accept_transfer(tx,user,tid,offer['id'])
            monkeypatch.setattr(persistence.tenants,'lock_owner',tracked)
            request=pool.submit(owner.post,path+'/usage/'+usage['id']+'/corrections',json=dict(revision=1,units=4,reason='must not commit'))
            _wait_lock(app.state.engine,pids.get(timeout=3),request)
        assert request.result(timeout=5).status_code==403
    assert member.get(path+'/usage/'+usage['id']+'/history').json()['history'][0]['units']==3
    assert len(member.get(path+'/usage/'+usage['id']+'/history').json()['history'])==1

def test_postgres_competing_usage_records_have_one_history(actors,app,event_relay,monkeypatch):
    if app.state.engine.dialect.name!='postgresql':pytest.skip('requires disposable PostgreSQL test database')
    from queue import Queue
    from threading import Event
    from app.application.ports import persistence
    owner,member,base,path,body,_=setup(actors,app,event_relay)
    create(member,base);send(owner,base+'/channel-operations/events')
    body={**body,'attempt_id':owner.get(path+'?section=sources').json()['items'][0]['attempt_id']}
    pids=Queue();entered=Event();release=Event();original_lock=persistence.tenants.lock_owner;original_record=persistence.tenant_channel_costs.record
    def lock(tx,tid):
        pids.put(tx.exec_driver_sql('SELECT pg_backend_pid()').scalar_one());return original_lock(tx,tid)
    def record(*args):
        entered.set();assert release.wait(5);return original_record(*args)
    monkeypatch.setattr(persistence.tenants,'lock_owner',lock);monkeypatch.setattr(persistence.tenant_channel_costs,'record',record)
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(owner.post,path+'/usage',json=body)
        try:
            assert entered.wait(3);pids.get(timeout=2)
            second=pool.submit(owner.post,path+'/usage',json=body)
            _wait_lock(app.state.engine,pids.get(timeout=3),second)
        finally:release.set()
        results=[first.result(timeout=5),second.result(timeout=5)]
    assert [r.status_code for r in results]==[200,200]
    ident=results[0].json()['usage']['id'];assert results[1].json()['usage']['id']==ident
    assert len(owner.get(path+'/usage/'+ident+'/history').json()['history'])==1
