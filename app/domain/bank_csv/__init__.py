"""ERP statement CSV reader adapted to a fixed Plus-x offline reconciliation profile."""
from collections import defaultdict
import csv
from datetime import date
from decimal import Decimal
import io
import re

from app.domain.bank_preview import match_deposits
from app.domain.commercial_plans import CURRENCIES


FIELDS = ('date', 'account', 'currency', 'reference', 'amount', 'balance', 'status')


def _minor(text, currency):
    # No implicit exponent or rounding. Reject locale-dependent or scientific notation.
    if not re.fullmatch(r'-?[0-9]{1,20}(?:\.[0-9]{1,3})?', text):
        raise ValueError('STATEMENT_AMOUNT_INVALID')
    places = CURRENCIES[currency]
    if len(text.partition('.')[2]) > places:
        raise ValueError('STATEMENT_AMOUNT_TOO_PRECISE')
    return int(Decimal(text) * (10 ** places))


def preview_csv(text, deposits):
    try:
        rows = csv.reader(io.StringIO(text, newline=''), strict=True)
        header = [h.strip() for h in next(rows, [])]
        if len(header) != len(FIELDS) or set(header) != set(FIELDS):
            raise ValueError('CSV_COLUMN_INVALID')
        credits = defaultdict(list)
        currency = account = previous = last_date = None
        for row in rows:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError('CSV_ROW_INVALID')
            entry = dict(zip(header, (v.strip() for v in row)))
            cur, acc = entry['currency'], entry['account']
            if (cur not in CURRENCIES or currency not in (None, cur) or account not in (None, acc)
                    or not re.fullmatch('[A-Za-z0-9_./-]{1,64}', acc)):
                raise ValueError('CSV_SCOPE_INVALID')
            currency, account = cur, acc
            booking = date.fromisoformat(entry['date']).isoformat()
            if booking != entry['date'] or last_date and booking < last_date:
                raise ValueError('STATEMENT_DATE_INVALID')
            last_date = booking
            status, reference = entry['status'], entry['reference']
            if status not in ('BOOK', 'PDNG', 'RVSL') or not re.fullmatch('[A-Za-z0-9_.-]{1,64}', reference):
                raise ValueError('CSV_ROW_INVALID')
            amount = _minor(entry['amount'], cur)
            balance = _minor(entry['balance'], cur)
            movement = 0 if status == 'PDNG' else amount
            if previous is not None and previous + movement != balance:
                raise ValueError('STATEMENT_BALANCE_MISMATCH')
            previous = balance
            if reference in ('NOTPROVIDED', 'NONREF'):
                continue
            credits[acc, reference].append((amount > 0 and status == 'BOOK', cur,
                Decimal(entry['amount']), 'reversal_or_batch' if status == 'RVSL' else 'noncredit_or_pending'))
        if previous is None:
            raise ValueError('STATEMENT_EMPTY')
        return match_deposits(credits, deposits)
    except csv.Error as error:
        raise ValueError('CSV_ROW_INVALID') from error
