# Tenant audit export and ownership readiness plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Export all matching tenant audit metadata from a consistent snapshot and validate explicit legacy ownership maps before any migration.

**Architecture:** Preserve existing audit allowlists and current-owner authorization. Build a complete JSON download in bounded pages inside a repeatable-read transaction, recheck live authority before delivery, and fail without a partial attachment at the synchronous byte limit (16 MiB). A separate offline/read-only mapping tool validates complete connected resource assignments; it never changes data or claims enforcement.

**Tech Stack:** Existing Python/FastAPI, SQLAlchemy PostgreSQL/SQLite, JavaScript and Chromium.

**Spec:** Existing AUD-01 and TEN-03 in docs/TENANT_PLATFORM_BACKLOG_AR.md. User explicitly requests continuing implementation and merging without further design pauses. These bounded implementation choices are ours, not a claim of user-selected retention policy.

## Global constraints
- No automatic legacy ownership inference, database mutation by the mapping tool, or changes to global identity.
- No secrets, message contents, or arbitrary audit metadata in export.
- No persistent public export URL; private no-store attachment; errors never download a partial file.
- Large asynchronous archives and retention remain separate; synchronous export refuses above 16 MiB with an explicit error.
- Keep CI gates; one verified batch push. No production deployment.

## Review focus
- Equal timestamps across pages: stable (at,id) ordering, every record exactly once.
- Concurrent backdated audit insert: excluded from fixed database snapshot.
- Ownership/session changes during preparation: recheck before returning bytes.
- Export fetch failure: no stale/partial download; explicit retry retaining applied filters.
- Mapping splits, orphan references, inactive target, secret fields: reject or exclude, deterministic safe output.

## Tasks
- [x] Add failing HTTP tests for export completeness, filtering, privacy, authority, overflow and concurrent snapshot.
- [x] Add snapshot transaction port, bounded export use case, and private GET attachment endpoint.
- [x] Add full-export button, applied-filter semantics, failure/retry browser coverage, help and PWA update.
- [x] Independently implement ownership map preflight and focused read-only tests in an isolated worktree.
- [x] Consolidate PostgreSQL, Docker, architecture/OpenAPI and real-browser verification; independent review.
- [ ] Record exact evidence and remaining limits, push one candidate and merge using expected head.
