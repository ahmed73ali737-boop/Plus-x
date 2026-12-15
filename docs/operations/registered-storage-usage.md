# Registered storage and export-byte quotas

## Delivery status

The local implementation is source-complete in the storage continuation branch. **All automated tests, syntax/lint checks, browser checks, migrations, scanners, and operational cleanup are deliberately UNRUN**, at the owner's direction until all implementation is integrated. No remote publication, provider operation, real message, payment, migration execution, or financial adjustment is included.

This document describes implemented behavior and the remaining composition hooks. It is not a claim that the deferred acceptance cases have passed.

## Immutable policy compatibility

`usage_policy` retains the original required `enabled` and three legacy limit keys. `storage_scope` and the `export_bytes` limit are additive, explicit choices in a newly published plan version. The normal catalog's version immutability and subscription workflow remain authoritative; the quota code never updates an existing plan, subscription price, invoice, payment, or entitlement by itself.

| Policy term | Meaning |
| --- | --- |
| Missing `storage_scope` | Original `chat_files-v1` denominator. The normalization function preserves the original definition shape. |
| `storage_scope: "chat_files-v1"` | All retained registered chat files, as before. Other known components are displayed separately. |
| `storage_scope: "registered-v2"` | Chat files + explicitly registered public media + retained private tenant audit exports + mapped analytics snapshot rows + pending exact export reservations. |
| Missing `limits.export_bytes` | This metric is not configured. The API returns `used: null`, `metered: false`, and `not_metered_unknown_history`; the UI does not call it zero or unlimited. |
| Present `limits.export_bytes: null` | Explicit metering with no numeric operational cap for the configured metric. Existing global export safety limits still apply. |
| Present numeric limit | Nonnegative safe integer. Zero prevents any positive new amount. No fee or deletion follows a refusal. |

The new-plan editor defaults to the explicit registered scope. Opening an existing plan without a scope retains the chat-only choice. Export-byte measurement has a separate checkbox, so merely editing an old plan does not silently enable the new metric. Publishing or applying a version remains the existing explicit workflow.

Period counters include consumed and reserved operations. `chat_messages` and `export_jobs` retain their existing meaning. The new `export_bytes` metric covers exact UTF-8 bytes of **completed background tenant audit-export artifacts**, once per successful job, in the effective period used immediately before publication. Repeated downloads do not add bytes. Synchronous analytics CSV and other export systems are not included. Historical export-byte totals are never backfilled from today's inventory.

## Truthful storage inventory

The account usage endpoint returns `storage_inventory` separately from the policy-covered `metrics.storage_bytes.used` value. The latter follows the immutable scope of the displayed effective/historical version.

| Inventory component | Source and treatment |
| --- | --- |
| `chat_files` | Existing `px_tenant_chat_files.size` for the tenant. |
| `public_media` | `px_registered_public_media.size_bytes`, once per tenant and SHA-256. |
| `audit_exports` | Existing private export job rows with a non-null artifact pointer and exact stored size. Includes old known completed artifacts, without pretending they generated historical period usage. |
| `analytics_snapshots` | Every extant `px_analytics_snapshots.size_bytes` row whose stored `tenant_id` matches. Includes expired but unpruned and held rows. Null/platform ownership is excluded. |
| `export_reservations` | Exact staged artifact sizes admitted before publication. These are pending capacity, not files claimed to be published. |
| `retained_bytes` | Sum of the first four components. |
| `capacity_bytes` | Retained bytes plus active export reservations; this is the registered-v2 denominator. |

This is a **tenant logical-byte inventory**, not a physical disk scan. One public file reused by two pages of one tenant counts once. The same file explicitly registered by two tenants counts fully for each tenant, even though the immutable physical file can be shared. No existing file's tenant is guessed from its URL, creator, site text, or filesystem location.

Excluded byte totals are explicitly unknown (`excluded_bytes: null`): legacy public media without registration, certificate assets, unassigned/platform snapshots, external URLs, database/index/backup overhead, and private export temporary or unreferenced attempt files. Those operational files retain their existing worker safety caps and retention behavior. The UI explains this coverage rather than presenting a total for the entire installation.

## Public media workflow

