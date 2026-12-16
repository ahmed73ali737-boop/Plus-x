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
        valid = valid_tax_policy(values)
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


def valid_tax_policy(values):
    from datetime import date
    base = {'prefix', 'rounding'}
    if (not isinstance(values.get('prefix'), str) or not re.fullmatch('[A-Z]{1,8}', values['prefix'])
            or values.get('rounding') not in ('down', 'half_up')):
        return False
    if set(values) == base:
        return True
    fields = {'jurisdiction', 'currency', 'starts_on', 'ends_on', 'treatments'}
    if set(values) != base | fields or not all(isinstance(values[k], str) for k in fields):
        return False
    if (not re.fullmatch('[A-Z]{2}(?:-[A-Z0-9]{1,8})?', values['jurisdiction'])
            or values['currency'] not in CURRENCIES or len(values['treatments']) > 5000):
        return False
    try:
        for key in ('starts_on', 'ends_on'):
            if date.fromisoformat(values[key]).isoformat() != values[key]:
                return False
    except ValueError:
        return False
    codes = values['treatments'].split(',')
    return (values['starts_on'] <= values['ends_on'] and 1 <= len(codes) <= 100
            and len(set(codes)) == len(codes)
            and all(re.fullmatch(r'(?:0|[1-9][0-9]{0,3}|10000|#[A-Za-z0-9_-]{1,48})', code)
                    for code in codes))


def enforce_tax_policy(values, inputs):
    check(inputs['rounding'] == values['rounding'], 'DECISION_ROUNDING')
    if 'treatments' not in values:
        return
    check(inputs['jurisdiction'] == values['jurisdiction'] and inputs['currency'] == values['currency'],
          'TAX_PROFILE_SCOPE')
    check(values['starts_on'] <= inputs['effective_on'] <= values['ends_on'], 'TAX_PROFILE_DATE')
    allowed = set(values['treatments'].split(','))
    for line in inputs.get('treatments') or [inputs]:
        reference = line['exemption_ref']
        code = '#' + reference if reference is not None else str(line['rate_bps'])
        check(code in allowed, 'TAX_PROFILE_TREATMENT')
