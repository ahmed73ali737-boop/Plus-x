# Internal tenant subscription contracts

Contracts reference an immutable published commercial-plan code/version. Amounts
are copied as integer minor units, with currency/exponent and limits/features.
Owners submit explicit UTC period boundaries; the end must be exactly one
published calendar month/year after the start (clamp a nonexistent month-end day).
There are no implicit trial, grace, credit, tax, refund, or prorated amounts.

Enrollment activates zero-price contracts immediately. Paid contracts remain
pending until a platform operator manually attests settlement with the exact
invoice amount/currency and a globally unique bank/accounting reference. This is
an audited manual attestation, **not payment-provider verification**. No checkout,
webhook, provider call, secret, or external charging capability is enabled.

Change explicitly replaces the current contract for the same period at the new
published full price. It voids an earlier open invoice, and requires settlement
again for a paid replacement. There is no automatic credit for an already settled
invoice. Cancellation is immediate, voids open invoices, and does not issue a
refund. Renewal requires the old period to have ended; advance renewal/scheduling
is intentionally rejected, preserving current access until the period ends.

All mutations require tenant ownership, CSRF protection, a request key and the
current revision. Durable receipts replay identical requests; changed reuse and
stale revisions fail. Manual settlement has its own platform-only audited route;
owners cannot mark invoices paid. Settlement reference uniqueness spans tenants.

Quota reservation and actual resource creation/deletion MUST share one database
transaction. `reserve(tx, tenant_id, resource, resource_id)` and `release(...)`
serialize through the tenant ownership row. Resource names are `users`, `sites`,
`devices`. Reservation is idempotent; over-limit creation fails and rollback
undoes both usage and resource creation. Sites count mapped events/agencies, not
organizations. Devices count active bound devices. Unsubscribed tenants retain
explicitly reported `unsubscribed_unmetered` compatibility behavior. First
subscription enrollment baselines existing membership and mapped inventory.
`baseline(tx, tenant_id)` must run after explicit ownership cutover in the same
transaction; it rejects over-quota inventory without partial application.

Composition: import `tenant_billing_tables` before metadata creation; install
`tenant_billing=SqlTenantBilling()` through the standard persistence port;
install `install_tenant_billing_routes(app, engine, identify)` before static
fallback routes. Run migration `034_tenant_billing.sql` on existing PostgreSQL.

Tests accept `PX_BILLING_TEST_DATABASE_URL` or `PX_TENANT_TEST_DATABASE_URL` and
create/drop an isolated schema. They do not start a database service.

Published feature flags now gate new event-scoped certificate templates, direct
and batch issuance, invitation creation/import/approval/token rotation, guest-list
creation, public invitation registration, metrics, and attendance report exports.
Event-bound self-certificate links/resumption and issuance acceptance are gated;
personal certificate models/assets and historical downloads remain available.
Existing certificate/invitation reads, revocation/rejection/declines, admission
using already-issued passes, raw recovery exports, and tenant audit exports are
not feature-gated. Changing a catalog draft/published version does not change a
contract until the owner explicitly switches its pinned version. Disabled flags,
future or expired periods, and pending/cancelled contracts deny new feature work.
The status response includes derived `effective_status` without changing the
persisted contract revision as time passes.
