"""Consent authorizes only a change of writing state, never room membership."""
import hashlib
import json
from app.domain.errors import Conflict, InvalidInput
from app.domain.independent_quorum import unanimous


def scope(room, owner, members):
    data = [room['tenant_id'], room['id'], room['event_id'], room['archive_revision'],
            owner['revision'], owner['user_id'], [[m['user_id'],m['joined_at']] for m in members]]
    return hashlib.sha256(json.dumps(data, separators=(',',':')).encode()).hexdigest()


def active_votes(row, stamp):
    if row and row['scope_hash'] == stamp and row['state'] in ('collecting','ready'):
        return row['approvals']
    return []


def ready(members, votes, owner):
    return all(m['active'] for m in members) and unanimous(
        [m['user_id'] for m in members], votes, owner['user_id'])


def next_revision(value):
    if value >= 2147483647:
        raise Conflict('CHAT_RECOVERY_LIMIT')
    return value + 1


def change(state, body):
    if (set(body) != {'revision','scope','agree'} or type(body['agree']) is not bool
            or type(body['revision']) is not int or body['revision'] < 0):
        raise InvalidInput('CHAT_RECOVERY_INVALID')
    if state['scope'] != body['scope']:
        raise Conflict('CHAT_RECOVERY_STALE')
    if state['revision'] == body['revision'] + 1 and state['agreed'] == body['agree']:
        return False
    if state['revision'] != body['revision'] or state['agreed'] == body['agree']:
        raise Conflict('CHAT_RECOVERY_STALE')
    return True


def decision(body):
    if (set(body) != {'decision','confirm'} or body['confirm'] is not True
            or body['decision'] not in ('approved','declined')):
        raise InvalidInput('CHAT_RECOVERY_INVALID')
    return body['decision']


def pause(body):
    if set(body) != {'confirm','revision'} or body['confirm'] is not True or type(body['revision']) is not int:
        raise InvalidInput('CHAT_RECOVERY_INVALID')
    return body['revision']


def active_objections(row, stamp):
    if row and row['scope_hash'] == stamp and row['state'] in ('collecting', 'ready'):
        return row.get('objections') or []
    return []


def object_change(state, body):
    if (set(body) != {'revision', 'scope', 'objected'} or type(body['objected']) is not bool
            or type(body['revision']) is not int or body['revision'] < 0):
        raise InvalidInput('CHAT_RECOVERY_INVALID')
    if state['scope'] != body['scope']:
        raise Conflict('CHAT_RECOVERY_STALE')
    if state['revision'] == body['revision'] + 1 and state['objected'] == body['objected']:
        return False
    if state['revision'] != body['revision'] or state['objected'] == body['objected']:
        raise Conflict('CHAT_RECOVERY_STALE')
    return True
