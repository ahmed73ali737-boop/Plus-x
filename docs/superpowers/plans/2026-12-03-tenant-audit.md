# Tenant owner audit activity

Scope: expose only tenant membership and support metadata to a current owner. Global
administrator status grants no membership. Keep all SQL in persistence adapters.

1. Add an allowlist and safe primitive detail projection; query tenant JSON scope
   with SQLAlchemy's portable JSON string expression and explicit columns.
2. Add an owner-authorized API with action/actor filters, 1–100 row pages, and
   descending `(at,id)` keyset pagination. Unknown actions fail closed.
3. Append support create/reply/triage/rating metadata in the same transaction as
   the mutation. Replays and failed mutations do not append duplicate events.
4. Add an Arabic owner-only navigation link, accessible audit filters and paging,
   and an explicitly current-page-only JSON download using text-safe DOM helpers.
5. Verify authorization, isolation, malformed details, secret redaction, retries,
   transaction rollback, stable paging, and browser flows locally.

No retention period or deletion policy is introduced. Export is bounded to the
visible page, not a complete history or retention guarantee. No external writes,
provider calls, workflow changes, or service worker edits belong to this slice.

## Local verification

- SQLite tenant audit/support/tenant API suite: 10 passed; subsequently expanded
  tenant audit tests for concurrent rating replay and malformed field values:
  4 passed (support/tenant implementation unchanged).
- Architecture and tenant platform boundary checks: 12 passed.
- Real Chromium flow: passed owner navigation, next/previous keyset pages,
  action filtering, current-page JSON export, and member denial.
- JavaScript syntax and `git diff --check`: passed.
- HTTP/browser runs used the local QA virtualenv and network-enabled local test
  execution. An initial restricted-network TestClient run stalled and was stopped;
  the network-enabled run completed normally.

PostgreSQL execution and full hosted CI remain integration checks. The JSON
expression is SQLAlchemy's dialect-aware `.as_string()`; no database-specific raw
SQL was added. Existing audit storage has no tenant JSON expression index, so
very large global logs may need a measured indexing follow-up. No retention or
exhaustive-export claim is made.
