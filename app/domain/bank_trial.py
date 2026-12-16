"""Offline statement preview. Neither a settlement command nor a verified provider receipt."""
from xml.etree.ElementTree import ParseError

from app.domain.bank_preview import preview, preview_mt940
from app.domain.commercial_plans import CURRENCIES
from app.domain.errors import InvalidInput
from app.domain.tenant_billing import check


def amount_text(amount, digits):
    units, fraction = divmod(amount, 10 ** digits)
    return f'{units}.{fraction:0{digits}d}' if digits else str(units)


def compare(snapshots, command):
    rows = command['items']
    check(len(snapshots) == len(rows) and all(r['revision'] in snapshots for r in rows),
          'PAYMENT_TRIAL_CONFLICT')
    deposits, reviews, invoices = [], set(), set()
    for row in rows:
        rev = row['revision']
        trial = snapshots[rev]
        inputs = trial['inputs']
        check(inputs['invoice_id'] not in invoices, 'PAYMENT_TRIAL_ALTERNATIVES', InvalidInput)
        invoices.add(inputs['invoice_id'])
        currency = inputs['currency']
        digits = CURRENCIES.get(currency)
        expected = trial['net_minor'] - row['fee_minor']
        check(digits is not None and trial['minor_unit_exponent']==digits and expected>0,
              'PAYMENT_TRIAL_PAYOUT_INVALID', InvalidInput)
        if trial['review_required']:
            reviews.add(rev)
        deposits.append(dict(id=str(rev), accountReference=command['account'],
                             bankReference=row['reference'], currency=currency,
                             confirmedAmount=amount_text(expected, digits)))
    try:
        content = command['content'].lstrip('\ufeff')
        if len(content.encode('utf-8')) > 262144 or '\x00' in content:
            raise ValueError()
        reader = preview_mt940 if command['format']=='mt940' else preview
        matches = reader(content, deposits)['deposits']
    except (ValueError, ParseError, LookupError, OverflowError):
        check(False, 'PAYMENT_STATEMENT_INVALID', InvalidInput)
    items = [dict(revision=int(m['depositId']), status=m['status'], reason=m['reason'],
                  review_required=m['status']!='matched' or int(m['depositId']) in reviews) for m in matches]
    return dict(items=items, complete=all(not item['review_required'] for item in items),
                simulation_only=True, provider_verified=False, financial_effect='none')
