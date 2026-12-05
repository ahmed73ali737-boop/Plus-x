# Support Automation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the opt-in automatic support escalation implementation gap.
**Architecture:** Tenant-lock serialized SQL settings/receipts, application orchestration through existing triage, owner API and UI, finite CLI.
**Tech Stack:** Python, SQLAlchemy, FastAPI, vanilla ESM, pytest, Playwright, PostgreSQL.
**Spec:** docs/superpowers/specs/2026-12-04-support-automation.md

## Global Constraints
Preserve tenant isolation, owner generation, private data, CI gates and existing schedules. No provider effects, deployments or persistent workers. Root continues the assigned integration coordinator role and must acquire account publication lease. No diagnostic pushes.

## Review Focus
Consent revocation and receipt replay, same-deadline duplication, transaction rollback, stale UI, bounded fairness, migration compatibility and PostgreSQL concurrency.

---
### Task 1: Settings and bounded escalation
- [x] Add failing behavioral tests in tests/test_tenant_support_automation.py for owner settings, preview, execution and deadline idempotency; observe RED.
- [x] Add app/domain/tenant_support_automation.py validation, app/infrastructure/persistence/tenant_support_automation_repository.py settings/receipts, migration ops/047_tenant_support_automation.sql, shared metadata/migration registration.
- [x] Add app/application/tenant_support_automation.py using existing triage, API routes installed alongside support policy. GET/PUT automation, POST preview/run. Settings use revision and request_key.
- [ ] Cover authority generation, closure, membership, concurrency, rollback and strict input. Expected: focused pytest passes on SQLite and native PostgreSQL.
- [ ] Commit cohesive backend implementation with verified test evidence.

### Task 2: Operator and owner flows
- [x] Write failing CLI bounded/fair selection tests and browser flow before implementation.
- [x] Add tools/tenant_support_automation_worker.py finite command, web/tenant-support-automation.mjs panel integrated in web/tenant-support-policy.mjs; update help and service-worker assets.
- [x] Verify preview does not mutate, run/reload/disable and failure state; document operational activation without creating a schedule.
- [ ] Commit verified UI/worker changes.

### Task 3: Integration verification and delivery
- [x] Update API snapshots, CI coverage commands and Arabic backlog with evidence-scoped status.
- [ ] Run full Docker suite, all affected browser suites and native PostgreSQL acceptance; retain artifacts outside source.
- [x] Fresh independent whole-branch review using requesting-code-review template; fix important findings with RED/GREEN regression.
- [ ] Publish exact tested tree once under account lease, await all required GitHub checks, merge with expected head, verify main tree and release own lease.
- [ ] Report implemented scope, operational prerequisites, rulings and deferred minors honestly.
