"""Local accounting for manually attested movements. No provider or tax issuance."""
from app.domain.journal_validation import journal_entry_template
from app.domain.tenant_billing import check
from app.domain.tax_credits import active, summary


def journal(kind, pairs, *, refund_revision=None):
    lines = [dict(account=account, debit_minor=max(0, amount), credit_minor=max(0, -amount))
             for account, amount in pairs if amount]
    return dict(kind=kind, refund_revision=refund_revision, lines=lines,
                total_minor=journal_entry_template(lines))


def entries(report):
    check(report['complete'] and report['settlement'], 'SETTLEMENT_INCOMPLETE')
    gross = report['gross_minor']
    result = [journal('collection', [('clearing', gross), ('receivable', -gross)])]
    for movement in report['lines'][1:]:
        value = -movement['expected_minor']
        result.append(journal('refund', [('refunds', value), ('clearing', -value)],
                              refund_revision=movement['revision']))
    payout = report['settlement']['payout_minor']
    fee = report['settlement']['fee_minor']
    if payout or fee:
        result.append(journal('transfer', [('bank', payout), ('fees', fee),
                                            ('clearing', -report['net_minor'])]))
    return result


def compensate(original):
    return [journal('reverse_'+row['kind'],
                    [(line['account'], line['credit_minor']-line['debit_minor']) for line in row['lines']],
                    refund_revision=row['refund_revision']) for row in reversed(original)]


def credit_match(report, draft, history):
    """Allocate active credits to approved refunds in recorded order, never by equal total alone."""
    check((draft.get('invoice') or {}).get('id') == report['invoice_id']
          and not draft.get('correction') and not draft.get('credit_schedule')
          and draft['inputs']['currency'] == report['currency']
          and draft['gross_minor'] == report['gross_minor'], 'SETTLEMENT_TAX_SCOPE')
    balance = summary(draft, history)
    check(balance['remaining_gross_minor'] == report['net_minor'], 'SETTLEMENT_CREDIT_GAP')
    credits = iter(active(history))
    left, allocations = 0, []
    for movement in report['lines'][1:]:
        due = -movement['expected_minor']
        while due:
            if not left:
                item = next(credits, None)
                check(item and item['gross_minor'] > 0 and item['currency'] == report['currency']
                      and item['draft_revision'] == draft['revision'], 'SETTLEMENT_CREDIT_GAP')
                left = item['gross_minor']
            used = min(due, left)
            allocations.append(dict(refund_revision=movement['revision'], credit_sequence=item['sequence'],
                                    line=item['line'], amount_minor=used))
            due -= used
            left -= used
    check(not left and next(credits, None) is None, 'SETTLEMENT_CREDIT_GAP')
    return dict(draft_revision=draft['revision'], through_sequence=len(history),
                remaining_tax_minor=balance['remaining_tax_minor'], allocations=allocations,
                issued_document=False)
