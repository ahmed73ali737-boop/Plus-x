"""Non-posting entries, scoped reversal, concurrent requests and price drift."""
from concurrent.futures import ThreadPoolExecutor
import pytest

from test_tenant_billing import system, setup
from test_billing_party import member, grant
from test_proration_preview import P


def prepare(system, amount=0):
    app, admin, owner, other = system
    tenant, base, body = setup(system, amount)
    enrolled = owner.post(base+'/enroll', json=body).json()
    if amount:
        path = '/api/admin/tenants/'+tenant+'/billing/invoices/'+enrolled['invoice']['id']+'/reconcile'
        assert admin.post(path, json=dict(request_key='paid', reference='trial-test', amount_minor=amount,
                                          currency='KWD')).is_success
    draft = admin.get('/api/admin/commercial/plans').json()['plans'][0]['draft']
    draft.update(price=dict(amount_minor=100, currency='KWD', interval='month'), proration_preview=P)
    plan = '/api/admin/commercial/plans/target'
    assert admin.put(plan, json=dict(revision=0, definition=draft)).is_success
    assert admin.post(plan+'/publish', json=dict(revision=1)).is_success
    revision = owner.get(base).json()['subscription']['revision']
    def quote(k):
        result = owner.post(base+'/preview/proration', json=dict(request_key=k, revision=revision,
            effective_at=body['period_start'], plan_code='target', version=1))
        assert result.is_success, result.text
    quote('price')
    return base, tenant, plan, draft, quote


COMMAND = dict(request_key='trial', preview_key='price', action='simulate')
UNDO = dict(request_key='undo', preview_key='price', action='reverse', original_revision=1, reason='test_complete')


@pytest.mark.parametrize('amount', [0, 100, 350])
def test_signed_delta_once_and_reversal_with_new_price(system, amount):
    app, admin, owner, _ = system
    base, tid, plan, draft, quote = prepare(system, amount)
    url = base+'/proration-trials'
    before = owner.get(base).json()
    def submit(command):
        return owner.post(url, json=command)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, [COMMAND, COMMAND]))
    assert all(r.is_success for r in results), [r.text for r in results]
    assert sorted(r.json()['replayed'] for r in results) == [False, True]
    assert results[0].json()['item']['delta_minor'] == 100 - amount
    assert submit({**COMMAND,'request_key':'another'}).status_code == 409
    quote('unused')
    assert submit({**COMMAND,'preview_key':'unused'}).status_code == 409
    draft['price']['amount_minor'] = 5000
    assert admin.put(plan, json=dict(revision=1, definition=draft)).is_success
    assert admin.post(plan+'/publish', json=dict(revision=2)).is_success
    assert submit({**COMMAND,'preview_key':'unused','request_key':'other'}).json()['detail']=='PRORATION_TARGET_STALE'
    assert submit({**UNDO,'original_revision':2}).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        undos = list(pool.map(submit, [UNDO, {**UNDO,'request_key':'second'}]))
    assert sorted(r.status_code for r in undos) == [200,409]
    assert submit(COMMAND).json()['replayed']
    app.state.engine.dispose()
    reversal, original = owner.get(url).json()['items']
    assert reversal['resulting_minor'] == 0 and reversal['delta_minor'] == amount - 100
    assert original['reversed_by'] == reversal['revision'] == 2
    assert reversal['preview'] == original['preview']
    assert len(original['journals']) == len(reversal['journals']) == int(amount != 100)
    if amount != 100:
        assert original['journals'][0]['total_minor']==abs(100-amount)
        assert reversal['journals'][0]['lines']==[dict(account=r['account'],debit_minor=r['credit_minor'],
            credit_minor=r['debit_minor']) for r in original['journals'][0]['lines']]
    assert owner.get(base).json() == before


def test_private_ledger_excludes_billing_readers_and_rechecks_source(system):
    app, _, owner, other = system
    base, tid, _, _, _ = prepare(system)
    url = base+'/proration-trials'
    assert other.get(url).status_code == 404
    uid = member(owner, other, tid)
    assert grant(owner, base+'-party', uid).is_success
    assert other.get(base).is_success
    assert other.get(url).status_code == other.post(url,json=COMMAND).status_code == 403
    assert owner.post(url, json={**COMMAND,'delta_minor':100}).status_code == 422
    assert owner.post(url, json=UNDO).status_code == 409
    assert owner.post(base+'/cancel',json=dict(request_key='cancel', revision=1)).is_success
    assert owner.post(url, json=COMMAND).json()['detail']=='PRORATION_SOURCE_STALE'
    assert owner.get(url).json()['items'] == []


