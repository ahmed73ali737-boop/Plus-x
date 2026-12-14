"""Versioned consent and bounded authority over one reported message snapshot."""
from app.domain.errors import Conflict, InvalidInput, NotFound
from app.domain.tenant_chat import key, text

LEGACY_POLICY_VERSION = 'reported-message-v1'
POLICY_VERSION = 'reported-message-v2'
CONSENT_VERSIONS = (LEGACY_POLICY_VERSION, POLICY_VERSION)
GRANT_MIN_MINUTES = 15
GRANT_MAX_MINUTES = 1440
GRANT_DEFAULT_MINUTES = 60
STATUSES = ('pending', 'hidden', 'appealed', 'dismissed', 'restored')
REASONS = ('abuse', 'spam', 'privacy', 'mistake', 'other', 'appeal')
DECISIONS = {'hide': ('pending', 'dismissed', 'restored'), 'dismiss': ('pending',),
             'restore': ('hidden', 'appealed'), 'uphold': ('appealed',)}
OWNER_POLICY = {
    'version': LEGACY_POLICY_VERSION, 'scope': 'reported_message_snapshot_only', 'reviewer_role': 'tenant_owner',
    'attachments_shared': False, 'surrounding_messages_shared': False, 'temporary_delegation': False,
    'shared_fields': ('message_body', 'message_created_at', 'author_id', 'reporter_id', 'report_reason'),
    'retention': 'retained_without_automatic_deletion',
    'notice': 'عند الإبلاغ توافق على مشاركة نسخة من نص هذه الرسالة ووقتها ومعرّف مؤلفها ومعرّفك وسبب البلاغ مع مالك المساحة المخول وقت المراجعة. '
              'لا تُشارك بقية المحادثة أو المرفقات. يُحفظ البلاغ وقراراته دون حذف تلقائي. '
              'يمكن إخفاء الرسالة أو استعادتها داخل المحادثة، ويمكن لمؤلفها الاعتراض ما دام مخولًا بالمشاركة. '
              'لا يمكن سحب نسخ سبق أن استلمها الآخرون.',
}
POLICY = {
    **OWNER_POLICY, 'version': POLICY_VERSION, 'reviewer_role': 'tenant_owner_and_scoped_reviewers',
    'temporary_delegation': True, 'maximum_delegation_minutes': GRANT_MAX_MINUTES,
    'shared_fields': (*OWNER_POLICY['shared_fields'], 'new_decision_reasons_within_current_consent',
                      'current_appeal_reason_only_with_separate_author_consent'),
    'notice': 'عند اختيار هذه الموافقة تشارك نسخة نص هذه الرسالة ووقتها ومعرّف مؤلفها ومعرّفك وسبب البلاغ '
              'مع مالك المساحة الحالي ومع عضو مخول يعيّنه المالك لمراجعة هذا البلاغ وحده لمدة محددة لا تتجاوز 24 ساعة. '
              'تتاح تفسيرات القرارات الجديدة للمراجع ضمن هذه الموافقة. لا تشمل الموافقة الغرفة أو الرسائل المحيطة أو المرفقات. يمكن إلغاء التفويض قبل انتهائه، '
              'ويمكنك إعادة نطاق بلاغك إلى المالك فقط لإيقاف وصول المراجعين لاحقًا. '
              'لا يراجع المؤلف أو المبلّغ بلاغه، ويحتاج الاعتراض إلى مراجع لم يتخذ القرار السابق وإلى موافقة مؤلف الاعتراض '
              'قبل مشاركة نصه مع مراجع مفوض. يُحفظ البلاغ وقراراته دون حذف تلقائي، ولا يمكن سحب نسخ استُلمت سابقًا.',
}
APPEAL_NOTICES = {
    LEGACY_POLICY_VERSION: 'يُشارك نص اعتراضك مع مالك المساحة الحالي فقط. لا تسمح هذه الموافقة بمشاركته مع مراجع مفوض. '
                           'إذا كان المالك قد اتخذ القرار السابق، يتطلب التفويض موافقتك المنفصلة وموافقة المبلّغ على المراجعة المحددة. '
                           'يُحفظ الاعتراض دون حذف تلقائي، ولا يمكن سحب نسخ سبق استلامها.',
    POLICY_VERSION: 'توافق على مشاركة نص هذا الاعتراض مع مالك المساحة الحالي ومراجع مستقل يعيّنه المالك لهذا الاعتراض '
                     'على هذا البلاغ وحده لمدة لا تتجاوز 24 ساعة. لا يكون المراجع مؤلف الرسالة أو المبلّغ أو من اتخذ قرارًا سابقًا. '
                     'لا يشمل التفويض الغرفة أو المرفقات، ويظل مشروطًا بموافقة المبلّغ. يمكنك إيقاف مشاركة الاعتراض مع '
                     'المراجعين لاحقًا بإعادة نطاقه إلى المالك فقط. يُحفظ الاعتراض دون حذف تلقائي، ولا يمكن سحب النسخ السابقة.',
}


