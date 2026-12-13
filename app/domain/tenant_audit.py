"""Explicit public tenant activity vocabulary; free text never crosses this view."""
from app.domain.errors import fail

DETAILS = {
    'tenant_plan_change_scheduled': ('tenant_id','renewal_id','plan_code','revision'),
    'tenant_billing_party_saved': ('tenant_id','revision'),
    **{'tenant_billing_view_'+action: ('tenant_id','user_id','revision') for action in ('granted','revoked')},
    'tenant_billing_delegated_read': ('tenant_id','user_id'),
    'tenant_subscription_reminders_updated': ('tenant_id','revision'),
    **{'tenant_subscription_'+action: ('tenant_id','revision') for action in ('cancellation_scheduled','cancellation_withdrawn','cancel_effective')},
    'tenant_proration_preview_saved': ('tenant_id','plan_code','revision'),
    **{'tenant_channel_cost_'+action: ('tenant_id','record_id') for action in ('rate','usage','correction','invoice','mapping')},
    'tenant_event_channel_policy_saved': ('tenant_id','revision','category','channel'),
    'tenant_faq_save': ('tenant_id','revision'),
    'tenant_faq_publish': ('tenant_id','revision'),
    'tenant_service_settings_updated': ('tenant_id','revision'),
    'tenant_closure_close': ('tenant_id','revision'),
    'tenant_closure_reopen': ('tenant_id','revision'),
    'tenant_closure_hold': ('tenant_id','revision'),
    'tenant_suspended': ('tenant_id','revision'),
    'tenant_resumed': ('tenant_id','revision'),
    'tenant_ownership_proposed': ('tenant_id','transfer_id','from_user_id','to_user_id'),
    'tenant_ownership_accepted': ('tenant_id','transfer_id','from_user_id','to_user_id'),
    'tenant_ownership_cancelled': ('tenant_id','transfer_id'),
    'tenant_created': ('tenant_id',),
    'tenant_invitation_created': ('tenant_id', 'invitation_id'),
    'tenant_invitation_accepted': ('tenant_id',),
    'tenant_invitation_revoked': ('tenant_id', 'invitation_id'),
    'tenant_member_removed': ('tenant_id', 'user_id'),
    'tenant_support_created': ('tenant_id', 'ticket_id', 'kind', 'revision'),
    'tenant_support_replied': ('tenant_id', 'ticket_id', 'message_id'),
    'tenant_support_triaged': ('tenant_id', 'ticket_id', 'revision'),
    'tenant_support_rated': ('tenant_id', 'ticket_id', 'revision', 'score'),
}


def filters(action, before_at, before_id):
    if action is not None and action not in DETAILS:
        fail('TENANT_AUDIT_ACTION_INVALID')
    if bool(before_at) != bool(before_id):
        fail('TENANT_AUDIT_CURSOR_INVALID')


def safe_details(action, details):
    if not isinstance(details, dict):
        return {}
    result = {}
    for key in DETAILS[action]:
        value = details.get(key)
        if key == 'kind':
            valid = value in ('complaint', 'suggestion', 'request')
        elif key in ('revision', 'score'):
            valid = type(value) is int and 1 <= value <= (5 if key == 'score' else 2147483647)
        else:
            # IDs are opaque bounded identifiers, never nested arbitrary payloads.
            valid = isinstance(value, str) and 0 < len(value) <= 64 and all(c.isalnum() or c in '-_' for c in value)
        if valid:
            result[key] = value
    return result


def require_export_size(size, maximum):
    if size > maximum:
        fail('TENANT_AUDIT_EXPORT_TOO_LARGE')