def test_rollback_and_paged_reversal_link(system, monkeypatch):
    from app.application import proration_trials
    app, _, owner, _, = system
    base, tid, _, _, quote = prepare(system)
    url = base+'/proration-trials'
    def broken(*args):
        raise RuntimeError('audit unavailable')
    with monkeypatch.context() as patch:
        patch.setattr(proration_trials, 'write_audit', broken)
        with pytest.raises(RuntimeError):
            owner.post(url,json=COMMAND)
    assert owner.get(url).json()['items'] == []
    assert owner.post(url,json=COMMAND).is_success
    for i in range(9):
        k = 'sample-'+str(i)
        quote(k)
        assert owner.post(url, json=dict(COMMAND, preview_key=k, request_key=k)).is_success
    assert owner.post(url,json=UNDO).is_success
    assert owner.post(url,json=UNDO).json()['replayed']
    first = owner.get(url).json()
    assert len(first['items']) == 10 and first['next_before'] == 2
    last = owner.get(url,params={'before':first['next_before']}).json()
    assert last['items'][0]['reversed_by'] == 11 and last['next_before'] is None


@pytest.mark.parametrize('price,expected', [(350,-100),(0,20)])
def test_trial_balance_partial_settlement_and_exact_compensation(system,price,expected):
    base,*_ = prepare(system, price)
    owner=system[2]
    before=owner.get(base).json()
    payments = [50,100] if price else [60,20]
    url=base+'/proration-trials'
    assert owner.post(url,json=dict(COMMAND,settlements=[price+500])).status_code in (409,422)
    cmd=dict(COMMAND,settlements=payments)
    item=owner.post(url,json=cmd).json()['item']
    assert item['resulting_minor']==expected
    assert owner.post(url,json=cmd).json()['replayed']
    undone=owner.post(url,json=UNDO).json()['item']
    assert undone['resulting_minor']==0
    assert sum(e['movement_minor'] for e in item['ledger']['entries']+undone['ledger']['entries'])==0
    assert owner.get(base).json()==before


def test_pinned_trial_preview_requires_same_inputs_and_credit_policy(system):
    from test_tenant_decisions import command, path
    _, _, owner, other = system
    base, *_ = prepare(system, 350)
    url = base+'/proration-trials'
    quote = url+'/preview'
    policy = path(base, 'proration')
    rules = dict(credit_mode='offset', currency='KWD', offset_cap_minor=75)
    body = dict(COMMAND, settlements=[100, 50])
    before = owner.get(base).json()
    assert other.post(quote, json=body).status_code == 404
    assert owner.put(policy, json=command('first', rules)).is_success
    assert owner.post(quote, json=dict(body, settlements=[251])).status_code == 409
    assert owner.post(quote, json=dict(body, settlements=[True])).status_code == 422
    first = owner.post(quote, json=body).json()
    assert first['preview_only'] and first['item']['financial_effect'] == 'none'
    assert first['item']['allocation'] == dict(offset_minor=75, carry_minor=25, refund_review_minor=0)
    assert 'revision' not in first['item'] and owner.post(quote, json=body).json() == first
    stale = dict(body, preview_digest=first['digest'])
    for changed in [dict(settlements=[50,100]),dict(request_key='different')]:
        assert owner.post(url,json={**stale,**changed}).json()['detail'] == 'PRORATION_TRIAL_PREVIEW_STALE'
    assert owner.put(policy, json=command('second', dict(rules,offset_cap_minor=60), 1)).is_success
    assert owner.post(url,json=stale).json()['detail'] == 'PRORATION_TRIAL_PREVIEW_STALE'
    assert owner.get(url).json()['items'] == []
    refreshed = owner.post(quote, json=body).json()
    save = dict(body, preview_digest=refreshed['digest'])
    assert refreshed['digest'] != first['digest']
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _:owner.post(url,json=save).json(),range(2)))
    assert sorted(r['replayed'] for r in results) == [False, True]
    item = results[0]['item']
    assert item['allocation']['offset_minor'] == 60
    assert item['journals'] == refreshed['item']['journals']
    assert item['inputs']['preview_digest'] == save['preview_digest']
    assert owner.post(quote,json=body).status_code == 409
    assert owner.post(url,json=body).status_code == 409
    undo = owner.post(quote,json=UNDO).json()
    assert undo['item']['resulting_minor'] == 0
    assert owner.put(policy,json=command('off', None, 2)).is_success
    assert owner.post(url,json=dict(UNDO,preview_digest=undo['digest'])).json()['item']['revision'] == 2
    assert owner.post(url,json=save).json()['item'] == item
    assert owner.get(base).json() == before


