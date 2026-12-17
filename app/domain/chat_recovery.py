"""Consent authorizes only a change of writing state, never room membership."""
from datetime import datetime, timedelta
import hashlib
import json
from app.domain.errors import Conflict, InvalidInput
from app.domain.independent_quorum import unanimous


def scope(room, owner, members):
    data = [room['tenant_id'], room['id'], room['event_id'], room['archive_revision'],
            owner['revision'], owner['user_id'], [[m['user_id'],m['joined_at']] for m in members]]
    return hashlib.sha256(json.dumps(data, separators=(',',':')).encode()).hexdigest()


VALID_DAYS = (1, 7, 30, 90)


def deadline(at, days):
    return (datetime.fromisoformat(at) + timedelta(days=days)).isoformat()


def active_votes(row, stamp, at):
    if not row or row['scope_hash'] != stamp or row['state'] not in ('collecting', 'ready'):
        return [], {}
    limits = row.get('approval_deadlines')
    if limits is None:  # Existing untimed consent
        return row['approvals'], {}
    if not isinstance(limits, dict):
        return [], {}
    votes, current = [], {}
    for uid in row['approvals']:
        if uid in limits:
            limit = limits[uid]
            try:
                if (type(limit['days']) is not int or limit['days'] not in VALID_DAYS
                        or datetime.fromisoformat(limit['until']) <= datetime.fromisoformat(at)):
                    continue
            except (ValueError, TypeError, KeyError):
                continue
            current[uid] = limit
        votes.append(uid)
    return votes, current


def ready(members, votes, owner):
    return all(m['active'] for m in members) and unanimous(
        [m['user_id'] for m in members], votes, owner['user_id'])


def next_revision(value):
    if value >= 2147483647:
        raise Conflict('CHAT_RECOVERY_LIMIT')
    return value + 1


def change(state, body):
    if (set(body) - {'valid_days'} != {'revision','scope','agree'} or type(body['agree']) is not bool
            or ('valid_days' in body and (not body['agree'] or type(body['valid_days']) is not int
                                         or body['valid_days'] not in VALID_DAYS))
            or type(body['revision']) is not int or body['revision'] < 0):
        raise InvalidInput('CHAT_RECOVERY_INVALID')
    if state['scope'] != body['scope']:
        raise Conflict('CHAT_RECOVERY_STALE')
    if state['revision'] == body['revision'] + 1 and state['agreed'] == body['agree']:
        if state.get('valid_days') != body.get('valid_days'):
            raise Conflict('CHAT_RECOVERY_STALE')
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
