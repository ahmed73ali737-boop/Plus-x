# Reviewing legacy tenant ownership

Run the assessment from a Plus-x environment with SQLAlchemy and the configured database driver. Choose one source. For PostgreSQL, set `DATABASE_URL` through the operator's normal secret environment and connect with a read-only role whose search path selects the Plus-x schema.

```sh
python tools/tenant_ownership_audit.py --postgres > ownership-audit.json
```

For SQLite, supply a standalone backup taken while the application was offline or through SQLite's backup API. Keep the backup immutable throughout the run. A live database or a copy with a WAL, shared-memory file or journal is unsuitable.

```sh
python tools/tenant_ownership_audit.py --sqlite-snapshot /path/to/backup.sqlite > ownership-audit.json
```

The CLI opens a read-only snapshot and writes its report to stdout. Exit status 0 means the scan completed, including when the report contains unresolved references. Status 2 indicates a source, schema or invocation error. Reports contain internal resource and account identifiers. Share them only with the operators undertaking the mapping.

## Reading the report

`schema` is `plusx.tenant-ownership-audit/1`. Counts cover all stored rows in the named tables, including inactive or historical records. The optional `personal_certificates` count is null when that table is absent. The report enumerates direct site, participation, user-scope and device-site references. It omits account assignments, guest data, credentials, names and contact details.

Each component lists events, agency sites and organizations connected by agency-parent, agency-event or participation references. A component can span several events. Sharing the same platform parent does not imply joint ownership. User scopes and device placement also do not connect components. The scan keeps conflicting references to existing entities visible. The `reference_issues` array identifies missing, dangling, wrong-kind and inconsistent references. `standalone` lists entities with no graph edges. `multi_event_organizations` lists organizations with participations referencing more than one existing event.

## Preparing a mapping

Record each event, agency and organization ID, its intended tenant ID, the person authorized to confirm that ownership, and the decision. Reconcile reference issues, unknown site kinds, standalone entities and organizations serving multiple events with the source owners. A participation records a relationship between an organization and an event. It cannot establish which tenant owns either one.

Review legacy user scopes, separate role assignments and device placement against the proposed mapping. A Plus-x account can participate in several tenants, so a site scope cannot select its memberships or confer tenant administration. Personal self-service certificates are owned by the issuing account. Their count is context for the review and cannot establish a tenant owner. Keep unresolved decisions explicit. Any subsequent migration needs a separately approved mapping and changes to enforce the resulting access boundaries.
