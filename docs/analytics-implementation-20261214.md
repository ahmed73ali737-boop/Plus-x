# Advanced local analytics implementation — 14 December 2026

## Implementation status

This candidate implements the remaining local report calculations, bounded
saved reports, explicit local threshold alerts, and their authorized JSON, CSV
and Arabic dashboard workflows. All tests, syntax checks,
builds, browser execution, migrations and external integrations are deliberately
**unrun** under the owner's instruction to complete all implementation first.
Source reading and edits are not acceptance evidence. Nothing has been pushed,
published, deployed or connected to a provider.

The integrated continuation also includes explicitly opted-in periodic eligibility
and a bounded one-shot operator command. Its consent, state, credential/authority
fences and operational limits are specified in `docs/analytics-schedules-20261214.md`.
Existing rules stay manual; no worker or host schedule has been activated. The
combined API descriptions were generated as documentation only, without HTTP
requests, migration scripts, application lifespan workers or acceptance tests.

## Report contract

The aggregate report has `schema_version: 2` and retains the original counters,
NPS report, immutable historical rating definitions and private-row policy.

| Section | Measure and denominator | Historical / privacy rule |
| --- | --- | --- |
| `matrix` | Per-row bounded mean, fixed bins, valid-row count, omitted-row count and excluded-answer count | Labels and bounds come from the published question version. An invalid supplied row/value excludes the whole answer. Optional omitted rows do not become zero. |
| `scales` | Mean and bounded histogram of valid numeric answers | Integer rating/emoji/NPS answers and bounded continuous sliders; large identifier-like scales are excluded. |
| `allocations` | Per-option point total, mean over all valid 100-point allocations, percentage of all allocated points and nonzero count | Omitted configured options in a valid allocation contribute zero. No financial currency is inferred. |
| `rankings` | Complete-ranking mean position, first-place count/percentage, rank-position counts and Borda points | Invalid, duplicate, partial and unknown-option rankings are excluded. Exact rank-sum ties share competition rank; lower mean rank is better. |
| `time_series` | Received-record totals by kind, with explicit UTC boundaries and empty intervals | Maximum 366 buckets. Auto selects hour/day/week/month. Explicit overlarge grids return an unavailable reason without truncating other totals. Weeks begin Monday. Partial boundary buckets and unfinished windows are identified. |
| `comparison` | Current, previous, absolute change, count percentage change and both denominators | Requires explicit start/end; preceding interval has exactly the same UTC duration and authorized sources. Scale changes use points; zero baselines have no invented percentage. Questions never match across different versions. |
| `groups` | Counts by allowed source, source site, or a configured categorical answer on the same received response | No visitor, session, contact or free-text joins. Score cells require five valid answers. Counts remain ordinary record counts. Maximum 100 groups and 100 score cells per group, with omission counts. |

Missing question answers are measured within received forms where the historical
question was visible. They do not describe abandoned forms or records still in
an offline outbox. Matrix fractions remain valid because the collection contract
accepts them; their histogram uses bounded ranges instead of arbitrary labels.

Categorical response groups are not verified-person cohorts or longitudinal
retention. They use a configured single-category/yes-no answer in the same
submission. The existing browser/session counters remain explicitly unverified.
Five-answer score suppression is not a claim of anonymity, and category counts
are not suppressed.

## API and export

The existing `/api/admin/sites/{sid}/metrics` and `.csv` routes accept:

- `received_from`, `received_until`, `kind`, `source` as before.
- `bucket`: `auto`, `hour`, `day`, `week`, `month`.
- `comparison`: `none`, `previous_period`; the latter requires both date bounds.
- `group_by`: `none`, `source`, `site`, `question`.
- `cohort`: an exact server-supplied key such as `agency-a / v2 / segment`, only
  with question grouping. Historical definitions are loaded only inside the
  authorized scope, including an empty selected period.

Unknown or repeated query parameters are rejected. Both periods are loaded in
one repository call using the same authorized source IDs, then separated by
inclusive-start/exclusive-end instants. Source scope is not broadened to get a
comparison baseline. Event/platform and read-only analysts remain aggregate-only.

CSV is an explicit scalar projection. New columns preserve bucket bounds,
comparison periods, scales, rank positions and grouping dimensions. Existing
formula neutralization applies to every configured label. Contact rows, written
notes, free answers and identity values are never exported through this route.

## Dashboard behavior

The report offers UTC bucket size, equal previous-period comparison, and safe
record grouping alongside the original filters. It displays units, denominators,
missing/invalid answers, empty selections, partial periods, unavailable baselines,
small-cell suppression and bounded-result notices. Long tables are created when
expanded, and expansion survives the five-second report refresh. Existing
request-generation and workspace-disposal guards protect the new sections and
CSV links. Authorization errors clear the report and stop polling; temporary
errors retain marked-old aggregates and remove private rows/export controls.

## Integration handoff

