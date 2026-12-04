# Tenant Workflow Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Complete internal notifications, support policy operations and scheduled renewal/plan selection.
**Architecture:** Independent domain/application/SQL modules, existing tenant-first transaction locks and resource authorization. Root integrates and publishes one verified batch.
**Tech Stack:** FastAPI, SQLAlchemy, PostgreSQL/SQLite, Arabic ES modules, Chromium, Docker.
**Spec:** docs/superpowers/specs/2026-12-04-tenant-workflows.md

## Global Constraints
No external sends, real charges, deletion or deployment. Preserve untracked QA and CI gates. User-authorized autonomous execution supersedes a separate plan approval pause. Isolated workers cannot publish. Migrations044 support,045 renewal,046 inbox; SQL must replay safely against metadata-created schemas.

## Review Focus
- Old recipient/owner membership must not resurrect access after rejoin or transfer.
- Lost acknowledgement and concurrent updates must not duplicate notifications, renewals or escalation.
- Calendar DST/nonexistent instants and stale previews cannot silently change deadlines.
- Paid scheduled renewal cannot settle itself or override newer billing changes.
- Preference/read-all changes cannot affect another tenant/user or future unseen notifications.

### Task 1: Support policy
Files: new tenant_support_policy domain/application/repository/routes/UI, migration044 and focused tests. Interfaces: installer(app,engine,identify), tenantSupportPolicyPage(main,id). Read/write through owner lock; preview no mutation; apply with expected ticket/policy revisions; bounded explicit escalation. Existing support.triage remains sole ticket mutation path.
- [ ] Write failing calendar, policy CAS, authority and stale apply tests.
- [ ] Implement settings, calendar calculation, preview/apply/escalation and UI.
- [ ] Run focused tests and return local commit with wiring notes.

### Task 2: Scheduled renewal and plan selection
Files: new tenant_renewal modules/routes/UI, migration045, billing/public-plans UI as needed and tests. Interfaces: installer(app,engine,identify), tenantRenewalPage(main,id); existing billing.mutate for due application. Capture explicit consent/current owner/subscription revision; paid result remains pending.
- [ ] Write failing replay, due boundary, ownership/state/revision and paid-plan tests.
- [ ] Implement opt-in schedule/cancel/apply and authenticated plan selection.
- [ ] Run tests and return commit; no workers started or remote actions.

### Task 3: Internal inbox
Files: tenant_notifications domain/application/port/SQL/routes/UI, migration046; hooks in support and billing mutations. Interfaces: support_event(tx,tenant_id,actor_id,ticket,event_key,kind), billing_event(tx,tenant_id,actor_id,event_key,kind), install_tenant_notification_routes(app,engine,identify).
- [ ] Write failing transactional dedupe, visibility/revocation, preferences and cutoff-read tests.
- [ ] Implement durable recipient records, authority-fenced listing/read and personal preferences.
- [ ] Add hooks only on successful non-replayed business mutations and wire Arabic screen.
- [ ] Run tests, native PostgreSQL and real browser acceptance.

### Task 4: Integration and delivery
- [ ] Wire composition, migrations, navigation/help/cache and API snapshots; review independently.
- [ ] Run final-tree local Docker, native replay/restore and browser checks; update truthful backlog.
- [ ] Verify publication coordinator and remote head; push reviewed batch, await all GitHub gates, merge and compare main tree.
