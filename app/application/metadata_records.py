"""Tenant metadata record use cases; no core account, money or external effects.

Every request reauthorizes the live actor/session and tenant before touching a
record. Pinned values and live policy are projected together, including retries.
"""
from collections import Counter
from copy import deepcopy
import csv
from datetime import datetime, timedelta
import io

from app.application import metadata_access as access
from app.application.metadata_admission import require_new_metadata
from app.application.access import can_read, resource_tenant
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain.errors import Conflict, DomainError, Forbidden, InvalidInput, NotFound
from app.domain import metadata_records as rules
from app.domain.metadata_definitions import condition_fields, evaluate_condition, roles_allow, schema_digest
from app.domain.values import new_id, now


def _context(tx, user, tenant_id, *, record_id=None, write=False, extra=(), candidates=False):
    repo = persistence.metadata_records
    preliminary = repo.get(tx, tenant_id, record_id) if record_id else None
    actors = {ident for ident in extra if ident}
    members = repo.active_members(tx, tenant_id, limit=rules.MAX_CHOICES + 1) if candidates else []
    if preliminary:
        actors.update(ident for ident in (preliminary['creator_id'], preliminary['assignee_id']) if ident)
        actors.update(preliminary.get('contributors', []))
        approval = repo.pending(tx, tenant_id, record_id, preliminary.get('pending_id')) if preliminary.get('pending_id') else None
        if approval:
            actors.update((approval['proposer_id'], approval['reviewer_id']))
    candidate_limit = min(rules.MAX_CHOICES, max(0, access.MAX_LOCKED_ACTORS - 1 - len(actors)))
    actors.update(row['id'] for row in members[:candidate_limit])
    ctx = access.context(tx, user, tenant_id, write=write, actor_ids=actors)
    ctx['_metadata_candidates'] = members[:candidate_limit]
    ctx['_metadata_candidates_truncated'] = len(members) > candidate_limit
    return ctx


def _definition(tx, tenant_id, ident, cache=None):
    if cache is not None and ident in cache:
        return cache[ident]
    row = persistence.metadata_definitions.get(tx, tenant_id, ident)
    if not row or not row.get('published_schema') or not row.get('published_version'):
        raise NotFound('METADATA_DEFINITION_UNAVAILABLE')
    if cache is not None:
        if len(cache) >= 128:
            cache.pop(next(iter(cache)))
        cache[ident] = row
    return row


def _schema(tx, row, cache=None):
    key = (row['definition_id'], row['definition_version'])
    if cache is not None and key in cache:
        return cache[key]
    version = persistence.metadata_definitions.version(tx, row['tenant_id'], *key)
    if not version:
        raise Conflict('METADATA_SCHEMA_UNAVAILABLE')
    if cache is not None:
        if len(cache) >= 128:
            cache.pop(next(iter(cache)))
        cache[key] = version['schema']
    return version['schema']


def _load(tx, ctx, ident, *, lock=False):
    row = persistence.metadata_records.get(tx, ctx['tenant_id'], ident, lock=lock)
    if not row:
        raise NotFound('METADATA_RECORD_NOT_FOUND')
    definition = _definition(tx, ctx['tenant_id'], row['definition_id'])
    if not access.allowed(ctx, definition, 'read', row):
        raise NotFound('METADATA_RECORD_NOT_FOUND')
    return row, definition, _schema(tx, row)


def _reference_allowed(tx, ctx, field, ident):
    if ident is None:
        return True
    reference = field['reference']
    cache = ctx.setdefault('_metadata_references', {})
    key = (reference['kind'], reference.get('definition_id'), ident)
    if key in cache:
        return cache[key]
    result = _reference_lookup(tx, ctx, reference, ident)
    if len(cache) >= 2048:
        cache.clear()
    cache[key] = result
    return result


def _reference_lookup(tx, ctx, reference, ident):
    if reference['kind'] == 'member':
        return persistence.metadata_records.member(tx, ctx['tenant_id'], ident) is not None
    if reference['kind'] == 'site':
        site = persistence.sites.get(tx, ident)
        return bool(site and resource_tenant(tx, site['kind'], ident) == ctx['tenant_id']
                    and can_read(tx, ctx['actor'], site))
    row = persistence.metadata_records.get(tx, ctx['tenant_id'], ident)
    if not row or row['definition_id'] != reference['definition_id']:
        return False
    try:
        definition = _definition(tx, ctx['tenant_id'], row['definition_id'], ctx.setdefault('_metadata_definitions', {}))
    except NotFound:
        return False
    return access.allowed(ctx, definition, 'read', row)


def _references_valid(tx, ctx, schema, values, keys):
    fields = rules.maps(schema)
    for key in keys:
        field = fields[key]
        if field['type'] == 'reference' and key in values and not _reference_allowed(tx, ctx, field, values[key]):
            raise InvalidInput('METADATA_REFERENCE_UNAVAILABLE')


def _reference_safe_row(tx, ctx, row, schema):
    values, hidden = dict(row['values']), set()
    for field in schema['fields']:
        key = field['key']
        if field['type'] == 'reference' and key in values and not _reference_allowed(tx, ctx, field, values[key]):
            values.pop(key)
            hidden.add(key)
    return {**row, 'values': values}, hidden


