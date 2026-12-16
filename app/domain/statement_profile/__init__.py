"""Local adaptation of ERP parse_csv profiles to the fixed Plus-x statement schema."""
import csv
from datetime import datetime
import io
import re

from app.domain.bank_csv import FIELDS

ARABIC = ('التاريخ', 'الحساب', 'العملة', 'المرجع', 'المبلغ', 'الرصيد', 'الحالة')
DATES = {'iso':'%Y-%m-%d', 'dmy':'%d/%m/%Y', 'mdy':'%m/%d/%Y'}
DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')


def _number(value, separator):
    value = value.translate(DIGITS)
    if not re.fullmatch(r'-?[0-9]{1,20}(?:' + re.escape(separator) + r'[0-9]{1,3})?', value):
        raise ValueError('STATEMENT_AMOUNT_INVALID')
    return value.replace(separator, '.')


def normalize(text, profile):
    # The caller passes the normalized text to the existing strict CSV reader.
    if not profile:
        return text
    if len(text.encode('utf-8')) > 262144 or '\x00' in text:
        raise ValueError('CSV_SIZE')
    delim = profile['delimiter']
    dec = profile['decimal']
    fmt = DATES[profile['date_format']]
    if delim not in (',',';','\t','،') or dec not in ('.',',','٫') or dec == delim:
        raise ValueError('CSV_PROFILE_INVALID')
    rows = csv.reader(io.StringIO(text.lstrip('\ufeff'), newline=''), delimiter=delim, strict=True)
    cols = ARABIC if profile['headers'] == 'ar' else FIELDS
    header = [h.strip() for h in next(rows, [])]
    if len(header) != len(cols) or set(header) != set(cols):
        raise ValueError('CSV_COLUMN_INVALID')
    indices = [header.index(name) for name in cols]
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    for row in rows:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError('CSV_ROW_INVALID')
        values = [row[i].strip() for i in indices]
        value = values[0].translate(DIGITS)
        booking = datetime.strptime(value, fmt).date()
        if booking.strftime(fmt) != value:
            raise ValueError('STATEMENT_DATE_INVALID')
        values[0] = booking.isoformat()
        for index in (4,5):
            values[index] = _number(values[index], dec)
        writer.writerow(values)
    return output.getvalue()
