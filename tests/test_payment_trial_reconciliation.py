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
