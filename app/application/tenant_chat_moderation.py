"""Consented report snapshots, bounded reviewer grants, and independent appeals."""
import hashlib
import json
from datetime import datetime, timedelta

from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member, require_tenant_owner
from app.domain import tenant_chat as chat, tenant_chat_moderation as rules
from app.domain.errors import Conflict, Forbidden, InvalidInput, NotFound
from app.domain.tenants import require_active
from app.domain.values import new_id, now

SUMMARY_FIELDS = ('id', 'room_id', 'message_id', 'state', 'revision', 'reason_code', 'created_at',
                  'decision_reason_code', 'decision_reason', 'decided_at', 'appealed_at')


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _member(tx, user, tid):
    tenant = require_tenant_member(tx, user, tid, lock=True)
    require_active(tenant)
    return tenant


def _participant(tx, user, tid, rid):
    tenant = _member(tx, user, tid)
    chat.found(persistence.tenant_chat.room(tx, tid, rid, user['id']))
    return tenant


def _context(tx, user, tid, owner=False):
    tenant = require_tenant_owner(tx, user, tid, lock=True) if owner else _member(tx, user, tid)
    require_active(tenant)
    ownership = persistence.tenants.lock_owner(tx, tid)
    return {'role': tenant['role'], 'ownership': ownership, 'at': now(),
            'stamp': persistence.tenants.membership_stamp(tx, tid, user['id']),
            'owner_stamp': persistence.tenants.membership_stamp(tx, tid, ownership['user_id'])}


def _summary(row, consent=None, *, reviewer=False):
    result = {key: row[key] for key in SUMMARY_FIELDS}
    if reviewer:
        # A queue contains no raw report, decision, or appeal reason.
        result['decision_reason'] = None
    if consent:
        result.update(consent=consent, initial_consent_version=row['consent_version'])
    return result


def _message(tx, tid, rid, mid):
    row = persistence.tenant_chat.message(tx, tid, rid, mid)
    if row is None:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    return row


def _consent(tx, row):
    saved = persistence.tenant_chat.latest_consent(tx, row['tenant_id'], row['id'])
    version = saved['version'] if saved else row['consent_version']
    return {'version': version, 'consented_at': saved['created_at'] if saved else row['consented_at'],
            'revision': saved['result_revision'] if saved else 1, 'delegation_allowed': version == rules.POLICY_VERSION}


def _appeal_scope(tx, row):
    store, tid = persistence.tenant_chat, row['tenant_id']
    action = store.latest_appeal(tx, tid, row['id'])
    if not action:
        return None, None
    saved = store.latest_consent(tx, tid, row['id'], 'appeal', action['result_revision'])
    version = saved['version'] if saved else rules.LEGACY_POLICY_VERSION
    return action, {'version': version, 'consented_at': saved['created_at'] if saved else action['created_at'],
                    'revision': saved['result_revision'] if saved else action['result_revision'],
                    'appeal_revision': action['result_revision'], 'delegation_allowed': version == rules.POLICY_VERSION}


def _eligible_grants(tx, tid, context, **filters):
    return persistence.tenant_chat.eligible_reviewer_grants(tx, tid, context['ownership'],
        context['owner_stamp'], context['at'], **filters)


def _grant_view(grant, at, active_ids):
    status = ('revoked' if grant['revoked_at'] else 'expired' if grant['expires_at'] <= at
              else 'active' if grant['id'] in active_ids else 'invalidated')
    return {**{key: grant[key] for key in ('id', 'report_id', 'reviewer_id', 'scope', 'created_at',
                                          'expires_at', 'revoked_at', 'result_revision')},
            'status': status, 'can_revoke': not bool(grant['revoked_at']),
            'scope_notice': 'reported_message_snapshot_only', 'attachments_shared': False,
            'room_access_granted': False}


