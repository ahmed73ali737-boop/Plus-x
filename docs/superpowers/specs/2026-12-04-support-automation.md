# Opt-in support escalation

The tenant owner can configure automatic escalation of existing overdue support tickets to urgent from the support-policy screen. Disabled by default. Delay is an integer from 0 to 10080 minutes; an optional current member may receive the escalation. Without a target, assignment and its membership generation remain unchanged. This feature never invents deadlines or sends external messages.

Consent binds current owner, ownership revision and membership generation; configured assignees bind membership generation. Transfer, removal/rejoin, inactive accounts and tenant suspension/closure prevent execution. A new owner must explicitly save current configuration. Receipts never revive consent. Fresh settings submissions carry a token for the displayed ownership/membership generations, rejecting delayed first saves after a generation change.

Each finite execution processes at most 20 eligible tickets per tenant. Each deadline is escalated at most once, including after manual demotion/reopening. Changed deadlines can become eligible again. Tenant locking serializes consent, ownership, ticket transitions and receipts. Existing triage creates timeline, audit and internal notifications in the same transaction; additional audit identifies automation revision.

GET/PUT support-policy/automation expose owner-only settings and CAS revision. POST preview is nonmutating; POST run performs a bounded check with expected settings revision and a request-key receipt, so a lost acknowledgement cannot start another batch. CLI processes 25 tenants by default, maximum 100, selecting least recently checked enabled configurations for fairness. No scheduler or persistent worker is installed. UI distinguishes enabled consent from observed execution and explains operational activation.

Acceptance: input/CAS/retry; isolation and CSRF; ownership roundtrip and membership generation; due cutoff, closed/urgent skips; exactly-once deadline and rollback; concurrency; finite fair selection; SQLite/PostgreSQL migrations; browser configuration/preview/run/reload/disable; full regression and unchanged CI gates.
