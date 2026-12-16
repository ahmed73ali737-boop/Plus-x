"""Internal inbox vocabulary: no external delivery or free-text payloads."""
from app.domain.errors import InvalidInput, Conflict
CATEGORIES=('support','billing')
ACCESS_TRANSITION_KIND = 'billing_access_transition'
KINDS=('billing_renewal_reminder','billing_period_ended','billing_grace_reminder','support_created','support_replied','support_triaged','support_rated',
       'billing_cancellation_scheduled','billing_cancellation_withdrawn','billing_enroll','billing_change','billing_renew','billing_cancel','billing_reconciled')
KINDS = (*KINDS, ACCESS_TRANSITION_KIND, 'billing_evidence_declined', 'billing_evidence_approved')

def preference(category,body):
    if category not in CATEGORIES or set(body)!={'enabled','revision'} or type(body['enabled']) is not bool or type(body['revision']) is not int or not 0<=body['revision']<2147483647:
        raise InvalidInput('NOTIFICATION_PREFERENCE_INVALID')

def same(actual,expected):
    if actual!=expected: raise Conflict('NOTIFICATION_PREFERENCE_CONFLICT')

def read(body):
    if set(body)!={'read'} or type(body['read']) is not bool: raise InvalidInput('NOTIFICATION_READ_INVALID')
    return body['read']

def batch(body):
    if set(body)!={'through_sequence','category'} or type(body['through_sequence']) is not int or not 0<=body['through_sequence']<=2147483647 or body['category'] not in ('all',*CATEGORIES):
        raise InvalidInput('NOTIFICATION_READ_INVALID')
    return body['through_sequence'],body['category']
