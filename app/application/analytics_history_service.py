"""Reauthorized history and the shared evaluator for explicit local alert actions."""
from __future__ import annotations

import json
from datetime import timedelta

from app.application.access import require_read_scope, resource_tenant
from app.application.audit_service import write_audit
from app.application.metrics_service import _source_sites, metrics_for_actor
from app.application.ports import persistence
from app.application import tenant_usage
from app.application.tenant_billing import require_resource_feature
from app.domain import Conflict, Gone, NotFound, Unavailable, fail, now
from app.domain import analytics_history as rules
from app.domain import analytics_schedule as timing
from app.domain.metrics_export import metrics_csv
from app.domain.values import CODE, new_id

SNAPSHOT_VIEW = ('id', 'title', 'filters', 'schema_version', 'size_bytes', 'created_at', 'expires_at', 'legal_hold')
RULE_VIEW = ('id', 'title', 'definition', 'metric_id', 'operator', 'threshold', 'filters', 'window_hours',
             'cooldown_minutes', 'minimum_count', 'enabled', 'revision', 'created_at', 'updated_at',
             'last_triggered_at', 'last_evaluation')


def _view(row, fields):
    return {key: row.get(key) for key in fields}


def _audit_tenant(context):
    """Only a bounded, server-resolved root tenant identifies tenant activity."""
    tenant_id = context.get('tenant_id')
    return {'tenant_id': tenant_id} if isinstance(tenant_id, str) and CODE.fullmatch(tenant_id) else {}


def _context(tx, user, site_id):
    site = require_read_scope(tx, user, site_id)
    sources = _source_sites(tx, user, site)
    source_facts = [{'id': item['id'], 'kind': item['kind'], 'event_id': item.get('event_id'),
                     'tenant_id': resource_tenant(tx, item['kind'], item['id'])}
                    for item in sorted(sources.values(), key=lambda item: item['id'])]
    tenant_id = resource_tenant(tx, site['kind'], site_id)
    tenant_ids = sorted({item['tenant_id'] for item in source_facts if item['tenant_id']} | ({tenant_id} if tenant_id else set()))
    # The authorization path already locks mapped ownership rows. Keep the
    # quota lock explicit before every owner/site history lock and byte mutation.
    retained_tenants = persistence.analytics_history.snapshot_tenant_ids(tx, user['id'], site_id)
    # Hold changes use the same ownership locks. Historical tenant bindings are
    # locked for retention, without treating them as current authorization.
    tenant_authorities = {}
    for ident in sorted(set(tenant_ids) | set(retained_tenants)):
        owner = persistence.tenants.lock_owner(tx, ident)
        if ident in tenant_ids:
            tenant_authorities[ident] = _view(owner or {}, ('user_id', 'revision', 'state_revision', 'state'))
    stamps = {ident: persistence.tenants.membership_stamp(tx, ident, user['id']) for ident in tenant_ids}
    if any(stamp is None for stamp in stamps.values()):
        fail('ANALYTICS_SCOPE_CHANGED', Conflict)
    grant_fields = ('id', 'site_id', 'role', 'status', 'valid_from', 'valid_until', 'created_at')
    grants = {ident: sorted([_view(row, grant_fields) for row in persistence.access.assignments(tx, user['id'], ident)],
                            key=rules.encoded) for ident in sorted(set(sources) | {site_id})}
    organizations = persistence.access.active_membership_org_ids(tx, user['id'], ('owner', 'admin', 'editor', 'analyst'))
    memberships = persistence.access.memberships_in(tx, user['id'], organizations) if organizations else []
    membership_facts = sorted([_view(row, ('organization_id', 'role', 'status', 'created_at')) for row in memberships], key=rules.encoded)
    generations = persistence.analytics_history.authority_generations(tx, user['id'], sorted(set(sources) | {site_id}), organizations)
    facts = {'actor_id': user['id'], 'role': user['role'], 'actor_scope': user.get('scope_id'),
             'site_id': site_id, 'kind': site['kind'], 'event_id': site.get('event_id'),
             'sources': source_facts, 'tenant_memberships': stamps, 'assignments': grants,
             'tenant_authorities': tenant_authorities,
             'organization_memberships': membership_facts, 'authority_generations': generations}
    return {'owner_id': user['id'], 'site_id': site_id, 'tenant_id': tenant_id,
            'scope_hash': rules.fingerprint(facts)}