The analytics agent has not edited central migration/table registration,
`app/server.py`, global ports, `web/admin.mjs`, `web/sw.js`, or help JSON.

1. Add `/assets/admin-metrics-details.mjs` and `/assets/admin-metrics-history.mjs` to the service worker's local asset
   list when integrating the complete implementation batch. Apply the root's
   normal cache version update for that batch.
2. Register `ops/057_analytics_history.sql` in `app/core/migrations.py` and import
   `analytics_history_tables as _analytics_history_tables` at the end of central
   persistence `tables.py`.
3. Import `AnalyticsHistoryRepository` from `app.application.analytics_history_port`
   in global ports and add `Persistence.analytics_history: AnalyticsHistoryRepository`.
   In the SQL installer import `SqlAnalyticsHistory` from
   `app.infrastructure.persistence.analytics_history_repository` and install
   `analytics_history=SqlAnalyticsHistory()`.
4. Import `install_analytics_history_routes` from `app.api.analytics_history_routes`
   in the composition root and call it with `(app, engine, identify)` using the
   existing identity/CSRF function. Its seven paths contain nine operations:
   GET history, POST snapshots, GET snapshot CSV, GET/DELETE snapshot,
   POST rules, PATCH/DELETE rule, POST rule/evaluate, below
   `/api/admin/sites/{sid}/metrics/history`.
5. Integrate the root SQL062 `authority_epochs` helper and the storage wave's
   `tenant_usage.check_retained_capacity(tx, tenant_id, operation='storage_bytes')`
   before exercising history. The SQL adapter alone reads authority generations.
   Registered-v2 inventory should count every extant mapped snapshot's exact
   `size_bytes`, including expired and legally held rows until physically cleaned. Platform/unmapped
   snapshots have `tenant_id=None` and must be disclosed as outside that inventory.
6. Integrate the root unsubscribed-policy `reports` operation key. New snapshot
   creation, after idempotent replay, checks `export_jobs` and `storage_bytes`
   plus the reports feature. New/edited/re-enabled/evaluated rules check
   `reports`. Reads, history, stored CSV, deletes and disabling rules do not invoke
   new-use gates. Legal holds independently prohibit deletion of held snapshots.
   Paused-rule status evaluation creates no new alert/analysis.
7. Regenerate or edit the API/OpenAPI contract artifacts after all implementation
   is complete. Both metrics GET routes now expose the four new query parameters,
   and the nine history operations need registration in contract artifacts.
8. Incorporate the above measure definitions and limitations into report help.
9. Run the prepared acceptance scope only after the owner permits checks. Do
   not treat prior CI evidence as covering these changed bytes.

## Saved reports and local alerts

Snapshots contain only the explicit aggregate allowlist from report schema 2.
They never serialize manager-only contact rows, written notes, raw identifiers,
future private report fields or export permissions. A missing upper bound is
frozen on creation; the dashboard uses the displayed report's generation time.
Snapshot names and configured labels remain ordinary administrator-authored text,
with spreadsheet escaping applied at CSV export.

Each actor/site normally retains the latest 20 snapshots, each at most 524,288
UTF-8 bytes of JSON Text. Logical expiry is 30 days, enforced on every read.
Physical cleanup runs when history is opened, a snapshot is created or a local
rule is evaluated; there is no new retention worker. A monotonically increasing
actor/site sequence decides eviction even when creation timestamps tie. The UI
states the expiry, oldest-snapshot eviction and cleanup behavior before saving.
Cleanup affects these report copies only; original submissions and financial or
evidence records remain intact.

An active tenant legal hold overrides physical snapshot cleanup and manual
deletion. Protection follows the snapshot's recorded `tenant_id`, including if a
resource is subsequently remapped. Held snapshots remain stored and continue to
consume registered bytes and the actor/site count even after the 30-day viewing
period ends. Expired or unauthorized payloads remain inaccessible. Creation
blocks at 20 retained snapshots when the current tenant or any retained snapshot
is under hold; idempotent replay of an unexpired existing snapshot still succeeds.
The API exposes only retention counts and each visible snapshot's hold flag. The
UI explains the hold, hides protected delete actions and directs the user to the
tenant owner when capacity is blocked. Lifting a hold permits ordinary cleanup on
the next history operation. Platform snapshots with `tenant_id=None` keep the
normal ephemeral retention. Alert-event retention is unchanged.

Access is personal to the creator and reauthorized on every operation. The scope
fingerprint covers the exact current source sites, tenant bindings, actor role,
tenant membership generations, site grants, organization memberships and root
authority epochs for users, assignments, organizations, memberships and
participations. Source facts are explicitly sorted by source ID, so an unchanged
authorized scope does not change merely because repository iteration order does.
A suspend/restore or leave/rejoin cycle cannot revive an old
artifact's scope. Old unavailable rule IDs can be deleted by their owner without
exposing their old names or definitions. A new published question version does
not rewrite a saved snapshot.