def _review_access(tx, user, row, context):
    if context['role'] == 'owner':
        return {'role': 'owner', 'grant': None}
    grants = _eligible_grants(tx, row['tenant_id'], context, report_id=row['id'], reviewer_id=user['id'])
    if not grants:
        raise NotFound('CHAT_REPORT_NOT_FOUND')
    return {'role': 'reviewer', 'grant': grants[0]}


def _conflict(tx, user, row, appeal_action=None):
    if user['id'] in (row['author_id'], row['reporter_id']):
        return 'CHAT_REVIEWER_CONFLICT_OF_INTEREST'
    if appeal_action and user['id'] in persistence.tenant_chat.prior_decision_actors(
            tx, row['tenant_id'], row['id'], appeal_action['result_revision']):
        return 'CHAT_APPEAL_INDEPENDENT_REVIEW_REQUIRED'
    return None


def _access_view(tx, user, row, message, context, access):
    appeal_action, _ = _appeal_scope(tx, row)
    conflict = _conflict(tx, user, row, appeal_action if row['state'] == 'appealed' else None)
    grant = access['grant']
    if grant and grant['scope'] == 'appeal' and row['state'] != 'appealed':
        conflict = 'CHAT_APPEAL_REVIEW_CLOSED'
    allowed = []
    if not conflict:
        for action in rules.DECISIONS:
            try:
                rules.require_decision(row, message, action)
            except Conflict:
                continue
            allowed.append(action)
    return {'role': access['role'], 'scope': 'reported_message_snapshot_only', 'allowed_actions': allowed,
            'decision_block': conflict,
            'grant': _grant_view(grant, context['at'], {grant['id']}) if grant else None,
            'can_manage_reviewers': access['role'] == 'owner', 'room_access_granted': False,
            'attachments_shared': False}


def policy(tx, user, tid):
    _member(tx, user, tid)
    return rules.policy_offer()


def report_message(tx, user, tid, rid, mid, body):
    _participant(tx, user, tid, rid)
    key, (code, reason), version = rules.report_fields(body)
    store = persistence.tenant_chat
    fingerprint = _hash([rid, mid, code, reason, version])
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    existing = store.report_by_key(tx, tid, user['id'], key)
    if existing:
        chat.same((existing['request_hash'], existing['reporter_stamp']), (fingerprint, stamp))
        return {'report': _summary(existing, _consent(tx, existing))}
    message = _message(tx, tid, rid, mid)
    if message['hidden']:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    if store.report_by_message(tx, tid, mid, user['id'], stamp):
        raise Conflict('CHAT_REPORT_EXISTS')
    at = now()
    row = dict(id=new_id(), tenant_id=tid, room_id=rid, message_id=mid, reporter_id=user['id'],
               reporter_stamp=stamp, author_id=message['author_id'], body_snapshot=message['body'],
               message_created_at=message['created_at'], reason_code=code, reason=reason,
               consent_version=version, consented_at=at, created_at=at,
               request_key=key, request_hash=fingerprint, state='pending', revision=1,
               decision_reason_code=None, decision_reason=None, decided_at=None, decided_by=None,
               appeal_reason=None, appealed_at=None)
    store.add_report(tx, row)
    write_audit(tx, user, None, 'tenant_chat_reported', {
        'tenant_id': tid, 'room_id': rid, 'message_id': mid, 'report_id': row['id'],
        'reason_code': code, 'consent_version': version,
    })
    return {'report': _summary(row, _consent(tx, row))}


def queue(tx, user, tid, offset=0, limit=30, status='pending'):
    context = _context(tx, user, tid)
    if status and status not in rules.STATUSES:
        raise InvalidInput('CHAT_REPORT_STATUS_INVALID')
    owner = context['role'] == 'owner'
    if owner:
        rows = persistence.tenant_chat.reports(tx, tid, offset, limit + 1, status)
    else:
        rows = persistence.tenant_chat.reviewer_reports(tx, tid, user['id'], context['ownership'],
            context['owner_stamp'], context['at'], offset, limit + 1, status)
    summaries = []
    for row in rows[:limit]:
        summary = _summary(row, _consent(tx, row), reviewer=not owner)
        if not owner:
            grant = _eligible_grants(tx, tid, context, report_id=row['id'], reviewer_id=user['id'])[0]
            summary.update(reviewer_scope=grant['scope'], expires_at=grant['expires_at'])
        summaries.append(summary)
    return {'reports': summaries,
            'has_more': len(rows) > limit, 'reviewer_role': 'owner' if owner else 'reviewer',
            'scope': 'reported_message_snapshots_only', 'policy': rules.policy_offer()}


