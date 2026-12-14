# Scoped chat moderation reviewers

Implementation candidate dated 14 December 2026. The owner deferred all tests,
checks, browser runs, migration execution and external integrations until the
implementation batch is finished. This document records intended behavior and
prepared validation; it does not claim runtime or production acceptance.

## Consent and data scope

The original `reported-message-v1` contract remains owner-only. Existing report
rows keep their original consent version, consent timestamp, snapshot, reason,
request hash and creation receipt. Merely opening a report, upgrading the code,
transferring ownership, appointing a member, or submitting an appeal cannot
upgrade that consent.

`reported-message-v2` explicitly permits the current owner and a temporary member
reviewer to see the reported message snapshot, its timestamp, author and reporter
identifiers, and report reason. The grant covers one report, has an explicit
expiry, and confers no room, search, participant-management or attachment access.
New decision explanations written within the current v2 consent may be shared
with that report's authorized reviewers. Older explanations retain their prior
scope and are redacted in reviewer history; the owner's history remains intact.

New UI reports default to v1. The reporter must deliberately select v2 and accept
its notice. A reporter can also renew an existing report's consent through
**حالة بلاغاتي → تغيير نطاق مشاركة البلاغ**. Switching either way appends a
consent receipt and increments the report revision. It does not overwrite the
initial consent or any snapshot. Every existing grant is bound to the exact
accepted consent revision, so narrowing and later broadening consent never
revives an old grant. Only the original reporting membership generation can
change that report's consent.

Appeal text has an independent consent boundary. Historical appeals and API
appeals that omit the new consent fields remain owner-only. The author can
explicitly accept v2 when filing an appeal, or later through
**القرار والاعتراض → تغيير نطاق مشاركة الاعتراض**. Reporter consent alone cannot
share an author's old appeal. An appeal grant requires both current report v2
consent and current appeal-author v2 consent. Changing either consent invalidates
that grant. Author controls also list prior appealed reports for the same message,
so a later visibility decision controlled by another report does not strand the
author's earlier sharing control. Author consent changes remain bound to the
appeal's membership generation; legacy appeals without a generation receipt fail
closed for an author who joined after the appeal was created.

The retained history is not erased when a grant expires, is revoked, or becomes
invalid. Revocation stops future server-authorized access; previously received
copies cannot be recalled. Retention continues as
`retained_without_automatic_deletion`. This module adds no retention sweep,
automatic deletion, final erasure, or financial/history cleanup.

## Grant lifecycle and defaults

| Property | Implemented rule |
| --- | --- |
| Assignment authority | Current active tenant owner under the existing tenant authority lock |
| Reviewer | Active member of the same tenant; explicit user selection |
| Scope | One report, or one specific appeal round on that report |
| UI default duration | 60 minutes |
| Allowed duration | Integer from 15 through 1440 minutes inclusive |
| Active grants | At most one applicable grant per report at a time |
| Expiry | Calculated on the server from the accepted duration; checked on every access, with no worker required |
| Renewal | Explicit new grant after revocation, expiry or invalidation; a retry never extends an existing expiry |
| Revocation | Explicit owner action with request key and expected report revision |
| Consent changes | Bound to exact report and, for appeals, author consent revisions |
| Owner changes | Bound to owner ID, ownership revision and owner's membership generation |
| Reviewer changes | Bound to reviewer ID and membership generation; removal/rejoin does not revive a grant |
| Suspension | Existing active-tenant and account checks apply to all reads and writes |
| Record preservation | Original report, decisions, snapshots, attachments and audit receipts stay intact |

Grant and revoke receipts preserve the accepted request hash and result revision.
All mutations use the existing tenant authority lock and optimistic report
revision. Decisions continue to compare message visibility revision as well.
The lock serializes assignment, revocation, consent changes, membership changes,
ownership transfers and visibility decisions within the tenant.

An access receipt on each new moderation action records the actor's membership
generation, owner revision and grant ID, if any. Receipt replay rechecks current
authority first. A revoked, expired or replaced reviewer grant cannot replay an
old decision as if it were still authorized. Historical action receipts remain
owner-only and are not converted into delegated authority.

## Independent decisions and appeals

The message author and reporter cannot decide their own report, including when
either becomes the current tenant owner. The owner's consented snapshot access
and assignment controls remain available, so the owner can arrange an eligible
independent review instead of receiving a misleading actionable decision button.

Every prior deciding actor is excluded from reviewing an appeal of that report.
This includes prior owners, primary delegates, dismissal actors and earlier
appeal deciders. Eligibility is evaluated against decisions made before the
specific appeal round. An owner who did not participate in the prior decisions
may independently resolve the appeal under the owner scope. A conflicted owner
must appoint an eligible member after both consent requirements are met.

A primary report grant stops being applicable when an appeal is filed and never
reappears merely because that appeal is resolved. An appeal grant is bound to the
specific appeal revision and permits only restore/uphold while that appeal is
pending. The recipient can read the completed scoped review until expiry or
revocation, but cannot make another decision using that completed-appeal grant.
A new appeal invalidates the old appeal grant. If no eligible independent member
exists, the UI explains the missing reviewer and links to tenant membership and
invitation management; it does not mark the appeal complete or silently let the
previous decider adjudicate it.

