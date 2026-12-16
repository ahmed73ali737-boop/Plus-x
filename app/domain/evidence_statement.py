"""Read a redacted, single-account statement without booking any movements."""
import csv
from datetime import date
from hashlib import sha256
import io
import json
import re

from app.domain.bank_csv import FIELDS, _minor
from app.domain.commercial_plans import CURRENCIES
from app.domain.errors import fail
from app.domain.statement_profile import normalize


def movements(data):
    text = normalize(data['content'], data['profile'])
    rows = csv.reader(io.StringIO(text, newline=''), strict=True)
    if tuple(next(rows, ())) != FIELDS:
        raise ValueError()
    previous = last = currency = None
    for number, row in enumerate(rows, 1):
        if number > 200:
            raise ValueError()
        booking, account, cur, ref, amount, balance, status = row
        if (account != data['account'] or cur not in CURRENCIES or currency not in (None, cur)
                or status not in ('BOOK','PDNG','RVSL')
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./-]{0,139}', ref)
                or booking != date.fromisoformat(booking).isoformat() or last and booking < last):
            raise ValueError()
        value, closing = _minor(amount, cur), _minor(balance, cur)
        if previous is not None and previous + (0 if status == 'PDNG' else value) != closing:
            raise ValueError()
        previous, last, currency = closing, booking, cur
        yield ref, cur, value, status, booking
    if last is None:
        raise ValueError()


def compare(row, data):
    proof = row['submission']
    try:
        entries = list(movements(data))
    except (ValueError, csv.Error, OverflowError):
        fail('EVIDENCE_STATEMENT_INVALID')
    matches = [item for item in entries if item[0] == proof['reference']]
    result = dict(rows=len(entries), occurrences=len(matches), provider_executed=False)
    if proof['reference'].upper() in ('NONREF','NOTPROVIDED'):
        return dict(result, outcome='unverified')
    if len(matches) != 1:
        return dict(result, outcome='duplicate' if matches else 'not_found')
    _, currency, value, state, booking = matches[0]
    signed = row['amount_minor'] if row['kind'] == 'payment' else -row['amount_minor']
    if state != 'BOOK':
        return dict(result, outcome='pending' if state == 'PDNG' else 'reversed')
    if currency != proof['currency'] or value != signed:
        return dict(result, outcome='wrong_amount')
    payload = ['evidence-csv-v1', row['tenant_id'], row['revision'], row['invoice_id'],
               proof['reference'], signed, currency, data]
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return dict(result, outcome='matched', booking=booking, digest=digest)


def review_invoice(tid, invoice, refunds, pending, data):
    """Compare one receipt and every approved refund against a redacted extract."""
    currency, gross = invoice['currency'], invoice['amount_minor']
    expected = [(invoice['reference'], None, gross)]
    for row in refunds:
        if row['submission']['currency'] != currency or row['amount_minor'] <= 0:
            fail('REFUND_TOTAL_CONFLICT')
        expected.append((row['submission']['reference'], row['revision'], -row['amount_minor']))
    net = sum(value for _, _, value in expected)
    if net < 0 or len({ref for ref, _, _ in expected}) != len(expected):
        fail('REFUND_TOTAL_CONFLICT')
    index = {}
    try:
        for ref, cur, value, state, booking in movements(data):
            index.setdefault(ref, []).append((cur, value, state, booking))
    except (ValueError, csv.Error, OverflowError):
        fail('EVIDENCE_STATEMENT_INVALID')
    lines = []
    for ref, revision, amount in expected:
        hits = index.pop(ref, [])
        item = dict(kind='refund' if revision else 'payment', revision=revision,
                    expected_minor=amount, occurrences=len(hits))
        if ref.upper() in ('NONREF', 'NOTPROVIDED'):
            outcome = 'unverified'
        elif len(hits) != 1:
            outcome = 'duplicate' if hits else 'not_found'
        else:
            cur, value, state, booking = hits[0]
            item.update(booking=booking, observed_minor=str(value), currency=cur)
            if state != 'BOOK':
                outcome = 'pending' if state == 'PDNG' else 'reversed'
            elif currency != cur:
                outcome = 'wrong_currency'
            else:
                outcome = 'matched' if value == amount else 'wrong_amount'
        lines.append(dict(item, outcome=outcome))
    extra = sum(map(len, index.values()))
    settlement = data.get('settlement')
    payout = None
    if settlement:
        if settlement['currency'] != currency:
            fail('PAYMENT_AMOUNT_MISMATCH')
        due = net - settlement['fee_minor']
        payout = dict(settlement, expected_minor=str(due),
                      variance_minor=str(settlement['payout_minor'] - due))
    complete = (not pending and not extra and all(row['outcome'] == 'matched' for row in lines)
                and (payout is None or payout['variance_minor'] == '0'))
    payload = ['invoice-review-v1', tid, expected, currency, pending, data]
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return dict(invoice_id=invoice['id'], currency=currency, gross_minor=gross,
                refunded_minor=gross-net, net_minor=net, settlement=payout, lines=lines,
                extra_rows=extra, pending_evidence=pending, complete=complete, digest=digest,
                provider_verified=False, financial_effect='none')