The actor/site history lock serializes capacity, retention and cooldown updates
on SQLite and PostgreSQL. Current and recorded snapshot tenant ownership locks
are acquired first, sharing the lock used by tenant hold changes.
Snapshot insertion and pruning happen in the same transaction as the registered
storage-capacity guard: a denied addition rolls back both the new snapshot and
any provisional eviction. No historical usage ledger is fabricated for existing
bytes; the inventory reads the retained snapshot rows themselves.

History audit metadata adds `tenant_id` only from the currently authorized root
report context when it is a 1–64 character CODE identifier. Platform aggregates
do not borrow a tenant ID from their source rows. Names, rule definitions,
thresholds, filters and report payloads never enter these audit details. Snapshot
CSV uses the same authorized context for its artifact read and audit attribution.
The underlying audit records the following bounded fields; `tenant_id` is optional
on every action. The integrated generic tenant activity/export view deliberately
projects only `tenant_id`, `snapshot_id` or `rule_id`, plus `revision` on a rule
update. It does not expose the richer details or a report payload:

| Action | Existing allowed detail fields, in addition to optional `tenant_id` |
| --- | --- |
| `metrics_snapshot_created` | `snapshot_id`, `size_bytes`, `expires_at`, `sensitive_fields_included` |
| `metrics_snapshot_export` | `snapshot_id`, `sensitive_fields_included` |
| `metrics_snapshot_deleted` | `snapshot_id` |
| `metrics_local_rule_created` | `rule_id`, `delivery` |
| `metrics_local_rule_updated` | `rule_id`, `revision` |
| `metrics_local_rule_deleted` | `rule_id` |
| `metrics_local_rule_evaluated` | `rule_id`, `status`, `delivery` |

Each actor/site can define up to 20 local rules. Rules choose a server-enumerated
metric/immutable version, numeric comparison, fixed rolling UTC window of 1–720
hours, minimum 5–1,000,000 valid answers for score metrics, and cooldown of
1–10,080 minutes. Record counters may alert at zero. A missing metric or small
score sample cannot trigger. An explicit POST evaluates one rule; dashboard
refresh never evaluates it. Only satisfied conditions outside the stored cooldown
create local history, bounded to the latest 100 events within 30 days. Rule
edits preserve `last_triggered_at`; optimistic revisions reject stale changes.
No external delivery, provider calls, notification queue or persistent background
worker is introduced. Explicit owner consent can now add periodic eligibility to
an enabled rule; the separate one-shot command uses the same evaluator, cooldown
and event writer. Rule edits and disabling pause that eligibility. The command
and host scheduling remain unrun, and the UI distinguishes a due time from an
actual completed evaluation. See the scheduling contract for its exact limits.

## Prepared acceptance scope — not executed

- `tests/test_metrics_advanced.py`: complete/invalid/fractional matrix values,
  per-row missingness, allocation zeros and denominators, ranking ties and
  completeness, immutable versions, bounded scales, UTC offsets/calendar gaps,
  bucket bounds, exact comparison periods/zero baselines, safe response groups,
  small score suppression, group bounds and CSV privacy/formula safety.
- `tests/test_metrics_reporting_privacy.py`: existing privacy/authorization
  coverage plus one-query comparison scope, empty historical group definitions,
  forbidden cohort source lookup, and matching HTTP JSON/CSV filters.
- `tests/metrics_dashboard_contract.mjs`: prepared DOM-like generation races,
  explicit-bound validation, parameter/export propagation, stale/private states,
  forbidden-scope polling shutdown, disposal and lazy expanded-table persistence,
  snapshot retention copy, idempotency-key retry behavior, new-use-policy failures
  preserving history controls, legal-hold read/delete/capacity states and
  history-generation disposal.
  This is not real-browser accessibility, rendering, performance or deployment
  acceptance.
- `tests/test_analytics_history.py`: aggregate snapshot allowlist and UTF-8 byte
  bound, finite thresholds and no delivery override, exact UTC cooldown boundary,
  small sample exclusion, zero-count alerts, SQL sequence-based retention,
  actor/site isolation, expiry, original-tenant legal holds, platform expiry,
  hold release cleanup, revision fencing and durable epoch cycles.
- Additional cases in `tests/test_metrics_reporting_privacy.py` cover aggregate
  immutable/idempotent snapshots, changed authority/membership generations,
  registered-quota rollback including provisional eviction, concurrent SQLite
  evaluations producing one local alert, retained cooldown after edits, CSRF
  delegation, legal-hold cap/replay/deletion/expired-access behavior and new-use
  policy preserving historical read/delete/disable. Additional prepared cases
  cover source-order-independent saved access, exact audit field projection for
  tenant and platform scopes, and omission of malformed tenant identifiers.
  These use synthetic actors and test adapters; real authorization/migration
  acceptance remains part of the final project gate.
- Subsequent authorized verification must include the final combined source,
  database/API contracts, real-browser RTL/mobile behavior and the normal required
  project gates. Those checks remain open.