The moderator UI uses server-provided allowed actions and blocking reasons.
Owner grant history shows active, expired, revoked and invalidated records.
Reviewer detail discloses report-only scope and the exact expiry. Open review
views poll a minimal authority endpoint every ten seconds and close when access
cannot be confirmed or changes; a local expiry check also closes an expired
view. Every server request remains independently authorized. Queue refresh is
periodic while visible and may also be requested manually. No external message,
provider or notification integration is enabled by this feature.

## HTTP surface

Paths below are relative to `/api/account/tenants/{tenant_id}/chat`.
All GET responses set private/no-store headers through the existing route setup;
all mutations retain the existing identity and CSRF handling.

| Method and path | Caller and purpose |
| --- | --- |
| `GET /moderation/policy` | Member; v1/v2 report notices, separate appeal notices and duration limits |
| `GET /moderation` | Owner sees the tenant queue; other members see only currently authorized grant rows, filtered before pagination |
| `GET /moderation/{report_id}` | Owner or applicable reviewer; one consented snapshot and permitted history |
| `GET /moderation/{report_id}/access` | Same authority; minimal role, grant, expiry and report revision for live-view rechecks |
| `POST /moderation/{report_id}/decision` | Current authorized, nonconflicted actor with both revision expectations |
| `GET /moderation/{report_id}/reviewer-candidates` | Owner; paginated eligible active members |
| `GET /moderation/{report_id}/reviewers` | Owner; paginated grant history with effective status |
| `POST /moderation/{report_id}/reviewers` | Owner; explicit member, scope, duration, request key and expected revision |
| `POST /moderation/{report_id}/reviewers/{grant_id}/revoke` | Owner; explicit revoke, request key and expected revision |
| `POST /rooms/{room_id}/reports/{report_id}/consent` | Original reporting membership and current room participant; explicit v1/v2 acceptance |
| `POST /rooms/{room_id}/messages/{message_id}/appeal` | Author and current participant; existing appeal payload plus optional explicit consent fields |
| `POST /rooms/{room_id}/messages/{message_id}/appeal-consent` | Author; change current controlling report's appeal consent |
| `GET /rooms/{room_id}/messages/{message_id}/appeals` | Author; paginated consent controls for the message's prior appealed reports, without reporter reasons |
| `POST /rooms/{room_id}/messages/{message_id}/appeals/{report_id}/consent` | Author; change one named prior report's current appeal consent |

The existing reporting, room polling, author status and own-report endpoints
continue to operate. Returned summaries include effective consent metadata where
appropriate; the original consent is retained separately. Queue entries never
include raw snapshot text or report/appeal reasons. Delegated queue entries also
omit raw decision reasons. Audit events store identifiers, version/revision
numbers, bounded reason codes, scope, expiry and outcomes; they contain no raw
message body, report reason, decision reason or appeal reason.

## Integration instructions

1. Register `ops/055_chat_moderation_delegation.sql` in `app/core/migrations.py`
   after the existing moderation schema (`053`) and in the coordinated numeric
   order with other batch migrations. Registration belongs to the integration
   coordinator; this module does not edit shared migration wiring.
2. The migration is additive and creates consent receipts, reviewer grants and
   moderation-action access receipts. It does not backfill old reports into v2 or
   rewrite old decisions. Do not run it during the deferred implementation phase.
3. Existing `tenant_chat_moderation_tables` registration loads the new tables;
   the existing chat repository mixin and chat repository port own their methods.
   There is no new global persistence namespace or server installer to wire.
4. Added routes are installed through the existing `install_tenant_chat_routes`.
   Both `web/chat-moderation.mjs` and `web/tenant-chat.mjs` remain the existing
   modules; the moderation section is now reachable for all tenant members.
   Include these changed modules in the integration coordinator's normal asset
   cache/version handling if that is part of the wider batch.
5. Preserve the current private-attachment visibility guard and room-membership
   generation controls. No grant path inserts a room participant or a file
   permission. Existing visibility changes still cancel pending notification
   intents and do not revive them upon restoration.

## Prepared validation, intentionally not executed

- `tests/test_tenant_chat_moderation.py` retains the original reversible
  moderation coverage and now uses an independent reviewer for appealed
  decisions. Historical owner-only policy and the empty unassigned-member queue
  are asserted explicitly.
- `tests/test_tenant_chat_moderation_delegation.py` prepares v1 preservation,
  explicit renewal, separate appeal consent, redacted historical reasons,
  report-only queue/detail/actions, no room/search/file expansion, duration
  limits, explicit revoke and exact expiry, no-worker expiry, consent withdrawal,
  membership rejoin and ownership round trips, conflicted-owner behavior,
  independent appeal rounds, previous-report consent controls, CSRF, cross-tenant
  concealment, atomic replay and safe audit scenarios.
- `tests/browser_chat_moderation.py` prepares the local browser journey through
  v1 reporting, explicit reporter renewal, owner hiding, owner-only appeal,
  separate author renewal, blocked prior-owner decision, scoped assignment,
  reviewer queue/restoration and explicit revocation. Private-room and attachment
  denial remain part of that journey. All users, bodies and files are synthetic.

No pytest, node, lint, compile, scanner, browser, database migration, external
provider call, hosted CI, push, PR, comment, merge or deployment was executed for
this implementation. Passing evidence from older source does not validate this
candidate. Migration rehearsal and final-source authorization/concurrency/UI
validation remain required in the later authorized validation phase.
