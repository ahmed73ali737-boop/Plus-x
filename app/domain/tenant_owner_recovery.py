"""Strict inputs and explicit, non-jurisdictional bounds for owner recovery."""
import hashlib
import json
import re
from datetime import datetime, timezone

from app.domain.errors import Conflict, InvalidInput

POLICY_VERSION = 'tenant-owner-recovery-v1'
CASE_LIFETIME_DAYS = 90
MIN_OBJECTION_HOURS = 24
MAX_OBJECTION_HOURS = 720
ACTIVE_STATES = ('collecting', 'notice_pending', 'objection_window')
STATES = (*ACTIVE_STATES, 'objected', 'cancelled', 'rejected', 'expired', 'invalidated', 'applied', 'applied_disputed')
REASONS = ('owner_unavailable', 'account_access_unresolved', 'authority_continuity')
OBJECTIONS = ('ownership_disputed', 'request_not_authorized', 'account_access_restored', 'other')
REJECTIONS = ('evidence_insufficient', 'policy_not_approved', 'notice_not_substantiated', 'conflict_of_interest', 'other')
POLICY = {
    'version': POLICY_VERSION, 'identity_verification': 'operator_attested_not_independently_verified',
    'password_recovery_changes_ownership': False, 'external_delivery_enabled': False,
    'minimum_independent_platform_actors': 3, 'case_lifetime_days': CASE_LIFETIME_DAYS,
    'objection_hours': {'minimum': MIN_OBJECTION_HOURS, 'maximum': MAX_OBJECTION_HOURS, 'default': None,
                        'meaning': 'technical_bounds_not_an_approved_jurisdictional_policy'},
    'notice': 'استعادة الحساب تعيد الدخول ولا تثبت ملكية المساحة أو تنقلها. هذا طلب مراجعة محلي لعضو قائم، '
              'ويستلزم قبول المرشح وإقرار أدلة وموافقة مستقلة وتنفيذًا من ثلاثة مسؤولين مستقلين على الأقل. '
              'تُسجل مراجع الأدلة دون جلبها أو التحقق من صحتها آليًا. تُحدد مهلة الاعتراض صراحةً وفق مرجع سياسة '
              'يقرّه المسؤولون؛ حدود النظام ليست حكمًا قانونيًا أو سياسة معتمدة بحد ذاتها. يُخطر المالك الحالي '
              'داخل الحساب، ويوقف اعتراضه الاستعادة. تسجيل الإشعار لا يثبت استلامه. تبقى العضويات والسجلات والالتزامات المالية محفوظة.',
}


def fail_if(condition, code, kind=InvalidInput):
    if condition:
        raise kind(code)


def fields(body, allowed):
    fail_if(not isinstance(body, dict) or set(body) - set(allowed), 'OWNER_RECOVERY_INPUT_INVALID')


def text(value, maximum=160):
    fail_if(not isinstance(value, str), 'OWNER_RECOVERY_REFERENCE_INVALID')
    value = value.strip()
    fail_if(not value or len(value) > maximum or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value),
            'OWNER_RECOVERY_REFERENCE_INVALID')
    return value


