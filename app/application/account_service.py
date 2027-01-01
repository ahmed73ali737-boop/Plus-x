"""Account use cases: login sessions, passwords, phone principals, user status,
preferences and the in-app inbox. Phone input never proves ownership.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app.application.access import require_scope
from app.domain.errors import Conflict, fail
from app.application.audit_service import AuditedDenial, new_id, write_audit
from app.application.phone_accounts import bind_phone, find_by_phone, public_user
from app.application.ports import is_conflict, persistence
from app.core.security import (
    digest,
    hash_password,
    new_csrf_token,
    new_session_token,
    verify_password,
)
from app.domain import DomainError, Forbidden, NotFound, Unauthenticated, now, text
from app.domain.accounts import (
    PREFERENCE_DEFAULTS,
    SESSION_MAX_SECONDS,
    check_password_change,
    check_preferences,
    platform_status,
    require_credentials,
    require_active_target_account,
    require_known_user,
    require_notification,
    require_organizer_reset_scope,
    require_platform,
    require_reset_authority,
    require_reset_target,
    site_user_status,
)
from app.domain.sites import require_platform_or_organizer


def open_session(tx, user, idle_seconds=SESSION_MAX_SECONDS) -> tuple[str, dict]:
    """Create a login session; returns (cookie token, response body)."""
    token, csrf = new_session_token(), new_csrf_token()
    issued = datetime.now(timezone.utc)
    absolute = (issued + timedelta(seconds=SESSION_MAX_SECONDS)).isoformat()
    session = {
        'token_hash': digest(token), 'user_id': user['id'], 'csrf': csrf,
        'expires_at': (issued + timedelta(seconds=idle_seconds)).isoformat(),
        'absolute_expires_at': absolute,
        'idle_timeout_seconds': idle_seconds,
    }
    require_credentials(persistence.identity.add_session(tx, session, user['password_hash']))
    write_audit(tx, user, user['scope_id'], 'login')
    return token, current_account(tx, user, session)


def authenticate(tx, body: dict, dummy_hash: str):
    """Phone or legacy e-mail login; constant work whether or not the user exists."""
    if body.get('phone'):
        try:
            user = find_by_phone(tx, body.get('phone'))
        except DomainError:
            user = None
    else:
        email = text(body.get('email'), 200).lower()
        # Retain existing email accounts; internal tel principals are not emails.
        matches = [] if email.startswith('tel:') else persistence.identity.users_with_email(tx, email)
        user = matches[0] if len(matches) == 1 else None
    valid = verify_password(body.get('password'), user['password_hash'] if user else dummy_hash)
    if not user or not valid or not user['active']:
        raise AuditedDenial('INVALID_CREDENTIALS', Unauthenticated, action='login_failed')
    return user


def current_account(tx, user, session) -> dict:
    result = {'user': public_user(tx, user), 'csrf': session['csrf']}
    if session.get('idle_timeout_seconds') and session['idle_timeout_seconds'] < SESSION_MAX_SECONDS:
        result['idle_timeout_seconds'] = session['idle_timeout_seconds']
    return result


def record_session_activity(tx, session) -> None:
    seconds = session.get('idle_timeout_seconds')
    if seconds is None or seconds == SESSION_MAX_SECONDS:
        return
    at = datetime.now(timezone.utc)
    deadline = min(session['absolute_expires_at'], (at + timedelta(seconds=seconds)).isoformat())
    if not persistence.identity.extend_live_session(tx, session['token_hash'], at.isoformat(), deadline):
        raise Unauthenticated('LOGIN_REQUIRED')


def logout(tx, user, session) -> None:
    persistence.identity.delete_session(tx, session['token_hash'])
    write_audit(tx, user, user['scope_id'], 'logout')


def session_summary(tx, user, session) -> dict:
    """Owner-only session summary, never session hashes or CSRF secrets."""
    return {
        'active_count': persistence.identity.active_session_count(tx, user['id']),
        'current_expires_at': session['expires_at'],
        'absolute_timeout_seconds': SESSION_MAX_SECONDS,
        'idle_timeout_seconds': session.get('idle_timeout_seconds') or SESSION_MAX_SECONDS,
        'absolute_expires_at': session.get('absolute_expires_at') or session['expires_at'],
        'device_inventory_available': False,
    }


def revoke_other_sessions(tx, user, current_session) -> int:
    revoked = persistence.identity.delete_other_sessions(tx, user['id'], current_session['token_hash'])
    if revoked:
        write_audit(tx, user, user['scope_id'], 'sessions_revoked_others', {'revoked_count': revoked})
    return revoked


def revoke_all_sessions(tx, user) -> int:
    revoked = persistence.identity.delete_sessions_of(tx, user['id'])
    write_audit(tx, user, user['scope_id'], 'sessions_revoked_all', {'revoked_count': revoked})
    return revoked


def change_password(tx, user, body: dict) -> None:
    require_credentials(verify_password(body.get('current'), user['password_hash']))
    check_password_change(body)
    hashed = hash_password(body.get('password'))
    require_credentials(persistence.identity.change_password(tx, user['id'], user['password_hash'], hashed))
    persistence.identity.delete_sessions_of(tx, user['id'])
    write_audit(tx, user, user['scope_id'], 'password_changed')


def add_phone_login(tx, user, phone: str, current_password) -> None:
    require_credentials(verify_password(current_password, user['password_hash']))
    bind_phone(tx, user['id'], phone)
    # A new login identifier ends other sessions, including this one.
    persistence.identity.delete_sessions_of(tx, user['id'])
    write_audit(tx, user, user['scope_id'], 'phone_login_added')


def admin_reset_password(tx, actor, user_id: str, identity_checked) -> dict:
    try:
        require_reset_authority(actor)
        snapshot = require_known_user(persistence.identity.user(tx, user_id))
        if actor['role'] != 'platform':
            require_organizer_reset_scope(snapshot)
            require_scope(tx, actor, snapshot['scope_id'])
        target = require_known_user(persistence.identity.user(tx, user_id, for_update=True))
        if actor['role'] != 'platform':
            # Refuse scope drift rather than taking another owner's lock while
            # already holding the target identity row.
            if target['scope_id'] != snapshot['scope_id']:
                raise AuditedDenial('FORBIDDEN_SCOPE', Forbidden,
                                    action='admin_password_reset_denied', user=actor)
            require_organizer_reset_scope(target)
            require_scope(tx, actor, target['scope_id'])
    except (Forbidden, NotFound, AuditedDenial):
        if actor['role'] == 'platform':
            raise
        # Keep unavailable targets indistinguishable. The denial writer commits
        # after rollback and only receives the authenticated actor and fixed code.
        raise AuditedDenial('FORBIDDEN_SCOPE', Forbidden, action='admin_password_reset_denied', user=actor) from None
    require_reset_target(actor, target)
    if identity_checked is not True:
        raise DomainError('RECOVERY_IDENTITY_CHECK_REQUIRED')
    token = new_session_token()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    # Disable the previous password immediately without issuing a login credential.
    if not persistence.identity.issue_recovery(tx, user_id, hash_password(new_session_token()), digest(token), expires):
        raise Forbidden('RECOVERY_UNAVAILABLE')
    persistence.identity.cancel_account_setup(tx, user_id)
    persistence.identity.delete_sessions_of(tx, user_id)
    persistence.identity.add_notification(tx, {
        'id': new_id(), 'user_id': user_id, 'sender_id': actor['id'],
        'title': 'تنبيه أمني: إعادة تعيين كلمة المرور',
        'body': 'أصدر مسؤول مخوّل رابط استعادة لحسابك وأنهى جلساتك السابقة. إذا لم تطلب ذلك، تواصل مع إدارة المنصة.',
        'created_at': now(),
    })
    write_audit(tx, actor, target['scope_id'], 'admin_password_reset',
                {'target_user_id': user_id, 'staff_identity_check_acknowledged': True})
    return {'recovery_token': token, 'expires_at': expires}


def complete_recovery(tx, body):
    token = body.get('token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise Forbidden('RECOVERY_UNAVAILABLE')
    recovery_digest = digest(token)
    target = persistence.identity.recovery_target(tx, recovery_digest, now())
    if not target:
        raise Forbidden('RECOVERY_UNAVAILABLE')
    if body.get('confirmation') != body.get('password'):
        raise DomainError('PASSWORD_CONFIRMATION_MISMATCH')
    password_hash = hash_password(body.get('password'))
    if not persistence.identity.consume_recovery(tx, target['id'], recovery_digest, password_hash, now()):
        raise Forbidden('RECOVERY_UNAVAILABLE')
    persistence.identity.delete_sessions_of(tx, target['id'])
    write_audit(tx, target, target['scope_id'], 'account_recovery_completed')


def lookup_by_phone(tx, actor, phone) -> list[dict]:
    require_platform(actor)
    target = find_by_phone(tx, phone)
    return [{**public_user(tx, target), 'active': bool(target['active'])}] if target else []


def _deactivate(tx, user_id: str) -> None:
    persistence.identity.cancel_account_setup(tx, user_id)
    persistence.identity.delete_sessions_of(tx, user_id)


def set_account_status(tx, actor, user_id: str, active) -> None:
    require_platform(actor)
    platform_status(active, actor, user_id)
    target = require_known_user(persistence.identity.user(tx, user_id, for_update=True))
    persistence.identity.set_active(tx, user_id, active)
    if not active:
        _deactivate(tx, user_id)
    write_audit(tx, actor, target['scope_id'], 'user_status_changed', {'user_id': user_id, 'active': active})


def set_site_user_status(tx, actor, site_id: str, user_id: str, active) -> dict:
    require_scope(tx, actor, site_id)
    require_platform_or_organizer(actor)
    target = persistence.identity.user(tx, user_id, for_update=True)
    require_known_user(target if target and target['scope_id'] == site_id else None)
    active = platform_status(site_user_status(active), actor, user_id)
    # Changing login status affects the whole account, just like recovery.
    if actor['role'] == 'organizer':
        require_organizer_reset_scope(target)
    persistence.identity.set_active(tx, user_id, active)
    if not active:
        _deactivate(tx, user_id)
    write_audit(tx, actor, site_id, 'user_status_changed', {'user_id': user_id, 'active': active})
    return {'id': user_id, 'active': active, 'sessions_revoked': not active}


def preferences(tx, user) -> dict:
    return {**PREFERENCE_DEFAULTS, **(persistence.identity.preferences(tx, user['id']) or {})}


def save_preferences(tx, user, body: dict) -> dict:
    if 'report_library' in body:
        value = check_preferences(body)['report_library']
        expected = value['revision']
        library = dict(value, revision=expected + 1)
        if not persistence.identity.save_report_library(tx, user['id'], library, expected):
            fail('REPORT_LIBRARY_CONFLICT', Conflict)
        write_audit(tx, user, user['scope_id'], 'report_library_saved',
                    {'revision': expected + 1, 'count': len(library['items'])})
        return {'report_library': library}
    persistence.identity.save_preferences(tx, user['id'], body)
    return body


def inbox(tx, user) -> dict:
    return {'items': persistence.identity.inbox(tx, user['id']), 'channel': 'in_app'}


def mark_read(tx, user, notification_id: str) -> None:
    require_notification(persistence.identity.mark_read(tx, notification_id, user['id']))


def send_notification(tx, sender, body: dict) -> dict:
    require_platform(sender)
    if body.get('phone'):
        target = find_by_phone(tx, body['phone'])
    else:
        target = persistence.identity.user_with_exact_email(tx, text(body.get('email'), 200, True).lower())
    require_active_target_account(target)
    notification_id = new_id()
    persistence.identity.add_notification(tx, {
        'id': notification_id, 'user_id': target['id'], 'sender_id': sender['id'],
        'title': text(body.get('title'), 160, True), 'body': text(body.get('body'), 2000, True), 'created_at': now(),
    })
    write_audit(tx, sender, sender['scope_id'], 'notification_sent',
                {'notification_id': notification_id, 'recipient_id': target['id']})
    return {'id': notification_id, 'status': 'delivered_to_inbox', 'channel': 'in_app'}


__all__ = [
    'PREFERENCE_DEFAULTS', 'add_phone_login', 'admin_reset_password', 'authenticate', 'change_password',
    'check_preferences', 'current_account', 'inbox', 'logout', 'lookup_by_phone', 'mark_read', 'open_session',
    'preferences', 'revoke_all_sessions', 'save_preferences', 'send_notification', 'session_summary',
    'set_account_status', 'set_site_user_status', 'is_conflict',
]
