# Explicit local alert scheduling — source handoff, 14 December 2026

## Status and scope

This source adds owner-consented periodic eligibility to existing local threshold
rules and a bounded, one-shot operator command. No command has been run. No
daemon, host schedule, provider, delivery queue or external message is created or
activated. All tests, browser/HTTP acceptance, compilation, lint, migrations and
other checks remain **unrun** under the owner's implementation-first instruction.
Source reading is not acceptance evidence.

Rules remain manual until their original owner explicitly chooses an interval
and affirms the displayed consent. Existing rules receive no schedule rows and
there is no migration backfill. The interval input is blank and the consent box
is unchecked on every new choice or reconfirmation. Technical bounds are
15–10,080 minutes and at most 100 selected rules per operator pass; these bounds
do not approve any operational host schedule. The default batch limit is 25.

## Owner workflow and persisted state

The Arabic metrics history shows **«جدولة تقييم محلي باختيارك»** under each
authorized rule. The form uses **«الفاصل الذي تختاره — دقائق»**, the consent
text below, and **«حفظ الموافقة وتفعيل الجدولة المحلية»**:

> أوافق على تقييم هذه القاعدة دوريًا محليًا بالفاصل الذي اخترته، عند تشغيل دفعة مصرح بها، مع صلاحياتي الحالية ودون إرسال خارجي.

**«إيقاف الجدولة»** pauses an active schedule. **«إلغاء الجدولة»** cancels the
current schedule without deleting the rule. **«اختيار جدولة جديدة أو إعادة
تأكيدها»** opens a blank explicit choice. Editing or disabling a rule pauses its
active schedule in the same transaction; re-enabling the rule does not resume
that schedule. New consent always sets the first due time to consent time plus
the chosen interval, including after pause, cancellation or error.

| Stored state / displayed status | Meaning and next action |
| --- | --- |
| No row / `unconfigured` | Manual only; no owner opt-in exists. |
| `active` / `scheduled` | Awaiting the next eligibility time; this does not claim a host worker is running. |
| `active` / `due` | Due as of the displayed read time; awaiting an explicit operator pass. |
| `paused` | Owner pause or rule edit/disable; a new choice and consent are required to resume. |
| `cancelled` | Owner cancelled; no next due time. Rule deletion physically removes the schedule row. |
| `blocked` | Current authority, credentials or admission no longer allow execution; no automatic retry. |
| `error` | Evaluation failed and its provisional writes were rolled back; no automatic retry. |

The owner sees the observed-at time, chosen interval, next due time, last attempt,
last periodic evaluation and fixed outcome, skipped intervals, a fixed error
reason, and the latest consent time and rule revision. Refreshing history reads
state; report polling never evaluates a rule or creates a schedule.

The row is **current configuration and current consent**, not an immutable
consent archive. It retains only the latest settings request receipt. Rule
deletion removes it, while existing audit history records the actions. Tenant
retention inventory should classify it as `review_required` with the label
**«جدولة التنبيهات وموافقاتها الحالية»**. The direct nullable `tenant_id` records
the root tenant at consent. A platform aggregate remains unmapped; do not infer
ownership from source tenants.

## API contract

The existing authenticated history installer adds one CSRF-protected operation:

`PUT /api/admin/sites/{sid}/metrics/history/rules/{ident}/schedule`

An explicit enable or reconfirm request contains:

```json
{
  "mode": "enable",
  "revision": 0,
  "rule_revision": 1,
  "interval_minutes": 30,
  "consent": true,
  "consent_version": 1,
  "request_key": "owner-chosen-request-key"
}
```

`revision` is the current schedule revision, or zero if absent; `rule_revision`
is the currently displayed rule revision. Pause and cancel accept only `mode`,
`revision` and `request_key`. Unknown fields, an owner override, delivery fields,
coerced booleans/numbers and out-of-range intervals are rejected. Actors cannot
schedule another actor's rule. Enable/reconfirm requires a live original owner,
completed password setup, current rule scope, an enabled rule and the existing
reports feature/`reports` new-operation gates. Read, pause, cancel and deletion
keep their existing read-authorization requirements without new-use gates.

The response is `{schedule, replayed}`. A replay of the latest identical request
does not change due time or revive a stopped schedule. A changed request body
under that key conflicts; stale schedule or rule revisions conflict. Changed
credentials require fresh consent. A changed scope exposes only an owned rule's
opaque ID, rule revision and schedule revision for cancellation/deletion; its
old names, thresholds, schedule configuration, events and results remain hidden.

The existing history GET adds `rules[].schedule`, `schedule_consent_version: 1`,
`schedule_execution: "operator_one_shot_only"`, and
`evaluation_mode: "manual_or_explicit_opt_in_one_shot"`. `limits` adds
`schedule_interval_min`, `schedule_interval_max` and `schedule_batch_max`.
`unavailable_rules[]` adds only `schedule_revision` to the existing opaque fields.

## One-shot execution and privacy contract