def _values_patch(tx, ctx, row, schema, live, supplied, *, creating=False):
    safe, hidden = _reference_safe_row(tx, ctx, row, schema)
    values = rules.validate_patch(schema, live, ctx, safe, supplied, creating=creating)
    # Losing target access conceals an old reference; it never silently erases it.
    for key in hidden - set(supplied):
        values[key] = row['values'][key]
    rules.bounded(values)
    return values


def _project(tx, ctx, row, definition, schema):
    safe, hidden = _reference_safe_row(tx, ctx, row, schema)
    if row.get('_access_record') is not None:
        safe['_access_record'], _current_hidden = _reference_safe_row(tx, ctx, row['_access_record'], schema)
    projected = rules.public_record(safe, schema, definition['published_schema'], ctx)
    projected['redacted_fields'] = sorted(set(projected['redacted_fields']) | hidden)
    return projected


def _form(tx, ctx, definition):
    schema = definition['published_schema']
    prospective = {'tenant_id': ctx['tenant_id'], 'definition_id': definition['id'],
                   'creator_id': ctx['actor_id'], 'assignee_id': None, 'values': {},
                   'state': rules.initial(schema), 'archived': 0}
    permitted = (access.allowed(ctx, definition, 'create', prospective)
                 and access.allowed(ctx, definition, 'read', prospective))
    if not permitted:
        return {'schema': None, 'permissions': {'create': False, 'assign': False}, 'initial_state': None}
    # Defaults are server-selected and visible/writable for this prospective creator.
    try:
        prospective['values'] = rules.validate_patch(schema, schema, ctx, prospective, {}, creating=True)
    except InvalidInput:
        # Missing required user inputs are expected in a blank creation form.
        prospective['values'] = {}
    prospective, hidden = _reference_safe_row(tx, ctx, prospective, schema)
    form_schema = rules.schema_projection(schema, schema, ctx, prospective)
    for field in form_schema['fields']:
        if (field['key'] in hidden or (field['type'] == 'reference' and field.get('default') is not None
                and not _reference_allowed(tx, ctx, field, field['default']))):
            field.pop('default', None)
    admission = _admission(tx, ctx, 'metadata_records')
    return {'schema': form_schema, 'permissions': {'create': admission['allowed'],
            'assign': access.allowed(ctx, definition, 'assign', prospective)},
            'admission': admission, 'initial_state': prospective['state'],
            'values': _safe_form_values(form_schema, prospective['values'])}


def _safe_form_values(schema, values):
    visible = {field['key'] for field in schema['fields'] if field['visible']}
    return {key: value for key, value in values.items() if key in visible}


def _admission(tx, ctx, operation):
    cache = ctx.setdefault('_metadata_admission', {})
    if operation not in cache:
        try:
            require_new_metadata(tx, ctx['tenant_id'], operation)
        except DomainError as error:
            cache[operation] = {'allowed': False, 'code': error.code}
        else:
            cache[operation] = {'allowed': True, 'code': None}
    return cache[operation]


def _query(definition_id, state, q, offset=0, limit=50):
    if definition_id:
        rules.identifier(definition_id)
    if state and (not isinstance(state, str) or not rules.ID.fullmatch(state)):
        raise InvalidInput('METADATA_STATE_INVALID')
    if not isinstance(q, str) or len(q) > 120:
        raise InvalidInput('METADATA_QUERY_INVALID')
    if type(offset) is not int or offset < 0 or offset > rules.MAX_RECORDS:
        raise InvalidInput('METADATA_PAGE_INVALID')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise InvalidInput('METADATA_PAGE_INVALID')
    return q.strip().casefold()


def _matches(projected, query):
    if not query:
        return True
    # Search is deliberately performed after the exact value projection.
    searchable = [projected['display_number'], projected['title'], *projected['values'].values()]
    return any(query in str(value).casefold() for value in searchable)


def _visible_rows(tx, ctx, *, definition_id=None, state=None, q='', export=False):
    definitions, schemas, after, scanned = {}, {}, None, 0
    while True:
        rows = persistence.metadata_records.list(tx, ctx['tenant_id'], definition_id=definition_id,
                                                 state=state, after=after, limit=250)
        scanned += len(rows)
        if scanned > rules.MAX_RECORDS:
            raise Conflict('METADATA_INVENTORY_LIMIT')
        for row in rows:
            try:
                definition = _definition(tx, ctx['tenant_id'], row['definition_id'], definitions)
            except NotFound:
                continue
            if not access.allowed(ctx, definition, 'read', row):
                continue
            if export and not access.allowed(ctx, definition, 'export', row):
                continue
            schema = _schema(tx, row, schemas)
            projected = _project(tx, ctx, row, definition, schema)
            if _matches(projected, q):
                yield row, definition, schema, projected
        if len(rows) < 250:
            break
        after = rows[-1]['created_at'], rows[-1]['id']


