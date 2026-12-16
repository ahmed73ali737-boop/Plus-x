"""Offline adaptation of ERP commercial_rules.payment_order for one currency."""
from app.domain.commercial_plans import MAX_SAFE_INTEGER
from app.domain.tenant_billing import check


def payment_order(lines, total_minor, currency):
    check(type(total_minor) is int and 0 < total_minor <= MAX_SAFE_INTEGER,
          'BILLING_AMOUNT_INVALID')
    total = 0
    for row in lines:
        n = row['amount_minor']
        check(row['currency'] == currency and type(n) is int and 0 <= n <= MAX_SAFE_INTEGER,
              'PAYMENT_AMOUNT_MISMATCH')
        total += n
    check(total == total_minor, 'PAYMENT_ORDER_TOTAL_MISMATCH')
