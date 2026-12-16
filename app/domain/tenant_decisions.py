"""Optional safeguards. No default money movement or authorization to erase."""
import re

from app.domain.commercial_plans import CURRENCIES, MAX_SAFE_INTEGER
from app.domain.errors import InvalidInput
from app.domain.tenant_billing import check


def validate(area, values):
    if values is None:
        return

    def number(field, minimum, maximum):
        value = values.get(field)
        return type(value) is int and minimum <= value <= maximum

    if area == 'storage':
        valid = (set(values) == {'public_media','chat_files','audit_exports','analytics_snapshots'}
                 and all(number(k,0,MAX_SAFE_INTEGER) for k in values))
    elif area == 'retention_classes':
        valid = (set(values) == {'chat_days','media_days','support_days','export_days'}
                 and all(number(k,1,36500) for k in values))
    elif area == 'download':
        valid = set(values) == {'daily_bytes'} and number('daily_bytes', 0, MAX_SAFE_INTEGER)
    elif area == 'payment':
        valid = set(values) == {'refund_limit_bps'} and number('refund_limit_bps', 0, 10000)
    elif area == 'tax':
        valid = (set(values) == {'prefix', 'rounding'} and isinstance(values['prefix'], str)
                 and re.fullmatch('[A-Z]{1,8}', values['prefix']) and values['rounding'] in ('down', 'half_up'))
    elif area == 'retention':
        valid = set(values) == {'minimum_days'} and number('minimum_days', 1, 36500)
    else:
        mode = values.get('credit_mode')
        valid = (area == 'proration' and set(values) == {'credit_mode', 'currency', 'offset_cap_minor'}
                 and values['currency'] in CURRENCIES and mode in ('carry', 'offset', 'refund_review')
                 and (number('offset_cap_minor', 1, MAX_SAFE_INTEGER) if mode == 'offset'
                      else number('offset_cap_minor', 0, 0)))
    check(valid, 'DECISION_INVALID', InvalidInput)


def allocation(delta, values):
    credit = max(0, -delta)
    offset = min(credit, values['offset_cap_minor'])
    review = credit if values['credit_mode'] == 'refund_review' else 0
    return dict(offset_minor=offset, refund_review_minor=review, carry_minor=credit-offset-review)
