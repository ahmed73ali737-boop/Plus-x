"""Manual receipts. No PSP command, tax credit or entitlement change on refund."""
from app.domain.errors import NotFound
from app.domain.commercial_plans import MAX_SAFE_INTEGER
from app.domain.tenant_billing import check
from app.domain.payment_order import payment_order


def validate(invoice, body, refunded):
    check(invoice is not None, 'INVOICE_NOT_FOUND', NotFound)
    check(invoice['currency'] == body['currency'], 'PAYMENT_AMOUNT_MISMATCH')
    amount = body['amount_minor']
    check(type(amount) is int and 0 < amount <= MAX_SAFE_INTEGER, 'BILLING_AMOUNT_INVALID')
    if body['kind'] == 'payment':
        check(invoice['status'] == 'open', 'INVOICE_NOT_OPEN')
        payment_order([body], invoice['amount_minor'], invoice['currency'])
        return
    check(body['kind'] == 'refund' and invoice['status'] == 'settled'
          and invoice.get('settlement') == 'manual_platform_attestation', 'REFUND_SOURCE_INVALID')
    check(0 <= refunded < refunded + amount <= invoice['amount_minor'], 'REFUND_EXCEEDS_RECEIPT')


def public(row):
    return {'revision': row['revision'], 'invoice_id': row['invoice_id'],
            'kind': row['kind'], 'state': row['state'], 'amount_minor': row['amount_minor'],
            **{k: row['submission'][k] for k in ('currency', 'reference', 'submitted_at')},
            'decision': {k: v for k, v in (row['decision'] or {}).items() if k != 'actor_id'}}


def statement(invoices, totals):
    """Report manual movements only. Decimal strings protect large aggregates in JS."""
    by_currency = {}
    sources = set()
    for invoice in invoices:
        if invoice['status'] != 'settled' or invoice.get('settlement') != 'manual_platform_attestation':
            continue
        currency, gross = invoice['currency'], invoice['amount_minor']
        sources.add(invoice['id'])
        refund = totals.get(invoice['id'], 0)
        check(0 <= refund <= gross, 'REFUND_TOTAL_CONFLICT')
        row = by_currency.setdefault(currency, dict(count=0, gross=0, refunded=0))
        row['count'] += 1
        row['gross'] += gross
        row['refunded'] += refund
    check(set(totals) <= sources, 'REFUND_SOURCE_INVALID')
    return [dict(currency=currency, invoices=row['count'], gross_minor=str(row['gross']),
                 refunded_minor=str(row['refunded']), net_minor=str(row['gross'] - row['refunded']))
            for currency, row in sorted(by_currency.items())]
