"""Consent-bound, finite escalation policy; no deadlines are created here."""
from app.domain.errors import InvalidInput


def validate(body):
    if type(body.get('enabled')) is not bool:
        raise InvalidInput('SUPPORT_AUTOMATION_ENABLED_INVALID')
    delay=body.get('delay_minutes')
    if type(delay) is not int or not 0<=delay<=10080:
        raise InvalidInput('SUPPORT_AUTOMATION_DELAY_INVALID')
    if type(body.get('revision')) is not int or body['revision']<0:
        raise InvalidInput('SUPPORT_AUTOMATION_REVISION_INVALID')
    target=body.get('assignee_id')
    if target is not None and (not isinstance(target,str) or not 1<=len(target)<=64):
        raise InvalidInput('SUPPORT_AUTOMATION_ASSIGNEE_INVALID')
    return dict(enabled=body['enabled'],delay_minutes=delay,assignee_id=target)
