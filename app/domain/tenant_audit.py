"""Explicit public tenant activity vocabulary; free text never crosses this view."""
from app.domain.errors import fail

DETAILS = {
    **{'tenant_settlement_'+action: ('tenant_id','invoice_id','revision') for action in
       ('submit','approve','decline','withdraw','reverse')},
    'tenant_invoice_statement_reviewed': ('tenant_id','invoice_id'),
    'metrics_local_receipt_matched': ('tenant_id','event_id'),
    'tenant_chat_recovery_approved': ('tenant_id','revision'),
    'tenant_chat_recovery_declined': ('tenant_id','revision'),
    **{'tenant_evidence_'+action: ('tenant_id','invoice_id','revision') for action in
       ('submitted','approved','declined','withdrawn','void','compared')},
    "tenant_export_cleanup_completed": ("tenant_id", "job_id"),
    **{'metadata_definition_'+action: ('tenant_id','definition_id','revision','review_id','reviewer_id','version') for action in
       ('created','saved','archived','submitted','approved','rejected','withdrawn','schema_exported')},
    **{'metadata_record_'+action: ('tenant_id','definition_id','record_id','revision','pending_id') for action in
       ('created','updated','assigned','commented','archived','transitioned','proposed','approved','rejected','cancelled','expired','invalidated')},
    'metrics_local_events_export': ('tenant_id', 'rows'),
    'metrics_alert_delivery_requested': ('tenant_id','event_id'),
    'metrics_snapshot_created': ('tenant_id', 'snapshot_id'),
    'metrics_snapshot_export': ('tenant_id', 'snapshot_id'),
    'metrics_snapshot_deleted': ('tenant_id', 'snapshot_id'),
    'metrics_local_rule_created': ('tenant_id', 'rule_id'),
    'metrics_local_rule_updated': ('tenant_id', 'rule_id', 'revision'),
    'metrics_local_rule_deleted': ('tenant_id', 'rule_id'),
    'metrics_local_rule_evaluated': ('tenant_id', 'rule_id'),
    'metrics_local_schedule_changed': ('tenant_id', 'rule_id', 'revision'),
    'metrics_local_schedule_evaluated': ('tenant_id', 'rule_id', 'revision'),
    'metrics_local_schedule_stopped': ('tenant_id', 'rule_id', 'revision'),
    **{'tenant_owner_recovery_'+action: ('tenant_id','recovery_id','revision') for action in
       ('create','accept','evidence','approve','reject','notice','acknowledge','open_window','object','cancel','expire','invalidate','apply')},
    **{'ad_campaign_'+action: ('tenant_id','campaign_id','revision') for action in
       ('create','save','submit','approve','reject','schedule','pause','resume','revise','revoke','end','archive')},
    'tenant_media_registered': ('tenant_id','site_id','media_id'),
    'tenant_media_adopted': ('tenant_id','site_id','media_id'),
    'tenant_media_linked': ('tenant_id','site_id','media_id'),
    'unsubscribed_access_transitioned': ('tenant_id', 'revision', 'version'),
    'tenant_plan_change_scheduled': ('tenant_id','renewal_id','plan_code','revision'),
    'tenant_billing_party_saved': ('tenant_id','revision'),
    **{'tenant_billing_view_'+action: ('tenant_id','user_id','revision') for action in ('granted','revoked')},
    'tenant_billing_delegated_read': ('tenant_id','user_id'),
    'tenant_subscription_reminders_updated': ('tenant_id','revision'),
    **{'tenant_subscription_'+action: ('tenant_id','revision') for action in ('cancellation_scheduled','cancellation_withdrawn','cancel_effective')},
    'tenant_proration_preview_saved': ('tenant_id','plan_code','revision'),
    'tenant_proration_trial_saved': ('tenant_id','revision'),
    'tenant_proration_review_prepared': ('tenant_id','revision'),
    'tenant_proration_review_compared': ('tenant_id','revision'),
    'tenant_proration_trial_reversed': ('tenant_id','revision'),
    **{'tenant_channel_cost_'+action: ('tenant_id','record_id') for action in ('rate','usage','correction','invoice','mapping')},
    'tenant_event_channel_policy_saved': ('tenant_id','revision','category','channel'),
    'tenant_faq_save': ('tenant_id','revision'),
    'tenant_faq_publish': ('tenant_id','revision'),
    'tenant_service_settings_updated': ('tenant_id','revision'),
    'tenant_decision_policy_saved': ('tenant_id','revision'),
    'metrics_local_event_reviewed': ('tenant_id','revision'),
    'tenant_tax_review_prepared': ('tenant_id','revision','sequence','opening_sequence'),
    'tenant_tax_credit_saved': ('tenant_id','revision','sequence','action'),
    'tenant_tax_draft_saved': ('tenant_id','revision'),
    'tenant_bank_candidates_viewed': ('tenant_id','rows'),
    'tenant_continuation_declined': ('tenant_id','revision'),
    'tenant_continuation_requested': ('tenant_id','revision'),
    'tenant_continuation_withdrawn': ('tenant_id','revision'),
    'tenant_chat_event_continued': ('tenant_id','archive_revision'),
    'tenant_bank_match_saved': ('tenant_id','revision','rows'),
    'tenant_bank_match_reversed': ('tenant_id','revision','rows'),
    'tenant_payment_trial_saved': ('tenant_id','revision'),
    'tenant_payment_statement_compared': ('tenant_id','revision','complete','rows'),
    'tenant_closure_close': ('tenant_id','revision','retention_days'),
    'tenant_closure_extend': ('tenant_id','revision','previous_days','retention_days'),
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
    'tenant_department_created': ('tenant_id', 'department_id', 'code'),
    'tenant_department_updated': ('tenant_id', 'department_id'),
    'tenant_department_deleted': ('tenant_id', 'department_id'),
    'tenant_business_role_created': ('tenant_id', 'role_id', 'code'),
    'tenant_business_role_updated': ('tenant_id', 'role_id'),
    'tenant_business_role_deleted': ('tenant_id', 'role_id'),
    'tenant_business_role_assigned': ('tenant_id', 'role_id', 'user_id'),
    'tenant_business_role_revoked': ('tenant_id', 'assignment_id', 'role_id', 'user_id'),
    'metadata_attachment_uploaded': ('tenant_id', 'record_id', 'attachment_id', 'size_bytes'),
    'metadata_attachment_deleted': ('tenant_id', 'record_id', 'attachment_id'),
    'metadata_schema_migration_committed': ('tenant_id', 'migration_id', 'definition_id', 'from_version', 'to_version', 'migrated_count'),
    'metadata_schema_migration_rolled_back': ('tenant_id', 'migration_id', 'definition_id'),
    'metadata_computed_field_created': ('tenant_id', 'definition_id', 'field_key'),
    'metadata_computed_field_updated': ('tenant_id', 'definition_id', 'field_id'),
    'metadata_computed_field_deleted': ('tenant_id', 'definition_id', 'field_id'),
    'metadata_workflow_policy_created': ('tenant_id', 'policy_id', 'definition_id', 'transition_key', 'mode'),
    'metadata_workflow_policy_updated': ('tenant_id', 'policy_id', 'definition_id'),
    'metadata_workflow_policy_deleted': ('tenant_id', 'policy_id', 'definition_id'),
    'metadata_workflow_started': ('tenant_id', 'run_id', 'record_id', 'policy_id', 'mode'),
    'metadata_workflow_voted': ('tenant_id', 'run_id', 'branch_key', 'decision', 'status', 'transition_applied'),
    'metadata_workflow_cancelled': ('tenant_id', 'run_id'),
    'metadata_workflow_escalated': ('tenant_id', 'run_id', 'record_id', 'escalated_to'),
    # Free-text references and amounts never cross into the activity view.
    'tenant_renewal_scheduled': ('tenant_id', 'renewal_id'),
    'tenant_renewal_cancelled': ('tenant_id', 'renewal_id'),
    'tenant_invoice_manually_reconciled': ('tenant_id', 'invoice_id'),
    'tenant_support_policy_saved': ('tenant_id', 'revision'),
    'tenant_support_automation_saved': ('tenant_id', 'revision', 'enabled'),
    'tenant_support_auto_escalated': ('tenant_id', 'ticket_id', 'config_revision'),
    'tenant_chat_event_room_created': ('tenant_id', 'room_id', 'event_id'),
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
        elif key in ('complete', 'transition_applied', 'enabled'):
            valid = type(value) is bool
        elif key in ('previous_days', 'retention_days'):
            valid = type(value) is int and 1 <= value <= 36500
        elif action == 'tenant_tax_review_prepared' and key in ('sequence', 'opening_sequence'):
            valid = type(value) is int and 0 <= value <= 200
        elif key in ('revision', 'version', 'score', 'archive_revision', 'rows', 'sequence',
                     'size_bytes', 'from_version', 'to_version', 'migrated_count', 'config_revision'):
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
