import hashlib
import json
import re
from app.domain.errors import Conflict, Forbidden, InvalidInput, NotFound


def _text(value, limit):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>limit:
        raise InvalidInput('SUPPORT_TEXT_INVALID')
    return value.strip()


def key(body):
    value=body.get('request_key')
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,96}',value):
        raise InvalidInput('SUPPORT_REQUEST_KEY_INVALID')
    return value


def content(body):
    return _text(body.get('body'),5000)


def new_ticket(body):
    kind=body.get('kind')
    if kind not in ('complaint','suggestion','request'):
        raise InvalidInput('SUPPORT_KIND_INVALID')
    subject, message = _text(body.get('subject'),160),content(body)
    fingerprint=hashlib.sha256(json.dumps([kind,subject,message],ensure_ascii=False).encode()).hexdigest()
    return dict(kind=kind,subject=subject,request_hash=fingerprint,request_key=key(body)), message


def require_ticket(row):
    if not row:
        raise NotFound('SUPPORT_TICKET_NOT_FOUND')
    return row


def check_replay(stored, supplied):
    if stored!=supplied:
        raise Conflict('SUPPORT_REQUEST_KEY_CONFLICT')


def allow_reply(row):
    if row['state']=='closed':
        raise Conflict('SUPPORT_TICKET_CLOSED')


def transition(tenant, row, body):
    if tenant['role']!='owner':
        raise Forbidden('SUPPORT_OWNER_REQUIRED')
    if type(body.get('revision')) is not int or body['revision']!=row['revision']:
        raise Conflict('SUPPORT_REVISION_CONFLICT')
    if not {'state','assignee_id'}.intersection(body):
        raise InvalidInput('SUPPORT_CHANGE_REQUIRED')
    state=body.get('state',row['state'])
    assignee=body.get('assignee_id',row['assignee_id'])
    if state not in ('open','pending','closed'):
        raise InvalidInput('SUPPORT_STATE_INVALID')
    if assignee is not None and (not isinstance(assignee,str) or not 1<=len(assignee)<=64):
        raise InvalidInput('SUPPORT_ASSIGNEE_INVALID')
    return state,assignee


def require_assignment_membership(stamp):
    if stamp is None:
        raise NotFound('TENANT_NOT_FOUND')
    return stamp
