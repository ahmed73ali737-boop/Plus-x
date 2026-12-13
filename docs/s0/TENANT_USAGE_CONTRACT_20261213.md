# Optional operational usage contract — S0, 2026-12-13

Implementation prepared on `feature/s0-usage-dec13`. **No tests have been executed
in this workstream:** the user requested all execution at final integration.
This document is a contract and execution backlog, not acceptance evidence.

## Configuration and scope

Published commercial plan definitions optionally contain:

```json
{"usage_policy":{"enabled":true,"limits":{"chat_messages":1000,"export_jobs":10,"storage_bytes":104857600}}}
```

Admin catalog UI edits these values; public cards expose them. Limits are exact
integers 0..9007199254740991; null means unlimited. Missing/disabled policy keeps
legacy behavior. Editing a previously explicit policy must retain the field;
disabling is an explicit new immutable plan version. Publishing does not change
existing contracts. These limits introduce no charges, financial credit, invoice,
provider choice, external delivery or permission grants.

The effective contract resolver, including grace and previous-contract access,
selects the published plan version. An inactive enabled contract blocks new
metered operations. Future unpaid plan capabilities are never used early. Tenant
state, current identity/membership, owner and room participation are still checked
by each existing business entry point before metering. Only the owner can read
the full usage/history API; another member or tenant cannot inherit that right
from a plan. There is no usage cache to invalidate.

## Accounting and atomicity

| Metric | Trigger | Basis | Failure / retry |
| --- | --- | --- | --- |
| chat_messages | Successful new tenant chat message | Cumulative opted-in messages per original contract period | Same request replays original message before metering. SQL failure rolls back message, outbox and receipt together. |
| export_jobs | Accepted durable audit export reserves one slot; fenced publication consumes it | Cumulative successes plus live reservations per acceptance/retry period | Failure/cancel/expiry releases a reservation. Retry reserves afresh under then-effective period. Stale workers cannot release a new worker's slot. Successful exports stay counted even after cleanup. |
| storage_bytes | New registered chat file, before physical write | Actual retained registered file bytes, including pre-policy files | SQL rollback removes receipt; failed write cannot create a registered file. Replayed upload does not add bytes. Never resets at renewal. |

Tenant ownership row locks serialize all consumers, subscription mutations and
current role checks; ledger writes share the business transaction. Receipts are
keyed by tenant, metric, hashed resource operation ID and hashed start/end period.
The period key excludes subscription revision, plan version and invoice ID, so a
same-period upgrade/downgrade/reconciliation cannot reopen a consumed allowance.
Export retries can retain released historical period rows; an active receipt for
the resource is reused once across periods. Export lease/job records remain the
source for attempt history; a receipt records latest reserved/consumed/released
state, original contract snapshot, creation and last-update timestamps.

Grace uses the original period bucket. A newly active renewed contract uses its
new anchored period exactly once; no scheduled reset worker or financial mutation
is introduced. Accepted jobs remain charged to their reservation period when
completed later. New jobs use the current period. Cancellation of the subscription
blocks publication through the live effective-service check; the failed job
releases its reservation. Changes to quota do not delete old messages/files/jobs.
An over-limit downgrade prevents additional usage, preserving existing resources.

Only post-opt-in message/export operations are metered; pre-policy cumulative
history is **not** invented. Files always use the existing registered-file sum.
Global existing safety limits still apply independently (chat/file limits, export
retention/disk budget). This is chat-file storage, not a claim to meter every
legacy platform file or export artifact byte. Physical orphan files caused by a
failed database commit remain under the existing private-storage disk safety
budget; this change does not erase evidence or add unreviewed deletion behavior.

## API and interface

`GET /api/account/tenants/{tenant_id}/usage?limit=25&after=<opaque cursor>`
requires current owner access, uses `Cache-Control: private, no-store`, returns
current effective period, per-metric used/limit/remaining/over_limit/reset_at,
receipt snapshots and bounded keyset pagination. No effective contract means no
active allowance; historical receipts remain visible. The RTL mobile panel
provides loading, empty, errors, retry, refresh and pagination. Limits are also
shown in catalog version history and public comparison. Arabic rejection reasons
point to renewal, pending reservations or plan review. No unconfigured external
integration is contacted.

## Integration owned by root

- Migration `ops/050_tenant_usage.sql`; metadata `tenant_usage_tables`.
- Protocol `app.application.tenant_usage_port.TenantUsageRepository`, Persistence
  attribute `tenant_usage`.
- Adapter `app.infrastructure.persistence.tenant_usage_repository.SqlTenantUsage`,
  initialize `tenant_usage=SqlTenantUsage()`.
- Install `install_tenant_usage_routes(app,engine,identify_request)` from
  `app.api.tenant_usage_routes`.
- Mount `tenantUsagePanel(id)` from `web/tenant-usage.mjs` in tenant billing page.
- Regenerate shared API/service-worker/contract artifacts after all streams merge.

## Final acceptance backlog — not run

`python -m pytest tests/test_tenant_usage.py`: concurrency, retry, rollback,
new-period reset, same-period downgrade, immutable version policy, owner/tenant
isolation, cancellation, storage gauge, export job failure/retry and stale leases,
bounded history. Run once with SQLite, separately with isolated native PostgreSQL
via `PX_BILLING_TEST_DATABASE_URL`; only the latter supplies native lock evidence.

`python tests/browser_tenant_usage.py`: actual Chromium mobile catalog inputs,
publishing, enrollment, real message cap, usage screen, refresh and overflow.

Existing chat/files/export/billing/catalog suites must also run at final
integration. Remaining acceptance work: full cross-session revocation sweep,
previous-contract grace plus queued jobs across renewal, native PostgreSQL
concurrency evidence and final browser results. A persistent export worker and
production private storage configuration remain operational prerequisites; this
workstream starts neither a background daemon nor a provider connection.

### Integration review corrections (execution still deferred)

Inactive service now returns `service_available=false`, no available allowance,
last contractual period counts/limits, and null remaining/reset time. These values
are historical evidence, not an unlimited entitlement. Export retry receipts keep
the original flat snapshot and append admission terms in `reservation_history`,
with `latest_reservation` for the latest accepted retry. Completion never rewrites
these snapshots. Prepared tests cover expiry display and retry across a same-period
plan change. Export coordination now consistently locks actor, tenant, then job;
selection locks are released before scope locking and eligibility is rechecked.


## قبول الدفعة المتكاملة — 13 ديسمبر 2026

عبارات تأجيل الاختبار أعلاه تسجل مرحلة كتابة التنفيذ. أُنجز القبول المحلي للمرشح `024951673aaa0931cc798834bd9b6600b2ffc9ca`: PostgreSQL بحسب التقارير المترابطة، وDocker كامل (1927 نجاحًا و14 اختبارًا فرعيًا و94 تخطيًا موثقًا)، و19 برنامج متصفح. الدليل النهائي في `qa/s0-completion-20261213/summary.json` و`docs/s0/COMPLETION_STATUS_20261213_AR.md`. حدود العقد والتشغيل والمالية المذكورة تبقى سارية؛ لا شهادة إنتاج أو تفعيل مزود أو عامل دائم.
