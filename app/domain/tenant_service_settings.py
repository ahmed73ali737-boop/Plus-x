"""Configuration intent only: no credentials, provider activation, or money movement."""
import re
from app.domain.errors import Conflict, fail
from app.domain.commercial_plans import CURRENCIES

FIELDS = {'payment_mode', 'provider_id', 'credential_ref', 'desired_currency', 'default_retention_days'}

def fields(body):
    if set(body) != FIELDS | {'revision', 'request_key'}:
        fail('TENANT_SERVICE_SETTINGS_INVALID')
    if type(body['revision']) is not int or not 0 <= body['revision'] < 2147483647:
        fail('TENANT_SERVICE_SETTINGS_INVALID')
    key = body['request_key']
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,140}', key):
        fail('TENANT_SERVICE_SETTINGS_INVALID')
    value = {name: body[name] for name in FIELDS}
    if value['payment_mode'] not in ('manual', 'external_draft'):
        fail('TENANT_SERVICE_SETTINGS_INVALID')
    # Only a named secret reference is accepted, never an endpoint or credential payload.
    for name in ('provider_id', 'credential_ref'):
        ref = value[name]
        if ref is not None and (not isinstance(ref,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}' if name == 'provider_id' else r'secret://[a-z][a-z0-9_-]{0,54}',ref)):
            fail('TENANT_SERVICE_REFERENCE_INVALID')
    # Drafts record intent only. Never attach a credential reference to an unnamed provider.
    if value['payment_mode'] == 'external_draft' and value['credential_ref'] and not value['provider_id']:
        fail('TENANT_SERVICE_REFERENCE_INVALID')
    if not isinstance(value['desired_currency'],str) or value['desired_currency'] not in CURRENCIES:
        fail('TENANT_SERVICE_CURRENCY_INVALID')
    days = value['default_retention_days']
    if type(days) is not int or not 1 <= days <= 36500:
        fail('TENANT_RETENTION_INVALID')
    return value


def same(actual, expected):
    if actual != expected:
        fail('TENANT_SERVICE_SETTINGS_CONFLICT', Conflict)


def view(row):
    result = {name: row[name] for name in FIELDS} if row else dict(payment_mode='manual', provider_id=None,
        credential_ref=None, desired_currency=None, default_retention_days=None)
    result['revision'] = row['revision'] if row else 0
    return result