def own_reports(tx, user, tid, rid, offset=0, limit=30):
    _participant(tx, user, tid, rid)
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    rows = persistence.tenant_chat.reports(tx, tid, offset, limit + 1, rid=rid,
                                         reporter_id=user['id'], stamp=stamp)
    return {'reports': [_summary(row, _consent(tx, row)) for row in rows[:limit]],
            'has_more': len(rows) > limit, 'policy': rules.policy_offer()}


def _history_view(history, owner, grant, consent):
    result = []
    for action in history:
        shared = owner or (action['action'] != 'appeal' and action.get('reviewer_shared') and
                           action.get('consent_revision') == consent['revision'])
        item = {key: action[key] for key in ('action', 'reason_code', 'created_at', 'result_state', 'result_revision')}
        item.update(reason=action['reason'] if shared else None, reason_shared=bool(shared))
        result.append(item)
    return result


def _delegation_state(tx, row, context, consent, appeal_action, appeal_consent):
    grants = _eligible_grants(tx, row['tenant_id'], context, report_id=row['id'])
    blockers = []
    if not consent['delegation_allowed']:
        blockers.append('CHAT_REVIEWER_CONSENT_REQUIRED')
    if row['state'] == 'appealed' and (not appeal_consent or not appeal_consent['delegation_allowed']):
        blockers.append('CHAT_APPEAL_CONSENT_REQUIRED')
    if grants:
        blockers.append('CHAT_REVIEWER_GRANT_EXISTS')
    return {'can_assign': not blockers, 'assignment_blocks': blockers,
            'required_scope': 'appeal' if row['state'] == 'appealed' else 'report',
            'appeal_consent': appeal_consent,
            'active_grants': [_grant_view(grant, context['at'], {grant['id']}) for grant in grants],
            'limits': rules.policy_offer()['delegation']}


def report_detail(tx, user, tid, ident):
    context = _context(tx, user, tid)
    store = persistence.tenant_chat
    row = rules.found(store.report(tx, tid, ident))
    access = _review_access(tx, user, row, context)
    message = _message(tx, tid, row['room_id'], row['message_id'])
    consent = _consent(tx, row)
    appeal_action, appeal_consent = _appeal_scope(tx, row)
    owner = access['role'] == 'owner'
    history = _history_view(store.moderation_history(tx, tid, ident, 100), owner, access['grant'], consent)
    summary = _summary(row, consent, reviewer=not owner)
    if not owner:
        latest_decision = next((item for item in history if item['action'] != 'appeal'), None)
        summary['decision_reason'] = latest_decision['reason'] if latest_decision else None
    # A reporter's renewed consent cannot disclose the author's old appeal.
    appeal_shared = owner or bool(access['grant'] and access['grant']['scope'] == 'appeal')
    write_audit(tx, user, None, 'tenant_chat_report_viewed', {
        'tenant_id': tid, 'report_id': ident, 'reviewer_role': access['role'],
        'grant_id': access['grant']['id'] if access['grant'] else None,
    })
    return {
        'report': {**summary, 'reporter_id': row['reporter_id'], 'reason': row['reason'],
                   'consent_version': consent['version'], 'consented_at': consent['consented_at'],
                   'appeal_reason': row['appeal_reason'] if appeal_shared else None,
                   'appeal_reason_shared': appeal_shared and bool(row['appeal_reason'])},
        'message_snapshot': {'id': row['message_id'], 'author_id': row['author_id'],
                             'body': row['body_snapshot'], 'created_at': row['message_created_at']},
        'visibility': {'hidden': message['hidden'], 'revision': message['visibility_revision'],
                       'controlled_by_report': message['moderation_report_id'] == ident},
        'access': _access_view(tx, user, row, message, context, access),
        'delegation': _delegation_state(tx, row, context, consent, appeal_action, appeal_consent) if owner else None,
        'history': history, 'history_limit': 100, 'policy': rules.consent_policy(consent['version']),
    }


