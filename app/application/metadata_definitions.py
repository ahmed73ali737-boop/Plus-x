"""Owner drafts, explicitly assigned independent review and immutable publication."""
from __future__ import annotations

import copy

from app.application import metadata_access as access
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain import metadata_definitions as rules, metadata_templates, metadata_values as values
from app.domain.errors import Conflict, DomainError, Forbidden, NotFound, fail
from app.domain.values import new_id, now

MAX_REVIEWS = 1024
LIMITS = {'definitions': rules.MAX_DEFINITIONS, 'versions': rules.MAX_VERSIONS,
          'review_submissions': MAX_REVIEWS, 'contributors': rules.MAX_CONTRIBUTORS,
          'fields': rules.MAX_FIELDS, 'states': rules.MAX_STATES, 'transitions': rules.MAX_TRANSITIONS,
          'options': rules.MAX_OPTIONS, 'schema_bytes': rules.MAX_SCHEMA_BYTES, 'sections': rules.MAX_SECTIONS,
          'list_columns': rules.MAX_COLUMNS, 'condition_depth': 4, 'condition_nodes': 32,
          'approval_hours_min': 1, 'approval_hours_max': 168, 'reviewer_choices': 200, 'review_history': 50,
          'version_history': 20, 'version_history_page_max': 50, 'review_history_page_max': 100}

VERSION_SUMMARY = ('version', 'hash', 'created_at', 'created_by', 'approved_by')
REVIEW_SUMMARY = ('id', 'submitted_revision', 'submitted_by', 'reviewer_id', 'status',
                 'created_at', 'decided_by', 'decided_at', 'published_version', 'reason')


def _owner(ctx):
    if not ctx['owner']:
        fail('METADATA_OWNER_REQUIRED', Forbidden)


def _participants(row):
    return ({*row['contributors'], row.get('submitted_by'), row.get('reviewer_id')} - {None}) if row else set()


def _load(tx, user, tenant_id, definition_id, *, write=False, extra=()):
    repository = persistence.metadata_definitions
    definition_id = values.identifier(definition_id)
    hint = repository.get(tx, tenant_id, definition_id)
    ctx = access.context(tx, user, tenant_id, write, actor_ids=sorted(_participants(hint) | set(extra)))
    row = repository.get(tx, tenant_id, definition_id, lock=True)
    if row is None:
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)
    if not _participants(row) <= ctx['_locked_actor_ids']:
        fail('METADATA_AUTHORITY_CHANGED', Conflict)
    review = repository.review(tx, tenant_id, definition_id, row.get('review_id'))
    return ctx, row, review


def _review_reason(tx, ctx, row, review):
    if (row['status'] != 'submitted' or not review or review['status'] != 'pending'
            or row['revision'] != review['submitted_revision']):
        return 'METADATA_REVIEW_NOT_PENDING'
    try:
        author = access.principal_context(tx, ctx, review['submitted_by'])
        reviewer = access.principal_context(tx, ctx, review['reviewer_id'])
    except DomainError:
        return 'METADATA_REVIEW_AUTHORITY_CHANGED'
    if (not author['owner'] or not author['write_allowed'] or not reviewer['write_allowed']
            or author['scope_fingerprint'] != review['submitted_scope']
            or reviewer['scope_fingerprint'] != review['reviewer_scope']
            or review['reviewer_id'] in set(review['contributors']) | {review['submitted_by']}
            or any(ctx['_authority_fingerprints'].get(ident) != stamp
                   for ident, stamp in review['contributor_authorities'].items())):
        return 'METADATA_REVIEW_AUTHORITY_CHANGED'
    if (rules.schema_digest(review['schema']) != review['hash']
            or rules.schema_digest(row['draft_schema']) != review['hash']):
        return 'METADATA_REVIEW_SCHEMA_CHANGED'
    return None


