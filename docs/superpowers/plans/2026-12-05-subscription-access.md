# Subscription Access and Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Close configurable subscription grace/continuity and provide a defensible trial-readiness inventory.
**Architecture:** Versioned plan JSON carries optional access policy; pure domain functions resolve current access, while tenant-locked billing transactions preserve immutable prior access and quota checks. Existing UI flows display the same resolution.
**Tech Stack:** Python, SQLAlchemy, FastAPI, ESM, pytest, PostgreSQL, Playwright.
**Spec:** docs/superpowers/specs/2026-12-05-subscription-access.md

## Global Constraints
Grace integer0..365, default0. Pending policy deny or previous_contract, defaultdeny. Never grant pending target features or extend prior deadlines. Preserve existing tenant locks, invoices and CI gates. No persistent workers, provider activation or deployment. Root continues assigned integration coordinator; acquire account lease only after local acceptance.

## Review Focus
- Pending replacement chains must not extend old entitlement or grant new features.
- Exact expiration, timezone offsets and year9999 overflow must fail safely.
- Old forms/clients cannot erase policy or inject owner-controlled policy.
- Quota downgrade plus new resources cannot activate over-capacity contracts.
- Trial readiness percentages must count defined criteria and never imply production acceptance.

---
### Task 1: Immutable access policy and transactional continuity
Files: app/domain/commercial_plans.py, app/domain/tenant_billing.py, app/application/plan_catalog.py, app/application/tenant_billing.py; tests/test_subscription_access_policy.py.
Interfaces: access_contract(subscription,at)->dict|None; access_deadline(contract)->str; capacity_limits(subscription,at)->dict; access_view(subscription,at)->dict. Existing effective_status incorporates grace and pending_with_access. All billing mutation remains under tenant lock.
- [x] Write RED policy validation and domain boundary tests, then implement policy0..365/defaults and pure access resolution. Run focused pytest: expectedPASS.
- [x] Write RED HTTP tests for pinned plans, paid pending replacements, quotas, repeated changes, reconciliation, cancellation and tenant suspension. Implement snapshot carry and checks. ExpectedPASS on SQLite and PostgreSQL.
- [x] Commit verified backend.

### Task 2: Owner/admin interfaces and source readiness inventory
Files: web/plan-catalog.mjs, web/public-plans.mjs, web/tenant-billing.mjs, web/tenant-overview.mjs, web/tenant-renewal.mjs as needed; web/uhef-knowledge.json; tests/browser_plan_catalog.py, tests/browser_subscription_access.py; docs/PLUSX_READINESS_20261205_AR.md and ops/plusx-readiness.json; tools/readiness_report.py; docs/TENANT_PLATFORM_BACKLOG_AR.md.
Interfaces: policy fields fromTask1, billing access_view. Readiness counts source criteria statusverified separately from partial/open; production blockers independently reported.
- [x] Write RED browser config/publication/reload/selection assertions; implement accessible Arabic controls and accurate access/source/limits labels. ExpectedChromiumPASS.
- [x] Inventory atomic criteria with code/test references, classify source completion and operational blockers; generate explicit denominators and documented trial conditions. Validate schema/count arithmetic and references.
- [x] Update help/cache/CI coverage; commit coherent UI/report.

### Task 3: Verification and integration
- [ ] Run full Docker suite, affected browser suites, native PostgreSQL and upgrade acceptance sequentially to avoid low disk; preserve artifacts.
- [ ] One fresh most-capable reviewer using requesting-code-review; fix Important/Critical with RED/GREEN and final suite.
- [ ] Single exact-tree publication under account lease; preserve gates, await checks, merge expected head, verify main tree.
- [ ] Report coverage percentages, trial readiness, detailed remaining work and every ruling/deferred minor.
