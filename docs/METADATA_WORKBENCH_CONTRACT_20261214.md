# Plus-x metadata workbench — implementation contract

Status: source implementation in progress. Tests, checks, migration execution,
browser/API execution and external integrations are deferred by the owner.

## Ownership and scope

The tenant workbench owns local metadata definitions and records. It never
creates login credentials, changes core roles, posts money, issues a tax invoice,
activates a device or calls another system. Existing tenant membership, current
ownership, account activity, membership epochs, closure policy and audit remain
authoritative. A user/terminal/order definition is a business record, with explicit
references where supported; it is not an implicit mutation of the existing core.

Reuse the local FastAPI, SQLAlchemy, tenant locks, identity locks, audit, CSRF,
request-key, optimistic-revision and RTL form patterns. No new runtime dependency.

## Shared schema v1

Definitions use `schema_version: 1`, `code` (immutable lowercase slug), `family`
(`party`, `product`, `request`, `order`, `operation`, `asset`, `document`, `custom`),
`label: {ar, en}`, `description: {ar, en}`, `title_field`, `fields`, `sections`,
`list_columns`, `numbering: {prefix, pad}`, `states`, `transitions`, and `access`.

Fields: `key`, bilingual `label`, bilingual optional `help`, `type`, `required`,
optional `default`, `min`, `max`, `max_length`, `options: [{value, label:{ar,en}}]`,
`reference: {kind: record|member|site, definition_id?}`, `section`, `read_roles`,
`write_roles`, `visible_when`, `required_when`. Types: `text`, `long_text`,
`integer`, `decimal`, `boolean`, `date`, `datetime`, `email`, `phone`, `url`,
`enum`, `multienum`, `reference`. Decimal values are finite canonical strings.
No file upload, credential field, executable code, remote ref or external action.
Max 64 fields, 16 states, 32 transitions, 64 enum options, 64 KiB schema.

Sections: `{key,label:{ar,en}}`. States: `{key,label:{ar,en},initial,terminal,editable}`.
Exactly one initial state. Transitions: `{key,label:{ar,en},from:[state],to:state,
roles:[role],require_reason,required_fields:[key],guards,requires_approval,
approver_roles:[role],approval_hours,set_values:{field:value}}`.

Roles in metadata policies are `owner`, `member`, `creator`, `assignee`.
`access` keys: `read`, `create`, `update`, `transition`, `archive`, `assign`,
`comment`, `export`, each a list of these roles. Owner remains the local governor.
Default policies are private; starter templates are drafts, never auto published.
No anonymous/public access. Current live definition policy controls access even
when the record is pinned to an earlier version. Field restrictions must also
honor current live restrictions to prevent old versions restoring revoked access.

Conditions are bounded non-executable objects: `{all:[...]}`, `{any:[...]}`,
`{not:...}`, or `{field,op,value}`. Operators: `eq`, `ne`, `in`, `not_in`,
`present`, `absent`, `gt`, `gte`, `lt`, `lte`, `contains`. Validate references,
value types, depth <= 4, nodes <= 32. Hidden values cannot be supplied as new
input or exported. Dynamic visibility is not an authorization grant.

## Layer A — definition governance (SQL064)

Files owned by definition implementer:
`app/domain/metadata_definitions.py`, `app/domain/metadata_templates.py`,
`app/application/metadata_access.py`, `app/application/metadata_definitions.py`,
`app/infrastructure/persistence/metadata_definition_tables.py`,
`app/infrastructure/persistence/metadata_definition_repository.py`,
`app/api/metadata_definition_routes.py`, `ops/064_metadata_definitions.sql`.
May add focused helper files with metadata prefix. Do not edit central wiring.

Persistence port `persistence.metadata_definitions` implements at least:
`get(tx,tenant_id,definition_id)`, `version(tx,tenant_id,definition_id,version)`,
`list(tx,tenant_id)` plus mutation methods as needed. Definition row includes
`id`, `tenant_id`, `code`, `family`, `revision`, `status`, `published_version`,
`draft_schema` (dict), `published_schema` (dict or None), reviewer/submission
authority stamps. Version row includes `schema` (dict), `version`, hash, creator
and independent approver receipts. JSON columns use repository decoding.

`app.application.metadata_access.context(tx,user,tenant_id,write=False)` locks
the actor then current tenant ownership, validates current active identity and
membership, and for writes active/open tenant. Return dict with `tenant_id`,
`actor_id`, `owner` bool, `tenant`, `owner_revision`, `state_revision`,
`membership_stamp`, `scope_fingerprint`. `allowed(ctx,definition,action,record=None)`
and `require(ctx,definition,action,record=None)` use current `published_schema`
policy, owner/member/record creator/assignee. Assignment is active current member.

Domain exports: `validate_schema(schema)` returns normalized schema or DomainError;
`evaluate_condition(condition,values)`; `validate_value(field,value)`;
`schema_digest(schema)`; `roles_allow(roles,ctx,record=None)`.
Definition implementer coordinates any signature changes directly with record/UI
implementers. Runtime consumes these functions without reimplementing the DSL.

Definition approval: owner authors draft, submits to explicitly selected active
independent member. All draft contributors/submitter excluded from approval.
Reviewer sees assigned definition metadata only, no implied record permission.
Revalidate owner/state/membership/identity authority before decision. Reject,
withdraw, publish and archive preserve immutable published versions and receipts.
Editing submitted draft requires withdrawal/new revision. Publication is atomic.

## Layer B — record/workflow runtime (SQL065)