def _assigned(ctx, row):
    return bool(row['status'] == 'submitted' and row['reviewer_id'] == ctx['actor_id']
                and row['reviewer_scope'] == ctx['scope_fingerprint'])


def _discoverable(ctx, row):
    if ctx['owner'] or _assigned(ctx, row):
        return True
    schema = row.get('published_schema')
    # Creator/assignee are record-relative rights. Discovery reveals only type
    # metadata; runtime still filters each actual record and every field.
    return bool(schema and any(role in ('member', 'creator', 'assignee')
                               for role in schema['access']['read']) or access.allowed(ctx, row, 'create'))


def _projection(ctx, row, schema):
    if ctx['owner'] or _assigned(ctx, row):
        return copy.deepcopy(schema), []
    projected = copy.deepcopy(schema)
    prospective = {'tenant_id': ctx['tenant_id'], 'definition_id': row['id'], 'creator_id': ctx['actor_id'], 'assignee_id': None}
    record = prospective if access.allowed(ctx, row, 'create') else None
    visible = {field['key'] for field in schema['fields'] if rules.roles_allow(field['read_roles'], ctx, record)}
    while True:
        narrowed = {field['key'] for field in schema['fields'] if field['key'] in visible and
                    (rules.condition_fields(field['visible_when']) | rules.condition_fields(field['required_when'])) <= visible}
        if narrowed == visible:
            break
        visible = narrowed
    projected['fields'] = [field for field in projected['fields'] if field['key'] in visible]
    for field in projected['fields']:
        # Defaults are owner-authored configuration, never a member data feed.
        field.pop('default', None)
    sections = {field['section'] for field in projected['fields']}
    projected['sections'] = [section for section in projected['sections'] if section['key'] in sections]
    projected['list_columns'] = [key for key in projected['list_columns'] if key in visible]
    projected['title_field'] = projected['title_field'] if projected['title_field'] in visible else None
    # Record actions are discovered against the actual authorized record; these
    # generic descriptors must not expose private guard/set-value constants.
    projected['transitions'] = []
    return projected, [field['key'] for field in schema['fields'] if field['key'] not in visible]


def _operations(tx, ctx, row, review, *, complete=True):
    if not ctx['write_allowed'] or row['status'] == 'archived':
        return []
    result = []
    if ctx['owner']:
        if row['status'] == 'submitted':
            result.append('withdraw')
        else:
            result.extend(('edit', 'archive'))
            if row['status'] in ('draft', 'rejected'):
                result.append('submit')
    elif _assigned(ctx, row):
        if complete and _review_reason(tx, ctx, row, review) is None:
            result.extend(('approve', 'reject'))
        elif not complete:
            result.append('review')
    return result


def _view(tx, ctx, row, review=None, *, full=False):
    if not _discoverable(ctx, row):
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)
    governance = ctx['owner'] or _assigned(ctx, row)
    schema = row['draft_schema'] if governance else row['published_schema']
    published, redacted = _projection(ctx, row, row['published_schema']) if row['published_schema'] else (None, [])
    result = {key: row[key] for key in ('id', 'tenant_id', 'code', 'family', 'status', 'revision', 'published_version')}
    result.update(label=schema['label'], description=schema['description'], published_schema=published,
        operations=_operations(tx, ctx, row, review, complete=full),
        review_assigned=_assigned(ctx, row), redacted_fields=redacted,
        review_excluded_ids=sorted(set(row['contributors']) | {ctx['actor_id']}) if ctx['owner'] else [])
    if full:
        result.update(draft_schema=copy.deepcopy(row['draft_schema']) if governance else None,
            contributors=list(row['contributors']) if governance else [], created_by=row['created_by'],
            created_at=row['created_at'], updated_at=row['updated_at'], archived_at=row['archived_at'],
            archive_reason=row['archive_reason'] if ctx['owner'] else None)
    return result


