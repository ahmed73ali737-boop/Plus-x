# Event-local guest profiles implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Prevent a guest's name, job title and organization entered or changed in one event from being exposed or overwritten in another event.

**Architecture:** Preserve the global phone identity and event-specific pass credentials. Store three profile fields on event registration, use only these fields for event reads, and stop updating global profiles. Migration 032 and SQLite compatibility copy the current legacy values once; repeating upgrades must preserve later event-local edits. The migration cannot recover previously overwritten history.

**Tech Stack:** Existing Python/FastAPI/SQLAlchemy, SQLite/PostgreSQL, JavaScript and Chromium.

**Spec:** Guest-profile boundary in docs/TENANT_RESOURCE_ISOLATION_NEXT_AR.md; user authorized continuing implementation and merge. Choosing per-event snapshots is a compatibility-preserving implementation decision, not an assertion that complete tenant resource isolation now exists.

## Constraints and review focus
- Existing pass numbers, tokens, identity deduplication and public redaction stay intact.
- New registration uses submitted profile fields, never another event's profile; staff edits target only the current registration.
- No runtime fallback to global profile on blanks; privacy takes precedence over displaying a profile copied from another event.
- Atomic registration, partial nonempty staff update semantics, same-event races and migration rerun safety.
- Audit every consumer: directory, CSV, gate manifest/check-in, invitations/admission and certificates.
- Coordinated upgrade: older writers/readers do not respect the new profile boundary.

## Tasks
- [x] Demonstrate cross-event overwrite/leak via failing API and browser tests.
- [x] Add event-local fields, one-time backfill and current-event registration/write/read changes in an isolated backend worktree.
- [x] Update UI explanation/help, add real-browser directory/edit/CSV acceptance and register native/browser checks in CI.
- [x] Review independently, run PostgreSQL upgrade/concurrency and full Docker/browser acceptance.
- [ ] Record evidence and remaining resource-isolation scope; push one batch and merge verified expected head.

Additional privacy finding: the public/sync/staff created receipt exposed global phone existence. Failing HTTP tests proved all three paths; receipts and audit now use event_registration_created.
