"""Boundary and conservation checks for the non-posting owner journeys."""
from datetime import datetime, timedelta, timezone
from itertools import product

import pytest

from app.domain import proration, tax_drafts, tenant_closure, tenant_decisions
from app.domain.commercial_plans import MAX_SAFE_INTEGER
from app.domain.errors import DomainError


@pytest.mark.parametrize('rounding,basis', list(product(('half_up', 'down'), ('seconds', 'days'))))
def test_swapping_prices_negates_delta_and_every_partial_settlement_reverses(rounding, basis):
    settings = dict(enabled=True, basis=basis, rounding=rounding)
    start = datetime(2024, 2, 1, tzinfo=timezone.utc)
    end = start + timedelta(days=29)
    old = dict(amount_minor=MAX_SAFE_INTEGER, currency='KWD', interval='month')
    new = dict(old, amount_minor=1)
    for day in range(30):
        times = [stamp.isoformat() for stamp in (start, end, start + timedelta(days=day))]
        credit = proration.calculate(settings, old, new, *times)['difference_minor']
        charge = proration.calculate(settings, new, old, *times)['difference_minor']
        assert -credit == charge >= 0
        assert (charge == 0) == (day == 29)
        for delta in (credit, charge):
            payment = abs(delta) // 3
            ledger = proration.settlement(delta, [payment] if payment else [])
            remaining = ledger['remaining_minor']
            for mode in ('offset', 'carry', 'refund_review'):
                policy = dict(credit_mode=mode, currency='KWD', offset_cap_minor=7 if mode=='offset' else 0)
                tenant_decisions.validate('proration', policy)
                split = tenant_decisions.allocation(remaining, policy)
                assert sum(split.values()) == max(0, -remaining)
                assert 0 <= split['offset_minor'] <= policy['offset_cap_minor']
            undo = proration.compensate(ledger)
            assert undo['remaining_minor'] == 0
            assert [r['movement_minor'] for r in undo['entries']] == [
                -r['movement_minor'] for r in reversed(ledger['entries'])]


@pytest.mark.parametrize('rounding,mode', list(product(('half_up', 'down'), ('inclusive', 'exclusive'))))
def test_every_two_part_credit_exhausts_exact_original_tax(rounding, mode):
    for rate, amount in product((0, 1, 500, 1500, 5000, 10000), (1, 2, 3, 10, 37)):
        source = tax_drafts.simulate(dict(jurisdiction='XX', effective_on='2024-02-29', currency='KWD',
            amount_minor=amount, mode=mode, rate_bps=rate, rounding=rounding, exemption_ref=None))
        gross = source['gross_minor']
        for first in range(1, gross + 1):
            parts = [dict(line=1, gross_minor=n) for n in (first, gross-first) if n]
            schedule = tax_drafts.credit_schedule(source, parts)
            assert schedule['remaining_tax_minor'] == schedule['remaining_gross_minor'] == 0
            for key in ('net_minor', 'tax_minor', 'gross_minor'):
                assert sum(row[key] for row in schedule['items']) == source[key]
                assert all(row[key] >= 0 for row in schedule['items'])
            with pytest.raises(DomainError):
                tax_drafts.credit_schedule(source, parts + [dict(line=1, gross_minor=1)])


@pytest.mark.parametrize('hold', [False, True])
def test_retention_boundary_never_releases_records_or_overrides_hold(hold):
    row = dict(closed_at='2024-02-01T00:00:00Z', retain_until='2024-03-01T00:00:00Z', legal_hold=hold)
    inventory = dict(categories=[
        dict(category='bank_register', treatment='preserve_evidence', records=2),
        dict(category='invoices', treatment='preserve_financial', records=1),
        dict(category='download_receipts', treatment='review_required', records=4)])
    for at, days in [('2024-02-29T23:59:59.999999Z', 1), ('2024-03-01T03:00:00+03:00', 0),
                     ('2026-12-16T00:00:00Z', 0)]:
        closure = tenant_closure.view(row, at)
        report = tenant_closure.review(closure, inventory, at)
        assert closure['destruction_authorized'] is False
        assert report['remaining_days_ceiling'] == days
        assert sum(report['treatment_counts'].values()) == 7
        if hold:
            assert set(report['dispositions'].values()) == {'legal_hold'}
        else:
            assert report['dispositions'] == dict(bank_register='preserve_evidence',
                invoices='preserve_financial', download_receipts='retained' if days else 'awaiting_policy')