1. Studio captures the originating page ID before opening the upload panel. The panel reads `/api/admin/sites/{site_id}/media-scope`, displays the page and current tenant, and keeps that target fixed if Studio later selects another page.
2. `POST /api/admin/media` requires exactly `site_id`, `tenant_id`, `request_key`, and `base64`. It validates bounded input and the existing PNG/JPEG/WebP/MP4 content signatures, with the existing 4 MiB file maximum.
3. The application locks the live actor before the tenant, requires existing site-management permission and current tenant membership, and checks that the explicit tenant still owns the site. Platform/unmapped sites cannot create new tenant registrations. Existing unregistered public URLs continue to be served.
4. The tenant/site/actor/membership-generation/request-key receipt rejects a different payload under the same key. An exact authorized replay returns the saved result without adding bytes or rewriting the file. A changed membership generation cannot replay a previous membership's receipt.
5. The transaction inserts a tenant/hash registration only when needed and a tenant/hash/site binding. The storage guard checks the resulting inventory before file publication. Failed checks or file writes roll back registry and receipt changes.
6. The artifact adapter writes an immutable content-addressed file atomically, refuses symlink traversal, and never overwrites conflicting existing content. The receipt records the resulting public URL, explicit ownership, logical bytes added, and admitted quota terms. Names, arbitrary URLs, and base64 data are absent from audit details.

The public file remains public by URL; this registration is ownership/accounting, not a new private-media access control system. Saving a campaign or page draft is still a separate editorial action. New registrations do not rewrite existing campaign approval snapshots.

Filesystem creation and database commit cannot form one database transaction. If commit fails after the immutable file is written, an unregistered physical file may remain. It is neither charged nor assigned to a guessed tenant. A later explicit upload can register the verified identical content. This change deliberately provides no automatic deletion of shared or legacy media.

## Export admission, replay, failure, and expiry

Existing request-key idempotency, owner authority, safety caps, lease fencing, private staging, and consistent snapshot export stay in place. The new byte flow is:

1. Reserve the existing export-job operation when the request is admitted. A reclaimed attempt releases the previous attempt's pending bytes and readmits its job operation under current terms.
2. Build the private bounded file from the consistent snapshot. No partial file is downloadable. Private staging remains governed by the existing per-file, retained-job, free-disk, and attempt bounds.
3. After closing the read snapshot and fsyncing the file, reacquire actor → tenant → job locks, verify the live lease/expiry/authority, and reserve its **exact** bytes in a short transaction. This avoids introducing quota writes inside a SQLite snapshot-read transaction.
4. Immediately before publication, reacquire the same locks and recheck exact bytes against current effective policy and current capacity. A concurrent plan change, new capacity consumer, cancellation, expiry, or authority change cannot expose an oversized artifact. If the effective period changed, an unconsumed byte reservation moves to the current period while its released original record is retained.
5. Publish privately and set the complete job pointer/size under the live fence; convert the job and optional byte counters from reserved to consumed and the pending storage reservation to published in the same business transaction. The known job artifact replaces the reservation in inventory, so bytes are not counted twice.
6. Failure, cancellation, expired pending jobs, and reclaimed attempts release unconsumed reservations. A stale worker cannot release its replacement's reservation. Successful period usage remains consumed after artifact expiry; actual retained capacity falls only after the file is removed and its pointer is cleared.

Admission snapshots preserve plan/version/period/limit and `financial_effect: none`. Byte-ledger and storage receipts retain retry/admission history, including changed exact sizes and policy terms. The new `px_tenant_export_byte_usage` companion ledger avoids rewriting the original historical usage-table constraint. Usage history merges both ledgers with the existing stable cursor ordering.

`require_new` is preserved. The new byte metric maps to the existing `export_jobs` operation gate for explicitly transitioned unsubscribed tenants; no unknown operation is passed to that policy.

## Legal holds

Tenant hold changes and export cleanup share the tenant ownership lock. Cleanup reads the current hold after acquiring that lock. An expired held completed artifact remains physically retained and counted, while download authorization still rejects expiry. The worker resumes ordinary expiry cleanup after the hold is lifted; this does not grant bulk erasure permission.

Expired held queued/running jobs stop and release their pending job/byte reservations without fabricating a retained completed file. Their private attempts are preserved under the hold. Candidate selection excludes already-stopped held jobs, so they cannot fill the first cleanup batch indefinitely and starve other tenants. Export rows expose `retained_under_hold` without exposing private artifact paths.

Analytics-history code applies its own hold-aware pruning/deletion to the snapshot's original stored tenant. This inventory counts all retained mapped rows without filtering on visibility or expiry.

## Required root composition hooks

These shared files are intentionally left to the root integrator:

