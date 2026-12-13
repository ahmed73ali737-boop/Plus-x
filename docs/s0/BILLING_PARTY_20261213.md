# Subscriber and billing read delegation — S0 contract

Status: implementation and acceptance sources written; **no tests or browser executed** in this isolated batch, as requested. S0 acceptance remains pending final assembled validation. No production, payment provider, legal verification, tax invoice compliance or automated collection claim.

The tenant owns its subscription. Login identity remains unchanged. Owner-declared person/organization data resides in a separate stable party record, versioned on every successful write. No implicit party is fabricated from an account's name/email. Existing invoices/contracts without a party remain without one; new billing mutations snapshot the current explicit profile into both new invoice and subscription. Existing values never refresh from live profile. Change preview includes the snapshot in its token; editing the profile requires a new preview. Financial policy remains existing full-price/manual settlement; delegation grants no settlement authority.

## API and permission contract

- `GET /api/account/tenants/{tenant_id}/billing-party`: owner or effective read delegate. `{profile,billing_permissions,delegations,next_after,identity_status,subscription_owner,financial_policy}`. Owner grant list is cursor-paginated (`after`, `limit` 1–100); delegates receive no other grant records.
- `PUT` same path: current active/open owner; `{request_key,revision,profile}`. Profile exact fields: `kind` (`person|organization`), `legal_name`, `registration_number`, `tax_number`, `country`, `billing_address`, `contact_name`, `billing_email`, `phone`. Blank optional strings allowed. Country uppercase two letters if provided. Stable party id; revision increments; idempotent full-command receipt.
- `GET .../billing-party/delegations/{user_id}`: current active/open owner only, current grant or null.
- `POST .../billing-party/delegations`: current active/open owner; `{request_key,revision,user_id,enabled}`. Enabling requires current active membership; revoking works for departed/deactivated recipients. A grant is strictly `billing_read`.
- Existing `GET .../billing` and `GET .../billing/history` now allow effective delegates; return status with `billing_permissions={read:true,manage:false,source:delegated}`. All billing mutation, preview, renewal management and platform settlement policies remain unchanged.
- Reads recheck active user/membership and current ownership after actor/user then tenant locks. Grant captures ownership revision and membership join stamp. Transfer away/back or remove/rejoin cannot resurrect it. Disabled account cannot read; a restored account can read if its unchanged membership/grant remains valid. Closed/suspended tenants deny delegated reads while preserving existing owner historical read policy.
- Browser `/account/tenants/{id}/billing-party` configures profile and grants. Delegated billing view returns before all mutation/renewal/proration panels. Arabic errors, revision conflicts, bounded fields, empty states, mobile standard layout. Grant retry preserves the same complete command after lost response.
- Audit events: `tenant_billing_party_saved`, `tenant_billing_view_granted`, `tenant_billing_view_revoked`, `tenant_billing_delegated_read`; legal/contact values excluded from event detail. Receipt/snapshot stores contain declared personal data and inherit tenant retention/access controls; no new retention policy assumed.

## Composition handoff

Root must register `BillingPartyRepository` in `app.application.ports.Persistence`, install `SqlBillingParty`, import `billing_party_tables` into metadata before creation, and register migration `ops/051_billing_party.sql`. Tables: `px_billing_parties`, `px_billing_view_grants`, `px_billing_party_receipts`. API installer `install_billing_party_routes(app,engine,identify)`; frontend export `billingPartyPage` from `web/billing-party.mjs`. Add tenant navigation and route. Regenerate service-worker/OpenAPI/registry artifacts in assembled batch. Required shared touches: tenant_billing read authorization, new invoice snapshot, preview quote, tenant_audit allowed events, status transaction.

Other invoice-producing preview flows must bind `invoice_snapshot(tx,tenant_id)` into their token/intent and revalidate before application. Scheduled changes must reject changed party snapshots for fresh approval. Parent and scheduled-change stream informed.

## Deferred acceptance

`tests/test_billing_party.py`: explicit profile, historical/new snapshots, preview drift, read-only denial, revocation, remove/rejoin fencing, transfer fencing, account deactivation, CSRF, scope, concurrent optimistic revision, replay conflict. Reuse billing fixture with isolated PostgreSQL when `PX_BILLING_TEST_DATABASE_URL`/`PX_TENANT_TEST_DATABASE_URL` configured. `tests/browser_billing_party.py`: mobile Arabic profile/delegation/read-only/revoke journey. Run all tests only after root composition integration. Native wait/race and external operational acceptance remain final-batch evidence, not claimed by source-only tests.


## قبول الدفعة المتكاملة — 13 ديسمبر 2026

عبارات تأجيل الاختبار أعلاه تسجل مرحلة كتابة التنفيذ. أُنجز القبول المحلي للمرشح `024951673aaa0931cc798834bd9b6600b2ffc9ca`: PostgreSQL بحسب التقارير المترابطة، وDocker كامل (1927 نجاحًا و14 اختبارًا فرعيًا و94 تخطيًا موثقًا)، و19 برنامج متصفح. الدليل النهائي في `qa/s0-completion-20261213/summary.json` و`docs/s0/COMPLETION_STATUS_20261213_AR.md`. حدود العقد والتشغيل والمالية المذكورة تبقى سارية؛ لا شهادة إنتاج أو تفعيل مزود أو عامل دائم.
