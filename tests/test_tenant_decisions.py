"""Tenant-scoped opt-in controls across closure and three non-posting workflows."""
from concurrent.futures import ThreadPoolExecutor

from test_tenant_billing import system, setup, sandbox_case
from test_proration_trials import prepare, COMMAND, UNDO


def path(base, area):
    return base.removesuffix('/billing') + '/service-settings/policies/' + area


def command(key, values, revision=0):
    return dict(request_key=key, values=values, revision=revision)


def test_history_scope_concurrent_replay_and_reset(system):
    _, _, owner, other = system
    _, base, _ = setup(system)
    url = path(base, 'payment')
    first = command('one', dict(refund_limit_bps=0))
    assert other.get(url).status_code in (403, 404)
    assert other.put(url, json=first).status_code in (403, 404)
    for bad in [True, -1, 10001, '10', 5.1]:
        assert 400 <= owner.put(url, json=command('bad', dict(refund_limit_bps=bad))).status_code < 500
    assert owner.get(url).json()['items'] == []
    assert owner.put(url, json=first).is_success
    assert owner.put(path(base, 'tax'), json=command('one', None)).status_code == 409
    assert owner.put(url, json=command('one', None)).status_code == 409
    for revision in range(1, 11):
        body = command(str(revision), dict(refund_limit_bps=revision), revision)
        assert owner.put(url, json=body).is_success
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda k: owner.put(url, json=command(k, None, 11)), ['left', 'right']))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert owner.put(url, json=first).json()['replayed']
    page = owner.get(url).json()
    assert page['items'][0]['values'] is None and page['next_before'] == 3
    assert [r['revision'] for r in owner.get(url+'?before=3').json()['items']] == [2, 1]


def test_credit_split_reversal_keeps_original_policy(system):
    owner = system[2]
    base, *_ = prepare(system, 350)
    url = path(base, 'proration')
    trial = base+'/proration-trials'
    values = dict(credit_mode='offset', currency='USD', offset_cap_minor=75)
    assert owner.put(url, json=command('wrong', values)).is_success
    assert owner.post(trial, json=COMMAND).status_code == 409
    assert owner.put(url, json=command('right', dict(values, currency='KWD'), 1)).is_success
    result = owner.post(trial, json=COMMAND).json()['item']
    assert result['allocation'] == dict(offset_minor=75, carry_minor=175, refund_review_minor=0)
    assert owner.put(url, json=command('reset', None, 2)).is_success
    reverse = owner.post(trial, json=UNDO).json()['item']
    assert reverse['policy'] == result['policy']
    assert all(reverse['allocation'][k] == -n for k,n in result['allocation'].items())
    assert owner.post(trial, json=COMMAND).json()['item'] == result


def test_review_threshold_boundary_and_mandatory_flags(system):
    owner = system[2]
    base, trial, refund = sandbox_case(system)
    url = path(base, 'payment')
    assert owner.put(url, json=command('threshold', dict(refund_limit_bps=5000))).is_success
    over = owner.post(trial, json=refund).json()['item']
    assert over['review_required'] and over['refund_limit_exceeded']
    exact = owner.post(trial, json=dict(refund, request_key='exact', refund_minor=525)).json()['item']
    assert not exact['review_required']
    mismatch = owner.post(trial, json=dict(refund, request_key='mis', scenario='mismatch', refund_minor=0)).json()['item']
    assert mismatch['review_required'] and not mismatch['refund_limit_exceeded']
    assert owner.put(url, json=command('reset', None, 1)).is_success
    assert owner.post(trial, json=refund).json()['item'] == over


def test_tax_draft_number_and_rounding(system):
    owner = system[2]
    _, base, _ = setup(system)
    url = path(base,'tax')
    drafts = url.split('/policies')[0]+'/tax-drafts'
    policy = dict(prefix='SIM', rounding='down')
    assert owner.put(url, json=command('p', policy)).is_success
    inputs = dict(jurisdiction='KW', currency='KWD', amount_minor=15, rate_bps=1000,
                  rounding='half_up', mode='exclusive', exemption_ref=None, effective_on='2026-12-01')
    body = dict(revision=0, inputs=inputs, request_key='tax')
    assert owner.post(drafts, json=body).status_code == 409
    inputs['rounding'] = 'down'
    row = owner.post(drafts, json=body).json()['item']
    assert row['draft_number']=='DRAFT-SIM-1' and row['tax_minor']==1
    assert owner.put(url, json=command('p2', dict(policy, rounding='half_up'), 1)).is_success
    assert owner.post(drafts, json=body).json()['item'] == row


