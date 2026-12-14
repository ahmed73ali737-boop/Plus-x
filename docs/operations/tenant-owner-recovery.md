# Local tenant owner recovery

Implementation candidate, 14 December 2026. All tests, checks, compilation,
scanners, browser exercises, migrations and external integrations remain deferred
by the owner until implementation of the coordinated batch is complete. This
record describes source behavior and prepared acceptance cases; it does not claim
runtime, database, UI, integration or production acceptance.

## Scope and trust boundary

Assisted **account recovery** continues to govern credentials and sessions.
Neither a password reset, a phone number, a platform role nor a claim reference
establishes tenant ownership. This workflow separately records a proposed change
to `px_tenant_ownerships` and may apply it only after independent review, explicit
successor acceptance, notice requirements and the objection window are satisfied.

The requester and proposed successor must be existing active members of the same
tenant. The successor must explicitly accept responsibility; submitting a request
on the successor's behalf does not imply acceptance. The current owner and the
immutable tenant creator are distinguished. Current ownership comes from
`px_tenant_ownerships`, never from `px_tenants.owner_user_id`.

Current owners are directed to the existing voluntary ownership-transfer flow.
This workflow does not create accounts, reactivate identities, create memberships,
reset credentials, sign people in, fetch evidence, upload identity documents,
start workers or contact external providers.

## Independent roles

The normal completed journey needs **three distinct active platform accounts**:

1. An evidence examiner records the references and explicit policy inputs as
   operator attestations.
2. A different operator approves the exact attestation digest and policy. That
   operator can independently confirm notice and open the objection window.
3. A further operator, who has not previously acted on that case, reviews an
   application preview and explicitly applies the ownership change.

The requester, successor, affected owner, current owner and immutable creator
cannot act as independent operators. Current tenant membership and known former
membership recorded by retained accepted invitations also disqualify an operator.
This prevents joining and later leaving the tenant from restoring the appearance
of independence. Every positive operator action requires an explicit no-conflict
attestation for interests not represented by the database. The system does not
claim to discover or verify external relationships.

If a new person records notice or confirms the window, the eventual executor must
also be independent from those prior actors. Consequently, some cases need more
than three platform accounts. Lack of an eligible independent operator is a
blocking condition, never a reason to reuse the claimant or previous reviewer.

Platform review grants only access to the recovery case and its protected
reference metadata. It does not add a tenant membership or permit private chat,
attachments, support, billing or other tenant content to be read.

## Evidence and policy

Evidence contains opaque internal labels for identity, authority, the unresolved
account-recovery attempt or attested exception, and the applicable policy. Labels
are bounded to 160 ASCII characters and cannot be URLs. The application does not
fetch or verify them. Evidence and notice attestations are append-only records.

Statuses intentionally distinguish:

| Status | Meaning |
| --- | --- |
| `not_submitted` | No operator evidence bundle exists |
| `operator_attested_unverified` | An operator has made the required attestations; references were not independently verified by the application |
| `approved_operator_attestation` | A different operator approved the exact submitted bundle and policy inputs |
| `identity_status: not_independently_verified` | Remains true throughout the workflow, including after application |

Reference values appear only in the independent platform-review detail. Case
parties receive progress, permitted actions, bounded public reason codes and safe
history, without the operator's raw identity, authority, account or notice
references. Password-derived identity fence values are never exposed to the UI.

The objection duration is an explicit per-case policy input. **There is no
selected or approved default.** The application accepts integer durations from
24 to 720 hours as technical bounds. Those bounds do not establish a legal
minimum, jurisdictional rule or approved organizational policy. The examiner
must record a policy reference and attest authority to propose it; an independent
approver must explicitly approve the exact input.

Cases have a technical lifetime of 90 days to bound dormant authority. That
lifetime is not a jurisdictional objection period. A full proposed objection
window must fit within the remaining case lifetime; the application never
silently shortens it.

## Notice and objection

The workflow uses the existing private account inbox via
`persistence.identity.add_notification`. It records notices when the case is
created, when evidence and policy are approved, when the window opens and when
important outcomes occur. No external channel intent or provider request is
created. Notice text is generated by the application and contains no protected
reference values or user-supplied free text.

