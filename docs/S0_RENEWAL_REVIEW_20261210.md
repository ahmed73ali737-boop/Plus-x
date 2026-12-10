# Renewal acceptance review — 10 December 2026

Base: 8812f92913109e7d160943e13fd2e4ea1bfda51b.

Existing contract is one explicit owner-consented renewal. `schedule` preserves the published definition, explicit UTC period, request key, and owner/membership/lifecycle/closure fences. `apply` holds the tenant owner lock and delegates to the existing billing transaction; paid renewals remain pending manual settlement. Cancellation is replay-safe. Calendar interval validation clamps month end; there is no recurring anchor or automatic consent contract.

Fixed: while subscription enrollment or renewal scheduling is submitted, plan, date, consent and submit controls are disabled together. An explicit busy guard prevents a second invocation. Controls recover after an error. This prevents editing displayed terms while a different immutable request is being committed.

Acceptance: `tests/browser_tenant_workflows.py` intercepts the real renewal POST and asserts all four controls are disabled, then allows the request and completes scheduling/cancellation. Existing account, support-calendar and mobile checks remain in the journey.

## Single-command worker

New `worker_consent: true` is a separate, default-off consent for the one immutable scheduled command. Older rows remain manual. The request fingerprint includes this flag. The screen explains that consent grants no later cycle and no collection. Cancel the pending command to revoke; ownership, membership, lifecycle and closure fences also invalidate it. An inactive consenting account cannot run it.

`DATABASE_URL=... python tools/tenant_renewal_worker.py` is a full application preview in a rolled-back savepoint (no committed mutations). Add `--execute` for one finite pass, `--limit 1..100`, and `--after <next_after>` to resume bounded enumeration. Finish each pagination sweep then start with an empty cursor for later due dates/retries. No daemon or scheduler is installed. The query may scan manual/future rows; they consume the page limit and are skipped. `eligible` validates the full billing path, including capacity and plan availability, then rolls it back. A later execution rechecks all conditions. Exhausted commands count as blocked/errors and return CLI exit 1.

Execution holds tenant ownership and actor locks, rechecks fences, retains original dates, and rejects periods already ended. Every command has at most five persisted attempts; failure rolls back its billing savepoint before recording a safe code. Successful application, invoice and attempt commit together. A process crash before commit leaves no effect; restart recovers eligible commands. A committed command is no longer scheduled, so replay cannot create another invoice. Attempts and exhaustion are visible to the owner. After exhaustion, inspect the cause and manually apply or cancel/create a fresh consented command. A database-wide failure may prevent recording an attempt and returns a storage error; process output must be monitored by the operator.

This is not recurring renewal. Recurring cycle anchors, future prices and open-ended financial consent remain unimplemented. Native tests cover concurrent single-command workers, rollback, authority changes and bounded retries. CLI process tests exercise dry-run, execution and restart separately. No provider, real charge or persistent scheduler was activated.


تحديث لاحق: أضيفت موافقة مستقلة لسلسلة محدودة؛ راجع [دليل التجديد الدوري](RECURRING_RENEWAL_AR.md). الوصف أعلاه يوثق عقد التجديد المفرد السابق، ولا تتحول موافقاته تلقائيًا إلى سلسلة.