def reference(value):
    value = text(value)
    # References are labels, never fetched URLs, credentials, or uploaded files.
    fail_if('://' in value or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{2,159}', value), 'OWNER_RECOVERY_REFERENCE_INVALID')
    return value


def request_key(body):
    value = body.get('request_key')
    fail_if(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,80}', value), 'OWNER_RECOVERY_REQUEST_KEY_INVALID')
    return value


def revision(value):
    fail_if(type(value) is not int or not 1 <= value < 2147483647, 'OWNER_RECOVERY_REVISION_INVALID')
    return value


def acknowledged(body, *names):
    fail_if(any(body.get(name) is not True for name in names), 'OWNER_RECOVERY_ATTESTATION_REQUIRED')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def identity_stamp(user):
    return digest([user['id'], user['role'], user.get('scope_id'), user['password_hash'],
                   bool(user['active']), bool(user.get('must_change_password')), user.get('authority_epoch', 0)])


def create_fields(body):
    fields(body, {'request_key', 'successor_id', 'reason_code', 'claim_reference', 'notice_acknowledged', 'policy_version'})
    acknowledged(body, 'notice_acknowledged')
    fail_if(body.get('policy_version') != POLICY_VERSION or body.get('reason_code') not in REASONS, 'OWNER_RECOVERY_INPUT_INVALID')
    return {'request_key': request_key(body), 'successor_id': text(body.get('successor_id'), 64),
            'reason_code': body['reason_code'], 'claim_reference': reference(body.get('claim_reference'))}


def command_fields(body, extra=()):
    fields(body, {'request_key', 'expected_revision', *extra})
    return request_key(body), revision(body.get('expected_revision'))


def acceptance_fields(body):
    key, expected = command_fields(body, ('accept_ownership_responsibility', 'policy_version'))
    acknowledged(body, 'accept_ownership_responsibility')
    fail_if(body.get('policy_version') != POLICY_VERSION, 'OWNER_RECOVERY_ATTESTATION_REQUIRED')
    return key, expected


def evidence_fields(body):
    allowed = ('no_conflict_attested', 'operator_attested', 'references_not_verified_acknowledged',
               'identity_reference', 'authority_reference', 'account_recovery_status', 'account_recovery_reference',
               'policy_reference', 'objection_hours', 'policy_authority_attested')
    key, expected = command_fields(body, allowed)
    acknowledged(body, 'no_conflict_attested', 'operator_attested', 'references_not_verified_acknowledged', 'policy_authority_attested')
    hours = body.get('objection_hours')
    fail_if(type(hours) is not int or not MIN_OBJECTION_HOURS <= hours <= MAX_OBJECTION_HOURS, 'OWNER_RECOVERY_POLICY_DURATION_REQUIRED')
    status = body.get('account_recovery_status')
    fail_if(status not in ('attempted_unresolved', 'not_applicable_with_attested_basis'), 'OWNER_RECOVERY_ACCOUNT_ROUTE_REQUIRED')
    value = {name: reference(body.get(name)) for name in
             ('identity_reference', 'authority_reference', 'account_recovery_reference', 'policy_reference')}
    return key, expected, {**value, 'account_recovery_status': status, 'objection_hours': hours,
                            'verification': 'operator_attested_not_independently_verified'}


def approval_fields(body):
    key, expected = command_fields(body, ('evidence_id', 'evidence_digest', 'no_conflict_attested',
        'evidence_reviewed', 'policy_approved', 'references_not_verified_acknowledged'))
    acknowledged(body, 'no_conflict_attested', 'evidence_reviewed', 'policy_approved', 'references_not_verified_acknowledged')
    return key, expected, text(body.get('evidence_id'), 64), text(body.get('evidence_digest'), 64)


def notice_fields(body, at):
    key, expected = command_fields(body, ('no_conflict_attested', 'approval_id', 'notice_reference', 'notified_at',
        'approved_terms_provided_attested', 'delivery_not_verified_acknowledged'))
    acknowledged(body, 'no_conflict_attested', 'approved_terms_provided_attested', 'delivery_not_verified_acknowledged')
    raw = text(body.get('notified_at'), 64)
    try:
        instant = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        fail_if(instant.tzinfo is None, 'OWNER_RECOVERY_NOTICE_TIME_INVALID')
        normalized = instant.astimezone(timezone.utc).isoformat(timespec='microseconds')
    except ValueError:
        raise InvalidInput('OWNER_RECOVERY_NOTICE_TIME_INVALID') from None
    fail_if(instant > datetime.fromisoformat(at), 'OWNER_RECOVERY_NOTICE_TIME_INVALID')
    return key, expected, {'approval_id': text(body.get('approval_id'), 64),
                           'notice_reference': reference(body.get('notice_reference')), 'notified_at': normalized,
                           'verification': 'operator_attested_delivery_not_independently_verified'}


def window_fields(body):
    key, expected = command_fields(body, ('no_conflict_attested', 'approval_id', 'notice_source',
        'notice_id', 'notice_digest', 'notice_basis_approved', 'duration_policy_confirmed'))
    acknowledged(body, 'no_conflict_attested', 'notice_basis_approved', 'duration_policy_confirmed')
    source = body.get('notice_source')
    fail_if(source not in ('owner_acknowledged', 'operator_attested'), 'OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
    value = {'approval_id': text(body.get('approval_id'), 64), 'notice_source': source}
    if source == 'operator_attested':
        value.update(notice_id=text(body.get('notice_id'), 64), notice_digest=text(body.get('notice_digest'), 64))
    else:
        fail_if(body.get('notice_id') is not None or body.get('notice_digest') is not None, 'OWNER_RECOVERY_INPUT_INVALID')
    return key, expected, value


def objection_fields(body, *, acknowledge=False):
    # Current-owner protection cannot be defeated by a stale case revision.
    allowed = {'request_key', 'owner_revision', 'approval_id', 'notice_received_not_transfer_consent'} if acknowledge else {
        'request_key', 'owner_revision', 'reason_code', 'object_to_recovery'}
    fields(body, allowed)
    key, owner_revision = request_key(body), revision(body.get('owner_revision'))
    if acknowledge:
        acknowledged(body, 'notice_received_not_transfer_consent')
        return key, owner_revision, text(body.get('approval_id'), 64)
    acknowledged(body, 'object_to_recovery')
    fail_if(body.get('reason_code') not in OBJECTIONS, 'OWNER_RECOVERY_INPUT_INVALID')
    return key, owner_revision, body['reason_code']


def application_fields(body):
    key, expected = command_fields(body, ('no_conflict_attested', 'preview_token', 'confirm_ownership_change',
                                        'preserve_memberships_and_history'))
    acknowledged(body, 'no_conflict_attested', 'confirm_ownership_change', 'preserve_memberships_and_history')
    return key, expected, text(body.get('preview_token'), 64)


def require_revision(row, expected):
    fail_if(row['revision'] != expected, 'OWNER_RECOVERY_CONFLICT', Conflict)