def _detail(tx, ctx, row, review):
    definition = _view(tx, ctx, row, review, full=True)
    governance = ctx['owner'] or _assigned(ctx, row)
    version_page = _versions_page(tx, ctx['tenant_id'], row['id'], None, 20) if ctx['owner'] else {
        'versions': [], 'next_before': None, 'total': None}
    review_page = _reviews_page(tx, ctx['tenant_id'], row['id'], None, 50) if ctx['owner'] else {
        'reviews': [], 'next_before': None, 'total': None}
    public_review = None
    if review and governance:
        blocked = _review_reason(tx, ctx, row, review) if review['status'] == 'pending' else None
        public_review = {'id': review['id'], 'reviewer_id': review['reviewer_id'], 'submitted_by': review['submitted_by'],
            'submitted_at': review['created_at'], 'submitted_revision': review['submitted_revision'],
            'status': review['status'], 'reason': review['reason'], 'decided_by': review['decided_by'],
            'decided_at': review['decided_at'], 'can_decide': ctx['actor_id'] == review['reviewer_id'] and blocked is None
                and review['status'] == 'pending' and ctx['write_allowed'], 'blocked_reason': blocked}
    return {'definition': definition, 'versions': version_page['versions'], 'review': public_review,
            'versions_next_before': version_page['next_before'], 'versions_total': version_page['total'],
            'review_history': review_page['reviews'], 'review_history_next_before': review_page['next_before'],
            'review_history_total': review_page['total'], 'can_read_governance': ctx['owner'],
            'can_manage': ctx['owner'] and ctx['write_allowed'],
            'limits': LIMITS, 'effects': 'local_business_records_only'}


def templates(tx, user, tenant_id):
    access.context(tx, user, tenant_id)
    return {'templates': metadata_templates.catalog(), 'publication': 'explicit_independent_review_required', 'effects': 'local_business_records_only'}


def listing(tx, user, tenant_id):
    ctx = access.context(tx, user, tenant_id)
    rows = persistence.metadata_definitions.list(tx, tenant_id)
    members = persistence.metadata_definitions.reviewer_candidates(tx, tenant_id) if ctx['owner'] and ctx['write_allowed'] else []
    return {'definitions': [_view(tx, ctx, row) for row in rows if _discoverable(ctx, row)],
            'can_manage': ctx['owner'] and ctx['write_allowed'], 'can_read_governance': ctx['owner'],
            'members': members[:200], 'members_omitted': len(members) > 200, 'limits': LIMITS}


def detail(tx, user, tenant_id, definition_id):
    return _detail(tx, *_load(tx, user, tenant_id, definition_id))


def _page_parameters(before, limit, maximum):
    if before is not None:
        values.integer(before, 1, 2147483647, 'METADATA_QUERY_INVALID')
    values.integer(limit, 1, maximum, 'METADATA_QUERY_INVALID')


def _versions_page(tx, tenant_id, definition_id, before, limit):
    _page_parameters(before, limit, 50)
    repository = persistence.metadata_definitions
    rows = repository.versions_page(tx, tenant_id, definition_id, before, limit)
    selected = [{key: item[key] for key in VERSION_SUMMARY} for item in rows[:limit]]
    return {'versions': selected, 'next_before': selected[-1]['version'] if len(rows) > limit else None,
            'total': repository.version_count(tx, tenant_id, definition_id)}


def _reviews_page(tx, tenant_id, definition_id, before, limit):
    _page_parameters(before, limit, 100)
    repository = persistence.metadata_definitions
    rows = repository.reviews_page(tx, tenant_id, definition_id, before, limit)
    selected = [{key: item[key] for key in REVIEW_SUMMARY} for item in rows[:limit]]
    return {'reviews': selected, 'next_before': selected[-1]['submitted_revision'] if len(rows) > limit else None,
            'total': repository.review_count(tx, tenant_id, definition_id)}