def report_access(tx, user, tid, ident):
    context = _context(tx, user, tid)
    row = rules.found(persistence.tenant_chat.report(tx, tid, ident))
    access = _review_access(tx, user, row, context)
    return {'role': access['role'], 'report_revision': row['revision'],
            'grant_id': access['grant']['id'] if access['grant'] else None,
            'expires_at': access['grant']['expires_at'] if access['grant'] else None}


def _result(action):
    return {'report_id': action['report_id'], 'state': action['result_state'],
            'revision': action['result_revision'], 'visibility_revision': action['result_visibility_revision'],
            'hidden': action['result_hidden']}


def _record_action(tx, user, row, key, fingerprint, action, reason_code, reason, state,
                   visibility_revision, hidden, room_revision, at, context, access, consent, appeal_revision=0):
    entry = dict(id=new_id(), tenant_id=row['tenant_id'], room_id=row['room_id'], message_id=row['message_id'],
                 report_id=row['id'], actor_id=user['id'], action=action, reason_code=reason_code, reason=reason,
                 created_at=at, request_key=key, request_hash=fingerprint, result_state=state,
                 result_revision=row['revision'] + 1, result_visibility_revision=visibility_revision,
                 result_hidden=hidden, room_revision=room_revision)
    store = persistence.tenant_chat
    store.add_moderation_action(tx, entry)
    store.add_moderation_action_access(tx, dict(action_id=entry['id'], tenant_id=row['tenant_id'],
        actor_stamp=context['stamp'], actor_role=access['role'], owner_revision=context['ownership']['revision'],
        grant_id=access['grant']['id'] if access['grant'] else None, consent_revision=consent['revision'],
        appeal_revision=appeal_revision, reviewer_shared=action != 'appeal' and consent['delegation_allowed']))
    write_audit(tx, user, None, 'tenant_chat_appealed' if action == 'appeal' else 'tenant_chat_moderated', {
        'tenant_id': row['tenant_id'], 'room_id': row['room_id'], 'message_id': row['message_id'],
        'report_id': row['id'], 'action': action, 'reason_code': reason_code,
        'revision': entry['result_revision'], 'visibility_revision': visibility_revision, 'hidden': hidden,
        'reviewer_role': access['role'], 'grant_id': access['grant']['id'] if access['grant'] else None,
    })
    return _result(entry)


def _replay_authority(tx, replay, context, access):
    saved = persistence.tenant_chat.moderation_action_access(tx, replay['tenant_id'], replay['id'])
    if not saved:
        # Old receipts retain owner-only replay, never becoming reviewer receipts.
        if access['role'] != 'owner':
            raise NotFound('CHAT_REPORT_NOT_FOUND')
        return
    if saved['actor_stamp'] != context['stamp'] or saved['actor_role'] != access['role']:
        raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
    if saved['owner_revision'] != context['ownership']['revision']:
        raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
    if access['role'] == 'reviewer' and saved['grant_id'] != access['grant']['id']:
        raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')


