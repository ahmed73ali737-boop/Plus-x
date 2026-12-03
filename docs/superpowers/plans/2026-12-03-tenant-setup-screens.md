# Tenant setup screens follow-up

User explicitly requests resource ownership, provider/currency/channel and retention configuration from interfaces, not chat answers. Base is merged PR83 (66cf1b9). Routine implementation and eventual verified push/merge already authorized.

- Integrate owner-only durable service settings with revision/replay, supported currency preference, explicit retention default, and external provider draft/secret references. Never claim provider activation.
- Integrate platform-only initial ownership wizard: full explicit component assignments, existing validator/fingerprint and downloadable CLI plan; receipt-only after cutover. No online cutover without an actual maintenance/drain facility.
- Add Arabic navigation/error recovery, existing channel forms, closure prefill, migration039, API snapshots and cache version.
- Verify native PostgreSQL + SQLite, real Chromium configuration/reload/negative-scope journeys, all existing Docker tests and browser journeys; independent review.
- Publish one new logical batch only after tests; ordinary expected-head merge after GitHub gates. No production migration, secrets, external payment/delivery or deletion.

Local integration, independent review and verification complete: 1624 Docker passes/85 documented exclusions, 13 browser scripts, 55 native PostgreSQL passes, control/help checks. Final ordinary expected-head publication/merge is recorded by the GitHub PR; no production effects.
