"""Uncharged catalog definitions. Monetary quantities are integers in ISO minor units."""
import re

from app.domain.errors import Conflict, fail

# Supported catalog currencies and ISO 4217 minor unit exponents. These are
# display/definition options, not claims about a merchant or payment provider.
CURRENCIES = {
    'AED': 2, 'AUD': 2, 'BHD': 3, 'CAD': 2, 'CHF': 2, 'CNY': 2,
    'DJF': 0, 'DZD': 2, 'EGP': 2, 'EUR': 2, 'GBP': 2, 'INR': 2,
    'IQD': 3, 'JOD': 3, 'JPY': 0, 'KWD': 3, 'MAD': 2, 'OMR': 3,
    'QAR': 2, 'SAR': 2, 'TND': 3, 'USD': 2, 'YER': 2,
}
FEATURES = ('certificates', 'invitations', 'reports')
LIMITS = ('sites', 'devices', 'users')
MAX_SAFE_INTEGER = 2**53 - 1


def plan_code(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,47}', value):
        fail('PLAN_CODE_INVALID')
    return value


def revision(value):
    if type(value) is not int or not 0 <= value <= 2**31-1:
        fail('PLAN_REVISION_INVALID')
    return value


def definition(body):
    if not isinstance(body, dict) or not {'name','limits','features','price'} <= set(body) or set(body) - {'name','limits','features','price','access_policy','proration_preview','usage_policy'}:
        fail('PLAN_DEFINITION_INVALID')
    name = body['name']
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160:
        fail('PLAN_NAME_INVALID')
    limits = body['limits']
    if (not isinstance(limits, dict) or set(limits) != set(LIMITS)
            or any(v is not None and (type(v) is not int or not 0 <= v <= 2**31-1) for v in limits.values())):
        fail('PLAN_LIMIT_INVALID')
    features = body['features']
    if (not isinstance(features, dict) or features.keys() - set(FEATURES)
            or any(type(v) is not bool for v in features.values())):
        fail('PLAN_FEATURE_INVALID')
    price = body['price']
    if not isinstance(price, dict) or set(price) != {'amount_minor','currency','interval'}:
        fail('PLAN_PRICE_INVALID')
    currency, amount = price['currency'], price['amount_minor']
    if (not isinstance(currency, str) or currency not in CURRENCIES
            or type(amount) is not int or not 0 <= amount <= MAX_SAFE_INTEGER
            or price['interval'] not in ('month','year')):
        fail('PLAN_PRICE_INVALID')
    policy={}
    if 'access_policy' in body:
        value=body['access_policy']
        if (not isinstance(value,dict) or set(value)!={'grace_days','pending_access'} or
            type(value['grace_days']) is not int or not 0<=value['grace_days']<=365 or
            value['pending_access'] not in ('deny','previous_contract')):
            fail('PLAN_ACCESS_POLICY_INVALID')
        policy={'access_policy':dict(value)}
    if 'proration_preview' in body:
        from app.domain.proration import policy as preview_policy
        policy['proration_preview']=preview_policy(body['proration_preview'])
    if 'usage_policy' in body:
        from app.domain.tenant_usage import policy as usage_policy
        policy['usage_policy']=usage_policy(body['usage_policy'])
    return {**policy,'name': name.strip(), 'limits': dict(limits),
            'features': {key: features.get(key, False) for key in FEATURES},
            'price': {**price, 'minor_unit_exponent': CURRENCIES[currency]}}


def require_current_revision(row, expected):
    if row['revision'] != expected:
        fail('PLAN_REVISION_CONFLICT', Conflict)


def require_access_policy_preserved(previous,draft):
    if 'usage_policy' in previous and 'usage_policy' not in draft:
        fail('PLAN_USAGE_POLICY_REQUIRED',Conflict)
    if 'proration_preview' in previous and 'proration_preview' not in draft:
        fail('PLAN_PRORATION_POLICY_REQUIRED',Conflict)
    if 'access_policy' in previous and 'access_policy' not in draft:
        fail('PLAN_ACCESS_POLICY_REQUIRED',Conflict)