def decide(tx, user, tid, ident, body):
    context = _context(tx, user, tid)
    key, action, (code, reason), expected, expected_visibility = rules.decision_fields(body)
    store = persistence.tenant_chat
    row = rules.found(store.report(tx, tid, ident))
    access = _review_access(tx, user, row, context)
    fingerprint = _hash([ident, action, code, reason, expected, expected_visibility])
    replay = store.moderation_action(tx, tid, user['id'], key)
    if replay:
        chat.same(replay['request_hash'], fingerprint)
        _replay_authority(tx, replay, context, access)
        return _result(replay)
    message = _message(tx, tid, row['room_id'], row['message_id'])
    rules.unchanged(row, message, expected, expected_visibility)
    access_view = _access_view(tx, user, row, message, context, access)
    if access_view['decision_block']:
        raise Forbidden(access_view['decision_block'])
    rules.require_decision(row, message, action)
    at = context['at']
    state = {'hide': 'hidden', 'dismiss': 'dismissed', 'restore': 'restored', 'uphold': 'hidden'}[action]
    hidden, visibility_revision, room_revision = message['hidden'], message['visibility_revision'], None
    if action != 'dismiss':
        hidden = action != 'restore'
        result = store.set_visibility(tx, tid, row['room_id'], row['message_id'], ident,
                                      expected_visibility, hidden, at)
        if result is None:
            raise Conflict('CHAT_MODERATION_CONFLICT')
        visibility_revision, room_revision = result
    changed = store.update_report(tx, tid, ident, expected, dict(state=state, decision_reason_code=code,
                                   decision_reason=reason, decided_at=at, decided_by=user['id']))
    if not changed:
        raise Conflict('CHAT_MODERATION_CONFLICT')
    appeal_action, _ = _appeal_scope(tx, row)
    return _record_action(tx, user, row, key, fingerprint, action, code, reason, state,
                          visibility_revision, hidden, room_revision, at, context, access, _consent(tx, row),
                          appeal_action['result_revision'] if row['state'] == 'appealed' and appeal_action else 0)


def _author_can_change_consent(tx, row, appeal_action, stamp):
    if not appeal_action:
        return False
    saved = persistence.tenant_chat.latest_consent(tx, row['tenant_id'], row['id'], 'appeal', appeal_action['result_revision'])
    if saved:
        return saved['actor_stamp'] == stamp
    authority = persistence.tenant_chat.moderation_action_access(tx, row['tenant_id'], appeal_action['id'])
    # Legacy appeals have no stamp receipt; a later join cannot claim them.
    return authority['actor_stamp'] == stamp if authority else bool(stamp and stamp <= appeal_action['created_at'])


def author_status(tx, user, tid, rid, mid):
    _participant(tx, user, tid, rid)
    message = _message(tx, tid, rid, mid)
    if message['author_id'] != user['id']:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    row = persistence.tenant_chat.report(tx, tid, message['moderation_report_id']) if message['moderation_report_id'] else None
    appeal_action, appeal_consent = _appeal_scope(tx, row) if row else (None, None)
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    return {'hidden': message['hidden'], 'visibility_revision': message['visibility_revision'],
            'report': _summary(row) if row else None,
            'can_appeal': bool(row and row['state'] == 'hidden' and message['hidden']),
            'appeal_consent': appeal_consent,
            'can_change_appeal_consent': bool(row and _author_can_change_consent(tx, row, appeal_action, stamp)),
            'report_allows_delegation': bool(row and _consent(tx, row)['delegation_allowed']),
            'policy': rules.policy_offer()}


