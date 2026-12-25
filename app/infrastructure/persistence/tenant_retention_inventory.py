"""Bounded, body-free inventory. A row count never authorizes destruction."""
from sqlalchemy import select, func
from app.infrastructure.persistence.tables import metadata, sites, versions, submissions, audit
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.tenant_audit_export_tables import jobs

SCOPED = (
    ('chat_recovery', 'px_chat_recovery', 'preserve_evidence'),
    ('settlement_events', 'px_settlement_events', 'preserve_financial'),
    ('payment_evidence', 'px_payment_evidence', 'preserve_financial'),
    ('manual_references', 'px_manual_references', 'preserve_financial'),
    ('export_retention', 'px_export_retention', 'preserve_evidence'),
    ('tax_credits', 'px_tenant_tax_credit_entries', 'preserve_evidence'),
    ('download_receipts', 'px_download_receipts', 'review_required'),
    ('download_totals', 'px_tenant_download_totals', 'review_required'),
    ('download_transfers', 'px_download_transfers', 'review_required'),
    ('chat_reopen_delegates', 'px_tenant_chat_event_reopen_delegates', 'preserve_evidence'),
    ('chat_continuations', 'px_chat_continuation_requests', 'preserve_evidence'),
    ('chat_successors', 'px_tenant_chat_successors', 'preserve_evidence'),
    ('decision_policies', 'px_tenant_decision_policies', 'preserve_evidence'),
    ('proration_trials', 'px_tenant_proration_trials', 'preserve_evidence'),
    ('bank_register', 'px_trial_bank_register', 'preserve_evidence'),
    ('bank_claims', 'px_trial_bank_claims', 'preserve_evidence'),
    ('payment_trials', 'px_tenant_payment_trials', 'preserve_evidence'),
    ('tax_drafts', 'px_tenant_tax_drafts', 'preserve_evidence'),
    ('billing_parties', 'px_billing_parties', 'preserve_financial'),
    ('billing_grants', 'px_billing_view_grants', 'preserve_evidence'),
    ('billing_party_receipts', 'px_billing_party_receipts', 'preserve_evidence'),
    ('renewals', 'px_tenant_renewals', 'preserve_evidence'),
    ('usage_entries', 'px_tenant_usage_ledger', 'preserve_evidence'),
    ('quota_reservations', 'px_tenant_quota_reservations', 'review_required'),
    ('reminder_receipts', 'px_subscription_reminder_settings_receipts', 'preserve_evidence'),
    ('reminder_events', 'px_subscription_reminder_events', 'preserve_evidence'),
    ('reminder_attempts', 'px_subscription_reminder_attempts', 'preserve_evidence'),
    ('channel_rates', 'px_channel_cost_rates', 'preserve_financial'),
    ('channel_usage', 'px_channel_cost_usage', 'preserve_financial'),
    ('channel_invoices', 'px_channel_cost_invoices', 'preserve_financial'),
    ('metadata_definitions', 'px_metadata_definitions', 'preserve_evidence'),
    ('metadata_definition_versions', 'px_metadata_definition_versions', 'preserve_evidence'),
    ('metadata_definition_reviews', 'px_metadata_definition_reviews', 'preserve_evidence'),
    ('metadata_definition_receipts', 'px_metadata_definition_receipts', 'preserve_evidence'),
    ('metadata_records', 'px_metadata_records', 'review_required'),
    ('metadata_record_counters', 'px_metadata_record_counters', 'preserve_evidence'),
    ('metadata_record_events', 'px_metadata_record_events', 'preserve_evidence'),
    ('metadata_record_pending', 'px_metadata_record_pending', 'preserve_evidence'),
    ('metadata_record_receipts', 'px_metadata_record_receipts', 'preserve_evidence'),
    ('tenant_departments', 'px_tenant_departments', 'review_required'),
    ('tenant_business_roles', 'px_tenant_business_roles', 'preserve_evidence'),
    ('tenant_business_role_assignments', 'px_tenant_business_role_assignments', 'preserve_evidence'),
    ('metadata_record_attachments', 'px_metadata_record_attachments', 'review_required'),
    ('metadata_schema_migrations', 'px_metadata_schema_migrations', 'preserve_evidence'),
    ('metadata_computed_fields', 'px_metadata_computed_fields', 'preserve_evidence'),
    ('metadata_workflow_policies', 'px_metadata_workflow_policies', 'preserve_evidence'),
    ('metadata_workflow_runs', 'px_metadata_workflow_runs', 'preserve_evidence'),
    ('metadata_workflow_votes', 'px_metadata_workflow_votes', 'preserve_evidence'),
    ('chat_rooms', 'px_tenant_chat_rooms', 'review_required'),
    ('event_chat_archives', 'px_tenant_chat_event_archives', 'review_required'),
    ('event_chat_links', 'px_tenant_chat_event_rooms', 'review_required'),
    ('chat_messages', 'px_tenant_chat_messages', 'review_required'),
    ('chat_files', 'px_tenant_chat_files', 'review_required'),
    ('moderation_reports', 'px_tenant_chat_reports', 'review_required'),
    ('support_tickets', 'px_tenant_support_tickets', 'review_required'),
    ('support_messages', 'px_tenant_support_messages', 'review_required'),
    ('audit_exports', 'px_tenant_audit_exports', 'review_required'),
    ('consent_receipts', 'px_legal_consent_receipts', 'preserve_evidence'),
    ('subscriptions', 'px_tenant_subscriptions', 'preserve_financial'),
    ('invoices', 'px_tenant_invoices', 'preserve_financial'),
    ('billing_receipts', 'px_tenant_billing_receipts', 'preserve_financial'),
    ('moderation_consents', 'px_tenant_chat_moderation_consents', 'preserve_evidence'),
    ('moderation_delegations', 'px_tenant_chat_reviewer_grants', 'preserve_evidence'),
    ('moderation_decisions', 'px_tenant_chat_moderation_actions', 'preserve_evidence'),
    ('ad_campaigns', 'px_ad_campaigns', 'review_required'),
    ('campaign_receipts', 'px_ad_campaign_receipts', 'preserve_evidence'),
    ('access_transitions', 'px_unsubscribed_transitions', 'preserve_evidence'),
    ('access_receipts', 'px_unsubscribed_transition_receipts', 'preserve_evidence'),
    ('analytics_snapshots', 'px_analytics_snapshots', 'review_required'),
    ('analytics_rules', 'px_analytics_rules', 'review_required'),
    ('analytics_schedules', 'px_analytics_schedules', 'review_required'),
    ('analytics_alert_events', 'px_analytics_events', 'review_required'),
    ('registered_media', 'px_registered_public_media', 'review_required'),
    ('registered_media_receipts', 'px_registered_media_receipts', 'preserve_evidence'),
    ('export_byte_receipts', 'px_tenant_export_byte_usage', 'preserve_evidence'),
    ('storage_reservations', 'px_registered_storage_reservations', 'preserve_evidence'),
    ('owner_recovery_cases', 'px_tenant_owner_recovery_cases', 'preserve_evidence'),
    ('owner_recovery_attestations', 'px_tenant_owner_recovery_attestations', 'preserve_evidence'),
    ('owner_recovery_decisions', 'px_tenant_owner_recovery_actions', 'preserve_evidence'),
)