Files owned by runtime implementer: `app/domain/metadata_records.py`,
`app/application/metadata_records.py`,
`app/infrastructure/persistence/metadata_record_tables.py`,
`app/infrastructure/persistence/metadata_record_repository.py`,
`app/api/metadata_record_routes.py`, `ops/065_metadata_records.sql`.
May add focused helpers with metadata prefix. Do not edit central wiring.
Port `persistence.metadata_records`, class `SqlMetadataRecords`.

Records include tenant/definition/version, monotonic number, title, typed values,
state, revision, creator/assignee/contributors, archive flag and timestamps.
Number counters never reset. New records require published active definition.
Versions are pinned; new schema never silently reinterprets existing values.
All commands use request keys and expected revisions; atomic receipt replay;
all reads/actions tenant scoped and current-policy filtered. Membership/owner
epochs fence pending actions. Hidden/private fields do not leak through list,
search, totals, export, labels, timeline or error details. References are verified
inside the same tenant and through current authorization, not raw arbitrary IDs.

Implement create/update/assign/comment/archive, paginated list/detail/timeline,
allowed transition discovery, direct transition, approval proposal/decision/
cancel/expiry. Independent reviewers exclude creator/contributors/proposer as
appropriate; bind exact record revision/schema/transition and bounded expiry.
Terminal/archived records cannot be mutated without configured explicit flow.
No destructive delete. No outbound notifications/providers or financial effects.
CSV export is bounded, quoted and formula-safe with visible projection only.

## API contract shared with UI

Prefix `P=/api/account/tenants/{tenant_id}/metadata`. All write endpoints enforce
existing session+CSRF patterns. Route installers follow local `(app, ...)` style.
Definition API:

- `GET P/templates` -> `{templates:[{key,label,description,schema}]}`
- `GET P/definitions` -> `{definitions:[...], can_manage, members:[{id,name}]}`
- `POST P/definitions` body `{schema,request_key}` -> `{definition}`
- `GET P/definitions/{id}` -> `{definition, versions, review, can_manage}`
- `PUT P/definitions/{id}` body `{schema,revision,request_key}` -> `{definition}`
- `POST P/definitions/{id}/submit` body `{reviewer_id,revision,request_key}`
- `POST P/definitions/{id}/decision` body `{decision:approve|reject,reason,revision,request_key}`
- `POST P/definitions/{id}/withdraw` body `{revision,request_key,reason}`
- `POST P/definitions/{id}/archive` body `{revision,request_key,reason}`
- `GET P/definitions/{id}/schema` -> JSON Schema-style portable descriptor.

Runtime API (same P):

- `GET P/records?definition_id=&state=&q=&offset=0&limit=50` -> `{records,total,offset,limit}`
- `POST P/records` body `{definition_id,values,assignee_id?,request_key}` -> `{record}`
- `GET P/records/{id}` -> `{record,schema,actions,history,pending,permissions}`
- `PATCH P/records/{id}` body `{values,revision,request_key}` -> `{record}`
- `POST P/records/{id}/assign` body `{assignee_id,revision,request_key}`
- `POST P/records/{id}/comments` body `{text,revision,request_key}`
- `POST P/records/{id}/archive` body `{reason,revision,request_key}`
- `POST P/records/{id}/actions` body `{transition,reason?,reviewer_id?,revision,request_key}`
- `POST P/records/{id}/decision` body `{pending_id,decision:approve|reject,reason?,revision,request_key}`
- `POST P/records/{id}/cancel` body `{pending_id,reason,revision,request_key}`
- `GET P/records-export?definition_id=&state=&q=` -> UTF-8 CSV.
- `GET P/references?kind=member|site|record&definition_id=&q=` -> `{items:[{id,label}]}`

Every mutation response contains the refreshed primary resource. Field values
absent due to access restrictions are omitted; a separate redacted-field key list
may explain omission without exposing values. IDs and public labels only in refs.
Runtime implementer must send exact implemented response shapes to UI implementer.

## Layer C — configurable Arabic UI

Owned files `web/metadata-workbench.mjs`, `web/metadata-editor.mjs`,
`web/metadata-records.mjs`, `web/metadata-workbench.css` and metadata-prefixed
helper modules. Entry export `renderMetadataWorkbench(root, tenantId)`.
Reuse API/error/escape helpers and existing account chrome patterns. Arabic RTL,
responsive keyboard-accessible forms. Visual definition/field/section/state/
transition/access editors, starter template preview, draft/save/submit/review,
immutable version view, schema download. Optional advanced JSON editing is an
escape hatch, not the only way to configure ordinary features. Explicit numbered
records, typed forms, references, filters, detail/history/comments/assignment,
transition/reviewer controls and archive. Empty/loading/error/stale-revision and
permission states must be present. Avoid unsafe innerHTML for user values.

## Root integration

Root owns all shared files: persistence port/bindings, metadata imports/migration
registry, server route install/static page, navigation/account entry, service worker,
audit catalog/activity, retention inventory, help routes/knowledge, source docs and
OpenAPI descriptions. UI route `/account/tenants/:id/workbench`.

## Publication and execution boundary

Subagents use isolated worktrees, commit locally with hooks disabled, return exact
commit plus integration hooks and known limitations. No remote writes, PRs,
comments, workflow triggers, workers, provider activation, deploys or budgets.
Do not execute tests/checks, compilation, lint, migrations, application imports,
HTTP/browser requests or acceptance. Root handles the user's requested integration
and publication with expected remote head and real server access rules.