def appeal(tx, user, tid, rid, mid, body):
    _participant(tx, user, tid, rid)
    context = _context(tx, user, tid)
    key, reason, expected, expected_visibility, version = rules.appeal_fields(body)
    store = persistence.tenant_chat
    message = _message(tx, tid, rid, mid)
    if message['author_id'] != user['id'] or not message['moderation_report_id']:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    row = rules.found(store.report(tx, tid, message['moderation_report_id']))
    fingerprint_parts = [row['id'], 'appeal', reason, expected, expected_visibility]
    if {'consent', 'consent_version'} & set(body):
        fingerprint_parts.append(version)
    fingerprint = _hash(fingerprint_parts)
    replay = store.moderation_action(tx, tid, user['id'], key)
    if replay:
        chat.same(replay['request_hash'], fingerprint)
        saved = store.moderation_action_access(tx, tid, replay['id'])
        if saved and saved['actor_stamp'] != context['stamp']:
            raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
        if not saved and context['stamp'] > replay['created_at']:
            raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
        return _result(replay)
    rules.unchanged(row, message, expected, expected_visibility)
    if not message['hidden'] or row['state'] != 'hidden':
        raise Conflict('CHAT_MODERATION_STATE')
    at = context['at']
    if not store.update_report(tx, tid, row['id'], expected, dict(state='appealed', appeal_reason=reason, appealed_at=at)):
        raise Conflict('CHAT_MODERATION_CONFLICT')
    result = _record_action(tx, user, row, key, fingerprint, 'appeal', 'appeal', reason, 'appealed',
        message['visibility_revision'], True, None, at, context, {'role': 'author', 'grant': None},
        _consent(tx, row), row['revision'] + 1)
    store.add_moderation_consent(tx, dict(id=new_id(), tenant_id=tid, report_id=row['id'], kind='appeal',
        appeal_revision=result['revision'], actor_id=user['id'], actor_stamp=context['stamp'], version=version,
        created_at=at, request_key=key, request_hash=_hash(['appeal_initial_consent', fingerprint]),
        result_revision=result['revision']))
    write_audit(tx, user, None, 'tenant_chat_appeal_consent_recorded', {
        'tenant_id': tid, 'report_id': row['id'], 'consent_version': version, 'revision': result['revision'],
    })
    return result


def change_consent(tx, user, tid, rid, ident, body):
    _participant(tx, user, tid, rid)
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    row = rules.found(persistence.tenant_chat.report(tx, tid, ident))
    if row['room_id'] != rid or row['reporter_id'] != user['id'] or row['reporter_stamp'] != stamp:
        raise NotFound('CHAT_REPORT_NOT_FOUND')
    return _change_consent(tx, user, row, body, stamp, 'report', 0)


def author_appeal_scopes(tx, user, tid, rid, mid, offset=0, limit=30):
    _participant(tx, user, tid, rid)
    message = _message(tx, tid, rid, mid)
    if message['author_id'] != user['id']:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    rows = persistence.tenant_chat.author_appeal_reports(tx, tid, rid, mid, user['id'], offset, limit + 1)
    scopes = []
    for row in rows[:limit]:
        action, consent = _appeal_scope(tx, row)
        scopes.append({'report_id': row['id'], 'revision': row['revision'], 'state': row['state'],
                       'appealed_at': row['appealed_at'], 'consent': consent,
                       'can_change': _author_can_change_consent(tx, row, action, stamp)})
    return {'appeals': scopes, 'has_more': len(rows) > limit, 'policy': rules.policy_offer()}


def change_appeal_consent(tx, user, tid, rid, mid, body, report_id=None):
    _participant(tx, user, tid, rid)
    message = _message(tx, tid, rid, mid)
    ident = report_id or message['moderation_report_id']
    if message['author_id'] != user['id'] or not ident:
        raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    row = rules.found(persistence.tenant_chat.report(tx, tid, ident))
    if row['message_id'] != mid or row['room_id'] != rid or row['author_id'] != user['id']:
        raise NotFound('CHAT_REPORT_NOT_FOUND')
    appeal_action, _ = _appeal_scope(tx, row)
    stamp = persistence.tenants.membership_stamp(tx, tid, user['id'])
    if not _author_can_change_consent(tx, row, appeal_action, stamp):
        raise NotFound('CHAT_REPORT_NOT_FOUND')
    return _change_consent(tx, user, row, body, stamp, 'appeal', appeal_action['result_revision'])


