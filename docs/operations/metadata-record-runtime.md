# Metadata record runtime — source contract, 14 December 2026

This document describes authored source, not executed acceptance. The owner has
deferred all tests, checks, application imports/requests, browser work, migration
execution and external integration. SQL065 has not been executed. No worker,
publication, remote write, provider operation or financial effect is part of this
runtime. Root owns central integration and the deferred acceptance inventory.

## Integration

- Bind `persistence.metadata_records` to `SqlMetadataRecords`, implementing
  `MetadataRecordRepository` from `app/application/metadata_record_port.py`.
- Register `app/infrastructure/persistence/metadata_record_tables.py` and
  `ops/065_metadata_records.sql` after SQL064.
- Install `install_metadata_record_routes(app, engine, identify)`.
- Layer A supplies `metadata_access.context`, `principal_context`,
  `request_actor`, `allowed`, `require`, `MAX_LOCKED_ACTORS`; domain functions
  `validate_value`, `condition_fields`, `evaluate_condition`, `roles_allow`,
  `schema_digest`; definition repository `get` and `version`.
- Root supplies `metadata_admission.require_new_metadata(tx, tenant_id,
  operation)` for `metadata_records` and `metadata_actions`.
- No shared central module is changed by this runtime commit.

Physical tables are `px_metadata_records`, `px_metadata_record_counters`,
`px_metadata_record_events`, `px_metadata_record_pending`, and
`px_metadata_record_receipts`. Every record has a composite foreign key to its
tenant, definition and immutable definition version. The counter is per tenant
and definition. Archive never deletes a record, releases its number or resets the
counter. Record values and receipt snapshots remain private tenant data.

## Read and write rules

HTTP requests recheck the live session after sorted actor locks and before the
tenant ownership lock. Record/receipt mutation follows that shared lock. Pending
proposer, reviewer, creator, assignee and contributor identities are prelocked;
candidate discovery stays below the shared 256-identity ceiling. Missing current
authority never causes a later out-of-order identity lock.

The pinned schema validates values, defaults, states and configured assignments.
The current published definition authorizes all actions. Field read/write roles
and visibility intersect pinned and current policy; removed or role-inaccessible
fields disappear. A descriptor depending on a private condition operand also
disappears. Role-accessible but condition-hidden fields keep safe descriptors with
`visible:false`; their stored values and defaults are omitted. Optional fields
clear with explicit `null`. PATCH is partial, not replacement.

References are checked within the same tenant and current authorization. A member
must be active, a site must be explicitly tenant-owned and readable, and a target
record must be readable under its current definition policy. A lost reference is
omitted from the read projection and conditional inputs; the stored historical
reference is preserved until an explicit edit. Lists, search, title fallback,
reference labels, summaries and CSV use the authorized projection. Search never
queries the stored unredacted title or hidden JSON values. A title that is private
falls back to the immutable displayed record number.

Every mutation uses a request key; commands after creation also require the
expected positive revision. A key is unique per tenant and actor. Reusing it for
different content conflicts. An identical retry precedes new-work admission,
checks the original membership/authority fingerprint, and reprojects its immutable
result under current access. It creates no second event or number. If assignment
or conditional visibility changed since the original command, both historical
and current field visibility apply; the former assignee gains no old field grant
through a replay. If assignment
removes the actor's read permission, the response contains only the resource ID,
definition ID and revision with `readable:false` and `access_lost:true`.

## Workflow and admission

Configured direct transitions require current action permission, pinned/current
transition roles, compatible same-key source/target states, both guards, and all
required or automatically assigned fields readable to the actor. Configured
`set_values` come only from the pinned schema and must also be writable. A removed
or incompatible current transition fails closed; no record migration is implied.
Terminal states allow only their explicitly configured transitions or the
separate configured archive capability. Archived records are permanently read-only.

Approval requires a selected active independent member who already has record
read and transition authority and can inspect the required fields. Selection
grants no new record, field, room, file or tenant access. Creator, contributors and
proposer are excluded. Proposal binds record revision/content, pinned schema hash,
live definition revision/version, transition configuration, both parties' live
authority fingerprints and an expiry of 1–168 hours. The stricter configured
approval duration applies when both schema versions require approval.

Pending records reject edits, reassignment, comments, archive and other actions.
Approve applies only the bound transition; reject leaves state/values unchanged.
Owner or an original party can cancel; stale authority/configuration is retained
as `invalidated`. At or after expiry, approval is denied and the explicit `/expire`
command closes the pending item. No automatic expiry worker exists. These events
increment the record revision and preserve approval evidence.

New record creation and direct/proposed transitions call the root new-work gate.
Approve calls it again at application time. Subscription/grace changes therefore
cannot apply a new effect through an old proposal. Reject/cancel/expire, repair
edits, comments, assignment, archive and historical reads remain governed by
existing tenant/action state. Capability responses explain new-work denial without
returning subscription prices or changing any immutable policy/financial history.

Timeline rows contain explicit user comments/reasons and state/action metadata;
there are no automatic value snapshots or field diffs in the timeline. Such user
notes are shared with the record's current read audience. Audit actions contain
only tenant, definition, record, revision and optional pending IDs, never field
values, titles, comment/reason text or reference labels.

## HTTP surface

`P = /api/account/tenants/{tenant_id}/metadata`. All responses use
`Cache-Control: private, no-store`; writes require the existing CSRF/session path.
Unknown or duplicate query keys are rejected, including misspelled export filters.
The CSV route declares an explicit `text/csv` OpenAPI response schema.

