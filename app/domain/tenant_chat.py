"""Tenant conversation and delivery validation; no provider credentials belong here."""
import re
from app.domain.errors import InvalidInput, NotFound, Conflict


def text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise InvalidInput('CHAT_TEXT_INVALID')
    return value.strip()


def key(body):
    value = body.get('request_key')
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,96}', value):
        raise InvalidInput('CHAT_REQUEST_KEY_INVALID')
    return value


def found(row):
    if row is None:
        raise NotFound('CHAT_ROOM_NOT_FOUND')
    return row


def same(a, b):
    if a != b:
        raise Conflict('CHAT_REPLAY_CONFLICT')


def participants(body):
    ids = body.get('participant_ids')
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(not isinstance(x, str) or not 1 <= len(x) <= 64 for x in ids):
        raise InvalidInput('CHAT_PARTICIPANTS_INVALID')
    return sorted(set(ids))


def sequence(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise InvalidInput('CHAT_SEQUENCE_INVALID')
    return value


def channel(name, body):
    ref = body.get('provider_ref')
    if name not in ('email', 'sms', 'whatsapp') or type(body.get('enabled')) is not bool:
        raise InvalidInput('CHANNEL_INVALID')
    # References identify separately provisioned adapters, never credentials or URLs.
    if ref is not None and (not isinstance(ref, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', ref)):
        raise InvalidInput('CHANNEL_REFERENCE_INVALID')
    if set(body) - {'enabled', 'provider_ref'} or (body['enabled'] and ref is None):
        raise InvalidInput('CHANNEL_CONFIGURATION_INVALID')
    return body['enabled'], ref


def participant_capacity(rows, target):
    if len(rows) >= 100 and target not in {r['user_id'] for r in rows}:
        raise Conflict('CHAT_PARTICIPANT_LIMIT')


def message_capacity(row):
    if row['sequence'] >= 2147483647:
        raise Conflict('CHAT_MESSAGE_LIMIT')


def writable(row):
    if row.get('archived'):
        raise Conflict('CHAT_EVENT_ARCHIVED')


def archive_change(row, body):
    """Explicit desired state. Retry the most recent transition without repeating its audit."""
    if not row.get('event_id'):
        raise NotFound('CHAT_ROOM_NOT_FOUND')
    if 'reopen_delegate_id' in body:
        target = body['reopen_delegate_id']
        revoke = target is None and row['archived'] and body.get('revision')
        if body.get('archived') is not True or (not revoke and (
                not isinstance(target, str) or not 1 <= len(target) <= 64)):
            raise InvalidInput('CHAT_ARCHIVE_INPUT_INVALID')
    if (set(body) - {'reopen_delegate_id'} != {'archived', 'revision'} or type(body['archived']) is not bool
            or type(body['revision']) is not int or not 0 <= body['revision'] < 2147483647):
        raise InvalidInput('CHAT_ARCHIVE_INPUT_INVALID')
    revision = row['archive_revision'] or 0
    if revision == body['revision'] + 1 and row['archived'] == body['archived']:
        return False
    edit = row['archived'] and body['archived'] and 'reopen_delegate_id' in body
    if revision != body['revision'] or (bool(row['archived']) == body['archived'] and not edit):
        raise Conflict('CHAT_ARCHIVE_CHANGED')
    return True


def continuation_revision(body):
    if (set(body) != {'revision', 'confirm_new_room'} or body['confirm_new_room'] is not True
            or type(body['revision']) is not int or not 1 <= body['revision'] <= 2147483647):
        raise InvalidInput('CHAT_CONTINUATION_INVALID')
    return body['revision']


def require_unlinked(link):
    if link is not None:
        raise Conflict('CHAT_ARCHIVE_CONTINUED')


def request_change(state, body):
    if (set(body) != {'revision','archive_revision','owner_revision','requested'}
            or type(body['requested']) is not bool
            or any(type(body[k]) is not int or not 0 <= body[k] < 2147483647
                   for k in ('revision','archive_revision','owner_revision'))):
        raise InvalidInput('CHAT_CONTINUATION_INVALID')
    for key in ('archive_revision','owner_revision'):
        same(state[key], body[key])
    if state['revision'] == body['revision'] + 1 and body['requested'] == state['requested']:
        return False
    if state['revision'] != body['revision'] or state['requested'] == body['requested']:
        raise Conflict('CHAT_CONTINUATION_STALE')
    return True


def confirm_continuation(body):
    if body != {'confirm_new_room':True} or body['confirm_new_room'] is not True:
        raise InvalidInput('CHAT_CONTINUATION_INVALID')


def confirm_decline(body):
    if set(body) != {'confirm_decline'} or body['confirm_decline'] is not True:
        raise InvalidInput('CHAT_CONTINUATION_INVALID')