- Register `app.infrastructure.persistence.registered_storage_tables` with the metadata composition root and add `ops/060_registered_storage_usage.sql` to the ordered migrations. Integrate analytics-history SQL057/table registration first. The expanded existing `SqlTenantUsage` binding and `TenantUsageRepository` port need no new persistence service name.
- Remove the previous unscoped `POST /api/admin/media` function from `app/server.py`. Import `install_registered_media_routes` and `RegisteredPublicMedia`, then call `install_registered_media_routes(app, engine, identify, RegisteredPublicMedia(media_dir))` before the fallback route. Keep the existing `/media/{name}` read route and directory creation.
- In `web/admin.mjs`, import `openRegisteredMediaUpload` from `./registered-media.mjs` and implement its existing upload handler as `return openRegisteredMediaUpload({siteId: current.id})`. Keep the separate `fileBase64` helper used by imports. The campaign module already uses `registeredMediaUpload`.
- Include `registered-media.mjs` in the static/service-worker manifest and normal version bump. The other edited UI modules are existing assets.
- Add `tenant_media_registered` and `tenant_media_linked` to the redacted tenant audit vocabulary, each with `('tenant_id', 'site_id', 'media_id')`. Root is coordinating this with the shared activity catalog.
- Analytics snapshot creation calls `tenant_usage.check_retained_capacity(tx, tenant_id, operation='storage_bytes')` after insert/prune, before audit, in the same transaction. Tenant locks must precede owner/site history locks. Nullable/platform tenant IDs must not be passed to the guard. Agent history commit `4176853` supplies this hook.

The root may replace the export action free-text filter with its shared safe-action catalog after this commit. This implementation changes export receipts/status/hold presentation only, leaving that filter owned by root.

## Deferred acceptance

`tests/test_registered_storage_usage.py` is prepared and **unrun**. It covers old policy preservation and unknown history, explicit ownership, exact media retries and conflicts, same-tenant and cross-tenant deduplication, concurrent admission, file-write rollback, pre-publication export refusal, publication-failure retry, cancellation release, held completed/pending expiry, and mapped versus platform snapshot inventory. Existing usage, billing, export, campaign, and analytics-history cases remain relevant. The optional native PostgreSQL fixture is required for actual PostgreSQL locking evidence; SQLite results alone would not establish it.

The final authorized UI pass should cover Arabic scope labels, changing Studio selection while a dialog remains open, a lost upload response followed by the same-key retry, a changed tenant mapping, over-limit/inactive errors with preserved input, old/new plan editor defaults, unknown byte history, retained/reserved totals, failed-export retry, and held expiry. No browser, syntax checker, migration, scanner, or test has been run in this implementation phase.

## Account and snapshot inventories, 2026-12-15

The account usage panel links to the certificate library at `/certificates`.
Opening its storage panel requests `GET /api/self-certificates/storage`.
The live account history permission applies even when new issuance is paused.
The server uses only the session account ID. It groups retained asset rows by
kind (background, stamp, final, thumbnail, export) and sums their stored
`size_bytes`. An asset used by several revisions counts once. Distinct records
with identical file content count separately. Cleanup affects the next read.
This is a registry total. It does not verify physical file presence. The
response excludes object names, IDs, digests, and source metadata.

The report history response includes `visible_storage` with exact `bytes`,
`unmapped_count` and `unmapped_bytes` for the returned snapshot page. The
unmapped subset uses the original null tenant reference. The summary follows
the same owner, page, grant generation, expiry and visibility filters as the
displayed snapshots. Expired snapshots retained under a hold are absent from
this view and remain subject to existing tenant inventory rules.

Neither view assigns ownership, modifies plan versions, changes the registered-v2
denominator or posts a financial entry. Legacy media and operational storage
still have no inferred tenant allocation. Regression cases are in
`tests/test_certificate_storage_inventory.py`, `tests/browser_certificate_storage.py`,
`tests/test_metrics_reporting_privacy.py` and `tests/metrics_dashboard_contract.mjs`.

## جرد الكتل على مضيف الاختبار

يستخدم `tools/physical_inventory.py` عدد الكتل مضروبًا في 512 على الأنظمة التي توفر `st_blocks`. على Windows يقرأ `AllocationSize` من `FileStandardInfo` بمقبض الملف بعد مطابقة هويته وعدد الروابط. تُستبعد نقاط إعادة التحليل والروابط الرمزية ولا يُتبع مسارها. استخدم مجلدات مخصصة ثابتة أثناء الجرد.

التخصيص على نظام الملفات قد يختلف عن الحجم المنطقي وعن التكلفة التي يحسبها المزود. عند تعذر القراءة يظهر `read_errors` و`incomplete_scan` وتبقى وحدات الملف غير محتسبة. لا تستبدلها بحجم المحتوى ولا تعتمد المجموع الناقص للفوترة. تظل الملفات ذات الروابط المتعددة خارج إسناد المستأجر. الاختبار `tests/test_physical_inventory.py` ينشئ مجلدات مؤقتة ويختبر الوصلات وتكرار الروابط وفشل القياس.
