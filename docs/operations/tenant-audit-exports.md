# Private asynchronous tenant audit exports

This path supplements the unchanged synchronous 16 MiB export. Jobs are durable
and owner-only; the worker builds a complete JSON snapshot into a private file.
No route serves queued, running, failed, cancelled, or expired artifacts. A final
file is linked atomically, fsynced, and exposed only after a fenced database
transaction commits its count, byte size and SHA-256 checksum. A crash between
filesystem publication and database commit leaves an inaccessible orphan.

## Composition and migration

Apply `ops/036_tenant_audit_exports.sql` with the normal migration tool. Import
`app.infrastructure.persistence.tenant_audit_export_tables` before metadata
creation in development. Install `SqlTenantAuditExports()` under the application
port `tenant_audit_exports`. Register
`install_tenant_audit_export_routes(app, engine, identify, artifacts_factory)`
before the SPA GET catch-all, where `artifacts_factory` creates
`PrivateAuditArtifacts(private_root)`.

The web app and worker must use the same filesystem directory, database and Unix
UID. The root must be outside every public/static/media mount, mode 0700; files
are created 0600. Every directory component is opened without following
symlinks, names are generated server-side, and downloads open regular files with
`O_NOFOLLOW`. The directory is trusted operator configuration, never a request
field. Local files are not replicated object storage: multiple hosts must share
a filesystem with the documented POSIX atomic-link/fsync semantics or route both
web and worker to the same host.

## API

All endpoints start `/api/account/tenants/{tenant_id}/audit/exports`.

- `POST` body: `request_key` (1–100 ASCII letters/digits/underscore/hyphen), optional
  allowlisted `action`, optional `actor_id`, optional `ttl_seconds`; returns 202.
  The same requester/key/filter/TTL returns the same job. Changed input returns
  409. Key receipts persist after expiry, so use a new key for a new snapshot.
- `GET` lists the latest 50 jobs. `GET /{id}` reads status.
- `POST /{id}/cancel` fences a queued/running attempt. `POST /{id}/retry` queues a
  failed/cancelled job for its original requester, within its original TTL.
- `GET /{id}/download` streams a completed artifact. Fresh authenticated session,
  active account and current owner membership are required before streaming.
  Revocation during an already-started HTTP stream does not retract bytes.

Status includes `id`, `tenant_id`, `state`, `created_at`, `expires_at`, `attempt`,
`filters`, `count`, `size_bytes`, `sha256`, and a bounded machine-readable `error`.
Mutations use existing session CSRF checks. Workers recheck the requesting active
account/current owner at claim, each heartbeat and before publication. Ownership
transfer does not silently adopt an old request; the current owner may create a
new request and may download already completed tenant artifacts until expiry.
New jobs, retries, claims and publication require active tenant lifecycle state;
reading completed evidence remains available to an authorized owner.

## Worker and deployment

One job, no persistent process:

```sh
python tools/tenant_audit_export_worker.py --artifact-root /app/data/tenant-audit-private
```

`DATABASE_URL` is required (or pass `--database-url`). The worker never creates
schema, bypasses migration gates, or seeds accounts. `--loop` polls every five
seconds. SIGTERM/SIGINT stops new claims and allows the current job to finish;
a forced kill leaves a recoverable lease. `--cleanup-expired` alone performs one
cleanup pass; combined with `--loop` it cleans expired jobs before each claim.
Cleanup removes only generated artifact files after each job's stated expiry;
it never deletes source audit records or job receipts.

The optional `compose.tenant-exports.yaml` override adds a worker using the same
image/UID and `app_data` volume, after the main app becomes healthy. It sets the
app's `PX_TENANT_EXPORT_ROOT` to the same private path. Review then deploy with
both compose files through the normal release approval and production gates.
The override enables expiry cleanup explicitly. No worker or deployment was
started as part of source implementation.

## Capacity and recovery limits

These are operational safety limits, not an unlimited export claim: 10 GiB and
10 million rows per attempt; 4 retained jobs per tenant; 32 globally; at most 5
attempts per job. Reservations remain until explicit expiry cleanup, including
failed/cancelled jobs. Worst-case retained attempt data is 1,600 GiB globally
(32 × 5 × 10 GiB); provision a filesystem quota below available capacity and
monitor free disk. Each page checks available space and keeps a 256 MiB reserve
plus a 2 MiB page allowance; concurrent unrelated disk users can still consume
space after that check. Low disk or ENOSPC fails the job without a downloadable partial artifact.
Database receipt growth, filesystem capacity, snapshot duration, query plans and
worker throughput need operator monitoring and workload-specific acceptance.

TTL is explicitly supplied or defaults to 86,400 seconds; accepted values are
3,600–604,800 seconds. It begins at request time and is not extended by retries.
It governs the derived export artifact only, not source evidence retention.

PostgreSQL uses one REPEATABLE READ snapshot and keyset pages of 250 rows. The
SQL projection returns only allowed detail scalars, capped before deserialization;
worker memory does not grow with total result size. Each page renews a 120-second
lease through an independent transaction. A stalled page that exceeds the lease
cannot publish. Claim uses row locking/SKIP LOCKED, and attempt/token fencing
prevents cancelled or stale workers from overwriting newer attempts. A retry
restarts a fresh snapshot from zero; it never appends to prior partial bytes.

SQLite is a development fallback: its BEGIN IMMEDIATE snapshot blocks writes;
therefore the CLI disables in-snapshot heartbeats, and the entire build must
finish within the 120-second lease. Large production exports require PostgreSQL.
A >16 MiB artifact test uses synthetic projected events to isolate filesystem
capacity; it is not a 10 GiB production load benchmark. Native PostgreSQL tests
are activated by `PX_TENANT_TEST_DATABASE_URL` and create/drop isolated schemas.

The private-file adapter requires POSIX directory descriptors, no-follow opens,
and permission bits; Windows requests fail explicitly with
`AUDIT_EXPORT_POSIX_REQUIRED`. The asynchronous file/HTTP tests use the existing
reviewed Windows-only exclusion `POSIX permission bits` in
`qa/accepted-skip-exclusions.json`; they must execute on the Linux Python/native
PostgreSQL gates. Windows skips are exclusions, not acceptance passes.
