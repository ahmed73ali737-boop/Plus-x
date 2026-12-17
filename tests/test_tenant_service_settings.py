"""Owner intent is durable; it never activates payment or rewrites billing."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from test_tenant_ownership import app, setup_space
from app.application.ports import persistence
from app.application.auth_service import identify_request
from app.api.tenant_service_settings_routes import install_tenant_service_settings_routes
from app.infrastructure.persistence.tenant_service_settings_repository import SqlTenantServiceSettings
from app.infrastructure.persistence.tenant_service_settings_tables import service_settings, service_settings_receipts


@pytest.fixture
def configured(app):
    persistence.install(tenant_service_settings=SqlTenantServiceSettings())
    for table in (service_settings,service_settings_receipts):
        table.create(app.state.engine,checkfirst=True)
    if not any(getattr(r,'path',None)=='/api/account/tenants/{tenant_id}/service-settings' for r in app.routes):
        fallback=next(r for r in app.routes if getattr(r,'path',None)=='/{path:path}')
        app.routes.remove(fallback)
        install_tenant_service_settings_routes(app,app.state.engine,identify_request)
        app.routes.append(fallback)
    return app


def payload(**changes):
    return dict(revision=0,request_key=uuid4().hex,payment_mode='external_draft',provider_id='merchant',
        credential_ref='secret://merchant-production',desired_currency='KWD',default_retention_days=30,**changes)


def test_owner_scope_durable_replay_and_safe_readiness(configured):
    owner,oid,member,mid,other,xid,path,_=setup_space(configured)
    endpoint=path+'/service-settings'
    initial=owner.get(endpoint).json()
    assert initial['settings']['default_retention_days'] is None
    assert initial['settings']['desired_currency'] is None
    body=payload()
    assert member.get(endpoint).status_code==403
    assert member.put(endpoint,json=body).status_code==403
    created=owner.put(endpoint,json=body)
    assert created.is_success,created.text
    assert created.json()['settings']['revision']==1
    assert created.json()['readiness']['external_payment']=='not_verified_or_active'
    again=owner.put(endpoint,json=body).json()
    assert again['replayed'] and again['applied_revision']==1
    assert owner.put(endpoint,json={**body,'desired_currency':'USD'}).status_code==409
    assert owner.put(endpoint,json={**body,'request_key':'stale'}).status_code==409
    next_body={**body,'request_key':'next','revision':1,'desired_currency':'USD'}
    assert owner.put(endpoint,json=next_body).is_success
    assert owner.put(endpoint,json=body).json()['settings']['revision']==2
    assert owner.get(endpoint).json()['settings']['desired_currency']=='USD'
    new_path='/api/account/tenants/'+member.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert owner.get(new_path+'/service-settings').status_code in (403,404)
    # The global platform administrator (owner above) has no tenant bypass.
    assert owner.put(new_path+'/service-settings',json=body).status_code in (403,404)
    audit_response=owner.get(path+'/audit')
    recorded=[event for event in audit_response.json()['events'] if event['action']=='tenant_service_settings_updated']
    assert recorded and all(set(event['details'])=={'tenant_id','revision'} for event in recorded)
    audit=audit_response.text
    assert 'merchant-production' not in audit and 'secret://' not in audit
    assert owner.get(path+'/billing').json()['invoices']==[]


@pytest.mark.parametrize('change',[
    {'default_retention_days':True},{'default_retention_days':0},{'default_retention_days':36501},
    {'desired_currency':'usd'},{'desired_currency':'ZZZ'},{'provider_id':'https://example.com'},
    {'credential_ref':'raw-token'},{'credential_ref':'secret://bad/path'},
    {'payment_mode':'active'},{'api_key':'secret'},{'revision':True},
])
def test_invalid_configuration(configured,change):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    assert owner.put(path+'/service-settings',json={**payload(),**change}).status_code==422
    assert owner.get(path+'/service-settings').json()['settings']['revision']==0


def test_lifecycle_and_closed_write_block_even_replay(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    body=payload()
    assert owner.put(path+'/service-settings',json=body).is_success
    tenant=owner.get(path).json()['tenant']
    assert owner.post(path+'/lifecycle',json={'state':'suspended','revision':tenant['state_revision']}).is_success
    assert owner.put(path+'/service-settings',json=body).status_code==403
    assert owner.get(path+'/service-settings').json()['writable'] is False
    assert owner.post(path+'/closure',json={'revision':0,'retention_days':30}).is_success
    assert owner.put(path+'/service-settings',json=body).status_code in (403,409)
    assert owner.get(path+'/service-settings').json()['settings']['revision']==1


def test_concurrent_revision_one_winner(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    bodies=[payload(),{**payload(),'desired_currency':'USD'}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda b:owner.put(path+'/service-settings',json=b),bodies))
    assert sorted(r.status_code for r in responses)==[200,409]
    assert owner.get(path+'/service-settings').json()['settings']['revision']==1


def tax_case(**changes):
    inputs = dict(jurisdiction='KW', effective_on='2028-02-29', currency='KWD', amount_minor=1050,
                  mode='inclusive', rate_bps=500, rounding='half_up', exemption_ref=None)
    return dict(request_key=uuid4().hex, revision=0, inputs={**inputs, **changes})


def test_tax_scope_retries_history_and_no_posting(configured):
    owner, _, member, _, other, _, path, _ = setup_space(configured)
    endpoint = path + '/service-settings/tax-drafts'
    body = tax_case()
    for denied in (member, other):
        assert denied.get(endpoint).status_code in (403, 404)
        assert denied.post(endpoint, json=body).status_code in (403, 404)
    assert owner.get(endpoint).json()['items'] == []
    result = owner.post(endpoint, json=body)
    assert result.is_success, result.text
    saved = result.json()['item']
    assert saved['inputs'] == body['inputs'] and saved['financial_effect'] == 'none'
    assert (saved['net_minor'], saved['tax_minor'], saved['gross_minor']) == (1000, 50, 1050)
    assert owner.post(endpoint, json={**body, 'inputs':tax_case(amount_minor=500)['inputs']}).status_code == 409
    assert owner.post(endpoint, json=tax_case()).status_code == 409
    for rev in range(1, 11):
        exempt = tax_case(mode='exempt', exemption_ref='case-42', rate_bps=0)
        assert owner.post(endpoint, json={**exempt, 'revision':rev}).json()['item']['tax_minor'] == 0
    assert owner.post(endpoint, json=body).json() == dict(item=saved, replayed=True)
    page = owner.get(endpoint).json()
    assert len(page['items']) == 10 and page['next_before'] == 2
    assert owner.get(endpoint+'?before=2').json() == dict(items=[saved], next_before=None)
    audit = owner.get(path+'/audit').json()['events']
    events = [e for e in audit if e['action']=='tenant_tax_draft_saved']
    assert len(events) == 11 and all(set(e['details']) == {'revision','tenant_id'} for e in events)
    assert owner.get(path+'/billing').json()['invoices'] == []
    tenant = owner.get(path).json()['tenant']
    assert owner.post(path+'/lifecycle',json={'state':'suspended','revision':tenant['state_revision']}).is_success
    assert owner.post(endpoint, json=body).status_code == 403
    assert owner.get(endpoint).json() == page


def test_tax_concurrent_writers(configured):
    owner, _, _, _, _, _, path, _ = setup_space(configured)
    url = path + '/service-settings/tax-drafts'
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda b: owner.post(url,json=b), [tax_case(),tax_case(amount_minor=100)]))
    assert sorted(r.status_code for r in responses) == [200,409]
    assert len(owner.get(url).json()['items']) == 1


@pytest.mark.parametrize('changes', [
    dict(rate_bps=True),dict(amount_minor=1.2),dict(rate_bps=-1),dict(effective_on='2025-02-29'),
    dict(mode='exempt'),dict(exemption_ref='unknown'),dict(currency='XYZ'),dict(jurisdiction=''),
    dict(mode='exclusive',amount_minor=2**53-1),dict(rounding='guess'),dict(extra='value')])
def test_invalid_tax_simulations(changes):
    from app.domain.tax_drafts import simulate
    from app.domain.errors import DomainError
    with pytest.raises(DomainError):
        simulate(tax_case(**changes)['inputs'])


@pytest.mark.parametrize('currency, digits', [('KWD',3),('USD',2),('JPY',0)])
def test_tax_rounding_boundary(currency, digits):
    from app.domain.tax_drafts import simulate
    values = tax_case(mode='exclusive', rate_bps=500, amount_minor=10, currency=currency)['inputs']
    result = simulate(values)
    assert result['minor_unit_exponent'] == digits and result['gross_minor'] == 11
    assert simulate({**values,'rounding':'down'})['gross_minor'] == 10


def test_tax_correction_immutable_scope_deltas_and_replay(configured):
    owner, _, member, _, other, _, path, _ = setup_space(configured)
    url = path+'/service-settings/tax-drafts'
    prior = owner.post(url, json=tax_case()).json()['item']
    link = dict(source_revision=1, reason_code='exemption_review')
    correction = dict(tax_case(mode='exempt', rate_bps=0, exemption_ref='EX-01'),
                      revision=1, correction=link)
    for denied in (member, other):
        assert denied.post(url,json=correction).status_code in (403,404)
    assert owner.post(url,json={**correction,'correction':{'source_revision':1}}).status_code == 422
    assert owner.post(url,json={**correction,'inputs':prior['inputs']}).status_code in (400,422)
    wrong = dict(correction, inputs={**correction['inputs'],'currency':'USD'})
    assert owner.post(url,json=wrong).status_code == 409
    future = dict(correction, correction={**link,'source_revision':2})
    assert owner.post(url,json=future).status_code == 409
    saved = owner.post(url,json=correction).json()['item']
    comparison = saved['correction']
    assert comparison['original'] == dict(net_minor=1000,tax_minor=50,gross_minor=1050)
    assert comparison['delta'] == dict(net_minor=50,tax_minor=-50,gross_minor=0)
    assert comparison['changed_fields'] == ['exemption_ref','mode','rate_bps']
    assert saved['financial_effect']=='none' and saved['preview_only']
    assert owner.post(url,json={**correction,'correction':None}).status_code == 409
    assert owner.post(url,json={**correction,'correction':{**link,'reason_code':'input_error'}}).status_code == 409
    second = dict(tax_case(),revision=2,correction={**link,'source_revision':2})
    row = owner.post(url,json=second).json()['item']
    assert row['correction']['delta']['tax_minor']==50
    assert owner.post(url,json=correction).json()==dict(item=saved,replayed=True)
    assert owner.get(url).json()['items']==[row,saved,prior]
    assert owner.get(path+'/billing').json()['invoices']==[]


def test_multi_line_rounding_and_credit_note(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    url=path+'/service-settings/tax-drafts'
    body=tax_case(mode='exclusive',amount_minor=20,line_amounts=[10,10])
    invalid=dict(body,inputs=dict(body['inputs'],line_amounts=[10,11]))
    assert owner.post(url,json=invalid).status_code==422
    row=owner.post(url,json=body).json()['item']
    assert row['tax_minor']==2 and row['rounding_delta_minor']==1
    changed=dict(tax_case(mode='exempt',amount_minor=20,line_amounts=[10,10],rate_bps=0,exemption_ref='A'),
                 revision=1,correction=dict(source_revision=1,reason_code='exemption_review'))
    note=owner.post(url,json=changed).json()['item']['credit_note_preview']
    assert note['gross_minor']==note['tax_minor']==2 and note['number']=='SIM-CN-00000002'
    assert owner.post(url,json=changed).json()['replayed']
    assert owner.get(path+'/billing').json()['invoices']==[]


def test_mixed_rates_and_exemption_are_rounded_by_group(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    url=path+'/service-settings/tax-drafts'
    rates=[dict(rate_bps=500),dict(rate_bps=500),dict(rate_bps=1500),dict(rate_bps=0,exemption_ref='EX1')]
    body=tax_case(mode='exclusive',amount_minor=220,line_amounts=[10,10,100,100],rate_bps=0,treatments=rates)
    for invalid in (rates[:-1],rates[:-1]+[dict(rate_bps=10,exemption_ref='EX1')]):
        assert owner.post(url,json=dict(body,inputs=dict(body['inputs'],treatments=invalid))).status_code==422
    row=owner.post(url,json=body).json()['item']
    assert (row['tax_minor'],row['gross_minor'],row['rounding_delta_minor'])==(17,237,1)
    assert owner.post(url,json=body).json()['replayed']


def test_partial_credit_rounding_exempt_lines_and_replay(configured):
    owner,_,_,_,_,_,path,_=setup_space(configured)
    url=path+'/service-settings/tax-drafts'
    def part(n, gross):
        return dict(line=n, gross_minor=gross)
    pieces=[part(1,5),part(2,7),part(1,1),part(1,5)]
    body=tax_case(mode='exclusive',amount_minor=17,line_amounts=[10,7],rate_bps=0,
                  treatments=[dict(rate_bps=500),dict(rate_bps=0,exemption_ref='X')],credit_parts=pieces)
    for bad in [pieces+[part(1,1)],[part(3,1)],[part(1,0)],[part(True,1)]]:
        assert owner.post(url,json=dict(body,inputs=dict(body['inputs'],credit_parts=bad))).status_code==422
    saved=owner.post(url,json=body).json()['item']
    schedule=saved['credit_schedule']
    assert schedule['remaining_gross_minor']==schedule['remaining_tax_minor']==0
    assert [item['tax_minor'] for item in schedule['items']]==[0,0,1,0]
    assert sum(i['net_minor'] for i in schedule['items'])==saved['net_minor']==17
    assert owner.post(url,json=body).json()['replayed']
    assert owner.post(url,json=dict(body,inputs=dict(body['inputs'],credit_parts=pieces[:1]))).status_code==409
    assert owner.get(url).json()['items']==[saved]
    assert owner.get(path+'/billing').json()['invoices']==[]


def test_tax_preview_scope_partial_credit_and_pinned_save(configured):
    owner, _, member, _, other, _, path, _ = setup_space(configured)
    url = path+'/service-settings/tax-drafts'
    body = tax_case(mode='exclusive', amount_minor=120, rate_bps=0, line_amounts=[10,10,100],
                    treatments=[dict(rate_bps=500),dict(rate_bps=500),dict(rate_bps=0,exemption_ref='EX')],
                    credit_parts=[dict(line=1,gross_minor=6),dict(line=3,gross_minor=40)])
    for denied in (member, other):
        assert denied.post(url+'/preview', json=body).status_code in (403,404)
    preview = owner.post(url+'/preview', json=body).json()
    assert preview['persisted'] is False and owner.get(url).json()['items'] == []
    assert preview == owner.post(url+'/preview', json=body).json()
    item = preview['item']
    first, exempt = item['treatment_totals']
    assert (first['line_count'], first['gross_minor'], first['tax_minor'], first['rounding_delta_minor']) == (2,22,2,1)
    assert exempt['exemption_ref']=='EX' and exempt['tax_minor']==0
    schedule = item['credit_schedule']
    assert schedule['credited'] == dict(net_minor=45,tax_minor=1,gross_minor=46)
    assert [r['gross_minor'] for r in schedule['remaining_lines']] == [5,11,60]
    for field in ('gross_minor','net_minor','tax_minor'):
        assert sum(r[field] for r in schedule['remaining_lines'])+schedule['credited'][field] == item[field]
    pinned = dict(body, preview_digest=preview['preview_digest'])
    changed = dict(pinned, inputs=dict(body['inputs'], credit_parts=[dict(line=2,gross_minor=1)]))
    assert owner.post(url,json=changed).status_code==409
    assert owner.get(url).json()['items']==[]
    saved = owner.post(url,json=pinned).json()['item']
    assert saved['preview_digest'] == preview['preview_digest']
    assert all(saved[k]==v for k,v in item.items())
    assert owner.post(url,json=pinned).json()==dict(item=saved,replayed=True)
    assert owner.post(url,json=body).status_code==409
    assert owner.get(path+'/billing').json()['invoices']==[]


def test_preview_stale_after_policy_revision_without_draft_write(configured):
    owner, _, _, _, _, _, path, _ = setup_space(configured)
    url = path+'/service-settings/tax-drafts'
    body = tax_case()
    before = owner.post(url+'/preview',json=body).json()
    policy = dict(request_key='tax-p',revision=0,values=dict(prefix='TAX',rounding='half_up'))
    assert owner.put(path+'/service-settings/policies/tax',json=policy).is_success
    stale = owner.post(url,json=dict(body,preview_digest=before['preview_digest']))
    assert stale.status_code==409 and owner.get(url).json()['items']==[]
    latest = owner.post(url+'/preview',json=body).json()
    assert latest['preview_digest']!=before['preview_digest']
    assert owner.post(url,json=dict(body,preview_digest=latest['preview_digest'])).is_success


def test_credit_book_concurrent_issue_void_and_replay(configured):
    owner, _, member, _, other, _, path, _ = setup_space(configured)
    drafts = path+'/service-settings/tax-drafts'
    row = owner.post(drafts,json=tax_case()).json()['item']
    assert row['journal']['total_minor']==1050
    endpoint = drafts+'/1/credits'
    first = dict(request_key='issue',action='issue',sequence=0,reason='return',line=1,gross_minor=525)
    for client in (member,other):
        assert client.post(endpoint,json=first).status_code in (403,404)
        assert client.get(endpoint).status_code in (403,404)
    def post(body):
        return owner.post(endpoint,json=body)
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(post,[first,first]))
    assert sorted(r.json()['replayed'] for r in replies)==[False,True]
    original=replies[0].json()['item']
    assert original['tax_minor']==25 and original['journal']['total_minor']==525
    assert post(dict(first,gross_minor=4)).status_code==409
    assert post(dict(first,request_key='old')).status_code==409
    assert post(dict(first,request_key='over',sequence=1,gross_minor=526)).status_code==422
    second=dict(first,request_key='two',sequence=1)
    assert post(second).json()['item']['sequence']==2
    state=owner.get(endpoint).json()
    assert state['remaining_tax_minor']==state['remaining_gross_minor']==0
    undo=dict(action='reverse',request_key='undo',reason='correction',sequence=2,source_sequence=1)
    assert post(undo).status_code==409
    undo['source_sequence']=2
    item=post(undo).json()['item']
    assert item['gross_minor']==-525 and item['tax_minor']==-25
    assert post(undo).json()==dict(item=item,replayed=True)
    assert owner.get(endpoint).json()['remaining_by_line']==[525]
    assert post(first).json()==dict(item=original,replayed=True)
    assert len(owner.get(endpoint).json()['items'])==3
    assert owner.get(drafts+'/99999999999999999999/credits').status_code==422
    assert owner.get(drafts).json()['items']==[row]
    events=owner.get(path+'/audit').json()['events']
    assert len([e for e in events if e['action']=='tenant_tax_credit_saved'])==3
    assert 'gross_minor' not in str(events)


def test_credit_book_mixed_treatments_and_preview_branches(configured):
    owner, *_, path, _ = setup_space(configured)
    drafts = path+'/service-settings/tax-drafts'
    body=tax_case(rate_bps=0,line_amounts=[1000,50],treatments=[
        dict(rate_bps=500,exemption_ref=None),dict(rate_bps=0,exemption_ref='REVIEW')])
    owner.post(drafts,json=body).raise_for_status()
    endpoint=drafts+'/1/credits'
    issue=dict(request_key='exempt',action='issue',reason='return',line=2,gross_minor=50,sequence=0)
    assert owner.post(endpoint,json=issue).json()['item']['tax_minor']==0
    assert owner.get(endpoint).json()['remaining_by_line']==[1000,0]
    owner.post(drafts,json=dict(tax_case(credit_parts=[dict(line=1,gross_minor=20)]),revision=1)).raise_for_status()
    assert owner.get(drafts+'/2/credits').status_code==409


def test_tax_review_as_of_sequence_and_tenant_scope(configured):
    import hashlib
    import json

    owner, _, member, _, other, _, path, _ = setup_space(configured)
    drafts = path+'/service-settings/tax-drafts'
    first = owner.post(drafts,json=tax_case()).json()['item']
    review = drafts+'/1/review'
    for client in (member, other):
        assert client.post(review,json={}).status_code in (403,404)
    assert owner.post(review,json={},headers={'X-CSRF':'wrong'}).status_code == 403
    for invalid in (True, -1, 201, '0'):
        assert owner.post(review,json={'through_sequence':invalid}).status_code == 422
    assert owner.post(drafts+'/2/review',json={}).status_code == 409
    assert owner.post(review,json={'through_sequence':1}).status_code == 409
    original = owner.post(review,json={}).json()
    assert json.loads(original['document'])['draft']==first
    post = drafts+'/1/credits'
    issue = dict(request_key='issue',action='issue',sequence=0,reason='return',line=1,gross_minor=525)
    owner.post(post,json=issue).raise_for_status()
    one = owner.post(review,json={}).json()
    assert hashlib.sha256(one['document'].encode()).hexdigest()==one['sha256']
    report = json.loads(one['document'])
    assert report['balance']['remaining_tax_minor']==25
    assert report['balance']['remaining_net_minor']==500
    assert report['credits'][0]['number']=='SIM-CN-00000001-001'
    undo = dict(action='reverse',request_key='undo',reason='correction',sequence=1,source_sequence=1)
    owner.post(post,json=undo).raise_for_status()
    latest = owner.post(review,json={}).json()
    assert json.loads(latest['document'])['balance']['remaining_gross_minor']==1050
    for cut, saved in enumerate([original,one]):
        assert owner.post(review,json={'through_sequence':cut}).json()==dict(saved,latest_sequence=2)
    assert len({s['sha256'] for s in (original,one,latest)})==3
    events=owner.get(path+'/audit').json()['events']
    assert len([e for e in events if e['action']=='tenant_tax_review_prepared'])==5
    assert one['sha256'] not in str(events) and 'gross_minor' not in str(events)
    planned = dict(tax_case(credit_parts=[dict(line=1,gross_minor=60)]),revision=1)
    owner.post(drafts,json=planned).raise_for_status()
    embedded = json.loads(owner.post(drafts+'/2/review',json={}).json()['document'])
    assert embedded['draft']['credit_schedule']['remaining_gross_minor']==990
    assert not embedded['credits'] and 'balance' not in embedded


def test_unconfigured_external_intent_and_deferred_reference(configured):
    owner,_,_,_,_,_,path,_ = setup_space(configured)
    endpoint = path+'/service-settings'
    first = payload()
    first.update(provider_id=None,credential_ref=None)
    result = owner.put(endpoint,json=first)
    assert result.is_success, result.text
    assert result.json()['readiness']['external_payment']=='not_verified_or_active'
    assert owner.put(endpoint,json=first).json()['replayed']
    assert owner.get(endpoint).json()['settings']['provider_id'] is None
    step = payload()
    step.update(revision=1,credential_ref=None)
    assert owner.put(endpoint,json=step).json()['settings']['provider_id']=='merchant'
    orphan = payload()
    orphan.update(revision=2,provider_id=None)
    assert not owner.put(endpoint,json=orphan).is_success
    assert owner.get(endpoint).json()['settings']['revision']==2


def test_tax_window_freezes_mixed_lines_reversals_and_audit(configured):
    import json
    owner,_,member,_,other,_,path,_=setup_space(configured)
    drafts=path+'/service-settings/tax-drafts'
    body=tax_case(mode='exclusive',amount_minor=110,line_amounts=[10,100],rate_bps=0,
                  treatments=[dict(rate_bps=500),dict(rate_bps=0,exemption_ref='EX1')])
    owner.post(drafts,json=body).raise_for_status()
    review=drafts+'/1/review'
    for client in (member,other):
        assert client.post(review,json={'opening_sequence':0}).status_code in (403,404)
    for invalid in (True,-1,201,'0',1.5):
        assert owner.post(review,json={'opening_sequence':invalid}).status_code==422
    zero=owner.post(review,json={'opening_sequence':0}).json()
    assert json.loads(zero['document'])['window']['movement_count']==0
    assert json.loads(owner.post(review,json={}).json()['document'])['schema']=='plusx.tax-review/1'
    event=next(x for x in owner.get(path+'/audit').json()['events'] if 'opening_sequence' in x['details'])
    assert event['details']['sequence']==event['details']['opening_sequence']==0
    endpoint=drafts+'/1/credits'
    issue=dict(request_key='first',action='issue',sequence=0,reason='return',line=1,gross_minor=6)
    owner.post(endpoint,json=issue).raise_for_status()
    before=owner.post(review,json={'opening_sequence':0}).json()
    owner.post(endpoint,json=dict(action='reverse',request_key='undo',reason='correction',
                                  sequence=1,source_sequence=1)).raise_for_status()
    owner.post(endpoint,json=dict(issue,request_key='exempt',sequence=2,line=2,gross_minor=40)).raise_for_status()
    result=owner.post(review,json={'opening_sequence':1}).json()
    report=json.loads(result['document'])
    assert report['schema']=='plusx.tax-window/1' and report['financial_effect']=='none'
    window=report['window']
    assert window['movement_count']==2 and window['through_sequence']==3
    first,second=window['lines']
    assert first['opening']['gross_minor']=='5' and first['opening']['tax_minor']=='0'
    assert first['reversed']==dict(net_minor='5',tax_minor='1',gross_minor='6')
    assert first['closing']['gross_minor']=='11'
    assert second['issued']==dict(net_minor='40',tax_minor='0',gross_minor='40')
    assert window['totals']['closing']==dict(net_minor='70',tax_minor='1',gross_minor='71')
    assert report['balance']['remaining_gross_minor']==71
    assert owner.post(review,json=dict(opening_sequence=0,through_sequence=1)).json()==dict(before,latest_sequence=3)
    assert owner.post(review,json=dict(opening_sequence=2,through_sequence=1)).status_code==409
    assert owner.post(review,json=dict(opening_sequence=4)).status_code==409
    assert owner.get(path+'/billing').json()['invoices']==[]
    planned=dict(tax_case(credit_parts=[dict(line=1,gross_minor=60)]),revision=1)
    owner.post(drafts,json=planned).raise_for_status()
    assert owner.post(drafts+'/2/review',json={'opening_sequence':0}).status_code==409


def test_tax_window_large_flows_and_cross_line_mismatch():
    from app.domain.tax_credits import movement_window
    from app.domain.errors import Conflict
    import pytest
    amount=9007199254740991
    line=dict(net_minor=amount,tax_minor=0,gross_minor=amount)
    issued=dict(line,action='issue',sequence=1,line=1,source_sequence=None)
    undo=dict(net_minor=-amount,tax_minor=0,gross_minor=-amount,action='reverse',sequence=2,line=1,source_sequence=1)
    rows=[issued,undo,dict(issued,sequence=3)]
    result=movement_window(line,rows,0)
    assert result['totals']['issued']['gross_minor']=='18014398509481982'
    assert result['totals']['closing']['gross_minor']=='0'
    with pytest.raises(Conflict):
        movement_window(line,[issued,dict(undo,gross_minor=-1,net_minor=-1)],0)
    with pytest.raises(Conflict):
        movement_window(line,[issued,dict(undo,line=2)],0)