def listing(tx, user, tenant_id, *, definition_id=None, state=None, q='', offset=0, limit=50):
    query = _query(definition_id, state, q, offset, limit)
    ctx = _context(tx, user, tenant_id)
    page, total, may_export = [], 0, False
    for row, definition, _schema_row, projected in _visible_rows(tx, ctx, definition_id=definition_id, state=state, q=query):
        may_export = may_export or access.allowed(ctx, definition, 'export', row)
        if offset <= total < offset + limit:
            page.append(projected)
        total += 1
    result = {'records': page, 'total': total, 'offset': offset, 'limit': limit,
              'permissions': {'export': may_export}}
    if definition_id:
        result['form'] = _form(tx, ctx, _definition(tx, tenant_id, definition_id))
        result['form']['permissions']['export'] = may_export
    return result


def summary(tx, user, tenant_id, *, definition_id=None, state=None, q=''):
    query = _query(definition_id, state, q)
    ctx = _context(tx, user, tenant_id)
    rows = _visible_rows(tx, ctx, definition_id=definition_id, state=state, q=query)
    states, creators, assignees = Counter(), Counter(), Counter()
    archived, open_pending, expired_pending, total = 0, 0, 0, 0
    expiries = persistence.metadata_records.pending_expiry(tx, tenant_id)
    at = now()
    for row, _definition_row, _schema_row, _projection in rows:
        total += 1
        states[row['state']] += 1
        creators[row['creator_id']] += 1
        assignees[row['assignee_id']] += 1
        archived += bool(row['archived'])
        if row.get('pending_id') and row['id'] in expiries:
            if rules.due(expiries[row['id']], at):
                expired_pending += 1
            else:
                open_pending += 1
    return {'total': total, 'active': total - archived, 'archived': archived,
            'by_state': [{'state': key, 'count': count} for key, count in sorted(states.items())],
            'by_creator': [{'id': key, 'count': count} for key, count in sorted(creators.items())],
            'by_assignee': [{'id': key, 'count': count} for key, count in sorted(assignees.items(), key=lambda item: item[0] or '')],
            'pending': {'open': open_pending, 'expired': expired_pending}}


def _history(tx, ctx, row, *, before=None, limit=50):
    events = persistence.metadata_records.history(tx, ctx['tenant_id'], row['id'], before=before, limit=limit)
    result = [{key: event[key] for key in ('id', 'kind', 'actor_id', 'at', 'text', 'from_state', 'to_state', 'revision')}
              for event in events[:limit]]
    return result, events[limit - 1]['revision'] if len(events) > limit else None


def history(tx, user, tenant_id, ident, *, before=None, limit=50):
    if type(limit) is not int or not 1 <= limit <= 100 or (before is not None and (type(before) is not int or before < 1)):
        raise InvalidInput('METADATA_PAGE_INVALID')
    ctx = _context(tx, user, tenant_id, record_id=ident)
    row, _definition_row, _schema_row = _load(tx, ctx, ident)
    items, next_before = _history(tx, ctx, row, before=before, limit=limit)
    return {'history': items, 'next_before': next_before}


def _state_editable(row, schema):
    current = rules.state(schema, row['state'])
    return bool(not row['archived'] and not row.get('pending_id') and current
                and current['editable'] and not current['terminal'])


def _permissions(ctx, row, definition, schema):
    editable = _state_editable(row, schema)
    permissions = {action: access.allowed(ctx, definition, action, row) for action in
                   ('read', 'update', 'assign', 'comment', 'archive', 'export')}
    for action in ('update', 'assign', 'comment'):
        permissions[action] = permissions[action] and editable
    permissions['archive'] = permissions['archive'] and not row['archived'] and not row.get('pending_id')
    _readable, writable = rules.role_fields(schema, definition['published_schema'], ctx, row)
    permissions['writable_fields'] = sorted(writable) if permissions['update'] else []
    return permissions


def detail(tx, user, tenant_id, ident):
    ctx = _context(tx, user, tenant_id, record_id=ident, candidates=True)
    row, definition, schema = _load(tx, ctx, ident)
    events, next_before = _history(tx, ctx, row)
    safe, hidden = _reference_safe_row(tx, ctx, row, schema)
    projected_schema = rules.schema_projection(schema, definition['published_schema'], ctx, safe)
    # Existing forms never need defaults; they must not resurrect an omitted value.
    for field in projected_schema['fields']:
        field.pop('default', None)
    return {'record': _project(tx, ctx, row, definition, schema),
            'schema': projected_schema,
            'actions': _actions(tx, ctx, row, definition, schema), 'history': events,
            'history_next_before': next_before, 'pending': _pending_view(tx, ctx, row, definition, schema),
            'permissions': _permissions(ctx, row, definition, schema),
            'admission': {'actions': _admission(tx, ctx, 'metadata_actions')}}


