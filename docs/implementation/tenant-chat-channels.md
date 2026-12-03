# Tenant chat and channel outbox

Chat uses authenticated HTTP polling with an exclusive per-room integer `after`
cursor, not WebSockets. Clients reconnect with their last `next_cursor`; only
current room participants can read messages or advance their own read receipts.
Tenant owners manage rooms and participants but gain no implicit content access.
Membership generation stamps prevent tenant remove/rejoin from reviving a room
membership. Writes use the existing tenant ownership lock, and read receipts never
move backwards. Room creation and messages require scoped idempotency keys.

Configured email/sms/whatsapp channels store opaque adapter aliases only. There
is no credentials field, secret resolver, real provider adapter or running worker.
Each new message and enabled-channel outbox row commit atomically. Duplicate
message requests do not enqueue duplicates. A configured channel means queued
work, not provider delivery. No external calls occur by default.

`tenant_channel_delivery.deliver_one` is an explicit installation hook. Its
adapter must deduplicate by durable outbox id, resolve authorized current
recipients, and resolve its reference in an external secret store. It may report
success only after actual provider acceptance. Leases fence stale acknowledgements
and use bounded exponential retry delay; external providers still require
idempotency to handle a send followed by a process crash. The hook rejects
suspended tenants and disabled or changed provider references at claim time.
Provider-specific acceptance tests and real delivery are unrun/unconfigured.

Integration wiring (owned by coordinator):
- Import `TenantChatRepository` from `app.application.tenant_chat_port` into
  ports.py and declare `Persistence.tenant_chat`.
- Install `SqlTenantChat()` as `tenant_chat` in SQL persistence installation.
- Import tenant_chat_tables alongside other table modules before create_all.
- Install `install_tenant_chat_routes(app,engine,identify)` before the catchall.
- Register `ops/035_tenant_chat_channels.sql` in migration paths.
- Add the coordinator's tenant-closure exclusion to outbox claim eligibility.

Local verification: four SQLite HTTP tests cover isolation, duplicate concurrent
messages, cursor polling, receipts, revocation/rejoin, suspension, configuration,
claim/retry/ack fencing, disabled channels and failed/no-adapter behavior.
Architecture suite: 11 passed. PostgreSQL runtime, provider delivery, native
cluster and UI integration were not exercised in this isolated candidate.
