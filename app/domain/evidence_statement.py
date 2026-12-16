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
