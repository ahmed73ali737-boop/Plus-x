"""Prepared acceptance: explicit new-period full-price reactivation, no automatic credit."""
from concurrent.futures import ThreadPoolExecutor
from test_tenant_billing import system, setup
from app.application import tenant_billing as billing
from app.application.ports import persistence


def expired(system, monkeypatch, amount=0):
    app, admin, owner, other = system
    tenant, path, body = setup(system, amount)
    result = owner.post(path+'/enroll', json=body).json()
    if amount:
        result = admin.post('/api/admin/tenants/'+tenant+'/billing/invoices/'+result['invoice']['id']+'/reconcile',
                            json={'request_key':'initial-settlement','reference':'reactivation-bank',
                                  'amount_minor':amount,'currency':'KWD'}).json()
    monkeypatch.setattr(billing, 'now', lambda:'2027-02-04T12:00:00+00:00')
    return tenant, path, {**body,'revision':result['subscription']['revision'],'request_key':'restart',
                          'period_start':'2027-02-04T00:00:00Z','period_end':'2027-03-04T00:00:00Z'}


def test_expired_contract_explicit_quote_replay_and_history(system, monkeypatch):
    app, admin, owner, other = system
    tenant, path, body = expired(system, monkeypatch)
    before = owner.get(path).json()
    q = owner.post(path+'/reactivation/preview',json=body)
    assert q.is_success, q.text
    assert owner.get(path).json()==before
    assert q.json()['proration'] is False and q.json()['credit_minor']==0
    request={**body,'preview_token':q.json()['preview_token']}
    result=owner.post(path+'/reactivation/apply',json=request)
    assert result.is_success,result.text
    assert result.json()['subscription']['status']=='active'
    assert owner.post(path+'/reactivation/apply',json=request).json()==result.json()
    assert len(owner.get(path).json()['invoices'])==2
    assert owner.get(path).json()['access']['available']
    assert owner.post(path+'/reactivation/apply',json={**request,'version':2}).status_code==409


def test_paid_reactivation_waits_for_reconciliation_and_preserves_old_invoice(system,monkeypatch):
    app, admin, owner, other=system
    tenant,path,body=expired(system,monkeypatch,4200)
    old=owner.get(path).json()['invoices'][0]
    q=owner.post(path+'/reactivation/preview',json=body).json()
    assert q['activation']=='manual_reconciliation' and q['price']['amount_minor']==4200
    result=owner.post(path+'/reactivation/apply',json={**body,'preview_token':q['preview_token']})
    assert result.is_success,result.text
    state=owner.get(path).json()
    assert state['subscription']['status']=='pending' and not state['access']['available']
    assert next(i for i in state['invoices'] if i['id']==old['id'])==old


def test_authorization_csrf_stale_usage_and_concurrent_replay(system,monkeypatch):
    app, admin, owner, other=system
    tenant,path,body=expired(system,monkeypatch)
    assert other.post(path+'/reactivation/preview',json=body).status_code==404
    assert owner.post(path+'/reactivation/preview',json=body,headers={'X-CSRF':'wrong'}).status_code==403
    q=owner.post(path+'/reactivation/preview',json=body).json()
    with app.state.engine.begin() as tx:persistence.tenant_billing.reserve(tx,tenant,'sites','changed-usage')
    assert owner.post(path+'/reactivation/apply',json={**body,'preview_token':q['preview_token']}).status_code==409
    q=owner.post(path+'/reactivation/preview',json=body).json()
    request={**body,'preview_token':q['preview_token']}
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:owner.post(path+'/reactivation/apply',json=request),range(2)))
    assert all(r.is_success for r in results)
    assert results[0].json()==results[1].json()
    assert len(owner.get(path).json()['invoices'])==2


