# S0 completion implementation plan — 13 December 2026

**Goal:** Complete the largest coherent group of remaining subscription journeys, keeping existing financial policies and tenant boundaries.
**Architecture:** Independent application/domain/repository modules using existing tenant transaction locks, immutable receipts and published plan definitions. The integration coordinator owns shared composition, generated contracts, CI and readiness artifacts.
**Spec:** User S0 requirements sections 2, 8, 10, 12–15; ops/s0/subscription-journeys.json.

## Global constraints and execution rulings
- User explicitly defers test execution until the end of implementation. Write tests now, run none until all streams are integrated. Baseline is current GitHub main 3dc98e974abb1304f0a9e48cd6df3784fb577665.
- Continue under existing execution/parallel work/push/merge authorization without a new approval checkpoint. Local branches isolate changes; only coordinator may publish after verifying the account lease and final tests.
- No production deployment, provider charges, external sends or permanent workers. Keep current full-price policy; financial proration/credit ledger remains separate.
- Preserve tenant membership, active user, role permissions, ownership fences, historical invoices and idempotency.
- New options configured in Arabic screens; defaults retain current behavior. No arbitrary automatic financial policy.

## Review focus
- Revocation/ownership transfer while an operation waits for a tenant lock.
- Two workers or repeated requests cannot duplicate financial, quota or notification effects.
- Scheduled changes cannot grant capabilities before the effective boundary.
- Missing configuration preserves old behavior; old clients cannot silently drop a published policy.
- Existing tenants/invoices and stored records remain compatible without fabricated history.

## Task 1 — Scheduled plan changes
- [x] Implement a clear future-plan intent with preview, replacement/cancellation and bounded execution using existing renewal full-price semantics at period boundary; preserve original cycle anchor, consent fences and pending payment behavior.
- [x] Add Arabic screen and durable history; prepare concurrency, cancellation, changed-plan and lost-response tests.
- [x] Files owned by stream: new scheduled-plan module plus tenant_renewal.py and web/tenant-renewal.mjs; tests/test_scheduled_plan_change.py and browser journey.

## Task 2 — Time-based subscription reminders
- [x] Add optional versioned reminder offsets, internal-only bounded generation and deterministic tenant/period/event keys; no implicit external send.
- [x] Add configuration/history screen, worker and source-event records; prepare timezone, repeat, opt-out, revocation and late-worker tests.
- [x] Files owned by stream: new subscription_reminders modules/routes/UI/tests. Avoid existing shared catalog edits; coordinator integrates schema/settings.

## Task 3 — Atomic usage quotas
- [x] Implement optional plan-version limits and a period-keyed usage ledger with operation replay protection, enforced on actual chat message, stored file and export creation paths.
- [x] Display usage/remaining and rejection reasons; preserve resources after downgrade/cancellation; no usage charge.
- [x] Files owned by stream: usage domain/application/repository plus commercial plan schema/UI and chat/file/export hooks. Prepare concurrency, rollback and period-reset tests.

## Task 4 — Subscriber party and billing delegation
- [x] Add tenant-scoped business-party profile, clear legal/subscription-owner relationship and revocable least-privilege billing-view delegation to active members; preserve global login identity.
- [x] Expose Arabic management/read screens with audit; no delegated settlement or ownership transfer. Prepare cross-tenant, revocation and stale-owner tests.
- [x] Files owned by stream: new billing_party modules/routes/UI, narrowly scoped billing read authorization hooks and tests.

## Task 5 — Explicit reactivation
- [x] New owner-only preview/apply endpoints reuse full-price renewal for an ended contract and a current new period, with no open invoices and no pending cancellation.
- [x] Preserve invoice history and deny stale quotes, duplicated effects and delegated mutation. Add Arabic panel and prepared SQLite/PostgreSQL/browser acceptance.

## Final integration and acceptance
- [x] Integrate all streams, resolve shared catalog/composition/contracts, update existing worklog and 20-journey Excel.
- [x] Fresh whole-change review before final tests; remediate concrete issues.
- [x] Run focused SQLite and native PostgreSQL, full Docker suite, browser journeys and contract checks only after implementation is assembled.
- [ ] Publish one cohesive candidate after local verification, require all GitHub gates, merge expected head, verify main tree and save delivery evidence.

Checked implementation items record source/integration completion only. Final acceptance and publication remain unchecked until their own evidence is recorded.


## Current acceptance checkpoint
Bounded local acceptance passed. Full Docker:1927 passed +14 subtests,94 documented exclusions,0 unknown;19 browser programs passed. Native evidence resolves312 unique cases with initial failures and scoped reruns preserved. Final browser source024951673aaa0931cc798834bd9b6600b2ffc9ca differs from full-pytest sourcecb477156104f3b76d4e2ca6a3aaddd60a1b56a6a only in one browser assertion selector; app and collected tests identical. Workbook renderer/readiness documentation validated separately afterward. Publication checkbox is this pre-publication checkpoint; live PR/required checks determine actual delivery. [Scope, evidence, remaining work](COMPLETION_STATUS_20261213_AR.md).
