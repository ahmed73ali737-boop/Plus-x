# Legacy tenant ownership preflight

This command validates an explicit proposal against a consistent read-only snapshot.
It does **not** assign ownership, migrate data, enable resource isolation, or change
authorization. Valid preflight is only a prerequisite for reviewed enforcement work.

Create a JSON file containing every event, agency site, and organization exactly
once (platform sites remain system resources):

```json
{"schema":"plusx.tenant-ownership-plan/1","assignments":[
  {"kind":"event","id":"event-id","tenant_id":"tenant-id"},
  {"kind":"agency","id":"agency-id","tenant_id":"tenant-id"},
  {"kind":"organization","id":"organization-id","tenant_id":"tenant-id"}
]}
```

Use the audit inventory for resource IDs. Tenant choices require an explicit
operator decision; creator, account scope, and organization membership are not
ownership evidence. Every connected event/agency/organization component must share
a tenant, including organizations participating in multiple events. Targets must
have an active current owner who remains a tenant member, and active lifecycle
state. Unknown kinds, broken references, duplicate or missing assignments block
validation. Reports contain operational IDs and should remain private; they omit
names, contacts, drafts, credentials and connection URLs.

```sh
python tools/tenant_ownership_plan.py --sqlite-snapshot /path/offline.sqlite --plan /path/proposal.json
# DATABASE_URL must reference the PostgreSQL snapshot source:
python tools/tenant_ownership_plan.py --postgres --plan /path/proposal.json
```

SQLite input must be a complete offline backup without sidecars. PostgreSQL uses
a repeatable-read, read-only transaction. Exit 0 means valid preflight; exit 2 means
blocked. `snapshot_plan_sha256` binds the normalized proposal, full audit inventory,
and current tenant authority records. Re-run and compare before subsequent work:
changed resources, owner revisions, membership stamps or mappings invalidate prior
evidence. This digest is not a signature or lock and cannot replace transactional
revalidation by a future migration tool. It excludes private resource contents.

Full isolation still requires ownership constraints and checks across admin and
account approval paths, public discovery/collection, device and guest credentials,
invitations, certificates and tenant suspension. Global guest profile reuse also
needs an isolation design. Personal certificates and login identities remain
separate from this proposed resource assignment.
