# Tenant support automation

The support-policy screen contains opt-in automation settings. Owners choose a delay (0–10080 elapsed minutes after an existing deadline) and optionally a current assignee. With no target, current assignment and its membership generation are preserved. Saving does not alter tickets. Preview is advisory; **Run one check now** performs at most 20 transitions.

Enabled means consent is recorded, not that a scheduler is running. The screen shows the last completed check, its count and a failed-attempt warning. No external channel delivery or payment is performed.

## Finite operator invocation

After applying migration `047_tenant_support_automation.sql` through the normal migration process, use the application environment and its private `DATABASE_URL`:

```sh
python tools/tenant_support_automation_worker.py --tenant-limit 25
```

Do not pass credentials in command-line arguments. The command exits after at most 25 tenants (allowed 1–100), each with at most 20 eligible tickets. JSON stdout reports `checked`, `processed`, `errors`; any tenant error produces exit code 1. Tenant transactions are independent. Queue order rotates on attempted checks, including stale consent and failures. Database-wide failure can prevent recording a failure marker; monitor exit status as well as the screen. The command does not install a schedule or a persistent worker. Operations must explicitly arrange any periodic invocation, monitor errors and verify production acceptance.

## Consent and consistency

Ownership revision and owner membership generation bind consent. Transfer away and back requires fresh approval. Configured assignees bind current active membership; removal/rejoin requires a new save. Suspended/closed tenants and inactive accounts do not execute. Current owners can inspect and replace stale settings; historical receipts never renew consent. Configuration saves use CAS revision, a form consent token bound to displayed membership/ownership generations, and request-key receipts. A changed generation requires reloading the form. Manual runs bind the displayed settings revision and keep a request-key receipt so lost acknowledgements do not start another batch.

A transaction takes the tenant ownership lock before checking consent or tickets. Existing triage writes ticket history, audit and internal notices; an additional audit identifies the automation configuration revision. A receipt uniquely identifies `(tenant, ticket, deadline)`. Manual demotion, reopening or disable/re-enable cannot repeat the same deadline. A new deadline may be escalated. Already urgent/closed tickets and tickets without deadlines are excluded. All transitions and receipts roll back together on failure. A savepoint preserves the tenant lock while the failure marker is recorded, preventing an older failure from overwriting a newer settings save or completed check. Delay is elapsed time, independent of the service calendar; changing that calendar does not rewrite existing deadlines.

## Acceptance and remaining activation

`tests/test_tenant_support_automation.py` covers settings, isolation, retries, ownership roundtrip, membership revocation, cutoff boundaries, queue limits/fairness, rollback, concurrent execution and migration replay. `tests/browser_tenant_support_automation.py` exercises the real owner screen on mobile Chromium. The same API tests run in the native PostgreSQL CI job. Production scheduling, deployment and an observed production execution remain separate operational acceptance; no such activation is claimed by this source change.