def test_retention_floor_no_deletion_or_shortening(system):
    owner = system[2]
    _, base, _ = setup(system)
    url = path(base,'retention')
    closure = base.removesuffix('/billing')+'/closure'
    preview = closure+'/retention-preview'
    old = owner.get(preview).json()
    assert owner.put(url, json=command('minimum', dict(minimum_days=30))).is_success
    new = owner.get(preview).json()
    assert new['preview_hash'] != old['preview_hash'] and not new['destruction_authorized']
    assert owner.post(closure, json=dict(revision=0, retention_days=29)).status_code == 409
    assert owner.post(closure, json=dict(revision=0, retention_days=45)).is_success
    assert owner.post(closure, json=dict(revision=1, retention_days=31)).status_code == 409
    assert owner.put(url, json=command('reset', None, 1)).status_code == 403
    assert owner.get(url).json()['items'][0]['values']['minimum_days'] == 30


def test_restore_and_other_credit_choices(system):
    owner = system[2]
    base, _, _, _, quote = prepare(system, 350)
    url = path(base,'proration')
    for revision, mode in enumerate(['carry', 'refund_review', 'carry']):
        values = dict(credit_mode=mode, currency='KWD', offset_cap_minor=0)
        key = 'policy'+str(revision)
        assert owner.put(url, json=command(key, values, revision)).is_success
        quote(key)
        body = dict(COMMAND, request_key=key, preview_key=key)
        row = owner.post(base+'/proration-trials', json=body).json()['item']
        assert row['policy']['revision'] == revision+1
        assert row['allocation'][mode+'_minor'] == sum(row['allocation'].values()) == 250


def test_only_unsettled_credit_is_allocated_and_reversed(system):
    owner = system[2]
    base, *_ = prepare(system, 350)
    values = dict(credit_mode='offset', currency='KWD', offset_cap_minor=80)
    assert owner.put(path(base, 'proration'), json=command('limit', values)).is_success
    url = base+'/proration-trials'
    item = owner.post(url, json=dict(COMMAND, settlements=[100, 50])).json()['item']
    assert item['ledger']['remaining_minor'] == -100
    assert item['allocation'] == dict(offset_minor=80, carry_minor=20, refund_review_minor=0)
    undo = owner.post(url, json=UNDO).json()['item']
    assert undo['ledger']['remaining_minor'] == 0 and sum(undo['allocation'].values()) == -100


def test_settled_credit_cannot_be_allocated_twice(system):
    owner = system[2]
    base, *_ = prepare(system, 350)
    values = dict(credit_mode='offset', currency='KWD', offset_cap_minor=75)
    assert owner.put(path(base, 'proration'), json=command('policy', values)).is_success
    url = base+'/proration-trials'
    result = owner.post(url, json=dict(COMMAND, settlements=[100, 90])).json()['item']
    assert result['resulting_minor'] == -60
    assert result['allocation'] == dict(offset_minor=60, carry_minor=0, refund_review_minor=0)
    reverse = owner.post(url, json=UNDO).json()['item']
    assert reverse['allocation']['offset_minor'] == -60
    assert reverse['ledger']['remaining_minor'] == 0