def consent_policy(version):
    return dict(POLICY if version == POLICY_VERSION else OWNER_POLICY)


def policy_offer():
    return {**POLICY, 'owner_only_policy': dict(OWNER_POLICY), 'appeal_notices': dict(APPEAL_NOTICES),
            'delegation': {'minimum_minutes': GRANT_MIN_MINUTES, 'maximum_minutes': GRANT_MAX_MINUTES,
                           'default_minutes': GRANT_DEFAULT_MINUTES, 'maximum_active_per_report': 1}}


def consent_version(body):
    if body.get('consent') is not True or body.get('consent_version') not in CONSENT_VERSIONS:
        raise InvalidInput('CHAT_REPORT_CONSENT_REQUIRED')
    return body['consent_version']


def report_fields(body):
    if set(body) - {'request_key', 'reason_code', 'reason', 'consent', 'consent_version'}:
        raise InvalidInput('CHAT_REPORT_INVALID')
    return key(body), reason(body), consent_version(body)


def consent_fields(body):
    if set(body) - {'request_key', 'consent', 'consent_version', 'expected_revision'}:
        raise InvalidInput('CHAT_REPORT_INVALID')
    return key(body), consent_version(body), revision(body.get('expected_revision'))


def delegation_fields(body):
    if set(body) - {'request_key', 'reviewer_id', 'scope', 'duration_minutes', 'expected_revision'}:
        raise InvalidInput('CHAT_REVIEWER_GRANT_INVALID')
    scope, duration = body.get('scope'), body.get('duration_minutes')
    if scope not in ('report', 'appeal') or type(duration) is not int or not GRANT_MIN_MINUTES <= duration <= GRANT_MAX_MINUTES:
        raise InvalidInput('CHAT_REVIEWER_GRANT_INVALID')
    return (key(body), text(body.get('reviewer_id'), 64), scope, duration,
            revision(body.get('expected_revision')))


def revocation_fields(body):
    if set(body) - {'request_key', 'expected_revision'}:
        raise InvalidInput('CHAT_REVIEWER_GRANT_INVALID')
    return key(body), revision(body.get('expected_revision'))


def reason(body):
    code = body.get('reason_code')
    if code not in REASONS:
        raise InvalidInput('CHAT_MODERATION_REASON_INVALID')
    return code, text(body.get('reason'), 1000)


def revision(value):
    if type(value) is not int or not 0 <= value < 2147483647:
        raise InvalidInput('CHAT_MODERATION_REVISION_INVALID')
    return value


def decision_fields(body):
    if set(body) - {'request_key', 'action', 'reason_code', 'reason', 'expected_revision', 'expected_visibility_revision'}:
        raise InvalidInput('CHAT_MODERATION_INVALID')
    action = body.get('action')
    if action not in DECISIONS:
        raise InvalidInput('CHAT_MODERATION_ACTION_INVALID')
    return key(body), action, reason(body), revision(body.get('expected_revision')), revision(body.get('expected_visibility_revision'))


def appeal_fields(body):
    if set(body) - {'request_key', 'reason', 'expected_revision', 'expected_visibility_revision', 'consent', 'consent_version'}:
        raise InvalidInput('CHAT_MODERATION_INVALID')
    # Historical callers only consented to owner review. Never infer v2 from
    # the report's consent, the current policy, or the presence of a delegate.
    version = consent_version(body) if {'consent', 'consent_version'} & set(body) else LEGACY_POLICY_VERSION
    return (key(body), text(body.get('reason'), 1000), revision(body.get('expected_revision')),
            revision(body.get('expected_visibility_revision')), version)


def found(row):
    if row is None:
        raise NotFound('CHAT_REPORT_NOT_FOUND')
    return row


def unchanged(row, message, expected, expected_visibility):
    if row['revision'] != expected or message['visibility_revision'] != expected_visibility:
        raise Conflict('CHAT_MODERATION_CONFLICT')


def require_decision(row, message, action):
    if row['state'] not in DECISIONS[action]:
        raise Conflict('CHAT_MODERATION_STATE')
    if action in ('restore', 'uphold'):
        if not message['hidden'] or message['moderation_report_id'] != row['id']:
            raise Conflict('CHAT_MODERATION_CONFLICT')
    elif action == 'hide' and message['hidden']:
        raise Conflict('CHAT_MODERATION_CONFLICT')


def participant_message(row):
    """Hidden rows remain sequence tombstones without their text or attachments."""
    hidden = bool(row.get('hidden', False))
    return {'id': row['id'], 'author_id': row['author_id'], 'sequence': row['sequence'],
            'body': '' if hidden else row['body'], 'created_at': row['created_at'], 'hidden': hidden,
            'visibility_revision': row.get('visibility_revision', 0)}
