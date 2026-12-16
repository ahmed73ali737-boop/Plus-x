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