def _unchanged(tx, user, context):
    if _context(tx, user, context['site_id'])['scope_hash'] != context['scope_hash']:
        fail('ANALYTICS_SCOPE_CHANGED', Conflict)


def _require_new(tx, context, operations):
    """New-use gates do not block reading or removing existing local history."""
    site = persistence.sites.get(tx, context['site_id'])
    require_resource_feature(tx, site['kind'], site['id'], 'reports')
    if context['tenant_id'] is not None:
        from app.application.unsubscribed_policy import require_new
        for operation in operations:
            require_new(tx, context['tenant_id'], operation)


def _owned(row, context):
    if row is None or row['scope_hash'] != context['scope_hash']:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)
    return row


def _replay(row, context, request_hash):
    if row is not None:
        _owned(row, context)
        if row['request_hash'] != request_hash:
            fail('ANALYTICS_REQUEST_KEY_REUSED', Conflict)
    return row


def _prune(tx, context, at):
    cutoff = (rules.instant(at) - timedelta(days=rules.EVENT_DAYS)).isoformat()
    persistence.analytics_history.prune(tx, context['owner_id'], context['site_id'], at, cutoff,
                                         rules.SNAPSHOT_LIMIT, rules.EVENT_LIMIT)


def _retention(tx, context):
    state = persistence.analytics_history.snapshot_retention(tx, context['owner_id'], context['site_id'], context['tenant_id'])
    return {**state, 'creation_blocked': state['legal_hold'] and state['retained_count'] >= rules.SNAPSHOT_LIMIT}


def history_for_actor(tx, user, site_id):
    context, at = _context(tx, user, site_id), now()
    repository = persistence.analytics_history
    owner = context['owner_id']
    repository.lock(tx, owner, site_id)
    _prune(tx, context, at)
    saved_rules = repository.rules(tx, owner, site_id)
    schedules = repository.schedules(tx, owner, site_id)
    return {'snapshots': repository.snapshots(tx, owner, site_id, context['scope_hash'], at, rules.SNAPSHOT_LIMIT),
            'rules': [{**_view(row, RULE_VIEW), 'schedule': timing.view(schedules.get(row['id']), at)}
                      for row in saved_rules if row['scope_hash'] == context['scope_hash']],
            # Only opaque IDs/revisions of the actor's own old rules are exposed
            # so the owner can delete unusable rules without reading old data.
            'unavailable_rules': [{**_view(row, ('id', 'revision')),
                'schedule_revision': schedules[row['id']]['revision'] if row['id'] in schedules else None}
                for row in saved_rules if row['scope_hash'] != context['scope_hash']],
            'events': [_view(row, ('id', 'rule_id', 'title', 'definition', 'evaluation', 'created_at'))
                       for row in repository.events(tx, owner, site_id, context['scope_hash'],
                           (rules.instant(at) - timedelta(days=rules.EVENT_DAYS)).isoformat(), rules.EVENT_LIMIT)],
            'limits': {'snapshot_count': rules.SNAPSHOT_LIMIT, 'snapshot_days': rules.SNAPSHOT_DAYS,
                       'snapshot_max_bytes': rules.SNAPSHOT_MAX_BYTES, 'rule_count': rules.RULE_LIMIT,
                       'event_count': rules.EVENT_LIMIT, 'event_days': rules.EVENT_DAYS,
                       'schedule_interval_min': timing.MIN_INTERVAL_MINUTES,
                       'schedule_interval_max': timing.MAX_INTERVAL_MINUTES,
                       'schedule_batch_max': timing.MAX_BATCH},
            'retention': 'expire_after_30_days_and_evict_oldest_beyond_20_unless_legal_hold',
            'snapshot_retention': _retention(tx, context),
            'evaluation_mode': 'manual_or_explicit_opt_in_one_shot', 'schedule_consent_version': timing.CONSENT_VERSION,
            'schedule_execution': 'operator_one_shot_only', 'delivery': 'in_app_only', 'generated_at': at}


