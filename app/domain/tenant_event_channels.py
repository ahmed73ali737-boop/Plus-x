"""Opt-in business-event delivery configuration; no recipient or transport secrets."""
import re
from app.domain.errors import InvalidInput, Conflict
CATEGORIES=('support','billing')
CHANNELS=('email','sms','whatsapp')
REFERENCE=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z')

def configuration(category,channel,body):
    if (category not in CATEGORIES or channel not in CHANNELS or set(body)!={'enabled','revision','provider_ref','template_ref'}
        or type(body['enabled']) is not bool or type(body['revision']) is not int or not 0<=body['revision']<2147483647):
        raise InvalidInput('EVENT_CHANNEL_POLICY_INVALID')
    for key in ('provider_ref','template_ref'):
        value=body[key]
        if body['enabled']:
            if not isinstance(value,str) or not REFERENCE.fullmatch(value):raise InvalidInput('EVENT_CHANNEL_POLICY_INVALID')
        elif value is not None:raise InvalidInput('EVENT_CHANNEL_POLICY_INVALID')
    return body

def same(actual,expected):
    if actual!=expected:raise Conflict('EVENT_CHANNEL_POLICY_CONFLICT')