def _governance_context(tx, user, tenant_id, definition_id):
    # History is a current-owner read. Tenant suspension/closure does not turn
    # it into a new-use command, and a reviewer assignment does not grant it.
    ctx = access.context(tx, user, tenant_id)
    _owner(ctx)
    definition_id = values.identifier(definition_id)
    if persistence.metadata_definitions.get(tx, tenant_id, definition_id) is None:
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)
    return ctx


def versions_history(tx, user, tenant_id, definition_id, *, before=None, limit=20):
    _page_parameters(before, limit, 50)
    _governance_context(tx, user, tenant_id, definition_id)
    return _versions_page(tx, tenant_id, definition_id, before, limit)


def reviews_history(tx, user, tenant_id, definition_id, *, before=None, limit=50):
    _page_parameters(before, limit, 100)
    _governance_context(tx, user, tenant_id, definition_id)
    return _reviews_page(tx, tenant_id, definition_id, before, limit)


def published_version(tx, user, tenant_id, definition_id, version):
    values.integer(version, 1, 2147483647, 'METADATA_QUERY_INVALID')
    _governance_context(tx, user, tenant_id, definition_id)
    row = persistence.metadata_definitions.version(tx, tenant_id, definition_id, version)
    if row is None:
        fail('METADATA_VERSION_NOT_FOUND', NotFound)
    result = {key: copy.deepcopy(row[key]) for key in ('tenant_id', 'definition_id', 'version', 'schema', 'hash',
        'created_at', 'created_by', 'submitted_by', 'approved_by', 'review_id', 'contributors')}
    # Publication evidence is visible; credential/authority equality fences
    # remain internal even when the owner opens one complete schema version.
    result['author_receipt'] = {key: row['author_receipt'].get(key) for key in ('submitted_revision', 'submitted_at')}
    result['approver_receipt'] = {key: row['approver_receipt'].get(key) for key in ('approved_at', 'reason')}
    return {'version': result}


def _references(tx, tenant_id, definition_id, schema):
    for field in schema['fields']:
        reference = field.get('reference')
        if reference and reference['kind'] == 'record' and reference['definition_id'] != definition_id:
            target = persistence.metadata_definitions.get(tx, tenant_id, reference['definition_id'])
            if target is None or target['status'] == 'archived':
                fail('METADATA_REFERENCE_DEFINITION_UNAVAILABLE', NotFound)


def _receipt(tx, ctx, definition_id, action, body):
    key = values.request_key(body['request_key'])
    digest = values.digest({'action': action, 'definition_id': definition_id, 'body': body})
    old = persistence.metadata_definitions.receipt(tx, ctx['tenant_id'], ctx['actor_id'], key)
    if old:
        if old['request_hash'] != digest:
            fail('METADATA_REQUEST_KEY_CONFLICT', Conflict)
        if old['scope_fingerprint'] != ctx['scope_fingerprint']:
            fail('METADATA_AUTHORITY_CHANGED', Conflict)
    return key, digest, old


def _reply(tx, ctx, row, receipt, replayed=False):
    review = persistence.metadata_definitions.review(tx, ctx['tenant_id'], row['id'], row.get('review_id'))
    return {**_detail(tx, ctx, row, review), 'receipt': {key: receipt[key] for key in ('action', 'definition_id', 'revision', 'version')},
            'replayed': replayed}


def _record(tx, ctx, row, action, key, request_hash, review_id=None, reason=None):
    receipt = {'tenant_id': ctx['tenant_id'], 'actor_id': ctx['actor_id'], 'request_key': key,
        'request_hash': request_hash, 'scope_fingerprint': ctx['scope_fingerprint'], 'action': action,
        'definition_id': row['id'], 'revision': row['revision'], 'version': row['published_version'],
        'review_id': review_id, 'reason': reason, 'created_at': now()}
    persistence.metadata_definitions.add_receipt(tx, receipt)
    detail = {'tenant_id': ctx['tenant_id'], 'definition_id': row['id'], 'revision': row['revision']}
    if review_id:
        detail['review_id'] = review_id
    if action == 'submitted':
        detail['reviewer_id'] = row['reviewer_id']
    if action == 'approved':
        detail['version'] = row['published_version']
    write_audit(tx, ctx['actor'], None, 'metadata_definition_' + action, detail)
    return _reply(tx, ctx, row, receipt)


