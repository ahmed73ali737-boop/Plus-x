# Explicit resource tenant cutover

Operational resources are assigned only by an operator-authored complete plan.
No legacy ownership is inferred from creator, platform role, organizer role,
organization membership, email, or current session. Deploy additive migrations
033 and 038 and the complete application before applying a plan. Migrations 033–038 are registered in
`app/core/migrations.py` in the integrated application. SQLite metadata creates both mapping
and receipt tables; production uses the migration runner.

Before the atomic cutover, existing unmapped resources retain their legacy scope
rules. This is a compatibility window, **not tenant isolation**. Mapped resources
always enforce active tenant membership, even before cutover. New installations
must explicitly activate a reviewed plan (which can have an empty assignments
list on an empty operational inventory) before accepting operational traffic.
After activation, every unmapped event, agency, or organization fails closed.
The platform control surface is not an operational resource; platform authority
never bypasses a mapped resource's tenant membership requirement.

1. Back up the database and stop operational writers for the maintenance window.
2. Run `tools/tenant_ownership_audit.py --postgres` with the target DATABASE_URL.
3. Write a `plusx.tenant-ownership-plan/1` JSON plan with exactly one
   `{kind,id,tenant_id}` assignment for every event, agency and organization.
   Every connected legacy component must belong to one active tenant with a
   current active owner who is a member. Resolve ambiguous ownership manually.
4. Run `tools/tenant_ownership_plan.py --postgres --plan PLAN.json`; review all
   blockers and retain `snapshot_plan_sha256`. The fingerprint binds inventory,
   assignments, and tenant ownership/lifecycle revisions. A SQLite snapshot
   fingerprint is for that SQLite target, not for a different PostgreSQL target.
5. Run `tools/tenant_ownership_apply.py --plan PLAN.json --expected-fingerprint
   SHA256` against the same target DATABASE_URL. The transaction locks inventory
   and authority, revalidates the complete plan and fingerprint, inserts resource
   mapping, binds existing devices, and creates the cutover receipt atomically.
   Migration/schema, validation, quota or any write error rolls back everything.
6. Verify positive member and negative outsider/read/write/export journeys,
   membership revocation, and tenant suspension before reopening traffic.

The exact same plan and fingerprint replay the durable receipt without changing
ownership or its timestamp. A different plan/fingerprint or changed original
binding is rejected; replay does not re-migrate resources created afterwards.
Never remove the cutover receipt to bypass enforcement. For a failed transaction
there is nothing to undo. After a successful cutover, rollback requires a
coordinated database restore and application restore during maintenance; do not
roll back only code and silently re-enable legacy access.

Creation inherits a mapped parent. Top-level administrative creation requires an
explicit tenant_id and active membership once activated. Participation requires
both resource owners to match, even if the actor belongs to both tenants. Legacy
account approval does not itself grant tenant membership; users must accept the
separate tenant invitation. Top-level public organizer signup lacks a reviewed
tenant binding and cannot create an unowned event after activation.

Tenant status and actor membership are rechecked and locked in the same
transaction as mutations. Legacy role/assignment/organization permissions remain
necessary after the tenant prerequisite. No production plan has been applied by
this change; choosing legacy owners remains an explicit operator responsibility.