def create_snapshot(tx, user, site_id, body):
    request = rules.snapshot_request(body)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    sequence = repository.lock(tx, user['id'], site_id)
    request_hash = rules.fingerprint(request)
    existing = _replay(repository.snapshot_by_key(tx, user['id'], site_id, request['request_key']), context, request_hash)
    at = now()
    if existing:
        if rules.instant(existing['expires_at']) <= rules.instant(at):
            fail('ANALYTICS_SNAPSHOT_EXPIRED', Gone)
        return {'snapshot': _view(existing, SNAPSHOT_VIEW), 'replayed': True}
    _require_new(tx, context, ('export_jobs', 'storage_bytes'))
    _prune(tx, context, at)
    retention = _retention(tx, context)
    if retention['creation_blocked']:
        fail('ANALYTICS_SNAPSHOT_HOLD_CAPACITY', Conflict)
    selected = request['filters']
    if selected['received_until'] is None:
        selected = {**selected, 'received_until': at}
    report = metrics_for_actor(tx, user, site_id, filters=selected, aggregate_only=True)
    _unchanged(tx, user, context)
    payload, size = rules.snapshot_payload(report)
    row = {**context, 'id': new_id(), 'title': request['title'], 'filters': report['filters'],
           'schema_version': report['schema_version'], 'payload': payload, 'size_bytes': size, 'sequence': sequence,
           'created_at': at, 'expires_at': (rules.instant(at) + timedelta(days=rules.SNAPSHOT_DAYS)).isoformat(),
           'request_key': request['request_key'], 'request_hash': request_hash}
    repository.add_snapshot(tx, row)
    _prune(tx, context, at)
    if context['tenant_id'] is not None:
        tenant_usage.check_retained_capacity(tx, context['tenant_id'], operation='storage_bytes')
    write_audit(tx, user, site_id, 'metrics_snapshot_created', {**_audit_tenant(context), 'snapshot_id': row['id'], 'size_bytes': size,
                'expires_at': row['expires_at'], 'sensitive_fields_included': False})
    return {'snapshot': _view({**row, 'legal_hold': retention['current_tenant_held']}, SNAPSHOT_VIEW), 'replayed': False}


def _read_snapshot(tx, context, ident):
    row = _owned(persistence.analytics_history.snapshot(tx, context['owner_id'], context['site_id'], ident), context)
    if rules.instant(row['expires_at']) <= rules.instant(now()):
        fail('ANALYTICS_SNAPSHOT_EXPIRED', Gone)
    if row['schema_version'] != 2:
        fail('ANALYTICS_SNAPSHOT_SCHEMA_UNSUPPORTED', Unavailable)
    if not isinstance(row['payload'], str) or len(row['payload'].encode('utf-8')) > rules.SNAPSHOT_MAX_BYTES:
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    try:
        report = json.loads(row['payload'])
    except (TypeError, ValueError):
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    if not isinstance(report, dict) or report.get('schema_version') != row['schema_version']:
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    return {'snapshot': _view(row, SNAPSHOT_VIEW), 'report': {key: report[key] for key in rules.SNAPSHOT_FIELDS if key in report}}


def read_snapshot(tx, user, site_id, ident):
    return _read_snapshot(tx, _context(tx, user, site_id), ident)


def snapshot_csv(tx, user, site_id, ident):
    context = _context(tx, user, site_id)
    saved = _read_snapshot(tx, context, ident)
    output = metrics_csv(saved['report'])
    write_audit(tx, user, site_id, 'metrics_snapshot_export', {**_audit_tenant(context), 'snapshot_id': ident, 'sensitive_fields_included': False})
    return output


def delete_snapshot(tx, user, site_id, ident):
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    row = repository.snapshot(tx, user['id'], site_id, ident)
    if row and row['legal_hold']:
        fail('ANALYTICS_SNAPSHOT_LEGAL_HOLD', Conflict)
    if not repository.delete_snapshot(tx, user['id'], site_id, ident):
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)
    write_audit(tx, user, site_id, 'metrics_snapshot_deleted', {**_audit_tenant(context), 'snapshot_id': ident})
    return {'deleted': True}


def create_rule(tx, user, site_id, body):
    request = rules.rule_request(body)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    request_hash = rules.fingerprint(request)
    existing = _replay(repository.rule_by_key(tx, user['id'], site_id, request['request_key']), context, request_hash)
    if existing:
        return {'rule': _view(existing, RULE_VIEW), 'replayed': True}
    _require_new(tx, context, ('reports',))
    if len(repository.rules(tx, user['id'], site_id)) >= rules.RULE_LIMIT:
        fail('ANALYTICS_RULE_LIMIT', Conflict)
    at = now()
    report = metrics_for_actor(tx, user, site_id, filters=rules.rolling_filters(request, at), aggregate_only=True)
    _unchanged(tx, user, context)
    measure = next((item for item in rules.metric_catalog(report) if item['id'] == request['metric_id']), None)
    if measure is None:
        fail('ANALYTICS_METRIC_UNAVAILABLE')
    definition = {key: value for key, value in measure.items() if key not in ('value', 'denominator')}
    row = {**context, **request, 'id': new_id(), 'definition': definition, 'revision': 1,
           'created_at': at, 'updated_at': at, 'last_triggered_at': None, 'last_evaluation': None,
           'request_hash': request_hash}
    repository.add_rule(tx, row)
    write_audit(tx, user, site_id, 'metrics_local_rule_created', {**_audit_tenant(context), 'rule_id': row['id'], 'delivery': 'in_app_only'})
    return {'rule': _view(row, RULE_VIEW), 'replayed': False}