def _update(tx, ctx, row, changes):
    if not persistence.metadata_definitions.update(tx, ctx['tenant_id'], row['id'], row['revision'], changes):
        fail('METADATA_REVISION_CONFLICT', Conflict)
    return {**row, **changes, 'revision': row['revision'] + 1}


def create(tx, user, tenant_id, body):
    values.fields(body, ('schema', 'request_key'), ('schema', 'request_key'))
    schema = rules.validate_schema(body['schema'])
    ctx = access.context(tx, user, tenant_id, True)
    _owner(ctx)
    key, digest, replay = _receipt(tx, ctx, None, 'created', {**body, 'schema': schema})
    repository = persistence.metadata_definitions
    if replay:
        row = repository.get(tx, tenant_id, replay['definition_id'])
        return _reply(tx, ctx, row, replay, True)
    if repository.by_code(tx, tenant_id, schema['code']):
        fail('METADATA_CODE_EXISTS', Conflict)
    if len(repository.list(tx, tenant_id)) >= rules.MAX_DEFINITIONS:
        fail('METADATA_DEFINITION_LIMIT', Conflict)
    ident, at = new_id(), now()
    _references(tx, tenant_id, ident, schema)
    row = {'id': ident, 'tenant_id': tenant_id, 'code': schema['code'], 'family': schema['family'], 'revision': 1,
        'status': 'draft', 'published_version': None, 'draft_schema': schema, 'published_schema': None,
        'contributors': [ctx['actor_id']], 'created_by': ctx['actor_id'], 'created_at': at, 'updated_at': at,
        'archived_at': None, 'archive_reason': None,
        'review_id': None, 'reviewer_id': None, 'submitted_by': None, 'submitted_revision': None,
        'submitted_at': None, 'submitted_scope': None, 'reviewer_scope': None}
    repository.add(tx, row)
    return _record(tx, ctx, row, 'created', key, digest)


def save(tx, user, tenant_id, definition_id, body):
    values.fields(body, ('schema', 'revision', 'request_key'), ('schema', 'revision', 'request_key'))
    schema, revision = rules.validate_schema(body['schema']), values.revision(body['revision'])
    ctx, row, _review = _load(tx, user, tenant_id, definition_id, write=True)
    _owner(ctx)
    key, digest, replay = _receipt(tx, ctx, definition_id, 'saved', {**body, 'schema': schema})
    if replay:
        return _reply(tx, ctx, row, replay, True)
    values.same_revision(row, revision)
    if row['status'] in ('submitted', 'archived'):
        fail('METADATA_DEFINITION_STATE', Conflict)
    if schema['code'] != row['code'] or schema['family'] != row['family']:
        fail('METADATA_DEFINITION_IDENTITY_IMMUTABLE', Conflict)
    _references(tx, tenant_id, definition_id, schema)
    contributors = sorted(({ctx['actor_id']} if row['status'] == 'published' else set(row['contributors']) | {ctx['actor_id']}))
    if len(contributors) > rules.MAX_CONTRIBUTORS:
        fail('METADATA_CONTRIBUTOR_LIMIT', Conflict)
    row = _update(tx, ctx, row, {'draft_schema': schema, 'contributors': contributors, 'status': 'draft', 'updated_at': now()})
    return _record(tx, ctx, row, 'saved', key, digest)