def _transition_check(tx, ctx, row, definition, schema, transition, *, reviewer=False):
    live = definition['published_schema']
    current = rules.transition(live, transition['key']) if transition else None
    if (row['archived'] or not transition or not current or current['to'] != transition['to']
            or row['state'] not in transition['from'] or row['state'] not in current['from']):
        raise Conflict('METADATA_TRANSITION_UNAVAILABLE')
    access.require(ctx, definition, 'transition', row)
    role_sets = ([item['approver_roles'] for item in (transition, current) if item['requires_approval']]
                 if reviewer else [transition['roles'], current['roles']])
    if not role_sets or not all(roles_allow(roles, ctx, row) for roles in role_sets):
        raise Forbidden('METADATA_TRANSITION_FORBIDDEN')
    safe, hidden = _reference_safe_row(tx, ctx, row, schema)
    visible, _writable = rules.visible_fields(schema, live, ctx, safe)
    required = set(transition.get('required_fields', [])) | set(current.get('required_fields', []))
    guards = (transition.get('guards'), current.get('guards'))
    dependencies = required | set(transition.get('set_values', {}))
    dependencies.update(set().union(*(condition_fields(guard) for guard in guards)))
    if not dependencies <= visible or dependencies & hidden:
        raise Forbidden('METADATA_TRANSITION_PRIVATE_FIELDS')
    values = {key: value for key, value in safe['values'].items() if key in visible}
    if any(rules.absent(values.get(key)) for key in required):
        raise Conflict('METADATA_TRANSITION_REQUIRED_VALUES')
    if not all(evaluate_condition(guard, values) for guard in guards):
        raise Conflict('METADATA_TRANSITION_GUARD')
    changed = transition.get('set_values', {})
    result = _values_patch(tx, ctx, row, schema, live, changed)
    _references_valid(tx, ctx, schema, result, set(changed))
    return result, current


def _reviewer(tx, ctx, row, definition, schema, transition, ident, proposer):
    if not rules.independent(row, ident, proposer):
        raise Forbidden('METADATA_REVIEWER_MUST_BE_INDEPENDENT')
    peers = ctx.setdefault('_metadata_peers', {})
    if ident not in peers:
        peers[ident] = access.principal_context(tx, ctx, ident)
    peer = peers[ident]
    if not access.allowed(peer, definition, 'read', row):
        raise Forbidden('METADATA_REVIEWER_UNAVAILABLE')
    _transition_check(tx, peer, row, definition, schema, transition, reviewer=True)
    return peer


def _actions(tx, ctx, row, definition, schema):
    if row['archived'] or row.get('pending_id') or not _admission(tx, ctx, 'metadata_actions')['allowed']:
        return []
    result = []
    for transition in schema['transitions']:
        try:
            _values, live = _transition_check(tx, ctx, row, definition, schema, transition)
        except DomainError:
            continue
        needs_approval = transition['requires_approval'] or live['requires_approval']
        reviewers = []
        if needs_approval:
            for member in ctx['_metadata_candidates']:
                try:
                    peer = _reviewer(tx, ctx, row, definition, schema, transition, member['id'], ctx['actor_id'])
                except DomainError:
                    continue
                reviewers.append({'id': member['id'], 'label': peer['actor']['name']})
        result.append({'key': transition['key'], 'label': transition['label'],
                       'requires_approval': needs_approval,
                       'require_reason': transition['require_reason'] or live['require_reason'],
                       'required_fields': sorted(set(transition['required_fields']) | set(live['required_fields'])),
                       'reviewers': reviewers, 'reviewers_truncated': ctx['_metadata_candidates_truncated']})
    return result


def _record_hash(row):
    return rules.digest({key: row[key] for key in (
        'id', 'tenant_id', 'definition_id', 'definition_version', 'number', 'values', 'state',
        'revision', 'creator_id', 'assignee_id', 'contributors', 'archived')})


def _pending_valid(tx, ctx, row, definition, schema, approval):
    if (not approval or approval['status'] != 'pending' or row.get('pending_id') != approval['id']
            or row['revision'] != approval['record_revision']
            or definition['revision'] != approval['definition_revision']
            or definition['published_version'] != approval['live_version']
            or schema_digest(schema) != approval['schema_hash']
            or _record_hash(row) != approval['record_hash']):
        return False
    transition = rules.transition(schema, approval['transition_key'])
    current = rules.transition(definition['published_schema'], approval['transition_key'])
    if rules.digest({'pinned': transition, 'live': current}) != approval['transition_hash']:
        return False
    try:
        proposer = access.principal_context(tx, ctx, approval['proposer_id'])
        reviewer = _reviewer(tx, ctx, row, definition, schema, transition,
                             approval['reviewer_id'], approval['proposer_id'])
        if (proposer['scope_fingerprint'] != approval['proposer_authority']
                or reviewer['scope_fingerprint'] != approval['reviewer_authority']):
            return False
        _transition_check(tx, proposer, row, definition, schema, transition)
    except DomainError:
        return False
    return True


def _pending_view(tx, ctx, row, definition, schema):
    if not row.get('pending_id'):
        return None
    approval = persistence.metadata_records.pending(tx, ctx['tenant_id'], row['id'], row['pending_id'])
    if not approval:
        return None
    expired = rules.due(approval['expires_at'], now())
    valid = _pending_valid(tx, ctx, row, definition, schema, approval)
    participant = ctx['owner'] or ctx['actor_id'] in (approval['proposer_id'], approval['reviewer_id'])
    transition = rules.transition(schema, approval['transition_key'])
    can_decide = bool(ctx['write_allowed'] and valid and not expired and ctx['actor_id'] == approval['reviewer_id'])
    admission = _admission(tx, ctx, 'metadata_actions')
    return {'id': approval['id'], 'transition': approval['transition_key'],
            'label': transition['label'] if transition else {'ar': 'إجراء سابق', 'en': 'Earlier action'},
            'status': 'expired' if expired else ('pending' if valid else 'invalidated'),
            'expires_at': approval['expires_at'], 'proposer_id': approval['proposer_id'],
            'reviewer_id': approval['reviewer_id'],
            'can_decide': can_decide, 'can_reject': can_decide,
            'can_approve': can_decide and admission['allowed'],
            'approve_blocked_code': admission['code'] if can_decide and not admission['allowed'] else None,
            'can_cancel': bool(ctx['write_allowed'] and participant and not expired),
            'can_expire': bool(ctx['write_allowed'] and participant and expired)}


