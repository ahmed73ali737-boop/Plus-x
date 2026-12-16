"""Local adaptation of ERP commercial_rules.journal_entry_template."""
from app.domain.tenant_billing import check
from app.domain.commercial_plans import MAX_SAFE_INTEGER


def journal_entry_template(lines):
    for row in lines:
        amounts = row['debit_minor'], row['credit_minor']
        check(all(type(n) is int and 0 <= n <= MAX_SAFE_INTEGER for n in amounts)
              and sum(n > 0 for n in amounts) == 1, 'JOURNAL_TEMPLATE_LINE_INVALID')
    debit = sum(row['debit_minor'] for row in lines)
    credit = sum(row['credit_minor'] for row in lines)
    check(0 < debit == credit <= MAX_SAFE_INTEGER, 'JOURNAL_TEMPLATE_UNBALANCED')
    return debit