`tools/analytics_schedule_worker.py` requires an explicit `DATABASE_URL` and
already-applied approved schema. Its default invocation previews at most the
chosen limit of due IDs. `--limit` accepts 1–100. `--execute` is an **explicit
operator action** to attempt that one bounded pass of owner-consented rules. The
command never installs a schedule, migrates schema, loops, starts the web server
or delivers externally. Host activation and an operating cadence remain separate
decisions; this source does not make them.

Preview returns selected rule/site IDs and `due_unverified`, with counts. It does
not calculate metrics, predict authorization, or expose rule titles, filters,
thresholds, owners, credential fingerprints or metric values. Execution returns
IDs, counts and fixed outcome codes. Driver/commit failures do not emit raw
exception text or SQL parameters. Fatal storage setup/selection failure produces
`ANALYTICS_SCHEDULE_STORAGE_UNAVAILABLE`; a failed per-rule transaction reports
`storage_failed`. A database failure may prevent persisting a stopped state;
there is no retry within that pass, and the operator must resolve storage before
any further attempt.

Each candidate gets its own transaction. The command locks and reloads the
original owner's current account first, acquires tenant ownership locks, then
the existing actor/site history lock. It rechecks the due revision, live read
scope, durable authority epochs, tenant ownership/state revisions, password
fingerprint and setup state, explicit consent version and rule definition. The
definition fence excludes evaluation-only revision changes, so manual evaluation
does not revoke a valid schedule. Manual and scheduled evaluation use the same
application function, persisted cooldown, event writer, privacy rules and lock.
Concurrent passes cannot both commit the same due revision; manual evaluation
and periodic evaluation cannot create duplicate cooldown alerts.

Evaluation, cooldown, local event/pruning, schedule advancement and audit are
atomic. An evaluation exception rolls back that work to a savepoint before a
fixed blocked/error state is persisted outside it. Inactive/revoked owners,
changed credentials/authority and other blocked states have no next due time,
preventing repeated automatic failures. Scope fingerprints now include current
tenant owner ID, ownership revision, state revision and state. Old recorded
snapshot tenants remain lock-only retention facts; they do not broaden current
authorization or alter existing legal-hold rules.

A successful attempt schedules the next eligibility from completion time plus
the interval. Missed intervals are counted and skipped, never replayed. Each
selected rule is attempted at most once per pass, with no follow-up loop even
when `more_due_possible` is true. A missing metric or small valid sample remains
the existing safe, non-triggering evaluator outcome. Delivery remains in-app only.

## Central integration hooks

The scheduler commit intentionally leaves central registration, service-worker,
global ports, help and audit catalog files to the integration coordinator.

| Hook | Exact source contract |
| --- | --- |
| Migration | Register `ops/063_analytics_schedules.sql` in the existing ordered migration list. No backfill. |
| Metadata | Import `analytics_schedule_tables as _analytics_schedule_tables` alongside the existing central metadata imports. Table: `px_analytics_schedules`. |
| Persistence | Existing `SqlAnalyticsHistory` inherits `SqlAnalyticsSchedules`; the existing `persistence.analytics_history` property and SQL installer suffice. Its protocol is extended in place. |
| Route | Existing `install_analytics_history_routes` now installs the schedule PUT above. History has ten operations after integration. |
| Asset | Add `/assets/admin-metrics-schedule.mjs` to the local service-worker asset list and use the root batch's cache-version update. |
| Tenant inventory | Count current schedule rows by their explicit nullable `tenant_id`; classify `review_required`, do not infer platform ownership or expose configuration/hash fields. |
| API artifacts | Regenerate the combined API descriptions only when implementation is complete and execution is authorized. |
| Help | Update `admin.metrics` with the explicit form labels, manual default, technical limits, read-time state, cancellation/resumption and one-shot operational boundary above. |

Audit details contain only the following bounded server-derived fields; nullable
`tenant_id` is omitted for platform scope. The generic tenant activity serializer
can continue projecting only `tenant_id`, `rule_id` and `revision`, with no
thresholds, definitions, private labels, values or credentials.

| Action | Detail fields in addition to optional `tenant_id` |
| --- | --- |
| `metrics_local_schedule_changed` | `rule_id`, `revision`, `mode` |
| `metrics_local_schedule_evaluated` | `rule_id`, `revision`, `status` |
| `metrics_local_schedule_stopped` | `rule_id`, `revision`, `state`, `reason` |

## Prepared acceptance — unrun

`tests/test_analytics_schedules.py` prepares strict consent/interval validation,
manual defaults, replay and revision fencing, CSRF/owner isolation, private-free
preview, concurrent manual/periodic cooldown and duplicate due passes,
no catch-up burst, credential/authority/tenant cycles, admission denial with
continued pause/cancel access, old-scope minimal controls, rule edit/disable/delete
handling, and savepoint rollback before durable stopped state. Fixtures use only
synthetic local rows and accounts. `tests/test_metrics_reporting_privacy.py` adds
the tenant revision fingerprint case; `tests/metrics_dashboard_contract.mjs`
prepares blank interval, unchecked consent, explicit payload, due-state and
disabled-rule UI cases. None has been executed.

Final combined migration/database/API/UI acceptance, PostgreSQL concurrency,
real-browser scheduling behavior, operating cadence, host activation and
external delivery remain outside this source handoff. No prior pass claim is
reused for these source bytes.