def _receipt(tx, ctx, key, expected, action, row=None, definition=None, schema=None):
    receipt = persistence.metadata_records.receipt(tx, ctx['tenant_id'], ctx['actor_id'], key)
    rules.same_receipt(receipt, expected)
    if not receipt:
        return None
    if (receipt['membership_stamp'] != ctx['membership_stamp']
            or receipt['authority_fingerprint'] != ctx['scope_fingerprint']):
        raise Conflict('METADATA_RECEIPT_AUTHORITY_CHANGED')
    if row is None:
        row, definition, schema = _load(tx, ctx, receipt['record_id'])
    if receipt['record_id'] != row['id']:
        raise Conflict('METADATA_IDEMPOTENCY_CONFLICT')
    # Historical command output remains immutable; its data is reprojected under
    # the current record access policy, so a replay cannot restore a revoked field.
    snapshot = receipt['result']['record']
    if not access.allowed(ctx, definition, 'read', row) or not access.allowed(ctx, definition, 'read', snapshot):
        raise NotFound('METADATA_RECORD_NOT_FOUND')
    return {'record': _project(tx, ctx, {**snapshot, '_access_record': row}, definition, schema), 'replayed': True}


def _persist_result(tx, ctx, action, key, expected, row, definition, schema, at):
    persistence.metadata_records.add_receipt(tx, {
        'tenant_id': ctx['tenant_id'], 'actor_id': ctx['actor_id'], 'request_key': key,
        'membership_stamp': ctx['membership_stamp'], 'authority_fingerprint': ctx['scope_fingerprint'],
        'record_id': row['id'], 'action': action, 'fingerprint': expected,
        'result': {'record': deepcopy(row)}, 'created_at': at})
    if not access.allowed(ctx, definition, 'read', row):
        return {'record': {'id': row['id'], 'definition_id': row['definition_id'],
                           'revision': row['revision'], 'readable': False}, 'access_lost': True}
    return {'record': _project(tx, ctx, row, definition, schema)}


def _event(tx, ctx, row, kind, at, *, previous=None, text=''):
    persistence.metadata_records.add_event(tx, {
        'id': new_id(), 'tenant_id': ctx['tenant_id'], 'record_id': row['id'],
        'revision': row['revision'], 'kind': kind, 'actor_id': ctx['actor_id'], 'at': at,
        'text': text, 'from_state': previous['state'] if previous else None, 'to_state': row['state']})
    detail = {'tenant_id': ctx['tenant_id'], 'definition_id': row['definition_id'],
              'record_id': row['id'], 'revision': row['revision']}
    pending_id = row.get('pending_id') or (previous.get('pending_id') if previous else None)
    if pending_id:
        detail['pending_id'] = pending_id
    write_audit(tx, ctx['actor'], None, 'metadata_record_' + kind, detail)


def _stored_title(schema, values, number):
    value = values.get(schema['title_field'])
    return str(value)[:200] if value is not None and not isinstance(value, (dict, list)) else rules.display_number(schema, number)


def _change(tx, ctx, row, changes, kind, at, *, text='', contribute=True):
    changes = {**changes, 'updated_at': at}
    if contribute:
        changes['contributors'] = rules.contributors(row, ctx['actor_id'])
    if not persistence.metadata_records.change(tx, ctx['tenant_id'], row['id'], row['revision'], changes):
        raise Conflict('METADATA_RECORD_CHANGED')
    updated = {**row, **changes, 'revision': row['revision'] + 1}
    _event(tx, ctx, updated, kind, at, previous=row, text=text)
    return updated


def create(tx, user, tenant_id, body, *, batch=None):
    key = rules.command(body, allowed={'assignee_id'}, required={'definition_id', 'values'}, revision=False)
    definition_id = rules.identifier(body['definition_id'])
    assignee = rules.identifier(body.get('assignee_id'), nullable=True)
    expected = rules.fingerprint('create', batch, body)
    ctx = _context(tx, user, tenant_id, write=True, extra=(assignee,))
    definition = _definition(tx, tenant_id, definition_id)
    schema = definition['published_schema']
    row = {'tenant_id': tenant_id, 'definition_id': definition_id,
           'creator_id': ctx['actor_id'], 'assignee_id': None, 'values': {},
           'state': rules.initial(schema), 'archived': 0}
    access.require(ctx, definition, 'create', row)
    replay = _receipt(tx, ctx, key, expected, 'create')
    if replay:
        return replay
    require_new_metadata(tx, tenant_id, 'metadata_records')
    if persistence.metadata_records.count(tx, tenant_id) >= rules.MAX_RECORDS:
        raise Conflict('METADATA_RECORD_LIMIT')
    if assignee:
        access.require(ctx, definition, 'assign', row)
        if not persistence.metadata_records.member(tx, tenant_id, assignee):
            raise InvalidInput('METADATA_ASSIGNEE_UNAVAILABLE')
        row['assignee_id'] = assignee
    values = _values_patch(tx, ctx, row, schema, schema, body['values'], creating=True)
    _references_valid(tx, ctx, schema, values, set(values))
    at = now()
    number = persistence.metadata_records.next_number(tx, tenant_id, definition_id)
    row.update(id=new_id(), tenant_id=tenant_id, definition_id=definition_id,
               definition_version=definition['published_version'], number=number, values=values,
               title=_stored_title(schema, values, number), revision=1, contributors=[ctx['actor_id']],
               pending_id=None, created_at=at, updated_at=at)
    # Creation must not become a blind write into a policy the creator cannot read.
    access.require(ctx, definition, 'read', row)
    persistence.metadata_records.add(tx, row)
    _event(tx, ctx, row, 'created', at)
    return _persist_result(tx, ctx, 'create', key, expected, row, definition, schema, at)