| Method/path | Input | Response |
| --- | --- | --- |
| `GET P/records` | `definition_id?`, `state?`, `q?`, `offset=0`, `limit=50` | `{records,total,offset,limit,permissions:{export},form?}` |
| `GET P/records-summary` | Same definition/state/query filters | `{total,active,archived,by_state,by_creator,by_assignee,pending:{open,expired}}` |
| `GET P/records-export` | Same definition/state/query filters | UTF-8 BOM CSV attachment `metadata-records.csv` |
| `GET P/references` | `kind=member|site|record`, `definition_id?`, `record_id?`, `q?` | `{items:[{id,label}],truncated,limit:200}` |
| `POST P/records` | `{definition_id,values,assignee_id?,request_key}` | `{record}` |
| `GET P/records/{id}` | — | `{record,schema,actions,history,history_next_before,pending,permissions,admission}` |
| `GET P/records/{id}/history` | `before?` revision, `limit=50` | `{history,next_before}` |
| `PATCH P/records/{id}` | `{values,revision,request_key}` | `{record}` |
| `POST P/records/{id}/assign` | `{assignee_id,revision,request_key}`; null unassigns | `{record}` or access-lost result |
| `POST P/records/{id}/comments` | `{text,revision,request_key}` | `{record}` |
| `POST P/records/{id}/archive` | `{reason,revision,request_key}` | `{record}` |
| `POST P/records/{id}/actions` | `{transition,reason?,reviewer_id?,revision,request_key}` | `{record}` |
| `POST P/records/{id}/decision` | `{pending_id,decision:approve|reject,reason?,revision,request_key}` | `{record}` |
| `POST P/records/{id}/cancel` | `{pending_id,reason,revision,request_key}` | `{record}` |
| `POST P/records/{id}/expire` | `{pending_id,reason?,revision,request_key}` | `{record}` |

An identical accepted retry additionally returns `replayed:true`. All write
results are projected; the receipt's private raw snapshot is never returned.
Member choices use the source `definition_id`, plus `record_id` for existing
creator/assignee policy. Record-reference choices use the target definition ID.
The current tenant owner may also search members without a definition ID, or with
an unpublished definition belonging to that tenant, to select a definition reviewer.
Member-name search is applied in SQL before its 201-candidate result window;
inactive and account-setup-required identities are omitted.
Member-name discovery requires assignment permission or a writable member-reference
field plus current create/update permission. References never return credentials,
email addresses or raw private target values.

### Response details

- `record`: `id`, `tenant_id`, `definition_id`, `definition_version`, `number`,
  `display_number`, `title`, filtered `values`, `state`, `revision`, `creator_id`,
  nullable `assignee_id`, `archived`, `created_at`, `updated_at`, `redacted_fields`.
- `form`: policy-filtered `schema`, `permissions:{create,assign,export}`,
  `initial_state`, visible `values`, and `admission:{allowed,code}` when creation
  is authorized. Denied creation returns no schema. New-work admission can disable
  creation while preserving a safe form descriptor.
- Projected schema fields include `visible`, `writable`, `required_now` and safe
  `visible_when`/`required_when`. Existing-record descriptors contain no defaults.
  They never expose the full stored schema/access/transition configuration.
- `actions`: `{key,label,requires_approval,require_reason,required_fields,
  reviewers:[{id,label}],reviewers_truncated}` for currently eligible actions.
  New-work admission failure suppresses new actions; `admission.actions` explains it.
- `pending`: `id`, `transition`, `label`, computed `status`, `expires_at`,
  `proposer_id`, `reviewer_id`, `can_decide`, `can_reject`, `can_approve`,
  `approve_blocked_code`, `can_cancel`, `can_expire`. Computed status can be
  `pending`, `expired`, or `invalidated`; closed history is retained separately.
- `history`: `{id,kind,actor_id,at,text,from_state,to_state,revision}`. Pagination
  uses the last returned revision as `before` only when `next_before` is non-null.
- Summary groups are `{state,count}` or `{id,count}`; assignee ID can be null.
  `active` means not archived. Pending `open` means retained pending before its
  deadline, not a guarantee that its current approval authority remains valid.

## Technical limits and remaining work

| Bound | Source behavior |
| --- | --- |
| Retained records | 5,000 per tenant, including archived records |
| Values | 64 KiB UTF-8 canonical JSON per record |
| Notes/comments/reasons | 2,000 characters; no control characters except line/tab separators |
| Contributors | 128 immutable contributing identities per record |
| Record/history pages | Default 50, maximum 100 |
| Search query | 120 characters |
| Choices | At most 200; reviewer list may be smaller to preserve the 256-lock bound |
| Source iteration | Batches of 250 under tenant authority lock; total still authorization-filtered |
| Reference discovery | Member search before its 201-candidate window; site scan at most 5,000, with explicit truncation |
| CSV | At most 2,000 authorized matching records and 4 MiB final UTF-8 bytes |

CSV quotes every cell and neutralizes formula-leading spreadsheet values. A
single-definition export has visible field columns; mixed definitions use a quoted
visible-values JSON cell. Exceeding row or byte limits is an explicit conflict,
never a truncated success. It is synchronous, retains no artifact and creates no
export/storage charge or historical byte receipt.

The new tables retain current data and evidence without erasure/TTL. Broad database
byte metering, a record-version migration tool, bulk imports, custom field numeric
aggregations, automated transitions, external delivery and physical deletion are
not implemented here. Increasing technical caps or introducing retention/financial
effects needs its own explicit design. All combined source, concurrency, SQL
dialect, HTTP, schema, browser/RTL and accessibility acceptance remains deferred.

Audit actions are `metadata_record_created`, `metadata_record_updated`,
`metadata_record_assigned`, `metadata_record_commented`, `metadata_record_archived`,
`metadata_record_transitioned`, `metadata_record_proposed`,
`metadata_record_approved`, `metadata_record_rejected`, `metadata_record_cancelled`,
`metadata_record_expired`, and `metadata_record_invalidated`.
