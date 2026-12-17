import hashlib
import json
import re
from datetime import datetime, timezone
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
    if {'priority','due_at'}.intersection(body):
        raise InvalidInput('SUPPORT_TRIAGE_FIELDS_ON_CREATE')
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


def overdue(row,as_of):
    return row['due_at'] is not None and row['state']!='closed' and row['due_at'] < as_of


def due_timestamp(value):
    if value is None:
        return None
    if (not isinstance(value, str) or len(value) > 40 or not re.fullmatch(
            r'\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)', value)):
        raise InvalidInput('SUPPORT_DUE_AT_INVALID')
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc).isoformat(timespec='microseconds')
    except (ValueError, OverflowError):
        raise InvalidInput('SUPPORT_DUE_AT_INVALID') from None


def transition(tenant, row, body):
    if tenant['role']!='owner':
        raise Forbidden('SUPPORT_OWNER_REQUIRED')
    if type(body.get('revision')) is not int or body['revision']!=row['revision']:
        raise Conflict('SUPPORT_REVISION_CONFLICT')
    if not {'state','assignee_id','priority','due_at'}.intersection(body):
        raise InvalidInput('SUPPORT_CHANGE_REQUIRED')
    state=body.get('state',row['state'])
    assignee=body.get('assignee_id',row['assignee_id'])
    if state not in ('open','pending','closed'):
        raise InvalidInput('SUPPORT_STATE_INVALID')
    if assignee is not None and (not isinstance(assignee,str) or not 1<=len(assignee)<=64):
        raise InvalidInput('SUPPORT_ASSIGNEE_INVALID')
    priority=body.get('priority',row['priority'])
    if priority not in ('low','normal','high','urgent'):
        raise InvalidInput('SUPPORT_PRIORITY_INVALID')
    due=due_timestamp(body['due_at']) if 'due_at' in body else row['due_at']
    return state,assignee,priority,due


def require_assignment_membership(stamp):
    if stamp is None:
        raise NotFound('TENANT_NOT_FOUND')
    return stamp


def rating_input(row, uid, body):
    if row['requester_id'] != uid:
        raise Forbidden('SUPPORT_REQUESTER_REQUIRED')
    score, comment = body.get('score'), body.get('comment', '')
    if type(score) is not int or not 1 <= score <= 5:
        raise InvalidInput('SUPPORT_RATING_INVALID')
    if not isinstance(comment, str) or len(comment.strip()) > 1000:
        raise InvalidInput('SUPPORT_RATING_COMMENT_INVALID')
    return score, comment.strip()


def allow_rating(row, body):
    if row['state'] != 'closed':
        raise Conflict('SUPPORT_RATING_REQUIRES_CLOSED')
    if type(body.get('revision')) is not int or body['revision'] != row['revision']:
        raise Conflict('SUPPORT_REVISION_CONFLICT')


def check_rating_replay(row, score, comment):
    if row['score'] != score or row['comment'] != comment:
        raise Conflict('SUPPORT_RATING_ALREADY_RECORDED')


def guest_loss_ticket(reference, confirmed):
    """Anonymous handover locator, never a guest identifier or proof."""
    if not confirmed or not re.fullmatch(r'GL1-(?:[0-9A-F]{4}-){4}[0-9]{2}',reference):
        raise InvalidInput('GUEST_LOSS_REFERENCE_INVALID')
    digits = ''.join(reference.split('-')[1:5])
    if int(digits,16) % 97 != int(reference[-2:]):
        raise InvalidInput('GUEST_LOSS_REFERENCE_INVALID')
    # Ordinary ticket keys cannot contain a colon. Keep one case per owner and tenant.
    return dict(kind='request',subject='مراجعة فقد إثباتات الضيف · '+reference,
                request_key='guest-loss:'+digits,
                request_hash=hashlib.sha256(reference.encode()).hexdigest()), (
        'بلاغ فقد البطاقتين دون رمز سحب سابق. يلزم التحقق المستقل وفق السياسة المعتمدة. '
        'لا تطلب كلمات مرور أو رموزًا أو وثائق شخصية هنا. إغلاق التذكرة لا يستعيد هوية ولا يسحب ربطًا.')