COMMAND_FIELDS = {
    'update': ({'values'}, {'values'}),
    'assign': ({'assignee_id'}, {'assignee_id'}),
    'comment': ({'text'}, {'text'}),
    'archive': ({'reason'}, {'reason'}),
    'actions': ({'transition', 'reason', 'reviewer_id'}, {'transition'}),
    'decision': ({'pending_id', 'decision', 'reason'}, {'pending_id', 'decision'}),
    'cancel': ({'pending_id', 'reason'}, {'pending_id', 'reason'}),
    'expire': ({'pending_id', 'reason'}, {'pending_id'}),
}


def mutate(tx, user, tenant_id, ident, body, action):
    if action not in COMMAND_FIELDS:
        raise InvalidInput('METADATA_COMMAND_INVALID')
    allowed, required = COMMAND_FIELDS[action]
    key = rules.command(body, allowed=allowed, required=required)
    rules.identifier(ident)
    extra = [rules.identifier(body.get(field), nullable=True) for field in ('reviewer_id', 'assignee_id') if field in body]
    ctx = _context(tx, user, tenant_id, record_id=ident, write=True, extra=extra)
    row, definition, schema = _load(tx, ctx, ident, lock=True)
    permission = {'actions': 'transition', 'decision': 'transition', 'cancel': 'read', 'expire': 'read'}.get(action, action)
    access.require(ctx, definition, permission, row)
    expected = rules.fingerprint(action, ident, body)
    replay = _receipt(tx, ctx, key, expected, action, row, definition, schema)
    if replay:
        return replay
    rules.expected_revision(row, body['revision'])
    at = now()
    if action in ('decision', 'cancel', 'expire'):
        changed = _resolve(tx, ctx, row, definition, schema, body, action, at)
    else:
        if row['archived']:
            raise Conflict('METADATA_RECORD_ARCHIVED')
        if row.get('pending_id'):
            raise Conflict('METADATA_APPROVAL_PENDING')
        if action in ('update', 'assign', 'comment') and not _state_editable(row, schema):
            raise Conflict('METADATA_STATE_READ_ONLY')
        if action == 'update':
            values = _values_patch(tx, ctx, row, schema, definition['published_schema'], body['values'])
            _references_valid(tx, ctx, schema, values, set(body['values']))
            changed = _change(tx, ctx, row, {'values': values, 'title': _stored_title(schema, values, row['number'])}, 'updated', at)
        elif action == 'assign':
            assignee = rules.identifier(body['assignee_id'], nullable=True)
            if assignee and not persistence.metadata_records.member(tx, tenant_id, assignee):
                raise InvalidInput('METADATA_ASSIGNEE_UNAVAILABLE')
            changed = _change(tx, ctx, row, {'assignee_id': assignee}, 'assigned', at)
        elif action == 'comment':
            changed = _change(tx, ctx, row, {}, 'commented', at, text=rules.note(body['text'], required=True))
        elif action == 'archive':
            changed = _change(tx, ctx, row, {'archived': 1}, 'archived', at, text=rules.note(body['reason'], required=True))
        else:
            changed = _act(tx, ctx, row, definition, schema, body, at)
    return _persist_result(tx, ctx, action, key, expected, changed, definition, schema, at)