def submit(tx, user, tenant_id, definition_id, body):
    values.fields(body, ('reviewer_id', 'revision', 'request_key'), ('reviewer_id', 'revision', 'request_key'))
    reviewer_id, revision = values.identifier(body['reviewer_id']), values.revision(body['revision'])
    ctx, row, _old_review = _load(tx, user, tenant_id, definition_id, write=True, extra=(reviewer_id,))
    _owner(ctx)
    key, digest, replay = _receipt(tx, ctx, definition_id, 'submitted', body)
    if replay:
        return _reply(tx, ctx, row, replay, True)
    values.same_revision(row, revision)
    if row['status'] not in ('draft', 'rejected'):
        fail('METADATA_DEFINITION_STATE', Conflict)
    contributors = sorted(set(row['contributors']) | {ctx['actor_id']})
    if len(contributors) > rules.MAX_CONTRIBUTORS:
        fail('METADATA_CONTRIBUTOR_LIMIT', Conflict)
    if reviewer_id in contributors:
        fail('METADATA_INDEPENDENT_REVIEW_REQUIRED', Forbidden)
    reviewer = access.principal_context(tx, ctx, reviewer_id)
    schema = rules.validate_schema(row['draft_schema'])
    _references(tx, tenant_id, definition_id, schema)
    if persistence.metadata_definitions.review_count(tx, tenant_id, definition_id) >= MAX_REVIEWS:
        fail('METADATA_REVIEW_LIMIT', Conflict)
    at, review_id = now(), new_id()
    review = {'id': review_id, 'tenant_id': tenant_id, 'definition_id': definition_id,
        'submitted_revision': revision + 1, 'schema': schema, 'hash': rules.schema_digest(schema),
        'contributors': contributors, 'contributor_authorities': {ident: ctx['_authority_fingerprints'][ident] for ident in contributors},
        'submitted_by': ctx['actor_id'], 'reviewer_id': reviewer_id, 'submitted_scope': ctx['scope_fingerprint'],
        'reviewer_scope': reviewer['scope_fingerprint'], 'created_at': at, 'status': 'pending',
        'decided_by': None, 'decided_at': None, 'reason': None, 'published_version': None}
    persistence.metadata_definitions.add_review(tx, review)
    row = _update(tx, ctx, row, {'status': 'submitted', 'updated_at': at, 'contributors': contributors,
        'review_id': review_id, 'reviewer_id': reviewer_id, 'submitted_by': ctx['actor_id'],
        'submitted_revision': revision + 1, 'submitted_at': at, 'submitted_scope': ctx['scope_fingerprint'],
        'reviewer_scope': reviewer['scope_fingerprint']})
    return _record(tx, ctx, row, 'submitted', key, digest, review_id)