**Inbox creation and an inbox read marker are not proof of owner receipt.** The
window can be opened only after an independent operator explicitly chooses and
approves one of these bases:

- The current owner explicitly acknowledged receipt of the approved terms in the
  recovery case. The acknowledgement states that it is not consent to transfer.
- A different operator recorded a reference and timestamp attesting provision of
  the approved terms. Its timestamp cannot precede approval or be in the future.
  The window confirmer must be independent of the notice attester. The application
  continues to label this as an operator attestation, not verified delivery.

The current owner's objection is a protective action under the ownership lock.
It does not require a current case revision, so an intervening review step cannot
make the objection stale. It remains possible after the objection deadline and
until execution. An objection blocks the entire captured ownership revision:
using another case ID or request key cannot bypass the hold. Existing voluntary
transfer remains a separate owner-controlled mechanism.

If execution won the authority lock before an objection arrived, the affected
former owner, whose membership is preserved, can record a **late objection**. The
case becomes `applied_disputed`. The objection and original execution receipt
remain preserved; ownership is not automatically rolled back. That state calls
for separate review and must not be displayed as an undisputed resolution.

## Concurrency, expiry and authority

Recovery locks all affected user rows in sorted order before taking the existing
tenant ownership lock. Unlocked rows only select the lock set; they never grant
authority. A changed set of review actors forces an ordinary decision to reload
rather than acquire new identity locks in a conflicting order. Protective owner
objections do not depend on newly added operator approvals, so a racing final
executor cannot prevent the owner from recording a current or late objection.

Positive decisions and final application revalidate:

- Current owner ID and ownership revision, tenant active state and state revision.
- Closure revision and whether the tenant is closed.
- Requester, successor and original-owner membership generations.
- Active identity, role, scope, credential fingerprint, password-change status
  and the monotonic user authority epoch for affected identities and current
  operator proofs.
- Independent evidence/approval/notice/window actors and their immutable digest
  bindings.
- Current owner notices, successor acceptance, the complete objection window,
  case expiry, all applicable objections and any ordinary transfer started since
  the recovery case was created.

The monotonic `user` epoch is supplied by the coordinated `authority_epochs`
implementation and SQL062. Suspend/restore or role round trips must not make old
operator evidence valid again. Tenant membership and owner revisions separately
prevent removal/rejoin or owner-transfer round trips from reviving a case.

Case commands compare a case revision and use actor-bound immutable request
receipts. An identical retry returns the historical receipt beside the **current**
case state; a later objection is never hidden by returning an older approved
state. Changed payloads, identity generations or membership generations cannot
reuse an old receipt. Creation retries reconcile under the locks before adding
another case or notification.

At most one case has an active slot for a tenant. Expired or invalidated cases
show their effective status immediately and cannot execute, without a worker.
An explicit expire/invalidate action records the terminal receipt and releases
the slot. Requesters and successors can withdraw active cases; independent staff
can reject cases. These actions preserve every attestation and receipt.

## Application and preservation

The final executor first receives a fresh preview describing the exact current
owner, proposed successor, expected ownership revision, next revision and
remaining blockers. A preview token binds the actor and exact case/authority
snapshot. The apply request requires explicit confirmations, current CSRF and
fresh server revalidation under the locks.

Application updates only the current owner ID and increments the ownership
revision by compare-and-set. It does not modify the immutable tenant creation
receipt, remove the former owner's membership, create a successor membership,
alter billing or financial obligations, delete history, or grant room/file
participation. Automatic ownership-dependent grants elsewhere continue to be
subject to their existing ownership revision fences.

## Integration hooks

The backend commit intentionally leaves shared composition and UI files to the
integration coordinator.

1. Include `ops/061_tenant_owner_recovery.sql` in `app/core/migrations.py` in the
   coordinated numeric order. Do not execute migrations in the deferred phase.
2. Register `app.infrastructure.persistence.tenant_owner_recovery_tables` with
   the metadata imports before schema creation.
