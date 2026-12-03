# Tenant ownership handover

Preserve the legacy owner_user_id/request_key pair as the immutable creation receipt.
Introduce current ownership with revision and backfill without overwriting transferred owners.
Write API regression tests before implementation. Add expiring explicit-acceptance offers,
serialized through the current ownership row before all tenant mutation authorization.
Keep old owners as ordinary members and prevent stale membership incarnations accepting.
Verify SQLite API/upgrade/concurrency and PostgreSQL when available. No remote publication.
