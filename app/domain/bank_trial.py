"""Offline statement preview. Neither a settlement command nor a verified provider receipt."""
import csv
from app.domain.statement_profile import normalize
import hashlib
import json
from app.domain.bank_csv import preview_csv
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
        if command.get('profile'):
            if command['format'] != 'csv':
                raise ValueError()
            content = normalize(content, command['profile'])
            if len(content.encode('utf-8')) > 262144:
                raise ValueError()
        reader = {'csv':preview_csv, 'mt940':preview_mt940, 'camt053':preview}[command['format']]
        matches = reader(content, deposits)['deposits']
    except (ValueError, csv.Error, ParseError, LookupError, OverflowError):
        check(False, 'PAYMENT_STATEMENT_INVALID', InvalidInput)
    items = [dict(revision=int(m['depositId']), status=m['status'], reason=m['reason'],
                  review_required=m['status']!='matched' or int(m['depositId']) in reviews) for m in matches]
    return dict(items=items, complete=all(not item['review_required'] for item in items),
                simulation_only=True, provider_verified=False, financial_effect='none')


def fingerprint(tid, value):
    encoded = json.dumps([tid, value], sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def claims(tid, snapshots, command):
    # The same reference must not be consumed through another file format.
    keys = set()
    for row in command['items']:
        invoice = snapshots[row['revision']]['inputs']['invoice_id']
        keys.add(fingerprint(tid, ['invoice', invoice]))
        keys.add(fingerprint(tid, ['bank', command['account'].upper(), row['reference'].upper()]))
    return keys


def matched_items(snapshots, command):
    result = compare(snapshots, command)
    check(result['complete'], 'BANK_MATCH_INCOMPLETE')
    items = []
    for row in command['items']:
        snapshot = snapshots[row['revision']]
        items.append(dict(trial_revision=row['revision'], currency=snapshot['inputs']['currency'],
                          fee_minor=row['fee_minor'], payout_minor=snapshot['net_minor'] - row['fee_minor']))
    return items


def reverse_items(source):
    check(source is not None and source['reversed_revision'] is None, 'BANK_MATCH_INVALID_SOURCE')
    return [dict(row, payout_minor=-row['payout_minor'], fee_minor=-row['fee_minor'])
            for row in source['snapshot']['items']]
