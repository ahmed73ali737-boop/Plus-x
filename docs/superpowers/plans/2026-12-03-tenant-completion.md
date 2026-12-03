# Tenant operational completion implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans task by task.

**Goal:** Implement actual tenant ownership boundaries and independently usable subscription, messaging, lifecycle and export workflows.
**Architecture:** Keep domain rules pure, application operations on persistence ports, SQL in repositories. Explicit resource mapping is an atomic cutover; do not infer production ownership. Independent modules are developed in isolated worktrees and integrated by root before one tested push.
**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL/SQLite, plain JavaScript, Chromium, Docker Node22.23.3.
**Spec:** User request and docs/TENANT_PLATFORM_BACKLOG_AR.md. User repeatedly authorized implementation and merging without design approval pauses.

## Global constraints
- No production resource assignment without explicit map; no guessed prices, payment providers, channel credentials or retention days.
- Existing published plans determine contract price/currency/limits. Unsubscribed legacy compatibility must be explicit, not called enforced quotas.
- No actual message sends or real payment collection in the absence of provider setup. Test adapters never count as delivery.
- Durable retries, tenant lock ordering, live membership checks, no platform data bypass after resource cutover.
- Preserve CI gates; no agent remote publishing; one local-tested integration batch.

## Review focus
- Global identity must not become tenant-owned merely because a guest registers or joins.
- Revocation/suspension during export, resource writes and device requests must win according to transaction ordering.
- Payment replay or currency mismatch must not double-grant entitlement.
- Room membership and tenant membership both required; reconnect must neither lose nor duplicate messages.
- Closure cannot be bypassed by old resume endpoint; retention dates do not silently authorize destruction.

## Tasks
- [x] Resource ownership: migration033, mapping receipt/expected digest, access/site/account gates, positive and cross-tenant HTTP tests.
- [x] Device/public isolation: migration038 bindings, event ownership guard on anonymous/token/device flows, revoke/suspend tests.
- [x] Billing: migration034, immutable contract, invoices/manual reconciliation, quota ledger integrated with member/site/device operations; native concurrency/replay tests.
- [x] Chat/channels: migration035, participant rooms, polling cursor, read receipts, private configuration and transactional outbox; no external delivery claim.
- [x] Export: migration036, queued private streaming artifact, worker leases/fencing, cancel/retry/expiry and authenticated download; fixed snapshot tests.
- [x] Lifecycle: migration037, owner closure/reopen, explicit retention interval and legal hold; enforce closed state at existing resume path, preserve recovery/read access.
- [x] Integration: wire repositories/routes/table metadata, Arabic UI, API snapshots, browser journeys, native PostgreSQL and full Docker.
- [x] Independent review and fixes; detailed remaining work records unactivated provider/production dependencies.
- Publication: authorized expected-head push/merge follows the verified candidate; GitHub PR is the authoritative merge record.
