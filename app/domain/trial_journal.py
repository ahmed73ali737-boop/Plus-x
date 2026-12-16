"""Isolated, non-posting entries. Never sum alternative scenarios into a balance."""
from app.domain.journal_validation import journal_entry_template
from app.domain.tenant_billing import check


def entry(currency, *amounts):
    lines = [dict(account=account, debit_minor=max(0, n), credit_minor=max(0, -n))
             for account, n in amounts if n]
    if not lines:
        return None
    return dict(currency=currency, lines=lines, total_minor=journal_entry_template(lines),
                financial_effect='none')


def tax(currency, row, sign=1):
    return entry(currency, ('receivable', sign * row['gross_minor']),
                 ('sales', -sign * row['net_minor']), ('tax', -sign * row['tax_minor']))


def bank(item):
    payout, fee = item['payout_minor'], item['fee_minor']
    return entry(item['currency'], ('bank', payout), ('fees', fee), ('provider', -payout-fee))


def proration(snapshot):
    currency = snapshot['preview']['simulation']['currency']
    entries = []
    for row in snapshot['ledger']['entries']:
        n = row['movement_minor']
        category = row['kind'].removeprefix('reverse_')
        check(category in ('difference', 'settlement', 'credit_used'), 'JOURNAL_TEMPLATE_LINE_INVALID')
        account = {'difference':'subscription', 'settlement':'cash', 'credit_used':'applied_credit'}[category]
        journal = entry(currency, ('receivable', n), (account, -n))
        if journal:
            entries.append(journal)
    return entries
