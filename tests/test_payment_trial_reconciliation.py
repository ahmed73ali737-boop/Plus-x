"""Synthetic reversals stay separate from a changing, tenant-scoped invoice."""
from typing import get_args

import pytest

from app.api.tenant_billing_routes import PaymentTrial
from app.domain.payment_trials import SCENARIOS, project, scenario_events
from test_tenant_billing import sandbox_case, system


def test_trial_catalog_matches_openapi():
    assert get_args(PaymentTrial.model_fields['scenario'].annotation) == SCENARIOS


@pytest.mark.parametrize('currency,total,first', [
    ('JPY', 2, 1), ('KWD', 1050, 1000), ('USD', 9007199254740991, 1)])
def test_refund_links_and_integer_totals(currency, total, first):
    checkout = dict(checkout_id='synthetic', tenant_id='t', invoice_id='i',
                    amount_minor=total, currency=currency)
    result = project(checkout, scenario_events(checkout, 'split_refund', first))
    entries = result['events']
    assert [e['net_after_minor'] for e in entries] == [total, total-first, total-first, 0, 0]
    assert [e['reverses_event_id'] for e in entries] == [
        None, entries[0]['event_id'], None, entries[0]['event_id'], None]
    assert result['refunded_minor'] == total and not result['review_required']
    mismatch = project(checkout, scenario_events(checkout, 'currency_mismatch', 0))
    assert mismatch['events'][0]['currency'] != currency
    assert mismatch['captured_minor'] == 0 and mismatch['review_required']


def test_trial_reconciliation_decisions_and_later_manual_settlement(system):
    _, admin, owner, other = system
    path, url, command = sandbox_case(system)
    before = owner.get(path).json()
    invoice_id = command['invoice_id']
    split = dict(command, scenario='split_refund')
    for amount in (0, 1050, 1051):
        assert owner.post(url, json=dict(split, refund_minor=amount)).status_code == 422
    assert owner.get(url).json()['invoice_states'] == {}
    assert other.get(url).status_code == 404
    for scenario, net, review, decisions in [
            ('split_refund', 0, False, ['applied','applied','duplicate','applied','duplicate']),
            ('excess_refund', 0, True, ['applied','applied','unmatched_refund','duplicate']),
            ('early_refund', 1050, True, ['unmatched_refund','applied','duplicate']),
            ('double_capture', 1050, True, ['applied','already_captured']),
            ('currency_mismatch', 0, True, ['mismatch'])]:
        body = dict(command, scenario=scenario, request_key=scenario,
                    refund_minor=550 if scenario == 'split_refund' else 0)
        response = owner.post(url, json=body)
        assert response.is_success, response.text
        item = response.json()['item']
        assert item['financial_effect'] == 'none' and item['simulation_only'] is True
        assert item['net_minor'] == net and item['review_required'] is review
        assert [event['decision'] for event in item['events']] == decisions
        assert owner.post(url, json=body).json() == dict(item=item, replayed=True)
        assert owner.post(url, json=dict(body, scenario='failed', refund_minor=0)).status_code == 409
    page = owner.get(url).json()
    assert len(page['items']) == 5 and page['invoice_states'] == {invoice_id:'open'}
    filtered = owner.get(url, params={'invoice_id':invoice_id,'review_only':'true','before':5}).json()
    assert [item['revision'] for item in filtered['items']] == [4,3,2]
    assert filtered['invoice_states'] == {invoice_id:'open'}
    absent = owner.get(url, params={'invoice_id':'other-invoice'}).json()
    assert absent == dict(items=[], invoice_states={}, next_before=None)
    assert owner.get(url, params={'invoice_id':'bad id'}).status_code == 422
    assert owner.get(path).json() == before
    # An explicit test-only settlement proves history cannot reinterpret trial outcomes.
    settle = path.replace('/account/', '/admin/') + '/invoices/'+invoice_id+'/reconcile'
    payment = dict(request_key='settle', reference='test-01', currency='KWD', amount_minor=1050)
    assert admin.post(settle, json=payment).is_success
    after = owner.get(url).json()
    assert after['items'] == page['items']
    assert after['invoice_states'] == {invoice_id:'settled'}