def decision(tx, user, tenant_id, definition_id, body):
    values.fields(body, ('decision', 'reason', 'revision', 'request_key'), ('decision', 'reason', 'revision', 'request_key'))
    if body['decision'] not in ('approve', 'reject'):
        fail('METADATA_DECISION_INVALID')
    reason = values.text(body['reason'], 1000, True)
    revision = values.revision(body['revision'])
    ctx, row, review = _load(tx, user, tenant_id, definition_id, write=True)
    action = 'approved' if body['decision'] == 'approve' else 'rejected'
    key, digest, replay = _receipt(tx, ctx, definition_id, action, {**body, 'reason': reason})
    if replay:
        # A refreshed governed view remains available to the original reviewer
        # only while their exact live authority receipt still matches.
        return _decision_reply(tx, ctx, row, review, replay, True)
    values.same_revision(row, revision)
    if not review or ctx['actor_id'] != review['reviewer_id']:
        fail('METADATA_REVIEWER_REQUIRED', Forbidden)
    if ctx['actor_id'] in set(review['contributors']) | {review['submitted_by']}:
        fail('METADATA_INDEPENDENT_REVIEW_REQUIRED', Forbidden)
    blocked = _review_reason(tx, ctx, row, review)
    if blocked:
        fail(blocked, Conflict)
    at, version = now(), None
    if action == 'approved':
        schema = rules.validate_schema(review['schema'])
        _references(tx, tenant_id, definition_id, schema)
        version = (row['published_version'] or 0) + 1
        if version > rules.MAX_VERSIONS:
            fail('METADATA_VERSION_LIMIT', Conflict)
        persistence.metadata_definitions.publish(tx, {'tenant_id': tenant_id, 'definition_id': definition_id,
            'version': version, 'schema': schema, 'hash': review['hash'], 'created_at': at,
            'created_by': review['submitted_by'], 'submitted_by': review['submitted_by'],
            'approved_by': ctx['actor_id'], 'review_id': review['id'], 'contributors': review['contributors'],
            'author_receipt': {'submitted_revision': review['submitted_revision'], 'scope_fingerprint': review['submitted_scope'],
                               'contributor_authorities': review['contributor_authorities'], 'submitted_at': review['created_at']},
            'approver_receipt': {'scope_fingerprint': ctx['scope_fingerprint'], 'approved_at': at, 'reason': reason}})
        changes = {'status': 'published', 'published_version': version, 'published_schema': schema, 'updated_at': at}
    else:
        changes = {'status': 'rejected', 'updated_at': at}
    if not persistence.metadata_definitions.decide_review(tx, tenant_id, definition_id, review['id'],
        {'status': action, 'decided_by': ctx['actor_id'], 'decided_at': at, 'reason': reason, 'published_version': version}):
        fail('METADATA_REVISION_CONFLICT', Conflict)
    row = _update(tx, ctx, row, changes)
    receipt = _decision_record(tx, ctx, row, action, key, digest, review['id'], reason)
    return _decision_reply(tx, ctx, row, {**review, 'status': action, 'decided_by': ctx['actor_id'],
                                        'decided_at': at, 'reason': reason, 'published_version': version}, receipt)


def _decision_record(tx, ctx, row, action, key, digest, review_id, reason):
    # A decision may revoke the reviewer's ordinary record-policy access. The
    # acknowledgement therefore contains only this review's metadata receipt.
    receipt = {'tenant_id': ctx['tenant_id'], 'actor_id': ctx['actor_id'], 'request_key': key,
        'request_hash': digest, 'scope_fingerprint': ctx['scope_fingerprint'], 'action': action,
        'definition_id': row['id'], 'revision': row['revision'], 'version': row['published_version'],
        'review_id': review_id, 'reason': reason, 'created_at': now()}
    persistence.metadata_definitions.add_receipt(tx, receipt)
    detail = {'tenant_id': ctx['tenant_id'], 'definition_id': row['id'], 'review_id': review_id, 'revision': row['revision']}
    if action == 'approved':
        detail['version'] = row['published_version']
    write_audit(tx, ctx['actor'], None, 'metadata_definition_' + action, detail)
    return receipt


def _decision_reply(tx, ctx, row, review, receipt, replayed=False):
    if review is None or receipt['review_id'] != review['id']:
        review = persistence.metadata_definitions.review(tx, ctx['tenant_id'], row['id'], receipt['review_id'])
    if (not review or review['reviewer_id'] != ctx['actor_id']
            or review['reviewer_scope'] != ctx['scope_fingerprint']):
        fail('METADATA_REVIEW_AUTHORITY_CHANGED', Conflict)
    if _discoverable(ctx, row):
        return _reply(tx, ctx, row, receipt, replayed)
    # Completed review metadata is confined to the assigned immutable submission.
    definition = {key: row[key] for key in ('id', 'tenant_id', 'code', 'family', 'status', 'revision', 'published_version')}
    definition.update(label=review['schema']['label'], description=review['schema']['description'],
        draft_schema=None, published_schema=None, operations=[], review_assigned=False, review_excluded_ids=[],
        redacted_fields=[], created_at=row['created_at'], updated_at=row['updated_at'], contributors=[])
    return {'definition': definition, 'versions': [], 'review': {**{key: review[key] for key in
        ('id', 'reviewer_id', 'submitted_by', 'submitted_revision', 'status', 'reason', 'decided_by', 'decided_at')},
        'submitted_at': review['created_at'], 'can_decide': False, 'blocked_reason': None},
        'can_manage': False, 'can_read_governance': False, 'versions_next_before': None, 'versions_total': None,
        'review_history': [], 'review_history_next_before': None, 'review_history_total': None, 'limits': LIMITS,
        'receipt': {key: receipt[key] for key in ('action', 'definition_id', 'revision', 'version')}, 'replayed': replayed,
        'visibility': 'review_receipt_only', 'effects': 'local_business_records_only'}


