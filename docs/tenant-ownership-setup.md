# Legacy resource ownership setup

The platform wizard prepares a complete explicit ownership plan. It never guesses
ownership, writes mappings, or activates enforcement. It groups connected events,
agencies and organizations because splitting a component is invalid. Each group
starts with an empty selection. Only active tenants with a valid current owner and
membership can be selected. Identifiers, counts and relationship groups are shown;
no drafts, profiles, contacts, device credentials or operational payloads are exposed.

Validation uses the same implementation and fingerprint as the operator CLI.
Changing any choice removes the validated result. Every download revalidates the
plan and rejects changed inventory or authority. The downloaded plan is compatible
with `tools/tenant_ownership_plan.py` and `tools/tenant_ownership_apply.py`.
No server-side draft is saved: leaving/reloading the page discards choices. Download
the plan and preflight report before handing the work to the maintenance operator.

## Integration at the composition root

In `app/server.py`, alongside the existing route installers after `identify`:

```python
from app.api.tenant_ownership_setup_routes import install_tenant_ownership_setup_routes
from app.infrastructure.persistence.tenant_ownership_setup_repository import SqlTenantOwnershipSetup
install_tenant_ownership_setup_routes(app, engine, identify, SqlTenantOwnershipSetup())
```

In `web/admin.mjs`, import `tenantOwnershipSetup` from
`./tenant-ownership-setup.mjs`, add the tab
`['tenant_ownership_setup','إعداد ملكية الموارد']`, make that tab visible only when
`user.role === 'platform'`, and dispatch it with `await tenantOwnershipSetup(host)`.
Register the new module in the service worker's static asset list if required by
the current asset policy. API responses have `Cache-Control: no-store`; do not cache
the setup API or downloads. No schema migration or global port installation is needed:
the composition root injects the dedicated repository port.

Endpoints: GET `/api/admin/tenant-ownership-setup`; POST `/validate` with `{plan}`;
POST `/export` with `{plan, expected_fingerprint}` under that same prefix. Both POSTs
use the application's mutation authentication/CSRF path even though preparation
does not mutate ownership. Authorization is enforced in the application service.
After a cutover receipt exists, GET exposes only receipt hashes/time; both POSTs
return `OWNERSHIP_SETUP_CLOSED`. Inventory is not queried after cutover.

## Activation remains a maintenance operation

The running UI cannot establish a safe maintenance window, stop all writers or
restart every application worker. It therefore offers no apply button or API.
The operator must stop/drain application and background writers, take and verify a
recoverable backup, ensure the required resource-ownership migrations are installed,
then run the existing preflight against that exact database and plan. If the
fingerprint differs, review and regenerate the validated plan/report before proceeding.
With the database still quiescent, use the reviewed report fingerprint:

```sh
python tools/tenant_ownership_apply.py --plan tenant-ownership-plan.json --expected-fingerprint REVIEWED_SHA256
```

`DATABASE_URL` selects the maintenance database. The apply CLI owns locking,
transaction rollback and the cutover receipt. Verify its receipt and required
tenant isolation checks before restarting writers. A prepared/downloaded plan
is never evidence that activation happened. This implementation performs no
production database mutation, deployment or maintenance operation.

## Focused local checks

`tests/test_tenant_ownership_setup.py` exercises route authorization, CSRF invocation,
metadata boundaries, no default owners, cross-component/reference validation,
stale fingerprints, read-only behavior and post-cutover closure using SQLite.
`tests/browser_tenant_ownership_setup.py` exercises the actual module in Chromium
with mocked transport backed by the real SQLite service; it does not replace an
integrated browser login/admin navigation acceptance run. Existing audit/plan CLI
tests cover compatibility. PostgreSQL checks require the repository's disposable
test database environment and are not implied by SQLite acceptance.