def test_statement_short_duplicate_and_refund_failure_retry(system):
    path,url,command=sandbox_case(system)
    owner=system[2]
    before=owner.get(path).json()
    for scenario in ('statement_short','statement_duplicate','refund_retry'):
        cmd=dict(command,request_key=scenario,scenario=scenario,refund_minor=0)
        response=owner.post(url,json=cmd)
        assert response.is_success,response.text
        result=response.json()['item']
        assert result['statement']['complete']==(scenario=='refund_retry')
        if scenario=='refund_retry':
            assert result['events'][1]['net_after_minor']==1050
            assert result['net_minor']==0 and result['refunded_minor']==1050
        else:
            assert result['review_required']
        assert owner.post(url,json=cmd).json()['replayed']
    assert owner.get(path).json()==before


def test_independent_extract_rechecks_owner_reference_and_amount(system):
    path,url,command=sandbox_case(system)
    owner,other=system[2:]
    before=owner.get(path).json()
    item=owner.post(url,json=command).json()['item']
    rows=[dict(reference=f'line-{i}',event_id=e['event_id'],checkout_id=item['checkout_id'],
               invoice_id=command['invoice_id'],currency='KWD',
               amount_minor=e['amount_minor']*(-1 if e['kind']=='refund' else 1))
          for i,e in enumerate(item['events']) if e['decision']=='applied']
    payload=dict(revision=item['revision'],rows=rows)
    assert other.post(url+'/compare',json=payload).status_code in (403,404)
    result=owner.post(url+'/compare',json=payload).json()
    assert result['complete'] and result['confirmed_minor']==500 and not result['provider_verified']
    for patch in [{'currency':'USD'}, {'invoice_id':'other'}, {'reference':rows[0]['reference']}, {'amount_minor':550}]:
        altered=[rows[0],dict(rows[1],**patch)]
        assert not owner.post(url+'/compare',json=dict(payload,rows=altered)).json()['complete']
    assert owner.get(path).json()==before
    settlement=dict(fee_minor=12,payout_minor=488,currency='KWD')
    settled=dict(payload,settlement=settlement)
    assert owner.post(url+'/compare',json=settled).json()['complete']
    assert not owner.post(url+'/compare',json=dict(settled,rows=rows[:1])).json()['complete']
    for diff in [-1,1]:
        data=dict(payload,settlement=dict(settlement,payout_minor=488+diff))
        result=owner.post(url+'/compare',json=data).json()
        assert not result['complete'] and result['settlement']['variance_minor']==diff
    for patch in [dict(currency='USD'),dict(fee_minor=-1),dict(payout_minor=True)]:
        data=dict(payload,settlement=dict(settlement,**patch))
        assert owner.post(url+'/compare',json=data).status_code==422
    assert owner.get(path).json()==before


def test_dispute_and_dispute_won_lifecycle():
    from app.domain.payment_trials import project, scenario_events
    checkout=dict(checkout_id='chk-d1',tenant_id='ten-1',invoice_id='inv-1',currency='KWD',amount_minor=500)
    disputed=project(checkout,scenario_events(checkout,'dispute',0))
    assert disputed['outcome']=='disputed'
    assert disputed['review_required'] is True
    assert disputed['captured_minor']==500 and disputed['refunded_minor']==0 and disputed['net_minor']==500
    assert [e['decision'] for e in disputed['events']]==['applied','applied','duplicate']

    won=project(checkout,scenario_events(checkout,'dispute_won',0))
    assert won['outcome']=='paid'
    assert won['review_required'] is False
    assert won['net_minor']==500
    assert [e['decision'] for e in won['events']]==['applied','applied','applied','duplicate']

    early=dict(checkout,event_id='chk-d1-early',sequence=1,kind='dispute',amount_minor=500)
    unmatched=project(checkout,[early])
    assert unmatched['review_required'] is True
    assert unmatched['events'][0]['decision']=='unmatched_dispute'