def _change_consent(tx, user, row, body, stamp, kind, appeal_revision):
    key, version, expected = rules.consent_fields(body)
    tid, store = row['tenant_id'], persistence.tenant_chat
    fingerprint = _hash([row['id'], kind, appeal_revision, version, expected])
    replay = store.consent_by_key(tx, tid, user['id'], key)
    if replay:
        chat.same((replay['request_hash'], replay['actor_stamp']), (fingerprint, stamp))
        return {'report_id': row['id'], 'revision': replay['result_revision'], 'consent_version': replay['version']}
    if not store.update_report(tx, tid, row['id'], expected, {}):
        raise Conflict('CHAT_MODERATION_CONFLICT')
    store.add_moderation_consent(tx, dict(id=new_id(), tenant_id=tid, report_id=row['id'], kind=kind,
        appeal_revision=appeal_revision, actor_id=user['id'], actor_stamp=stamp, version=version,
        created_at=now(), request_key=key, request_hash=fingerprint, result_revision=expected + 1))
    write_audit(tx, user, None, 'tenant_chat_consent_changed', {
        'tenant_id': tid, 'report_id': row['id'], 'kind': kind, 'consent_version': version, 'revision': expected + 1,
    })
    return {'report_id': row['id'], 'revision': expected + 1, 'consent_version': version}


def reviewer_candidates(tx, user, tid, ident, offset=0, limit=100):
    _context(tx, user, tid, owner=True)
    row = rules.found(persistence.tenant_chat.report(tx, tid, ident))
    excluded = {row['author_id'], row['reporter_id'], user['id']}
    appeal_action, _ = _appeal_scope(tx, row)
    if row['state'] == 'appealed' and appeal_action:
        excluded.update(persistence.tenant_chat.prior_decision_actors(tx, tid, ident, appeal_action['result_revision']))
    eligible = [dict(member) for member in persistence.tenants.members(tx, tid) if member['user_id'] not in excluded]
    return {'reviewers': eligible[offset:offset + limit], 'has_more': len(eligible) > offset + limit,
            'report_revision': row['revision'], 'scope': 'appeal' if row['state'] == 'appealed' else 'report'}


def reviewer_grants(tx, user, tid, ident, offset=0, limit=30):
    context = _context(tx, user, tid, owner=True)
    row = rules.found(persistence.tenant_chat.report(tx, tid, ident))
    active_ids = {grant['id'] for grant in _eligible_grants(tx, tid, context, report_id=ident)}
    rows = persistence.tenant_chat.reviewer_grant_history(tx, tid, ident, offset, limit + 1)
    return {'grants': [_grant_view(grant, context['at'], active_ids) for grant in rows[:limit]],
            'has_more': len(rows) > limit, 'report_revision': row['revision']}