@pytest.mark.parametrize('price,payments,remaining', [(0,[25,50],25),(100,[],0),(300,[120],-80)])
def test_trial_review_pins_history_and_matches_individual_lines(system,price,payments,remaining):
    _,admin,owner,other=system
    base,tid,plan,draft,quote=prepare(system,price)
    url=base+'/proration-trials'
    endpoint=url+'/review'
    original=owner.get(base).json()
    owner.post(url,json=dict(COMMAND,settlements=payments)).raise_for_status()
    body=dict(revision=1,preview_key='price',accounts=dict(receivable='AR-1'))
    assert other.post(endpoint,json=body).status_code==404
    assert owner.post(endpoint,json=body,headers={'X-CSRF':'bad'}).status_code==403
    reply=owner.post(endpoint,json=body)
    assert reply.is_success,reply.text
    data=reply.json()
    assert data['remaining_minor']==remaining and data['financial_effect']=='none'
    assert 'actor_id' not in reply.text and 'request_key' not in reply.text
    assert data['rows']==(2*len(payments)+2 if price!=100 else 1)
    assert sum(int(r['net_minor']) for r in data['balances'])==0
    if remaining:
        assert next(r['net_minor'] for r in data['balances'] if r['account']=='AR-1')==str(remaining)
    for invalid in [dict(receivable='CASH'),dict(other='A'),dict(receivable='=1+1'),dict(receivable='')]:
        assert owner.post(endpoint,json=dict(body,accounts=invalid)).status_code==422
    assert owner.post(endpoint,json=dict(body,revision=2)).status_code==409
    assert owner.post(endpoint,json=dict(body,content='bad')).status_code==422
    lines=data['csv'].splitlines()
    def compare(text):
        result=owner.post(endpoint,json=dict(body,content=text))
        assert result.is_success,result.text
        return result.json()['comparison']
    assert compare('\ufeff'+'\n'.join([lines[0],*reversed(lines[1:])]))['matched']
    assert compare(data['csv']+lines[-1])['errors']==dict(duplicate=1)
    assert compare('\n'.join(lines[:-1]))['errors']==dict(missing=1)
    assert compare(data['csv'].replace(',KWD,',',SAR,',1))['errors']==dict(currency=1)
    assert compare(data['csv']+lines[-1].replace(',1,',',999,',1))['extra_rows']==1
    draft['price']['amount_minor']=800
    admin.put(plan,json=dict(revision=1,definition=draft)).raise_for_status()
    admin.post(plan+'/publish',json=dict(revision=2)).raise_for_status()
    assert owner.post(endpoint,json=body).json()==data
    owner.post(url,json=UNDO).raise_for_status()
    assert owner.post(endpoint,json=body).json()['detail']=='PRORATION_REVIEW_CHANGED'
    body.update(reversal_revision=2)
    current=owner.post(endpoint,json=body).json()
    assert current['rows']==2*data['rows'] and current['remaining_minor']==0
    assert all(r['net_minor']=='0' for r in current['balances'])
    assert not compare(data['csv'])['matched']
    assert compare(current['csv'])['matched']
    assert owner.get(base).json()==original
    audit=owner.get(base.removesuffix('/billing')+'/audit?action=tenant_proration_review_compared')
    assert audit.is_success and 'tenant_proration_review_compared' in audit.text and 'AR-1' not in audit.text
    uid=member(owner,other,tid)
    assert grant(owner,base+'-party',uid).is_success
    assert other.post(endpoint,json=body).status_code==403


def test_review_rejects_unbalanced_historical_entries(system):
    from app.domain.proration_review import worksheet
    from app.domain.errors import Conflict
    base,tid,*_=prepare(system)
    item=system[2].post(base+'/proration-trials',json=COMMAND).json()['item']
    item['journals'][0]['lines'][0]['debit_minor']+=1
    with pytest.raises(Conflict,match='PRORATION_EVIDENCE_INCOMPLETE'):
        worksheet(tid,item,None,{})


@pytest.mark.parametrize('mode,expected', [
    ('carry',{'CR':'-200'}),('refund_review',{'REV':'-200'}),('offset',{'CR':'-125','OFF':'-75'})])
