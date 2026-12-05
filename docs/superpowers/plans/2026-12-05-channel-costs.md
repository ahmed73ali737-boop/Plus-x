# Channel Costs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete internally verifiable tenant channel cost recording and invoice reconciliation.
**Architecture:** Pure validation/calculation rules, application port, SQL repository, owner-only routes and channel UI panel. Existing ownership lock serializes mutations; immutable rates/invoices plus versioned usage history retain evidence.
**Tech Stack:** Python/FastAPI/SQLAlchemy, PostgreSQL/SQLite, vanilla JS, pytest/Playwright.
**Spec:** docs/superpowers/specs/2026-12-05-channel-costs.md

## Global Constraints
No provider calls, charges, workers or schedules. Preserve tenant isolation and old contracts. Use integer minor units, half-up rounding, supported currency exponents. Maximum200invoice lines,100page rows,1e9rate price,1e6bundle/units,1e12line/total amounts. Preview binds current inputs; immutable invoice identity prevents duplicate retries.

## Review Focus
- Concurrent owner transfers/duplicate writes must not bypass lock or create duplicate usage/invoices (Task1 native concurrency).
- Corrections after invoice ingestion must remain audited and show current differences, not change stored invoices (Task1).
- Decimal/bool/overflow inputs, cross-currency and fraction-unit bundles must not silently round through floats (Task1).
- Duplicate external references across invoices and lost commit responses must remain visible/idempotent (Task1/2).
- Unprovisioned/foreign identifiers and disabled tenants must not expose private chat/recipient data (Task1/2).

### Task1: Accounting API and database
**Files:** domain/application/api tenant_channel_costs modules; persistence tenant_channel_cost_tables/repository; ports/composition/migrations049; tests/test_tenant_channel_costs.py.
**Interfaces:** application calls repository.listing(tx,tid,section,offset,limit), publish(tx,tid,uid,body), record(tx,tid,uid,body), correct(tx,tid,uid,ident,body), preview(tx,tid,body), commit(tx,tid,uid,body), report(tx,tid,ident), history(tx,tid,ident), map_line(tx,tid,uid,ident,body), mapping_history(tx,tid,ident,line_ref,offset,limit). API prefix channel-operations/costs.
- [ ] RED HTTP tests: defaults/authorization; immutable rate version and half-up estimate; accepted-source usage dedup; audited correction; invoice preview/import/replay/staleness; differences/duplicate claims; bounded invalid inputs and pagination; PostgreSQL concurrent uniqueness.
- [ ] Implement exact interfaces and additive tables; no source payload/private destination in accounting view.
- [ ] GREEN focused tests on SQLite and PostgreSQL; migration/restore check; commit.

### Task2: UI and final acceptance
**Files:** web/tenant-channel-costs.mjs and channel operations import; UI errors/help/sw; tests/browser_tenant_channel_costs.py; API snapshots; readiness/docs; required CI test commands.
**Interfaces:** consumes Task1 API, owner panel only; forms for rates, source usage, corrections, invoice rows/preview/confirmed import/current reconciliation/history, bounded pagination.
- [ ] RED Chromium flow using real synthetic server: rate publish, usage record/correction, preview/import/lost response, difference display, member exclusion/mobile.
- [ ] Implement Arabic forms with money labels, immutable versions, explicit import confirmation consumed per preview; GREEN browser and existing channel journeys.
- [ ] Regenerate API snapshots, document manual invoice evidence/current comparison limits; update criterion only after proven.
- [ ] One fresh whole-branch review; fix findings with reproductions; final Docker/native/browser/GitHub gates; one verified publish/merge under coordinator lease.
