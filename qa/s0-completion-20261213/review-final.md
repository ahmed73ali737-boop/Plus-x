# Focused final source review

Reviewed commit: `da09bf95b9fad8e739fafb25115e8ce38443eede` (tree `842e9094d90d7776df7b92c2a04217c42d7a0c01`). Scope: billing party/delegation, reactivation, deferred plan snapshots, lost-response receipts, tenant/role fences. This is not complete S0 acceptance. No tests were rerun during the read-only review; subsequent targeted repair/test was separately authorized.

## Findings on reviewed candidate

1. **P1 — renewal worker lock inversion** (`app/application/tenant_renewal.py:162`, `:177`). The worker held tenant then waited on actor, while new billing reads and party writes hold actor then wait on tenant. Concurrent owner billing reads and due scheduled changes can deadlock PostgreSQL, failing a request or worker attempt. After review, coordinator authorized repair: worker now reads a hint, locks actor before tenant, reloads and rechecks current consent/state/due time/fence. Added lock-order, changed-hint and native NOWAIT regression cases. Targeted SQLite result is recorded separately in `renewal-lock-fix-final.log`; native new regression remains to execute on PostgreSQL.

2. **P2 — reactivation preview does not bind ownership generation** (`app/application/subscription_reactivation.py`, canonical quote). Canonical `owner` is tenant scope (`id,name,role,state,state_revision`), not current owner id or ownership revision. A transfer without subscription/party/state changes leaves this owner-shaped value equal, so a new owner can reuse the predecessor's preview token. This does not grant access to a non-owner, but fails to invalidate prior-owner approval context. Bind current ownership id/revision to the quote and prepare transfer/transfer-back tests. Immediate change preview has the same existing shape; scheduled-plan preview correctly uses the ownership fence. Coordinator informed.

## Boundaries checked

- Delegates are current active members, fenced by ownership revision and membership join stamp; revocation and owner/member changes are rechecked under locks. Billing mutations remain owner-only; delegation does not grant settlement, renewal management, or identity privileges.
- Explicit party snapshots are added to newly created invoice/contract values only. Profile edits do not reinterpret historical invoices. Immediate/deferred/reactivation quotes bind party data; deferred application compares the accepted snapshot before financial mutation.
- Successful reactivation receipts return the saved result before new preview checks; deferred schedule receipts and already-applied renewal rows provide retry recovery while retaining current authorization checks. Price policy remains full-price/manual settlement.
- Source/browser/API evidence are distinct. This focused review does not certify provider integration, permanent scheduling hosts, complete financial policy, or Production readiness.

## Follow-up status

Coordinator reported ownership-quote correction and 20 passing targeted tests after the reviewed commit. Renewal targeted test initially stalled under network-denied sandbox (no output; terminated own PID15121); rerun with local network permission writes `renewal-lock-fix-final.log`. Native NOWAIT regression is intentionally skipped without PostgreSQL. Findings above describe the exact reviewed candidate, not an assertion that later corrected working-tree bytes retain them.

Renewal repair verification completed: `PYTHONPATH=.:tests /tmp/plusx-qa/bin/python -m pytest -q tests/test_scheduled_plan_change.py tests/test_tenant_renewal.py tests/test_recurring_renewal.py` with local network enabled: **43 passed, 1 skipped, 1 dependency deprecation warning, 46.22s**, exit 0. Skip is the native PostgreSQL lock-order acceptance; SQLite ordering and changed-hint regressions passed. No remote publication or commit performed by reviewer.

## Final delta disposition — candidate cb477156104f3b76d4e2ca6a3aaddd60a1b56a6a

Read-only reinspection confirms both reported source defects are corrected:

- **P1 closed in source:** renewal worker selects an actor from an unlocked hint, locks that actor before tenant, reloads the renewal, and rechecks current status/consent/due time/owner identity and full authority fence before application. It does not acquire another actor lock while holding tenant.
- **P2 closed in source:** immediate change and reactivation quote canonical payloads now include `actor_id`, `ownership_revision`, and current `owner_id`, acquired under the tenant lock. Ownership transfer and transfer-back therefore invalidate old previews even if subscription and party remain unchanged. Parameterized ownership-roundtrip acceptance is present.
- Inspected final native evidence `native-final-review.log`: 65 passed, no skips reported, including the prepared worker wait/NOWAIT coverage according to coordinator's selected-suite record. This resolves the earlier missing native execution limitation for that selected suite; it does not imply all repository tests passed.

No concrete unresolved blocker found within this focused delta. Full Docker rerun and regenerated API-contract acceptance remain coordinator gates; this disposition is not complete S0 or Production certification. No source edits or test executions were performed in this final delta review.