def assign_reviewer(tx, user, tid, ident, body):
    context = _context(tx, user, tid, owner=True)
    key, reviewer_id, scope, duration, expected = rules.delegation_fields(body)
    store = persistence.tenant_chat
    row = rules.found(store.report(tx, tid, ident))
    fingerprint = _hash([ident, reviewer_id, scope, duration, expected])
    replay = store.reviewer_grant_by_key(tx, tid, user['id'], key)
    if replay:
        chat.same(replay['request_hash'], fingerprint)
        if replay['owner_revision'] != context['ownership']['revision'] or replay['grantor_stamp'] != context['stamp']:
            raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
        active_ids = {grant['id'] for grant in _eligible_grants(tx, tid, context, report_id=ident)}
        return {'grant': _grant_view(replay, context['at'], active_ids), 'revision': replay['result_revision']}
    if row['revision'] != expected:
        raise Conflict('CHAT_MODERATION_CONFLICT')
    consent = _consent(tx, row)
    if not consent['delegation_allowed']:
        raise Conflict('CHAT_REVIEWER_CONSENT_REQUIRED')
    appeal_action, appeal_consent = _appeal_scope(tx, row)
    if (scope == 'appeal') != (row['state'] == 'appealed'):
        raise Conflict('CHAT_REVIEWER_SCOPE_CHANGED')
    if scope == 'appeal' and (not appeal_action or not appeal_consent['delegation_allowed']):
        raise Conflict('CHAT_APPEAL_CONSENT_REQUIRED')
    require_tenant_member(tx, {'id': reviewer_id}, tid)
    if reviewer_id == user['id']:
        raise Conflict('CHAT_REVIEWER_SELF_ASSIGNMENT')
    conflict = _conflict(tx, {'id': reviewer_id}, row, appeal_action if scope == 'appeal' else None)
    if conflict:
        raise Conflict(conflict)
    if _eligible_grants(tx, tid, context, report_id=ident):
        raise Conflict('CHAT_REVIEWER_GRANT_EXISTS')
    at = context['at']
    grant = dict(id=new_id(), tenant_id=tid, report_id=ident, scope=scope, reviewer_id=reviewer_id,
        reviewer_stamp=persistence.tenants.membership_stamp(tx, tid, reviewer_id), granted_by=user['id'],
        grantor_stamp=context['stamp'], owner_revision=context['ownership']['revision'], consent_revision=consent['revision'],
        appeal_revision=appeal_action['result_revision'] if scope == 'appeal' else 0,
        appeal_consent_revision=appeal_consent['revision'] if scope == 'appeal' else 0,
        created_at=at, expires_at=(datetime.fromisoformat(at) + timedelta(minutes=duration)).isoformat(),
        request_key=key, request_hash=fingerprint, result_revision=expected + 1, revoked_at=None, revoked_by=None,
        revoked_by_stamp=None, revoked_owner_revision=None, revoke_request_key=None, revoke_request_hash=None,
        revoke_result_revision=None)
    if not store.update_report(tx, tid, ident, expected, {}):
        raise Conflict('CHAT_MODERATION_CONFLICT')
    store.add_reviewer_grant(tx, grant)
    write_audit(tx, user, None, 'tenant_chat_reviewer_assigned', {
        'tenant_id': tid, 'report_id': ident, 'grant_id': grant['id'], 'reviewer_id': reviewer_id,
        'scope': scope, 'expires_at': grant['expires_at'], 'revision': expected + 1,
    })
    return {'grant': _grant_view(grant, at, {grant['id']}), 'revision': expected + 1}


def revoke_reviewer(tx, user, tid, ident, grant_id, body):
    context = _context(tx, user, tid, owner=True)
    key, expected = rules.revocation_fields(body)
    store = persistence.tenant_chat
    row = rules.found(store.report(tx, tid, ident))
    grant = store.reviewer_grant(tx, tid, grant_id)
    if not grant or grant['report_id'] != ident:
        raise NotFound('CHAT_REVIEWER_GRANT_NOT_FOUND')
    fingerprint = _hash([ident, grant_id, 'revoke', expected])
    replay = store.reviewer_grant_by_key(tx, tid, user['id'], key, revoke=True)
    if replay:
        chat.same(replay['revoke_request_hash'], fingerprint)
        if replay['revoked_owner_revision'] != context['ownership']['revision'] or replay['revoked_by_stamp'] != context['stamp']:
            raise Conflict('CHAT_REVIEWER_AUTHORITY_CHANGED')
        return {'grant': _grant_view(replay, context['at'], set()), 'revision': replay['revoke_result_revision']}
    if row['revision'] != expected:
        raise Conflict('CHAT_MODERATION_CONFLICT')
    if grant['revoked_at']:
        raise Conflict('CHAT_REVIEWER_GRANT_REVOKED')
    if not store.update_report(tx, tid, ident, expected, {}):
        raise Conflict('CHAT_MODERATION_CONFLICT')
    values = dict(revoked_at=context['at'], revoked_by=user['id'], revoked_by_stamp=context['stamp'],
        revoked_owner_revision=context['ownership']['revision'], revoke_request_key=key,
        revoke_request_hash=fingerprint, revoke_result_revision=expected + 1)
    if not store.revoke_reviewer_grant(tx, tid, grant_id, values):
        raise Conflict('CHAT_MODERATION_CONFLICT')
    write_audit(tx, user, None, 'tenant_chat_reviewer_revoked', {
        'tenant_id': tid, 'report_id': ident, 'grant_id': grant_id, 'revision': expected + 1,
    })
    return {'grant': _grant_view({**grant, **values}, context['at'], set()), 'revision': expected + 1}