def _act(tx, ctx, row, definition, schema, body, at):
    transition = rules.transition(schema, rules.identifier(body['transition']))
    values, current = _transition_check(tx, ctx, row, definition, schema, transition)
    reason = rules.note(body.get('reason'), required=transition['require_reason'] or current['require_reason'])
    require_new_metadata(tx, ctx['tenant_id'], 'metadata_actions')
    if transition['requires_approval'] or current['requires_approval']:
        reviewer_id = rules.identifier(body.get('reviewer_id'))
        reviewer = _reviewer(tx, ctx, row, definition, schema, transition, reviewer_id, ctx['actor_id'])
        pending_id = new_id()
        changed = _change(tx, ctx, row, {'pending_id': pending_id}, 'proposed', at, text=reason)
        hours = min(item['approval_hours'] for item in (transition, current) if item['requires_approval'])
        expires = (datetime.fromisoformat(at.replace('Z', '+00:00')) + timedelta(hours=hours)).isoformat()
        persistence.metadata_records.add_pending(tx, {
            'id': pending_id, 'tenant_id': ctx['tenant_id'], 'record_id': row['id'],
            'record_revision': changed['revision'], 'definition_revision': definition['revision'],
            'live_version': definition['published_version'], 'schema_hash': schema_digest(schema),
            'record_hash': _record_hash(changed), 'transition_key': transition['key'],
            'transition_hash': rules.digest({'pinned': transition, 'live': current}),
            'transition_payload': deepcopy(transition), 'proposer_id': ctx['actor_id'], 'reviewer_id': reviewer_id,
            'proposer_authority': ctx['scope_fingerprint'], 'reviewer_authority': reviewer['scope_fingerprint'],
            'status': 'pending', 'reason': reason, 'created_at': at, 'expires_at': expires,
            'decided_at': None, 'decided_by': None, 'decision_reason': None})
        return changed
    if body.get('reviewer_id'):
        raise InvalidInput('METADATA_REVIEWER_NOT_REQUIRED')
    return _change(tx, ctx, row, {'state': transition['to'], 'values': values,
        'title': _stored_title(schema, values, row['number'])}, 'transitioned', at, text=reason)


def _resolve(tx, ctx, row, definition, schema, body, action, at):
    pending_id = rules.identifier(body['pending_id'])
    approval = persistence.metadata_records.pending(tx, ctx['tenant_id'], row['id'], pending_id)
    if not approval or approval['status'] != 'pending' or row.get('pending_id') != pending_id:
        raise Conflict('METADATA_APPROVAL_UNAVAILABLE')
    expired = rules.due(approval['expires_at'], at)
    valid = _pending_valid(tx, ctx, row, definition, schema, approval)
    participant = ctx['owner'] or ctx['actor_id'] in (approval['proposer_id'], approval['reviewer_id'])
    changes = {'pending_id': None}
    if action == 'decision':
        if ctx['actor_id'] != approval['reviewer_id']:
            raise Forbidden('METADATA_REVIEWER_REQUIRED')
        if expired:
            raise Conflict('METADATA_APPROVAL_EXPIRED')
        if not valid:
            raise Conflict('METADATA_APPROVAL_AUTHORITY_CHANGED')
        if body['decision'] not in ('approve', 'reject'):
            raise InvalidInput('METADATA_DECISION_INVALID')
        status = 'approved' if body['decision'] == 'approve' else 'rejected'
        reason = rules.note(body.get('reason'), required=status == 'rejected')
        if status == 'approved':
            transition = rules.transition(schema, approval['transition_key'])
            # Exact configured values are checked for both parties; never copied
            # from an editable request payload or from a later schema version.
            values, _current = _transition_check(tx, ctx, row, definition, schema, transition, reviewer=True)
            require_new_metadata(tx, ctx['tenant_id'], 'metadata_actions')
            changes.update(state=transition['to'], values=values,
                           title=_stored_title(schema, values, row['number']))
    else:
        if not participant:
            raise Forbidden('METADATA_APPROVAL_PARTY_REQUIRED')
        if action == 'expire':
            if not expired:
                raise Conflict('METADATA_APPROVAL_NOT_EXPIRED')
            status, reason = 'expired', rules.note(body.get('reason'))
        else:
            if expired:
                raise Conflict('METADATA_APPROVAL_EXPIRED')
            status = 'cancelled' if valid else 'invalidated'
            reason = rules.note(body.get('reason'), required=True)
    if not persistence.metadata_records.close_pending(tx, ctx['tenant_id'], pending_id, {
            'status': status, 'decided_at': at, 'decided_by': ctx['actor_id'], 'decision_reason': reason}):
        raise Conflict('METADATA_APPROVAL_CHANGED')
    # A decision is not a contribution to the proposed material. Its immutable
    # approval receipt is separate from the author/contributor independence set.
    return _change(tx, ctx, row, changes, status, at, text=reason, contribute=False)


def export_csv(tx, user, tenant_id, *, definition_id=None, state=None, q=''):
    query = _query(definition_id, state, q)
    ctx = _context(tx, user, tenant_id)
    fields, count = set(), 0
    for _row, _definition_row, _schema_row, projected in _visible_rows(
            tx, ctx, definition_id=definition_id, state=state, q=query, export=True):
        count += 1
        if count > rules.MAX_EXPORT_ROWS:
            raise Conflict('METADATA_EXPORT_ROW_LIMIT')
        if definition_id:
            fields.update(projected['values'])
    fixed = ['id', 'display_number', 'definition_id', 'definition_version', 'title', 'state', 'archived']
    # A single definition produces ordinary columns; a cross-definition export
    # uses one quoted JSON cell so unrelated schemas do not form a huge sparse grid.
    fields = sorted(fields)
    output = io.StringIO(newline='')
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    writer.writerow([rules.csv_cell(value) for value in fixed + (fields if definition_id else ['values'])])
    for _row, _definition_row, _schema_row, projected in _visible_rows(
            tx, ctx, definition_id=definition_id, state=state, q=query, export=True):
        values = [projected[key] for key in fixed]
        values += [projected['values'].get(key) for key in fields] if definition_id else [projected['values']]
        writer.writerow([rules.csv_cell(value) for value in values])
        if output.tell() > rules.MAX_EXPORT_BYTES:
            raise Conflict('METADATA_EXPORT_BYTE_LIMIT')
    result = ('\ufeff' + output.getvalue()).encode('utf-8')
    if len(result) > rules.MAX_EXPORT_BYTES:
        raise Conflict('METADATA_EXPORT_BYTE_LIMIT')
    return result