def test_active_pending_cancellation_and_past_new_period_rejected(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    assert owner.post(path+'/enroll',json=body).is_success
    renewal={**body,'revision':1,'request_key':'restart','period_start':'2027-01-01T00:00:00Z','period_end':'2027-02-01T00:00:00Z'}
    assert owner.post(path+'/reactivation/preview',json=renewal).status_code==409
    assert owner.post(path+'/cancel',json={'revision':1,'request_key':'later','timing':'period_end'}).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-02-04T12:00:00+00:00')
    assert owner.post(path+'/reactivation/preview',json={**renewal,'revision':2}).status_code==409
    from app.application.subscription_cancellation import run_batch
    assert run_batch(app.state.engine,dry_run=False)['applied']==1
    assert owner.post(path+'/reactivation/preview',json={**renewal,'revision':3}).status_code==409


def test_cancelled_contract_reactivates_without_rewriting_history(system,monkeypatch):
    app,admin,owner,other=system
    tenant,path,body=expired(system,monkeypatch)
    cancelled=owner.post(path+'/cancel',json={'revision':body['revision'],'request_key':'cancel-ended'})
    assert cancelled.is_success,cancelled.text
    before=owner.get(path).json()
    assert before['subscription']['status']=='cancelled'
    body={**body,'revision':cancelled.json()['subscription']['revision']}
    quote=owner.post(path+'/reactivation/preview',json=body)
    assert quote.is_success,quote.text
    request={**body,'preview_token':quote.json()['preview_token']}
    result=owner.post(path+'/reactivation/apply',json=request)
    assert result.is_success,result.text
    assert result.json()['subscription']['status']=='active'
    assert owner.post(path+'/reactivation/apply',json=request).json()==result.json()
    after=owner.get(path).json()
    assert len(after['invoices'])==len(before['invoices'])+1
    for old in before['invoices']:
        assert next(i for i in after['invoices'] if i['id']==old['id'])==old
    assert after['access']['available']


def test_open_obligation_blocks_preview_and_previously_accepted_quote(system,monkeypatch):
    from uuid import uuid4
    app,admin,owner,other=system
    tenant,path,body=expired(system,monkeypatch,4200)
    quote=owner.post(path+'/reactivation/preview',json=body)
    assert quote.is_success,quote.text
    # Explicit fixture for an unresolved historical obligation. Do not change
    # the paid contract's settled invoice to manufacture this state.
    original=owner.get(path).json()['invoices'][0]
    obligation={**original,'id':uuid4().hex,'status':'open','settlement':None}
    with app.state.engine.begin() as tx:
        persistence.tenant_billing.save_invoice(tx,obligation)
    before=owner.get(path).json()
    for endpoint,payload in [('preview',body),('apply',{**body,'preview_token':quote.json()['preview_token']})]:
        response=owner.post(path+'/reactivation/'+endpoint,json=payload)
        assert response.status_code==409,response.text
        assert response.json()['detail']=='REACTIVATION_OPEN_INVOICE'
    assert owner.get(path).json()==before


def test_party_change_invalidates_quote_and_new_invoice_keeps_accepted_party(system,monkeypatch):
    from test_billing_party import save
    app,admin,owner,other=system
    tenant,path,body=expired(system,monkeypatch)
    party_path=path.removesuffix('/billing')+'/billing-party'
    assert save(owner,party_path).is_success
    quote=owner.post(path+'/reactivation/preview',json=body)
    assert quote.is_success,quote.text
    assert save(owner,party_path,1,legal_name='Changed legal party').is_success
    response=owner.post(path+'/reactivation/apply',json={**body,'preview_token':quote.json()['preview_token']})
    assert response.status_code==409,response.text
    assert response.json()['detail']=='REACTIVATION_PREVIEW_STALE'
    assert len(owner.get(path).json()['invoices'])==1
    fresh=owner.post(path+'/reactivation/preview',json=body)
    assert fresh.is_success,fresh.text
    result=owner.post(path+'/reactivation/apply',json={**body,'preview_token':fresh.json()['preview_token']})
    assert result.is_success,result.text
    invoice=result.json()['invoice']
    assert invoice['subscriber_party']['data']['legal_name']=='Changed legal party'
    assert save(owner,party_path,2,legal_name='Later party').is_success
    assert next(i for i in owner.get(path).json()['invoices'] if i['id']==invoice['id'])==invoice


def test_delegated_reader_and_former_owner_cannot_reactivate_or_replay(system,monkeypatch):
    from uuid import uuid4
    from test_billing_party import member,grant
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    base=path.removesuffix('/billing')
    uid=member(owner,other,tenant)
    assert owner.post(path+'/enroll',json=body).is_success
    assert grant(owner,base+'/billing-party',uid).is_success
    monkeypatch.setattr(billing,'now',lambda:'2027-02-04T12:00:00+00:00')
    body={**body,'revision':1,'request_key':'restart','period_start':'2027-02-04T00:00:00Z','period_end':'2027-03-04T00:00:00Z'}
    quote=owner.post(path+'/reactivation/preview',json=body)
    assert quote.is_success,quote.text
    request={**body,'preview_token':quote.json()['preview_token']}
    assert other.get(path).is_success
    for endpoint,payload in [('preview',body),('apply',request)]:
        assert other.post(path+'/reactivation/'+endpoint,json=payload).status_code==403
    assert grant(owner,base+'/billing-party',uid,1,False).is_success
    assert other.get(path).status_code==403
    assert other.post(path+'/reactivation/apply',json=request).status_code==403
    result=owner.post(path+'/reactivation/apply',json=request)
    assert result.is_success,result.text
    offer=owner.post(base+'/ownership-transfers',json={'target_user_id':uid,'request_key':uuid4().hex})
    assert offer.is_success,offer.text
    assert other.post(base+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept').is_success
    for endpoint,payload in [('preview',body),('apply',request)]:
        assert owner.post(path+'/reactivation/'+endpoint,json=payload).status_code==403
    assert len(other.get(path).json()['invoices'])==2


import pytest

@pytest.mark.parametrize('action',['change','reactivation'])
def test_preview_requires_new_consent_after_ownership_roundtrip(system,monkeypatch,action):
    from uuid import uuid4
    from test_billing_party import member
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    base=path.removesuffix('/billing')
    uid=member(owner,other,tenant)
    owner_id=next(m['user_id'] for m in owner.get(base).json()['members'] if m['role']=='owner')
    assert owner.post(path+'/enroll',json=body).is_success
    body={**body,'revision':1,'request_key':uuid4().hex}
    if action=='reactivation':
        monkeypatch.setattr(billing,'now',lambda:'2027-02-04T12:00:00+00:00')
        body.update(period_start='2027-02-04T00:00:00Z',period_end='2027-03-04T00:00:00Z')
    preview='/reactivation/preview' if action=='reactivation' else '/preview/change'
    apply='/reactivation/apply' if action=='reactivation' else '/change'
    quote=owner.post(path+preview,json=body)
    assert quote.is_success,quote.text
    command={**body,'preview_token':quote.json()['preview_token']}
    for sender,recipient,target in [(owner,other,uid),(other,owner,owner_id)]:
        transfer=sender.post(base+'/ownership-transfers',json={'target_user_id':target,'request_key':uuid4().hex})
        assert transfer.is_success,transfer.text
        assert recipient.post(base+'/ownership-transfers/'+transfer.json()['transfer']['id']+'/accept').is_success
        denied=recipient.post(path+apply,json=command)
        assert denied.status_code==409 and 'PREVIEW_STALE' in denied.text,denied.text
    refreshed=owner.post(path+preview,json=body)
    assert refreshed.is_success,refreshed.text
    assert refreshed.json()['preview_token']!=command['preview_token']
    assert owner.post(path+apply,json={**body,'preview_token':refreshed.json()['preview_token']}).is_success
