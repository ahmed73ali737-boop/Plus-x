# Tenant service settings

Owners configure services at `/account/tenants/:id/service-settings`. The GET/PUT
API is `/api/account/tenants/:id/service-settings`. No chat-supplied provider,
currency or retention choice is required. Unconfigured currency and retention are
null; saving requires an explicit supported catalog currency and 1–36500 days.
Currency is a preference, not an override of published plans, contracts, invoices,
or existing reconciliation rules. Closure uses the saved days as an editable
prefill and still requires the existing explicit closure confirmation.

Payment mode is `manual` or `external_draft`. Only existing manual reconciliation
by an authorized administrator is available. External provider configuration is
neither verified nor active. Provider IDs use lowercase slug syntax; credential
references use `secret://lowercase-slug`. These references identify externally
provisioned secrets and are never dereferenced, validated against a provider, or
used to send network requests. Raw secrets and arbitrary URL fields are unsupported.
The screen connects the existing email/SMS/WhatsApp settings APIs and clearly
states their adapter is unconfigured. It does not simulate payment or delivery.

Only current tenant owners can read or write settings. Global platform privileges
do not bypass membership. Suspended or closed tenants cannot write, including
idempotent replay. The owner row lock serializes requests; repository updates also
compare revision. Request receipts bind tenant + request key to the complete
validated intent and base revision. Exact retries return current settings plus
the original `applied_revision`; changed reuse or stale revision returns conflict.
Audit stores tenant ID and revision only, never provider or credential references.

Migration 039 adds settings and receipts. It is additive; rollback application
routing before any table removal, and retain stored configuration and receipts.
No provider activation or production migration is part of this change.

## Composition integration

- Register `SqlTenantServiceSettings` as `persistence.tenant_service_settings` and
  annotate with `TenantServiceSettingsRepository` from the dedicated port module.
- Import the table module before metadata creation and register migration 039.
- Install `install_tenant_service_settings_routes(app, engine, identify)`.
- Route the Arabic page to `tenantServiceSettingsPage(main,id)` and include the
  module in the service worker shell list.
- Add owner-only `service_settings` to tenant detail using the domain `view`
  function; closurePanel reads `data.service_settings.default_retention_days`.

Tests use the existing tenant fixture and optional isolated native PostgreSQL
schema (`PX_TENANT_TEST_DATABASE_URL`). Their fallback route registration is only
for independent development before composition integration lands.


### Deferred choice
An owner may save external_draft without a provider or reference, then choose a provider without a reference. A reference in that mode requires a provider. The editor clears the reference field when the provider changes. Changing to manual keeps dormant configuration and never triggers a transfer. Only existing reconciliation permissions apply. No external call, secret lookup or new migration occurs. A saved preference is not authorization to charge.
