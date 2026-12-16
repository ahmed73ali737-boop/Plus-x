import pytest
from app.domain.proration import calculate
from app.domain.errors import DomainError
from test_tenant_billing import system,setup

P={'enabled':True,'basis':'seconds','rounding':'half_up'}
def price(n,c='KWD'):return {'amount_minor':n,'currency':c,'interval':'month','minor_unit_exponent':3}

@pytest.mark.parametrize('start,end,at,expected',[
 ('2028-02-01T00:00:00Z','2028-03-01T00:00:00Z','2028-02-01T00:00:00Z',100),
 ('2028-02-01T00:00:00Z','2028-03-01T00:00:00Z','2028-03-01T00:00:00Z',0),
 ('2028-01-31T00:00:00Z','2028-02-29T00:00:00Z','2028-02-14T12:00:00Z',50),
])
def test_exact_boundaries_leap_and_month_end(start,end,at,expected):
 q=calculate(P,price(100),price(200),start,end,at)
 assert q['difference_minor']==expected and q['financial_effect']=='none'

def test_rounding_currency_and_days():
 args=(price(1),price(3),'2026-01-01T00:00:00Z','2026-01-03T00:00:00Z','2026-01-02T00:00:00Z')
 q=calculate(P,*args);assert(q['unused_value_minor'],q['replacement_value_minor'])==(1,2)
 q=calculate({**P,'rounding':'down'},*args);assert(q['unused_value_minor'],q['replacement_value_minor'])==(0,1)
 assert calculate({**P,'basis':'days'},*args)['remaining_units']==1
 with pytest.raises(DomainError):calculate(P,price(1),price(1,'USD'),*args[2:])
 with pytest.raises(DomainError):calculate({**P,'basis':'days'},*args[:-1],'2026-01-02T12:00:00Z')
 with pytest.raises(DomainError):calculate(P,price(1),{**price(2),'interval':'year'},*args[2:])
 assert calculate(P,price(2,'JPY'),price(1,'JPY'),*args[2:])['minor_unit_exponent']==0

def test_saved_simulation_is_scoped_immutable_and_no_financial_effect(system):
 app,admin,owner,other=system
 tenant,path,body=setup(system,0)
 enrolled=owner.post(path+'/enroll',json=body).json()
 draft=admin.get('/api/admin/commercial/plans').json()['plans'][0]['draft']
 draft={**draft,'price':{'amount_minor':100,'currency':'KWD','interval':'month'},'proration_preview':P}
 assert admin.put('/api/admin/commercial/plans/target',json={'revision':0,'definition':draft}).status_code==200
 assert admin.post('/api/admin/commercial/plans/target/publish',json={'revision':1}).status_code==200
 command={'request_key':'simulation','revision':1,'plan_code':'target','version':1,'effective_at':body['period_start']}
 before=owner.get(path).json()
 assert other.post(path+'/preview/proration',json=command).status_code==404
 assert owner.post(path+'/preview/proration',json=command,headers={'X-CSRF':'bad'}).status_code==403
 r=owner.post(path+'/preview/proration',json=command);assert r.status_code==200,r.text
 assert r.json()['simulation']['proposed_charge_minor']==100
 assert owner.get(path).json()==before
 assert owner.post(path+'/preview/proration',json=command).json()==r.json()
 assert owner.post(path+'/preview/proration',json={**command,'effective_at':body['period_end']}).status_code==409
 assert owner.post(path+'/preview/proration',json={**command,'request_key':'stale','revision':0}).status_code==409
 assert admin.put('/api/admin/commercial/plans/target',json={'revision':1,'definition':{k:v for k,v in draft.items() if k!='proration_preview'}}).status_code==409

def test_disabled_and_unsettled_contract_rejected(system):
 app,admin,owner,other=system
 tenant,path,body=setup(system,100)
 owner.post(path+'/enroll',json=body)
 command={**body,'request_key':'simulate','revision':1,'effective_at':body['period_start']}
 r=owner.post(path+'/preview/proration',json=command)
 assert r.status_code==409 and 'SETTLED_CONTRACT' in r.text
 with pytest.raises(DomainError):calculate({**P,'enabled':False},price(0),price(1),body['period_start'],body['period_end'],body['period_start'])


def test_saved_anchor_period_not_reinterpreted_and_new_policy_does_not_rewrite_evidence(system):
 app,admin,owner,other=system
 tenant,path,body=setup(system,0)
 owner.post(path+'/enroll',json=body)
 from app.application.ports import persistence
 with app.state.engine.begin() as tx:
  current=persistence.tenant_billing.get(tx,tenant)
  current.update(period_start='2027-02-28T00:00:00+00:00',period_end='2027-03-31T00:00:00+00:00')
  persistence.tenant_billing.save(tx,tenant,current)
 draft=admin.get('/api/admin/commercial/plans').json()['plans'][0]['draft']
 draft={**draft,'price':{'amount_minor':310,'currency':'KWD','interval':'month'},'proration_preview':P}
 admin.put('/api/admin/commercial/plans/target',json={'revision':0,'definition':draft})
 admin.post('/api/admin/commercial/plans/target/publish',json={'revision':1})
 command={'request_key':'anchor','revision':1,'plan_code':'target','version':1,'effective_at':'2027-03-01T00:00:00Z'}
 first=owner.post(path+'/preview/proration',json=command);assert first.status_code==200,first.text
 assert first.json()['simulation']['replacement_value_minor']==300
 updated={**draft,'proration_preview':{**P,'rounding':'down'}}
 assert admin.put('/api/admin/commercial/plans/target',json={'revision':1,'definition':updated}).is_success
 assert admin.post('/api/admin/commercial/plans/target/publish',json={'revision':2}).is_success
 assert owner.post(path+'/preview/proration',json=command).json()==first.json()
 assert owner.post(path+'/cancel',json={'revision':1,'request_key':'cancel-after-simulation'}).is_success
 assert owner.post(path+'/preview/proration',json=command).json()==first.json()
 assert owner.post(path+'/preview/proration',json={**command,'request_key':'new-after-cancel'}).status_code==409

