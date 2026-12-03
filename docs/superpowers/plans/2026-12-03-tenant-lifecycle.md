# Tenant lifecycle backend

Add independent active/suspended state and revision to the existing serialized ownership row. Preserve ownership transfer revisions and immutable creation receipts. Current owners may toggle state using optimistic revisions; same-state current and immediately preceding revisions are harmless retries. Keep authorized reads and security cleanup available while denying invitations, new ownership handovers and support writes. Preserve historical transfer receipts and original expiries.

1. Add endpoint-level failing tests for authorization, suspension gates, replay, cleanup, races and upgrade preservation.
2. Add PostgreSQL 031 and SQLite additive startup upgrade before ownership reads; expose scoped state.
3. Implement locked lifecycle command and state checks behind existing authorization and lock order. Add minimal audit vocabulary.
4. Run lifecycle, tenant, ownership, support and audit tests locally. Native PostgreSQL is parameterized via PX_TENANT_TEST_DATABASE_URL and isolated schemas; root coordinates native infrastructure and broader verification.

Source-only delivery. Pre-031 application processes ignore suspension; coordinated application cutover is required. No remote publication or deployment.