def references(tx, user, tenant_id, *, kind, definition_id=None, q='', record_id=None):
    query = _query(definition_id, None, q)
    if kind not in ('member', 'site', 'record'):
        raise InvalidInput('METADATA_REFERENCE_KIND')
    if record_id:
        rules.identifier(record_id)
    ctx = _context(tx, user, tenant_id, record_id=record_id)
    items, source_truncated = [], False
    if kind == 'record':
        if not definition_id:
            raise InvalidInput('METADATA_REFERENCE_DEFINITION_REQUIRED')
        for row, _definition_row, _schema_row, projected in _visible_rows(tx, ctx, definition_id=definition_id, q=query):
            if not row['archived']:
                items.append({'id': row['id'], 'label': projected['display_number'] + ' — ' + projected['title']})
                if len(items) > rules.MAX_CHOICES:
                    break
    elif kind == 'site':
        sites = persistence.metadata_records.sites(tx, tenant_id, limit=rules.MAX_RECORDS + 1)
        source_truncated = len(sites) > rules.MAX_RECORDS
        for site in sites[:rules.MAX_RECORDS]:
            if can_read(tx, ctx['actor'], site):
                label = site['label']
                if not query or query in label.casefold():
                    items.append({'id': site['id'], 'label': label})
    else:
        # Member-name choices are a record policy capability, not a general
        # directory elevation for every tenant member or an arbitrary ID probe.
        if ctx['owner']:
            # Local governor may select a definition reviewer before publication.
            # A supplied definition still has to belong to this tenant.
            if definition_id and not persistence.metadata_definitions.get(tx, tenant_id, definition_id):
                raise NotFound('METADATA_DEFINITION_UNAVAILABLE')
            if record_id:
                _load(tx, ctx, record_id)
            permitted = True
        elif not definition_id:
            raise InvalidInput('METADATA_REFERENCE_DEFINITION_REQUIRED')
        elif record_id:
            definition = _definition(tx, tenant_id, definition_id)
            prospective, record_definition, record_schema = _load(tx, ctx, record_id)
            if record_definition['id'] != definition_id:
                raise InvalidInput('METADATA_REFERENCE_DEFINITION_REQUIRED')
            source_schema = record_schema
            edit_action = 'update'
        else:
            definition = _definition(tx, tenant_id, definition_id)
            prospective = {'tenant_id': tenant_id, 'definition_id': definition_id,
                           'creator_id': ctx['actor_id'], 'assignee_id': None, 'values': {}}
            source_schema = definition['published_schema']
            edit_action = 'create'
        if not ctx['owner']:
            _readable, writable = rules.role_fields(source_schema, definition['published_schema'], ctx, prospective)
            member_field = any(field['key'] in writable and field['type'] == 'reference'
                               and field['reference']['kind'] == 'member' for field in source_schema['fields'])
            permitted = (access.allowed(ctx, definition, 'assign', prospective)
                         or (member_field and access.allowed(ctx, definition, edit_action, prospective)))
        if not permitted:
            raise Forbidden('METADATA_REFERENCE_FORBIDDEN')
        members = persistence.metadata_records.active_members(tx, tenant_id, limit=rules.MAX_CHOICES + 1, q=query)
        items = [{'id': member['id'], 'label': member['name']} for member in members]
    return {'items': items[:rules.MAX_CHOICES], 'truncated': source_truncated or len(items) > rules.MAX_CHOICES,
            'limit': rules.MAX_CHOICES}


def import_records(tx, user, tenant_id, body, *, preview):
    key = rules.command(body, allowed=set(), required={'definition_id', 'rows'} |
                        (set() if preview else {'preview_hash'}), revision=False)
    rows = body['rows']
    if not isinstance(rows, list) or not 1 <= len(rows) <= 25 or not all(isinstance(r, dict) for r in rows):
        raise InvalidInput('METADATA_IMPORT_ROWS')
    ident = rules.identifier(body['definition_id'])
    ctx = _context(tx, user, tenant_id, write=True)
    definition = _definition(tx, tenant_id, ident)
    version = definition['published_version']
    batch = rules.digest([tenant_id, ctx['actor_id'], ctx['membership_stamp'],
                          ctx['scope_fingerprint'], ident, version, key, rows])
    if not preview and body['preview_hash'] != batch:
        raise Conflict('METADATA_IMPORT_STALE')
    results = []
    for index, values in enumerate(rows, 1):
        command = {'definition_id': ident, 'values': values,
                   'request_key': rules.digest(['import', key, index])}
        try:
            result = create(tx, user, tenant_id, command, batch=batch)
        except InvalidInput as error:
            raise InvalidInput(f'METADATA_ROW_{index}_{error.code}') from error
        results.append(result)
    if preview:
        return {'preview_hash': batch, 'version': version, 'count': len(rows)}
    return {'record_ids': [item['record']['id'] for item in results],
            'replayed': all(item.get('replayed') for item in results)}