def test_fractional_second_and_negative_difference_are_integer_exact():
 q=calculate(P,price(9007199254740991),price(0),'2026-01-01T00:00:00Z','2026-01-01T00:00:01Z','2026-01-01T00:00:00.500000Z')
 assert q['proposed_credit_minor']==4503599627370496 and q['proposed_charge_minor']==0
 q=calculate(P,price(1),price(2),'2026-01-01T00:00:00Z','2026-01-03T00:00:00Z','2026-01-02T00:00:00Z')
 assert q['difference_minor']==0 and q['rounding_scope']=='each_component_before_difference'


def test_history_compares_only_published_versions_without_rewriting_or_charging(system):
    from test_billing_party import member, grant
    _,admin,owner,other=system
    tenant,path,body=setup(system,0)
    party=path.removesuffix('/billing')+'/billing-party'
    uid=member(owner,other,tenant)
    assert owner.post(path+'/enroll',json=body).is_success
    assert grant(owner,party,uid).is_success
    draft=admin.get('/api/admin/commercial/plans').json()['plans'][0]['draft']
    endpoint='/api/admin/commercial/plans/target'

    def edit(version,amount,currency='KWD',settings=P):
        definition={**draft,'price':{'amount_minor':amount,'currency':currency,'interval':'month'},
                    'proration_preview':settings}
        assert admin.put(endpoint,json={'revision':version-1,'definition':definition}).is_success

    def publish(version):
        assert admin.post(endpoint+'/publish',json={'revision':version}).is_success

    def entry(client):
        items=client.get(path+'/history').json()['items']
        assert len(items)==2
        return next(item for item in items if 'proration_comparison' in item)

    edit(1,310)
    publish(1)
    command=dict(request_key='history',require_latest_target=True,revision=1,plan_code='target',version=1,effective_at='2026-12-11T00:00:00Z')
    before=owner.get(path).json()
    saved=owner.post(path+'/preview/proration',json=command).json()
    assert saved['simulation']['difference_minor']==210
    assert other.post(path+'/preview/proration',json=command).status_code==403
    edit(2,620)
    assert entry(owner)['proration_comparison']==dict(state='same_inputs',published_version=1,
                                                       simulation=None,reason=None,financial_effect='none')
    publish(2)
    assert owner.post(path+'/preview/proration',json=command).json()==saved
    stale={**command,'request_key':'guarded'}
    assert owner.post(path+'/preview/proration',json=stale).json()['detail']=='PRORATION_TARGET_STALE'
    invalid={**stale,'require_latest_target':'false'}
    assert owner.post(path+'/preview/proration',json=invalid).json()['detail']=='PRORATION_TARGET_GUARD_INVALID'
    assert owner.post(path+'/preview/proration',json={**command,'require_latest_target':False}).json()['detail']=='BILLING_IDEMPOTENCY_CONFLICT'
    item=entry(other)
    assert item['snapshot']['response']==saved
    comparison=item['proration_comparison']
    assert comparison['published_version']==2 and comparison['state']=='target_changed'
    assert comparison['simulation']['difference_minor']==420 and comparison['financial_effect']=='none'
    assert grant(owner,party,uid,1,False).is_success
    assert other.get(path+'/history').status_code==403
    edit(3,620,'USD')
    publish(3)
    comparison=entry(owner)['proration_comparison']
    assert comparison['reason']=='PRORATION_CURRENCY_MISMATCH' and comparison['simulation'] is None
    edit(4,620,settings={**P,'enabled':False})
    publish(4)
    assert entry(owner)['proration_comparison']['reason']=='PRORATION_PREVIEW_DISABLED'
    assert owner.get(path).json()==before
    assert owner.post(path+'/cancel',json={'revision':1,'request_key':'cancel'}).is_success
    items=owner.get(path+'/history').json()['items']
    item=next(item for item in items if 'proration_comparison' in item)
    assert item['proration_comparison']['state']=='source_changed'
    assert item['snapshot']['response']==saved


def test_recompute_receipt_before_distribution():
    from app.domain.proration import verify_receipt
    sim = calculate(P, price(1), price(2), '2028-02-01T00:00:00Z',
                    '2028-03-01T00:00:00Z', '2028-02-01T00:00:00Z')
    plan = {'definition': {'price': price(2), 'proration_preview': P}}
    verify_receipt(sim, plan)
    for change in [{'difference_minor': True}, {'difference_minor': 2}, {'old_price': None},
                   {'old_price': dict(price(1), minor_unit_exponent=2)}]:
        with pytest.raises(DomainError):
            verify_receipt({**sim, **change}, plan)