def update_rule(tx, user, site_id, ident, body):
    rules.request_fields(body, ('revision', 'title', 'operator', 'threshold', 'window_hours',
                                'cooldown_minutes', 'minimum_count', 'enabled'), ('revision',))
    revision = rules.integer(body['revision'], 1, 2147483646)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    row = _owned(repository.rule(tx, user['id'], site_id, ident), context)
    if not (set(body) <= {'revision', 'enabled'} and body.get('enabled') is False):
        _require_new(tx, context, ('reports',))
    values = rules.rule_values({**row, **body})
    changes = {**values, 'updated_at': now()}
    if not repository.update_rule(tx, user['id'], site_id, ident, revision, changes):
        fail('ANALYTICS_RULE_CHANGED', Conflict)
    repository.pause_schedule(tx, user['id'], site_id, ident,
                              'rule_disabled' if not values['enabled'] else 'rule_changed', changes['updated_at'])
    write_audit(tx, user, site_id, 'metrics_local_rule_updated', {**_audit_tenant(context), 'rule_id': ident, 'revision': revision + 1})
    return {'rule': _view({**row, **changes, 'revision': revision + 1}, RULE_VIEW)}


def delete_rule(tx, user, site_id, ident, body):
    rules.request_fields(body, ('revision',), ('revision',))
    revision = rules.integer(body['revision'], 1, 2147483646)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    if repository.rule(tx, user['id'], site_id, ident) is None:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)
    if not repository.delete_rule(tx, user['id'], site_id, ident, revision):
        fail('ANALYTICS_RULE_CHANGED', Conflict)
    repository.remove_schedule(tx, user['id'], site_id, ident)
    write_audit(tx, user, site_id, 'metrics_local_rule_deleted', {**_audit_tenant(context), 'rule_id': ident})
    return {'deleted': True}


def evaluate_rule(tx, user, site_id, ident):
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    sequence = repository.lock(tx, user['id'], site_id)
    row = _owned(repository.rule(tx, user['id'], site_id, ident), context)
    return _evaluate_locked(tx, user, context, row, sequence, now())


def _evaluate_locked(tx, user, context, row, sequence, at, *, evaluation_mode='explicit_request'):
    """Single evaluator for manual and consented periodic execution under one lock."""
    repository = persistence.analytics_history
    site_id, ident, measure = context['site_id'], row['id'], None
    if row['enabled']:
        _require_new(tx, context, ('reports',))
        report = metrics_for_actor(tx, user, site_id, filters=rules.rolling_filters(row, at), aggregate_only=True)
        _unchanged(tx, user, context)
        measure = next((item for item in rules.metric_catalog(report) if item['id'] == row['metric_id']), None)
    evaluation = rules.evaluate(row, measure, at)
    evaluation['evaluation_mode'] = evaluation_mode
    changes = {'last_evaluation': evaluation, 'updated_at': at}
    if evaluation['status'] == 'triggered':
        changes['last_triggered_at'] = at
    if row['revision'] >= 2147483647 or not repository.update_rule(tx, user['id'], site_id, ident, row['revision'], changes):
        fail('ANALYTICS_RULE_CHANGED', Conflict)
    if evaluation['status'] == 'triggered':
        repository.add_event(tx, {**context, 'id': new_id(), 'rule_id': ident, 'title': row['title'], 'sequence': sequence,
                                'definition': {**row['definition'], 'operator': row['operator'], 'threshold': row['threshold']},
                                'evaluation': evaluation, 'created_at': at})
    _prune(tx, context, at)
    write_audit(tx, user, site_id, 'metrics_local_rule_evaluated', {**_audit_tenant(context), 'rule_id': ident, 'status': evaluation['status'], 'delivery': 'in_app_only'})
    return {'rule': _view({**row, **changes, 'revision': row['revision'] + 1}, RULE_VIEW), 'evaluation': evaluation}