def test_review_projects_frozen_credit_allocation_and_exact_reversal(system,mode,expected):
    from test_tenant_decisions import path,command
    from app.domain.proration_review import worksheet
    from app.domain.errors import Conflict
    app,_,owner,other=system
    base,tid,*_=prepare(system,350)
    policy=path(base,'proration')
    rules=dict(currency='KWD',credit_mode=mode,offset_cap_minor=75 if mode=='offset' else 0)
    owner.put(policy,json=command('rules',rules)).raise_for_status()
    url=base+'/proration-trials'
    before=owner.get(base).json()
    saved=owner.post(url,json=dict(COMMAND,settlements=[50])).json()['item']
    review=url+'/review'
    basic=dict(preview_key='price',revision=1)
    legacy=owner.post(review,json=basic).json()
    accounts=dict(carry='CR',offset='OFF',refund_review='REV')
    body=dict(basic,include_allocation=True,accounts=accounts)
    assert other.post(review,json=body).status_code==404
    assert owner.post(review,json=dict(body,include_allocation=1)).status_code==422
    assert owner.post(review,json=dict(basic,accounts=accounts)).status_code==422
    assert owner.post(review,json=dict(body,accounts=dict(accounts,offset='cr'))).status_code==422
    sheet=owner.post(review,json=body).json()
    assert sheet['financial_effect']=='none' and sheet['remaining_minor']==-200
    balances={r['account']:r['net_minor'] for r in sheet['balances']}
    assert balances.pop('receivable')=='0'
    assert balances==dict(expected,subscription='250',applied_credit='-50')
    assert ',allocation,KWD,' in sheet['csv'] and legacy['digest']!=sheet['digest']
    assert owner.post(review,json=dict(body,content=sheet['csv'])).json()['comparison']['matched']
    assert not owner.post(review,json=dict(body,content=legacy['csv'])).json()['comparison']['matched']
    assert owner.put(policy,json=command('disable',None,1)).is_success
    app.state.engine.dispose()
    assert owner.post(review,json=body).json()==sheet
    assert owner.post(review,json=basic).json()==legacy
    owner.post(url,json=UNDO).raise_for_status()
    assert owner.post(review,json=body).status_code==409
    body.update(reversal_revision=2)
    undo=owner.post(review,json=body).json()
    assert ',2,1,1,reverse_allocation,KWD,receivable,0,200' in undo['csv']
    assert all(r['net_minor']=='0' for r in undo['balances'])
    assert owner.get(base).json()==before
    saved['allocation']['carry_minor']+=1
    with pytest.raises(Conflict,match='PRORATION_EVIDENCE_INCOMPLETE'):
        worksheet(tid,saved,None,{},include_allocation=True)


def test_no_projection_without_residual_credit_or_recorded_policy(system):
    from test_tenant_decisions import path,command
    owner=system[2]
    base,_,_,_,quote=prepare(system,350)
    url=base+'/proration-trials'
    owner.post(url,json=COMMAND).raise_for_status()
    quote('exhausted')
    rules=dict(currency='KWD',credit_mode='carry',offset_cap_minor=0)
    owner.put(path(base,'proration'),json=command('rules',rules)).raise_for_status()
    owner.post(url,json=dict(COMMAND,preview_key='exhausted',request_key='second',settlements=[250])).raise_for_status()
    for revision,key in enumerate(['price','exhausted'],1):
        response=owner.post(url+'/review',json=dict(preview_key=key,revision=revision,include_allocation=True))
        assert response.json()['detail']=='PRORATION_ALLOCATION_UNAVAILABLE'


def test_compare_reports_supplied_balance_and_unbalanced_entries(system):
    from app.domain.proration_review import compare
    owner=system[2]
    base,_,_,_,quote=prepare(system,350)
    url=base+'/proration-trials'
    owner.post(url,json=COMMAND).raise_for_status()
    sheet=owner.post(url+'/review',json=dict(preview_key='price',revision=1)).json()
    ok=compare(sheet,sheet['csv'])
    assert ok['matched'] is True
    assert ok['supplied_balanced'] is True
    assert ok['supplied_debit_minor']==ok['supplied_credit_minor']
    assert ok['unbalanced_entries']==[]

    lines=sheet['csv'].splitlines()
    parts=lines[1].split(',')
    parts[7]=str(int(parts[7])+1)
    broken='\n'.join([lines[0],','.join(parts),*lines[2:]])+'\n'
    bad=compare(sheet,broken)
    assert bad['matched'] is False
    assert bad['supplied_balanced'] is False
    assert len(bad['unbalanced_entries'])==1