3. Include the already coordinated `authority_epochs` implementation from root
   commit `3f7d280` and SQL062. `SqlTenantOwnerRecovery.lock_users` imports
   `authority_epochs.generations` lazily and stores generation zero when a user
   has no epoch row. Recovery depends on the actual schema and mutation adapters,
   not a missing-table fallback.
4. Install the API in the composition root, before the static fallback:

   ```python
   from app.api.tenant_owner_recovery_routes import install_tenant_owner_recovery_routes
   from app.infrastructure.persistence.tenant_owner_recovery_repository import SqlTenantOwnerRecovery

   install_tenant_owner_recovery_routes(app, engine, identify_request, SqlTenantOwnerRecovery())
   ```

   Use the composition root's actual engine and identification function names.
   The service uses constructor injection through the new
   `TenantOwnerRecoveryRepository` protocol; no global persistence namespace is
   required.
5. The coordinator owns `web/tenant-owner-recovery.mjs` and its navigation/help
   integration. Expected initializers are `tenantOwnerRecoveryPage(main,
   tenantId)` for `/account/tenants/{tenant_id}/owner-recovery` and
   `ownerRecoveryAdminPage(main)` for the platform Studio review surface. The
   member page supports `?case={case_id}` inbox references. Cache/version handling
   belongs to the coordinated batch.

### Route contract

Account prefix: `/api/account/tenants/{tenant_id}/owner-recovery`.

- `GET /` lists cases visible to the current member; unrelated members see none.
- `POST /` creates a request for an existing active successor.
- `GET /{case_id}` returns current party-safe detail.
- `POST /{case_id}/accept`, `/cancel`, `/acknowledge`, `/object`, `/expire`,
  `/invalidate` perform the corresponding explicit action.

Platform prefix: `/api/admin/tenant-owner-recovery`.

- `GET /` lists only cases without a modeled reviewer conflict, filtered before
  pagination. `GET /{case_id}` returns protected review detail.
- `POST /{case_id}/evidence`, `/approve`, `/reject`, `/notice`, `/open-window`,
  `/apply`, `/expire`, `/invalidate` perform operator commands.
- `GET /{case_id}/apply-preview` returns exact proposed effects and blockers.

Lists accept bounded `offset`, `limit` (maximum 100) and optional stored `status`.
Queue phases are provisional until the detail's current authority assessment;
window expiry is never labelled automatic approval or execution. All responses
use private/no-store headers and all mutations use the existing CSRF-aware
identity resolver. Domain input schemas define the exact required acknowledgements
and disallow additional fields.

## Prepared acceptance, not executed

`tests/test_tenant_owner_recovery.py` prepares local API journeys for:

- Full manual-notice approval through independent execution with retained tenant
  creation receipt, memberships, invoices, subscription state and private-room
  exclusion.
- Party/independent-review boundaries, protected references, safe audit/inbox
  metadata, active existing-member requirements and explicit successor consent.
- Mandatory explicit policy durations and labels that distinguish attestation
  from verification.
- Separate examiner/approver/executor roles and permanent known former-member
  conflicts.
- Inbox read versus owner acknowledgement, owner objections before execution,
  late disputes and retry/new-key preservation of objections.
- Membership and ownership round trips, credential recovery, and monotonic
  suspend/restore invalidation of stored operator proofs.
- Cancellation, rejection, expiry and invalidation receipts, tenant scope, CSRF,
  concurrent creation replay and concurrent objection/application outcomes.

The coordinator's Arabic UI should later be exercised with separate synthetic
member/owner/examiner/approver/executor contexts. Cover the initially unchecked
attestations, empty duration field, protected reference rendering, required
notice basis, blocked self-approval/execution, objection with an older open view,
preview confirmation, lost acknowledgement retry and terminal/late-dispute labels.
No browser scenario was executed here, and no prepared case has passing evidence.

No local test/check, migration, provider call, external message, hosted CI, push,
PR, comment, merge or deployment was run as part of this implementation. The
account-wide publication restriction remains unchanged; this is a local candidate
for the integration coordinator.
