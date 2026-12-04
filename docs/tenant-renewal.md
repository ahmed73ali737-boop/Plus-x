# Scheduled tenant renewal

An active tenant owner may explicitly consent to one scheduled renewal. The
request fixes a published immutable plan version, its server-side definition,
and an explicit monthly/yearly UTC period validated by existing billing rules.
The current subscription is untouched when scheduling or cancelling.

The owner must explicitly apply the intention on or after its chosen start.
There is no installed worker, repeating renewal, provider call or automatic
charge. Application uses `tenant_billing.mutate` in the same transaction and
under the tenant lock. A paid plan creates a pending subscription and an open
invoice; only the existing platform manual reconciliation can settle it.

An ownership revision, membership stamp, lifecycle revision, closure revision
or subscription revision change invalidates pending application. A suspended
or closed tenant cannot schedule/apply. The current owner can cancel obsolete
intentions even while suspended, then explicitly re-consent when permitted.
Cancellation and successful application are idempotent. A replay returns the
original result; it is not a new billing operation or a statement that a past
result is the current subscription. Historical intentions are retained; the
screen shows up to 100 rows, always including the pending intention first.

`/plans` choice links carry identifiers only. `/account/plan-selection` requires
login and an active owned tenant. Its confirmation screen fetches the immutable
version from an authenticated owner endpoint and displays price, entitlements,
UTC period and consent. It can explicitly enroll an unsubscribed tenant using
the existing billing endpoint, or schedule renewal for an existing contract.
Anonymous visitors can log in in another tab and explicitly resume the choice.

## Integration

- Register `tenant_renewal_tables` before metadata creation and add migration
  `045_tenant_renewal.sql` to the normal migration sequence.
- Call `install_tenant_renewal_routes(app, engine, identify)` before SPA fallback.
- Route `/account/plan-selection` to `planSelectionPage(main)` before account
  login redirection; this page handles authentication itself.
- Route `/account/tenants/{id}/renewal` to `tenantRenewalPage(main,id)` in the
  existing authenticated tenant screen dispatcher.
- Add the new asset to the normal asset/cache manifest and update API snapshots.
- The SQL repository is injectable as `tenant_renewal.repository`.

Focused tests: `PYTHONPATH=.:tests python -m pytest tests/test_tenant_renewal.py
 tests/test_tenant_billing.py -q`. Set `PX_BILLING_TEST_DATABASE_URL` (or the
existing `PX_TENANT_TEST_DATABASE_URL`) for an isolated native PostgreSQL schema.
