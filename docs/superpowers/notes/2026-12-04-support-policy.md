# Support policy integration

Independent implementation based on `6aff7de6bf895ebb9531e6e7bb0ba258e0fd749d`.

- Import and call `install_tenant_support_policy_routes(app, engine, identify)` from
  `app.api.tenant_support_policy_routes` before the catchall. Import it before
  metadata creation; its standalone repository registers both metadata tables.
- Add `ops/044_tenant_support_policy.sql` to the migration registry. Its two tables
  exactly match the repository metadata, and `CREATE TABLE IF NOT EXISTS` supports
  metadata-created databases and repeated native migrations.
- Wire `tenantSupportPolicyPage(main, id)` from `web/tenant-support-policy.mjs` to
  an owner navigation route, e.g. `/account/tenants/:id/support-policy`, and include
  the module in offline asset/cache and help inventories. No central artifacts
  were edited by the isolated worker.
- No new persistence facade field is required: the route injects the standalone
  SQL repository into the framework-free application service. Tickets still use
  `persistence.tenant_support`; all mutations pass through `support.triage`.
- API prefix: `/api/account/tenants/{tenant_id}/support-policy`; GET returns
  `{policy}`, PUT saves full settings with `revision` and `request_key`.
  POST `/preview`, `/apply`, `/escalate` take `policy_revision` and `tickets`
  (`[{id,revision}]`, 1–20 unique tickets). Mutations also require `request_key`.
  Escalation accepts an optional explicit `assignee_id`; omission preserves the
  assignment generation. Preview does not write policy, ticket, audit or receipt.
- All requests authorize a current active owner under the tenant lock before
  checking receipts. Ticket revisions and policy revisions are checked before
  mutation. The entire batch rolls back if any item fails. A retry of a successful
  mutation returns its original receipt after current owner/state checks.

## Calendar contract

Ruling: one same-day interval per weekday, Monday first, specified as local minute
bounds `[start,end]` (`0 <= start < end <= 1440`), or `null` for a day off. At least
60 working minutes weekly. SLA priorities are 1–2400 working minutes and must not
increase with urgency. Default UTC Monday–Friday 09:00–17:00, with low/normal/high/
urgent deadlines of 2400/480/120/60 working minutes. A settings save affects no
existing ticket until explicit apply.

Ruling: deadlines start at ticket creation rounded up to the next minute; UTC
elapsed minutes count only while their local wall-clock minute is inside the
calendar. Both occurrences of a repeated DST hour count; nonexistent local
minutes do not. A hard 366-day traversal bound prevents unbounded calculations.
Cost: this is a weekly working-time SLA, with no holiday exceptions or multiple
shifts; those would require an explicit future contract. Existing individual
manual due dates remain available through support triage.

Escalation is explicitly invoked for overdue open/pending tickets only, changes
priority to urgent and optionally assigns a current active member. It does not
reset deadlines or refresh an omitted stale assignee. There is no scheduler,
background worker, external send, or production configuration change.

## Verification

Focused SQLite API/domain/support plus architecture suite: 27 tests passed.
Command: `PYTHONPATH=.:tests /tmp/plusx-qa/bin/python -m pytest tests/test_tenant_support_policy.py tests/test_tenant_support.py tests/test_architecture.py -q`. Tests include DST folds
and gaps, weekends, validation bounds, CAS, lost acknowledgement/concurrent retry,
preview immutability, stale revisions, batch rollback, assignment generation,
CSRF, cross-tenant denial, closure, ownership transfer and rejoin, and SQL replay.
`node --check web/tenant-support-policy.mjs` passed. The API fixture reuses
`test_tenant_support.app`; set `PX_SUPPORT_TEST_DATABASE_URL` for native PostgreSQL.
Root integration owns native PostgreSQL, browser acceptance, API snapshot,
central wiring, complete-suite checks and publication. No remote action taken.
