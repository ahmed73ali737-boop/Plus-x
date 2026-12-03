# Tenant notification relay v1

This is a **new, explicit integration contract**, not the phone OTP gateway API.
No provider is installed or activated by this change. The operational screen
sends at most one queued recipient notification per explicit owner action.
Saving channel configuration or consent never calls a provider. Existing chat
outbox rows remain compatible; only newly enqueued messages produce the new
per-recipient ledger, with consent captured at enqueue time.

## Provisioning (operator only)

`PX_CHANNEL_RELAYS` is a JSON object keyed by the public alias, for example:

```json
{"mail_primary":{"tenant_id":"TENANT_ID","channels":["email"],"url":"https://relay.example.com/v1/notifications","ip":"PUBLIC_LITERAL_IP","token_env":"PX_MAIL_RELAY_TOKEN"}}
```

Set `PX_MAIL_RELAY_TOKEN` in the operator environment, never in a tenant screen,
URL, database or API body. Each alias is bound to exactly one tenant and allowed
channels. HTTPS certificate validation uses the configured hostname; connections
use the provisioned public IP directly, preventing DNS rebinding. Private,
loopback, link-local and non-global IPs, URLs with credentials/query/fragment,
and any path except `/v1/notifications` are rejected. Redirects are not followed.
Local plaintext loopback is available only through a test constructor flag;
`from_env()` never enables it. TLS and HTTP are bounded by a 3-second socket
inactivity timeout and a 5-second socket shutdown deadline; responses are limited
to 4096 bytes. Transport failure, invalid/oversized JSON, redirects and unexpected
HTTP results produce `unknown`, never delivery success.

`PX_CHANNEL_VERIFIED_EMAILS` maps user IDs to exact verified account email
addresses. Existing account emails have no email verification ledger, so the
operator must verify control before provisioning this mapping. Without it email
notifications are excluded. SMS/WhatsApp destinations are derived exclusively
from the account's `px_user_phones` binding, and require a matching user/phone
`px_phone_verifications` record with non-null `verified_at`. A binding alone
never proves phone ownership. The recipient can only
change their own channel consent; no destination field exists in these APIs.

## Request and acknowledgement

POST `/v1/notifications` with Bearer authorization, JSON content type, and
`Idempotency-Key` equal to the immutable recipient intent ID:

```json
{"version":1,"idempotency_key":"INTENT_ID","channel":"email","recipient":"verified-account@example.com","notification":{"tenant_id":"TENANT_ID","room_id":"ROOM_ID","message_id":"MESSAGE_ID"}}
```

No message body, attachment, subject, room name or sender name leaves the system.
The relay may compose a generic notification/link from these opaque identifiers.
It MUST enforce durable, atomic idempotency by intent ID: identical retries return
the original acknowledgement without resending; a conflicting payload for the
same ID must be rejected. It MUST NOT report accepted before durably accepting
responsibility. Return HTTP 200 or 202:

```json
{"version":1,"idempotency_key":"INTENT_ID","status":"accepted"}
```

`rejected` means definitive rejection before accepting responsibility. `accepted`
means **provider acceptance, not delivery**; there is no delivery receipt contract
or delivered state in this ledger. A lost/malformed acknowledgement is `unknown`.
Operators must use only a relay that implements this contract, including durable
idempotency; this code does not claim any existing provider supports it.

## Durability and controls

Each recipient intent captures tenant membership and consent generations.
Dispatch rechecks current tenant state, enabled provider reference, active user,
live room participation and current consent. The tenant ownership row is locked
through the bounded transport call, serializing tenant/member/consent changes.
Room removal and consent changes cancel old work; rejoining or opting back in
never revives it. The author receives no notification for their own message.

Claims and transport use a consistent owner-then-intent row lock order; live
lease/token authority is checked after acquiring those locks. Claims last 30 seconds; immutable intent IDs are reused after lost acknowledgements.
Attempts are durable before calling the relay. Unknown outcomes use exponential
backoff and a total limit of five attempts, then `dead_letter`. Manual retry does
not reset that cap and cannot retry accepted/cancelled work. Expired final claims
also become dead letters; they cannot remain dispatchable indefinitely. A crash
may leave the attempt outcome `started` until recovery; that is uncertainty, not
acceptance. No exactly-once guarantee is possible without relay idempotency.

Migration: `ops/040_tenant_channel_operations.sql` (additive tables only). Rollback
is disabling channel configurations and removing the route wiring; retain ledgers
for audit/recovery. Do not drop them to retry uncertain accepted work.

## Integration

Before SPA catch-all registration, call:

```python
install_tenant_channel_routes(app, engine, identify, SqlTenantChannels(), RelayRegistry.from_env())
```

Register the UI route `/account/tenants/:id/channel-operations` with
`tenantChannelOperationsPage(main, id)` from `tenant-channel-operations.mjs`.
The injected repository avoids adding SQL dependencies to application use cases.
Legacy `deliver_one(adapter=...)` is retained for old compatibility tests only;
new operational screens use the per-recipient ledger and never invoke that hook.

Local validation uses fake transports and a loopback-only HTTP contract server.
No real messages, provider acceptance, delivery, production rollout or live
provider interoperability are asserted by these tests.