def test_tax_controlled_drafts_dates_mixed_rates_and_policy_revision(system):
    _,_,owner,other=system
    _,base,_=setup(system)
    url=path(base,'tax')
    drafts=url.split('/policies')[0]+'/tax-drafts'
    values=dict(prefix='SIM',rounding='down',jurisdiction='KW',currency='KWD',
                starts_on='2028-02-29',ends_on='2028-03-31',treatments='500,1500,#EX')
    assert other.put(url,json=command('policy',values)).status_code==404
    for invalid in [dict(starts_on='2027-02-29'),dict(ends_on='2028-02-28'),dict(treatments=''),
                    dict(treatments='500,500'),dict(treatments='#'),dict(treatments='0500'),
                    dict(treatments='10001'),dict(currency='ZZZ'),dict(jurisdiction='kw'),
                    dict(treatments=500),dict(treatments=','.join(map(str,range(101))))]:
        assert owner.put(url,json=command('bad',dict(values,**invalid))).status_code==422
    assert owner.put(url,json=command('policy',values)).is_success
    inputs=dict(jurisdiction='KW',currency='KWD',amount_minor=1100,rate_bps=0,
                effective_on='2028-02-29',mode='inclusive',rounding='down',exemption_ref=None,
                line_amounts=[1050,50],treatments=[dict(rate_bps=500),dict(rate_bps=0,exemption_ref='EX')])
    body=dict(inputs=inputs,revision=0,request_key='mixed')
    def preview(**changes):
        return owner.post(drafts+'/preview',json=dict(body,inputs=dict(inputs,**changes)))
    for changes,reason in [
        (dict(currency='USD'),'SCOPE'),(dict(jurisdiction='US'),'SCOPE'),
        (dict(effective_on='2028-02-28'),'DATE'),(dict(effective_on='2028-04-01'),'DATE'),
        (dict(treatments=[dict(rate_bps=0),dict(rate_bps=500)]),'TREATMENT'),
        (dict(treatments=[dict(rate_bps=500),dict(rate_bps=0,exemption_ref='OTHER')]),'TREATMENT')]:
        assert preview(**changes).json()['detail']=='TAX_PROFILE_'+reason
    assert preview(effective_on='2028-03-31').is_success
    assert owner.post(drafts,json=body).json()['detail']=='TAX_PROFILE_PREVIEW_REQUIRED'
    initial=preview().json()
    assert initial['item']['tax_minor']==50
    assert owner.get(drafts).json()['items']==[]
    assert owner.put(url,json=command('revised',dict(values,prefix='NEW'),1)).is_success
    stale=owner.post(drafts,json=dict(body,preview_digest=initial['preview_digest']))
    assert stale.json()['detail']=='TAX_PREVIEW_STALE'
    request=dict(body,preview_digest=preview().json()['preview_digest'])
    saved=owner.post(drafts,json=request).json()['item']
    assert saved['draft_number']=='DRAFT-NEW-1' and saved['policy']['revision']==2
    assert saved['policy']['values']['treatments']=='500,1500,#EX'
    assert owner.put(url,json=command('off',None,2)).is_success
    assert owner.post(drafts,json=request).json()==dict(item=saved,replayed=True)
    assert owner.get(drafts).json()['items']==[saved]


def test_zero_tax_rate_does_not_imply_exemption(system):
    owner=system[2]
    _,base,_=setup(system)
    url=path(base,'tax')
    drafts=url.split('/policies')[0]+'/tax-drafts'
    policy=dict(prefix='TEST',rounding='half_up',jurisdiction='US-CA',currency='USD',
                starts_on='2027-01-01',ends_on='2027-01-01',treatments='0')
    assert owner.put(url,json=command('p',policy)).is_success
    inputs=dict(jurisdiction='US-CA',currency='USD',amount_minor=101,rate_bps=0,mode='exclusive',
                effective_on='2027-01-01',rounding='half_up',exemption_ref=None)
    body=dict(inputs=inputs,revision=0,request_key='zero')
    assert owner.post(drafts+'/preview',json=body).is_success
    inputs.update(mode='exempt',exemption_ref='EX')
    assert owner.post(drafts+'/preview',json=body).json()['detail']=='TAX_PROFILE_TREATMENT'
    assert owner.put(url,json=command('e',dict(policy,treatments='#EX'),1)).is_success
    assert owner.post(drafts+'/preview',json=body).is_success


def test_closure_plan_invalidated_by_class_policy_and_concurrent_extension(system):
    owner=system[2]
    _,base,_=setup(system)
    url=base.removesuffix('/billing')+'/closure'
    policy=path(base,'retention_classes')
    def plan(days):
        return owner.get(url,params=dict(retention_days=days)).json()['plan']
    previous=plan(60)
    classes=dict(chat_days=30,support_days=40,media_days=20,export_days=90)
    assert owner.put(policy,json=command('categories',classes)).is_success
    assert plan(39)['minimum_days']==40 and not plan(39)['eligible']
    assert plan(40)['eligible'] and 'export_days' not in plan(40)['floors']
    assert owner.post(url,json=dict(revision=0,retention_days=60,plan_hash=previous['plan_hash'])).status_code==409
    pin=plan(60)['plan_hash']
    assert owner.post(url,json=dict(revision=0,retention_days=61,plan_hash=pin)).status_code==409
    closed=owner.post(url,json=dict(revision=0,retention_days=60,plan_hash=pin)).json()['closure']
    candidates=[dict(revision=1,retention_days=n,plan_hash=plan(n)['plan_hash']) for n in (70,80)]
    with ThreadPoolExecutor(2) as pool:
        responses=list(pool.map(lambda data:owner.post(url,json=data),candidates))
    assert sorted(r.status_code for r in responses)==[200,409]
    row=owner.get(url).json()['closure']
    assert row['closed_at']==closed['closed_at'] and row['revision']==2
    assert row['retention_days'] in (70,80)
