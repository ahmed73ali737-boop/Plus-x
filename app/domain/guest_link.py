"""Both proofs are mandatory for grant/status. A unilateral withdrawal reveals no peer data."""
import hmac
from app.domain.errors import Conflict, Forbidden, fail


def lost_number(events, body):
    if set(body) != {'action','purpose','other_event','first'}:
        fail('GUEST_LINK_INVALID')
    # Reuse the same constraints for the remaining proof and event pair.
    proofs(events, dict(body, action='withdraw_only', second={'number':''}))
    return body['first']


def proofs(events, body):
    if (body.get('action') not in ('status','history','grant','withdraw','withdraw_only','issue_withdrawal','cancel_withdrawal_code') or events[0]['id']==events[1]['id']
            or body.get('purpose')!='self_history_v1'):
        fail('GUEST_LINK_INVALID')
    pairs = [(events[0]['id'], body.get('first')), (events[1]['id'], body.get('second'))]
    for eid, proof in pairs:
        if not isinstance(proof, dict) or not isinstance(proof.get('number'), str):
            fail('GUEST_LINK_INVALID')
        if body['action']=='withdraw_only' and eid==events[1]['id']:
            continue
        if not isinstance(proof.get('proof'), str) or not 1 <= len(proof['proof']) <= 512:
            fail('GUEST_LINK_UNAVAILABLE', Forbidden)
    return sorted(pairs, key=lambda item:item[0])


def verify(row, supplied):
    if not row or not row['pass_token_hash'] or not hmac.compare_digest(row['pass_token_hash'], supplied):
        fail('GUEST_LINK_UNAVAILABLE', Forbidden)


def basis(rows):
    if rows[0]['guest_id'] != rows[1]['guest_id']:
        fail('GUEST_LINK_UNAVAILABLE', Forbidden)
    # Keep old pair keys until the first assignment change following migration.
    return [[r['tenant_id'], r['event_id'], r['id']] + ([r['generation']] if r.get('generation') else [])
            for r in rows]


def transition(current, body):
    action = body['action']
    if action == 'status':
        return None
    revision = current['revision'] if current else 0
    expected = body.get('revision')
    if type(expected) is not int or expected < 0 or (action == 'grant' and body.get('consent') is not True):
        fail('GUEST_LINK_INVALID')
    if expected == revision and (not current or current['decision'] != action):
        if not current and action == 'withdraw':
            fail('GUEST_LINK_CONFLICT', Conflict)
        return revision+1
    if not current or current['decision'] != action or expected not in (revision, revision-1):
        fail('GUEST_LINK_CONFLICT', Conflict)
    return None


def issuance(current, body):
    if (set(body) != {'first','second','purpose','action','other_event','revision','confirm_replace'}
            or body['confirm_replace'] is not True or type(body['revision']) is not int):
        fail('GUEST_LINK_INVALID')
    if not current or current['decision']!='grant' or current['revision']!=body['revision']:
        fail('GUEST_LINK_CONFLICT',Conflict)


def withdrawal_code(body):
    import re
    code=body.get('code')
    if (set(body)!={'code','confirm_withdraw'} or body['confirm_withdraw'] is not True
            or not isinstance(code,str) or not re.fullmatch('PXW1-[0-9a-f]{64}',code)):
        fail('GUEST_LINK_INVALID')
    return code


def history_cursor(body, revision):
    before = body.get('before')
    if before is not None and (type(before) is not int or not 1 <= before <= 2147483647):
        fail('GUEST_LINK_INVALID')
    if type(body.get('revision')) is not int or body['revision'] != revision:
        fail('GUEST_LINK_CONFLICT', Conflict)
    return before


def duration(body):
    if 'valid_days' not in body:
        return None
    value = body['valid_days']
    if body.get('action') != 'grant' or type(value) is not int or value not in (1,7,30,90):
        fail('GUEST_LINK_INVALID')
    return value


def term_end(at, days):
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(at) + timedelta(days=days)).isoformat()


def is_expired(term, at):
    from datetime import datetime
    return bool(term and datetime.fromisoformat(at) >= datetime.fromisoformat(term['expires_at']))


def require_current_term(term, days, expired=False):
    if expired or (term['valid_days'] if term else None) != days:
        fail('GUEST_LINK_CONFLICT',Conflict)


def sweep(body):
    import re
    if (set(body) != {'number','proof','request_key','confirm_withdraw_all'}
            or body['confirm_withdraw_all'] is not True
            or not isinstance(body['number'],str) or not 1 <= len(body['number']) <= 64
            or not isinstance(body['proof'],str) or not 1 <= len(body['proof']) <= 512
            or not isinstance(body['request_key'],str)
            or not re.fullmatch('[A-Za-z0-9_-]{16,96}',body['request_key'])):
        fail('GUEST_LINK_INVALID')


def code_receipt(pair, record):
    # This version identifies a specific issue, never the bearer code or its hash.
    import hashlib
    if not record:
        return None
    version = hashlib.sha256(('withdrawal-v1:' + pair + ':' + record['code_hash']).encode()).hexdigest()
    return dict(version=version, issued_at=record['issued_at'])


def cancellation(current, body, receipt):
    import re
    if (set(body) != {'first','second','purpose','action','other_event','revision','confirm_cancel','code_version'}
            or body['confirm_cancel'] is not True or type(body['revision']) is not int
            or not isinstance(body['code_version'], str)
            or not re.fullmatch('[0-9a-f]{64}', body['code_version'])):
        fail('GUEST_LINK_INVALID')
    if not current or current['decision'] != 'grant' or current['revision'] != body['revision']:
        fail('GUEST_LINK_CONFLICT', Conflict)
    if receipt and not hmac.compare_digest(receipt['version'],body['code_version']):
        fail('GUEST_LINK_CONFLICT', Conflict)
    return receipt is not None


def require_cancelled(changed):
    if not changed:
        fail('GUEST_LINK_CONFLICT', Conflict)
