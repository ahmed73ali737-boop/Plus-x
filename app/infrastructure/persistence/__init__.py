"""SQLAlchemy Core persistence adapters (tables, repositories, unit of work).

``install_sql_persistence`` is called by the composition root (``make_engine``)
and binds every application port to its SQL implementation.
"""
from __future__ import annotations


def install_sql_persistence() -> None:
    from app.infrastructure.persistence.metadata_definition_repository import SqlMetadataDefinitions
    from app.infrastructure.persistence.metadata_record_repository import SqlMetadataRecords
    from app.infrastructure.persistence.metadata_extension_repository import SqlMetadataExtensions
    from app.infrastructure.persistence.analytics_history_repository import SqlAnalyticsHistory
    from app.infrastructure.persistence.ad_campaign_repository import SqlAdCampaignRepository
    from app.infrastructure.persistence.unsubscribed_policy_repository import SqlUnsubscribedPolicy
    from app.infrastructure.persistence.tenant_context_repository import SqlTenantContext
    from app.infrastructure.persistence.legal_consent_repository import SqlLegalConsent
    from app.application.ports import persistence
    from app.infrastructure.persistence.tenant_support_repository import SqlTenantSupport
    from app.infrastructure.persistence.plan_catalog_repository import SqlPlanCatalog
    from app.infrastructure.channel_gateway import ChannelGatewayPhoneVerifier
    from app.infrastructure.persistence.integration_settings_repository import SqlIntegrationSettings
    from app.infrastructure.persistence.access_repository import SqlAccessRepository
    from app.infrastructure.persistence.account_request_repository import SqlAccountRequestRepository
    from app.infrastructure.persistence.audit_repository import SqlAuditLog
    from app.infrastructure.persistence.certificate_repository import SqlCertificateRepository
    from app.infrastructure.persistence.committee_repository import SqlCommitteeRepository
    from app.infrastructure.persistence.identity_repository import SqlIdentityRepository
    from app.infrastructure.persistence.self_certificate_repository import SqlSelfCertificateRepository
    from app.infrastructure.persistence.site_admin_repository import SqlSiteAdminRepository
    from app.infrastructure.persistence.submission_repository import SqlSubmissionRepository
    from app.infrastructure.persistence.admission_repository import SqlAdmissionRepository
    from app.infrastructure.persistence.device_repository import SqlDeviceRepository
    from app.infrastructure.persistence.gate_repository import SqlCheckinLog, SqlPresenceRepository
    from app.infrastructure.persistence.guest_repository import SqlGuestRepository
    from app.infrastructure.persistence.site_repository import SqlSiteRepository
    from app.infrastructure.persistence.transactions import SqlTransactions
    from app.infrastructure.persistence.tenant_repository import SqlTenantRepository

    from app.infrastructure.persistence.tenant_closure_repository import SqlTenantClosure

    from app.infrastructure.persistence.tenant_chat_repository import SqlTenantChat

    from app.infrastructure.persistence.tenant_billing_repository import SqlTenantBilling

    from app.infrastructure.persistence.tenant_audit_export_repository import SqlTenantAuditExports

    from app.infrastructure.persistence.tenant_service_settings_repository import SqlTenantServiceSettings

    from app.infrastructure.persistence.tenant_faq_repository import SqlFaq
    from app.infrastructure.persistence.tenant_chat_file_repository import SqlTenantChatFiles
    from app.infrastructure.persistence.tenant_notification_repository import SqlTenantNotifications
    from app.infrastructure.persistence.tenant_event_channel_repository import SqlTenantEventChannels
    from app.infrastructure.persistence.tenant_channel_cost_repository import SqlTenantChannelCosts
    from app.infrastructure.persistence.tenant_usage_repository import SqlTenantUsage
    from app.infrastructure.persistence.billing_party_repository import SqlBillingParty
    persistence.install(
        metadata_definitions=SqlMetadataDefinitions(),
        metadata_records=SqlMetadataRecords(),
        metadata_extensions=SqlMetadataExtensions(),
        analytics_history=SqlAnalyticsHistory(),
        ad_campaigns=SqlAdCampaignRepository(),
        unsubscribed_policy=SqlUnsubscribedPolicy(),
        tenant_context=SqlTenantContext(),
        legal_consent=SqlLegalConsent(),
        tenant_usage=SqlTenantUsage(),
        billing_party=SqlBillingParty(),
        tenant_channel_costs=SqlTenantChannelCosts(),
        tenant_event_channels=SqlTenantEventChannels(),
        tenant_notifications=SqlTenantNotifications(),
        tenant_chat_files=SqlTenantChatFiles(),
        faq=SqlFaq(),
        tenant_service_settings=SqlTenantServiceSettings(),
        tenant_audit_exports=SqlTenantAuditExports(),
        tenant_billing=SqlTenantBilling(),
        tenant_chat=SqlTenantChat(),
        tenant_closure=SqlTenantClosure(),
        transactions=SqlTransactions(),
        tenant_support=SqlTenantSupport(),
        plan_catalog=SqlPlanCatalog(),
        sites=SqlSiteRepository(),
        tenants=SqlTenantRepository(),
        guests=SqlGuestRepository(),
        presence=SqlPresenceRepository(),
        checkins=SqlCheckinLog(),
        admission=SqlAdmissionRepository(),
        devices=SqlDeviceRepository(),
        access=SqlAccessRepository(),
        identity=SqlIdentityRepository(),
        audit=SqlAuditLog(),
        submissions=SqlSubmissionRepository(),
        site_admin=SqlSiteAdminRepository(),
        account_requests=SqlAccountRequestRepository(),
        committee=SqlCommitteeRepository(),
        certificates=SqlCertificateRepository(),
        self_certificates=SqlSelfCertificateRepository(),
        phone_verifier=ChannelGatewayPhoneVerifier(),
        integration_settings=SqlIntegrationSettings(),
    )
