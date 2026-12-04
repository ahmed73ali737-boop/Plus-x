# Remaining tenant workflow requirements

Implement three independently testable software gaps from TENANT_PLATFORM_BACKLOG_AR:
NOT-01 internal tenant inbox; SUP-02 configurable support calendar/deadlines and
explicit escalation; SUB-01/WEB-01 scheduled renewal intentions and plan selection.
The user authorizes autonomous implementation, local verification and GitHub merge,
and explicitly wants configuration from screens. Existing production/provider and
physical acceptance constraints remain: no real sends/charges/deployment/deletion.

Inbox: same-transaction notification records for support and billing business
mutations, no message bodies or financial details. Capture recipient membership
stamp and recheck current resource authority on reads/actions; owner changes and
rejoining must not resurrect past access. Personal category preferences, cursor
paging, unread count and read/read-all actions bounded to a view cutoff. No outgoing
transport in this batch. Do not reinterpret internal read as external delivery.

Support policy: owner-managed working timezone/calendar and response deadlines,
revision-guarded preview/apply and bounded explicit escalation. Settings alone do
not mutate tickets. Closed/suspended tenants and stale ticket/config revisions
fail closed. Existing ticket visibility and generation guards stay authoritative.

Renewal: explicit owner-consented scheduled renewal using a published immutable
plan version and fixed period. No proration or new money policy inferred. Preserve
current subscription until due; cancellation and ownership/state/revision fences
prevent stale schedules applying. Paid renewal is pending until existing manual
settlement; never fabricate provider payment. New worker/operator entrypoints are
opt-in, not started or deployed. Public-plan choice leads through authenticated
owner confirmation, never trusts URL price or client-supplied entitlement.
