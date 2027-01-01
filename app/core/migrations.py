from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATHS = (
    ROOT / "ops/002_windows07_devices.sql",
    ROOT / "ops/003_windows11_people_password.sql",
    ROOT / "ops/004_windows12_guest_identity.sql",
    ROOT / "ops/005_guest_presence.sql",
    ROOT / "ops/006_guest_pass_token.sql",
    ROOT / "ops/007_event_guest_pass_number.sql",
    ROOT / "ops/008_event_pass_isolation.sql",
    ROOT / "ops/009_invitations.sql",
    ROOT / "ops/010_account_preferences_notifications.sql",
    ROOT / "ops/011_certificates.sql",
    ROOT / "ops/011_phone_accounts.sql",
    ROOT / "ops/012_certificate_batches.sql",
    ROOT / "ops/013_account_requests.sql",
    ROOT / "ops/014_account_request_workflows.sql",
    ROOT / "ops/015_platform_account_invites.sql",
    ROOT / "ops/016_self_certificates.sql",
    ROOT / "ops/017_self_certificate_branding.sql",
    ROOT / "ops/018_self_certificate_export_leases.sql",
    ROOT / "ops/019_self_certificate_link_inputs.sql",
    ROOT / "ops/020_self_certificate_export_snapshots.sql",
    ROOT / "ops/021_self_certificate_owner_chain.sql",
    ROOT / "ops/022_self_certificate_model_operations.sql",
    ROOT / "ops/023_session_idle_timeout.sql",
    ROOT / "ops/024_assisted_account_recovery.sql",
    ROOT / "ops/025_tenant_spaces.sql",
    ROOT / "ops/026_commercial_plan_catalog.sql",
    ROOT / "ops/027_tenant_support.sql",
    ROOT / "ops/028_tenant_support_triage.sql",
    ROOT / "ops/029_tenant_support_ratings.sql",
    ROOT / "ops/030_tenant_ownership.sql",
    ROOT / "ops/031_tenant_lifecycle.sql",
    ROOT / "ops/032_event_guest_profiles.sql",
    ROOT / "ops/033_resource_tenant_ownership.sql",
    ROOT / "ops/034_tenant_billing.sql",
    ROOT / "ops/035_tenant_chat_channels.sql",
    ROOT / "ops/036_tenant_audit_exports.sql",
    ROOT / "ops/037_tenant_closure.sql",
    ROOT / "ops/038_device_tenant_bindings.sql",
    ROOT / "ops/039_tenant_service_settings.sql",
    ROOT / "ops/040_tenant_channel_operations.sql",
    ROOT / "ops/041_tenant_chat_files.sql",
    ROOT / "ops/042_device_operational_acceptance.sql",
    ROOT / "ops/043_tenant_faq.sql",
    ROOT / "ops/044_tenant_support_policy.sql",
    ROOT / "ops/045_tenant_renewal.sql",
    ROOT / "ops/046_tenant_notifications.sql",
    ROOT / "ops/047_tenant_support_automation.sql",
    ROOT / "ops/048_tenant_event_channels.sql",
    ROOT / "ops/049_tenant_channel_costs.sql",
    ROOT / "ops/050_tenant_usage.sql",
    ROOT / "ops/051_billing_party.sql",
    ROOT / "ops/052_subscription_reminders.sql",
    ROOT / "ops/053_tenant_chat_moderation.sql",
    ROOT / "ops/054_ad_campaigns.sql",
    ROOT / "ops/055_chat_moderation_delegation.sql",
    ROOT / "ops/056_versioned_legal_consent.sql",
    ROOT / "ops/057_analytics_history.sql",
    ROOT / "ops/058_account_tenant_context.sql",
    ROOT / "ops/059_unsubscribed_access_policy.sql",
    ROOT / "ops/060_registered_storage_usage.sql",
    ROOT / "ops/061_tenant_owner_recovery.sql",
    ROOT / "ops/062_authority_generations.sql",
    ROOT / "ops/063_analytics_schedules.sql",
    ROOT / "ops/064_metadata_definitions.sql",
    ROOT / "ops/065_metadata_records.sql",
    ROOT / "ops/066_tax_drafts.sql",
    ROOT / "ops/067_payment_trials.sql",
    ROOT / "ops/068_event_chat_rooms.sql",
    ROOT / "ops/069_proration_trials.sql",
    ROOT / "ops/070_event_chat_archives.sql",
    ROOT / "ops/071_scoped_choices_usage.sql",
    ROOT / "ops/072_archive_on_event_transfer.sql",
    ROOT / "ops/073_event_chat_reopen_delegates.sql",
    ROOT / "ops/074_analytics_event_reviews.sql",
    ROOT / "ops/075_tenant_decision_policies.sql",
    ROOT / "ops/076_transfer_receipts.sql",
    ROOT / "ops/077_event_chat_continuity.sql",
    ROOT / "ops/078_trial_bank_register.sql",
    ROOT / "ops/079_chat_continuation_requests.sql",
    ROOT / "ops/080_download_receipts.sql",
    ROOT / "ops/081_link_withdrawal_codes.sql",
    ROOT / "ops/082_tax_credit_entries.sql",
    ROOT / "ops/083_export_retention.sql",
    ROOT / "ops/084_payment_evidence.sql",
    ROOT / "ops/085_chat_recovery.sql",
    ROOT / "ops/086_guest_link_control.sql",
    ROOT / "ops/087_chat_recovery_objections.sql",
    ROOT / "ops/088_settlement_events.sql",
    ROOT / "ops/089_guest_link_scope.sql",
    ROOT / "ops/090_chat_approval_deadlines.sql",
    ROOT / "ops/091_metadata_extensions.sql",
    ROOT / "ops/092_gate_reviews.sql",

)


def migration_checksum(path: Path) -> str:
    """Historical v1: UTF-8 text with universal newline normalization only."""
    with path.open("r", encoding="utf-8", newline=None) as stream:
        normalized=stream.read()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def expected_migration_checksums() -> dict[str, str]:
    return {path.name:migration_checksum(path) for path in MIGRATION_PATHS}


def postgres_migration_status(connection) -> dict:
    """Return an evidence-oriented migration status for PostgreSQL readiness.

    Readiness is current only when every migration expected by this build is
    recorded with the exact checksum. Extra historical rows do not make the
    build unready, but missing or changed required rows do.
    """
    expected = expected_migration_checksums()
    table_exists = connection.execute(
        text("SELECT to_regclass('public.px_schema_migrations')")
    ).scalar_one()
    if not table_exists:
        return {
            "schema_migrations_current": False,
            "migration_count": 0,
            "migration_expected": len(expected),
            "migration_missing": sorted(expected),
            "migration_checksum_mismatch": [],
        }

    rows = connection.execute(
        text("SELECT migration_id, checksum FROM px_schema_migrations")
    ).mappings()
    applied = {row["migration_id"]: row["checksum"] for row in rows}
    missing = sorted(name for name in expected if name not in applied)
    mismatched = sorted(
        name for name, checksum in expected.items()
        if name in applied and applied[name] != checksum
    )
    matched = sum(
        1 for name, checksum in expected.items()
        if applied.get(name) == checksum
    )
    return {
        "schema_migrations_current": not missing and not mismatched,
        "migration_count": matched,
        "migration_expected": len(expected),
        "migration_missing": missing,
        "migration_checksum_mismatch": mismatched,
    }