def withdraw(tx, user, tenant_id, definition_id, body):
    values.fields(body, ('revision', 'request_key', 'reason'), ('revision', 'request_key', 'reason'))
    reason, revision = values.text(body['reason'], 1000, True), values.revision(body['revision'])
    ctx, row, review = _load(tx, user, tenant_id, definition_id, write=True)
    _owner(ctx)
    key, digest, replay = _receipt(tx, ctx, definition_id, 'withdrawn', {**body, 'reason': reason})
    if replay:
        return _reply(tx, ctx, row, replay, True)
    values.same_revision(row, revision)
    if row['status'] != 'submitted' or review is None or review['status'] != 'pending':
        fail('METADATA_DEFINITION_STATE', Conflict)
    at = now()
    if not persistence.metadata_definitions.decide_review(tx, tenant_id, definition_id, review['id'],
        {'status': 'withdrawn', 'decided_by': ctx['actor_id'], 'decided_at': at, 'reason': reason}):
        fail('METADATA_REVISION_CONFLICT', Conflict)
    row = _update(tx, ctx, row, {'status': 'draft', 'updated_at': at})
    return _record(tx, ctx, row, 'withdrawn', key, digest, review['id'], reason)


def archive(tx, user, tenant_id, definition_id, body):
    values.fields(body, ('revision', 'request_key', 'reason'), ('revision', 'request_key', 'reason'))
    reason, revision = values.text(body['reason'], 1000, True), values.revision(body['revision'])
    ctx, row, _review = _load(tx, user, tenant_id, definition_id, write=True)
    _owner(ctx)
    key, digest, replay = _receipt(tx, ctx, definition_id, 'archived', {**body, 'reason': reason})
    if replay:
        return _reply(tx, ctx, row, replay, True)
    values.same_revision(row, revision)
    if row['status'] in ('submitted', 'archived'):
        fail('METADATA_DEFINITION_STATE', Conflict)
    at = now()
    row = _update(tx, ctx, row, {'status': 'archived', 'updated_at': at, 'archived_at': at, 'archive_reason': reason})
    return _record(tx, ctx, row, 'archived', key, digest, reason=reason)


def portable(tx, user, tenant_id, definition_id):
    ctx, row, review = _load(tx, user, tenant_id, definition_id)
    if not _discoverable(ctx, row):
        fail('METADATA_DEFINITION_NOT_FOUND', NotFound)
    source = 'draft' if ctx['owner'] else 'review' if _assigned(ctx, row) else 'published'
    selected = row['draft_schema'] if source == 'draft' else review['schema'] if source == 'review' else row['published_schema']
    schema, redacted = _projection(ctx, row, selected)
    version = row['published_version'] if source == 'published' else None
    write_audit(tx, ctx['actor'], None, 'metadata_definition_schema_exported',
                {'tenant_id': tenant_id, 'definition_id': definition_id, 'version': version})
    return {'format': 'json-schema-style', 'schema_version': 1, 'definition_id': definition_id,
            'definition_version': version, 'source': source, 'descriptor': rules.portable_schema(schema),
            'editable_definition': False, 'redacted_fields': redacted}