def inventory(tx, tenant_id):
    # Only independent scalar aggregates, never a join multiplying unrelated rows.
    # Each category and the active-job check use the same statement snapshot.
    aggregates = {}
    treatments = {}

    def count(key, table, condition, treatment):
        aggregates[key] = select(func.count()).select_from(table).where(condition).scalar_subquery()
        treatments[key] = treatment

    def owned_ids(name):
        table = metadata.tables[name]
        return select(table.c.id).where(table.c.tenant_id == tenant_id)

    for key, name, treatment in SCOPED:
        table = metadata.tables[name]
        count(key, table, table.c.tenant_id == tenant_id, treatment)
    owned = select(resource_ownerships.c.resource_id).where(resource_ownerships.c.tenant_id == tenant_id,
                resource_ownerships.c.kind.in_(('event', 'agency')))
    for key, table, column in (('site_pages', sites, sites.c.id), ('published_versions', versions, versions.c.site_id),
                               ('visitor_submissions', submissions, submissions.c.site_id)):
        count(key, table, column.in_(owned), 'review_required')
    campaign_ids = owned_ids('px_ad_campaigns')
    for key, name in (('campaign_material_versions', 'px_ad_campaign_snapshots'),
                      ('campaign_approvals', 'px_ad_campaign_approvals'), ('campaign_decisions', 'px_ad_campaign_events')):
        table = metadata.tables[name]
        count(key, table, table.c.campaign_id.in_(campaign_ids), 'preserve_evidence')
    for key, name, column, parent in (
        ('analytics_handoffs', 'px_analytics_handoffs', 'event_id', 'px_analytics_events'),
        ('settlement_references', 'px_tenant_settlement_references', 'invoice_id', 'px_tenant_invoices'),
        ('channel_history', 'px_channel_cost_history', 'usage_id', 'px_channel_cost_usage'),
        ('channel_lines', 'px_channel_cost_invoice_lines', 'invoice_id', 'px_channel_cost_invoices'),
        ('channel_mappings', 'px_channel_cost_mappings', 'invoice_id', 'px_channel_cost_invoices'),
    ):
        table = metadata.tables[name]
        count(key, table, table.c[column].in_(owned_ids(parent)), 'preserve_financial')
    count('registration_notice_events', audit, audit.c.site_id.in_(owned) &
          audit.c.action.in_(('guest_registration_consent', 'onsite_registration', 'invitation_rsvp',
                              'public_registration_requested')), 'preserve_evidence')
    active = select(func.count()).select_from(jobs).where(jobs.c.tenant_id == tenant_id,
                          jobs.c.state.in_(('queued', 'running'))).scalar_subquery()
    att_table = metadata.tables['px_metadata_record_attachments']
    att_bytes = select(func.coalesce(func.sum(att_table.c.size_bytes), 0)).select_from(att_table).where(
        att_table.c.tenant_id == tenant_id, att_table.c.deleted_at.is_(None),
    ).scalar_subquery()
    statement = select(
        *(expr.label(key) for key, expr in aggregates.items()),
        active.label('active_export_jobs'),
        att_bytes.label('registered_metadata_attachment_bytes'),
    )
    counts = tx.execute(statement).mappings().one()
    result = [dict(category=key, treatment=treatment, records=counts[key]) for key, treatment in treatments.items()]
    # Reuse the same registered-byte definition shown by the usage screen. This
    # does not infer ownership of legacy shared assets or measure physical disk.
    from app.infrastructure.persistence.tenant_usage_repository import SqlTenantUsage
    storage = SqlTenantUsage().storage_inventory(tx, tenant_id)
    return {'categories': result, 'registered_chat_bytes': storage['chat_files'],
            'registered_export_bytes': storage['audit_exports'],
            'registered_metadata_attachment_bytes': int(counts['registered_metadata_attachment_bytes'] or 0),
            'registered_storage': storage,
            'active_export_jobs': counts['active_export_jobs'],
            'physical_files_examined': False, 'backups_examined': False,
            'unknown_scopes': ['backups', 'unattributed_legacy_media', 'unmapped_platform_analytics',
                               'shared_guest_identity', 'global_account_records',
                               'self_certificate_assets', 'global_audit_retention']}
