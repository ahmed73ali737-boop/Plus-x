# Tenant event delivery implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver authorized support/billing notifications through optional owner-configured external channels.
**Architecture:** Add policy and event ledger tables; retain chat transport v1, add explicitly provisioned v2 event relay. Transactional enqueue and current authorization at dispatch.
**Tech Stack:** Python/FastAPI, SQLAlchemy, SQLite/PostgreSQL, vanilla JS, Playwright.
**Spec:** docs/superpowers/specs/2026-12-05-event-delivery.md

## Global Constraints
- No sends on configuration/event creation; owner-confirmed one-event dispatch only.
- Preserve membership generations, owner revisions, active tenant and actor authorization.
- Default disabled; optimistic policy revision; no resurrection after revocation.
- Preserve existing v1 chat contract; v2 event relay requires explicit provisioning.
- Queue max5attempts, same lease fencing and owner-first lock order.
- No production changes, persistent workers, budget/schedule changes or independent publishers.

## Review Focus
- Transfer away/back and assignee regrant: old notices never regain transport rights (Task1 tests).
- Disable/re-enable preference, consent or policy: historical intents cannot send (Task1 tests).
- Acknowledgement loss, receipt spoof/overlength, expired lease: never imply delivery or overwrite current claim (Task1 tests).
- Cross-tenant provider/template/intent selection and malformed nested payload: fail without secret exposure (Task1 tests).
- Slow configuration loads and stale revision/UI edits: visible conflict, no accidental send (Task2 browser).

### Task1: transactional backend and explicit v2 contract
Files: new tenant_event_channel_tables/repository, domain/application/api tenant_event_channels; modify migration registry, notification emit, generic queue binding, channel consent, relay and route composition; new tests/test_tenant_event_channels.py.
Interfaces: SqlTenantEventChannels.policy/listing/configure/enqueue_notice/authorized_destination/finish; RelayRegistry.event_templates, deliver_event and receipt_event return {status,receipt_ref}; explicit receipt queries are bounded20 and preserve matching provider proof; routes /channel-operations/events.
- [ ] Write HTTP tests for separate event consent with disabled defaults, policy validation/revision, support/billing enqueue/replay, privacy, cross-tenant roles, cancellation/retry/receipt, revocation generations and transactional rollback. Run focused tests: expected missing-route failures.
- [ ] Implement domain policy validation, additive SQL tables/migration and transactional enqueue. Run focused tests: PASS.
- [ ] Write real localhost v2 relay and lease/revocation tests; observe failure, implement bounded adapter and authorization; run channel/notification/event tests: PASS.
- [ ] Commit cohesive backend after green focused suite.

### Task2: dynamic Arabic screens and operational docs
Files: web/tenant-event-channels.mjs, web/tenant-channel-operations.mjs, web/sw.js; tests/browser_tenant_event_channels.py; help and docs.
Interfaces: consumes Task1 routes and fields exactly; exposes event settings/queue within existing channel screen.
- [ ] Write browser journey for configure/opt-in/event/history, stale revision, no implicit send, mobile and reader permission. Run: expected missing UI failure.
- [ ] Implement UI, help and provider configuration documentation; run browser and relevant UI/help contracts: PASS.
- [ ] Commit UI and documentation.

### Task3: whole-candidate acceptance and delivery
Files: readiness inventory/report, workflow additions for new tests, evidence outside repository.
- [ ] Run fresh-context whole-branch review; fix important findings with RED/GREEN; resolve feasible minors under user instruction.
- [ ] Run full Docker pytest/OpenAPI, affected browsers, PostgreSQL focused suites and upgrade rehearsal on final source. Require exit0; skips never passes.
- [ ] Update readiness only for proven scope, commit; validate final exact tree.
- [ ] Acquire own coordinated publisher lease, publish one verified batch with expected head, await all required GitHub gates; merge under existing user authorization and verify main tree. No deployment.
