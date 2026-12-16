"""Reauthorized history and the shared evaluator for explicit local alert actions."""
from __future__ import annotations

from datetime import timedelta

from app.application.access import require_read_scope, resource_tenant
from app.application.audit_service import write_audit
from app.application.metrics_service import _source_sites, metrics_for_actor
from app.application.ports import persistence
from app.application import tenant_usage
from app.application.tenant_billing import require_resource_feature
from app.domain import analytics_policy as policy, now
from app.domain import analytics_history as rules
from app.domain import analytics_schedule as timing
from app.domain import analytics_review as review
from app.domain import analytics_evidence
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
    policy.require_memberships(stamps)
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
    policy.require_same_scope(_context(tx, user, context['site_id']), context)


def _require_new(tx, context, operations):
    """New-use gates do not block reading or removing existing local history."""
    site = persistence.sites.get(tx, context['site_id'])
    require_resource_feature(tx, site['kind'], site['id'], 'reports')
    if context['tenant_id'] is not None:
        from app.application.unsubscribed_policy import require_new
        for operation in operations:
            require_new(tx, context['tenant_id'], operation)


def _prune(tx, context, at):
    cutoff = (rules.instant(at) - timedelta(days=rules.EVENT_DAYS)).isoformat()
    persistence.analytics_history.prune(tx, context['owner_id'], context['site_id'], at, cutoff,
                                         rules.SNAPSHOT_LIMIT, rules.EVENT_LIMIT)


def _retention(tx, context):
    state = persistence.analytics_history.snapshot_retention(tx, context['owner_id'], context['site_id'], context['tenant_id'])
    return policy.snapshot_retention(state)


HANDOFF_LEASE = timedelta(minutes=5)


def _configured_for(adapter, site_id, owner_id):
    if adapter is None:
        return False
    scoped = getattr(adapter, 'configured_for', None)
    return scoped is None or scoped(site_id, owner_id) is True


def _receipt(row, at):
    state = row.get('handoff_state')
    if not state:
        return {}
    started = rules.instant(row['handoff_at'])
    eligible = started + HANDOFF_LEASE if state == 'sending' else started
    expires = rules.instant(row['created_at']) + timedelta(days=rules.EVENT_DAYS)
    # This is the current claim only. Retention and permissions are rechecked on every POST.
    retry_at = eligible if state != 'accepted' and eligible <= expires else None
    return {'handoff': {'status': state, 'attempt': row['attempt'], 'updated_at': row['handoff_at'],
                        'retry_at': retry_at.isoformat() if retry_at else None,
                        'retry_due': bool(retry_at and eligible <= rules.instant(at) <= expires)}}


def _visible_events(tx, context, at):
    cutoff = (rules.instant(at) - timedelta(days=rules.EVENT_DAYS)).isoformat()
    events = persistence.analytics_history.events(tx, context['owner_id'], context['site_id'],
                                                 context['scope_hash'], cutoff, rules.EVENT_LIMIT)
    rows = []
    for row in events:
        handoff = _receipt(row, at)
        rows.append({**_view(row, ('id', 'rule_id', 'title', 'definition', 'evaluation', 'created_at')),
                     'review': review.view(row, at), **handoff, **analytics_evidence.evidence(row, handoff, at)})
    return rows


def events_csv(tx, user, site_id, query):
    filters = analytics_evidence.selectors(query)
    context = _context(tx, user, site_id)
    _require_new(tx, context, ['reports'])
    persistence.analytics_history.lock(tx, context['owner_id'], site_id)
    at = now()
    output, count = analytics_evidence.export_events(_visible_events(tx, context, at), at, filters)
    _unchanged(tx, user, context)
    write_audit(tx, user, site_id, 'metrics_local_events_export',
                {**_audit_tenant(context), 'rows': count})
    return output


def history_for_actor(tx, user, site_id, adapter=None):
    context, at = _context(tx, user, site_id), now()
    repository = persistence.analytics_history
    owner = context['owner_id']
    repository.lock(tx, owner, site_id)
    _prune(tx, context, at)
    saved_rules = repository.rules(tx, owner, site_id)
    schedules = repository.schedules(tx, owner, site_id)
    visible = [{**_view(row, RULE_VIEW), 'schedule': timing.view(schedules.get(row['id']), at)}
               for row in saved_rules if row['scope_hash'] == context['scope_hash']]
    # Only sum the rows already visible to this actor and scope. Old grants,
    # expired held rows and other owners must not be exposed via aggregates.
    snapshots = repository.snapshots(tx, owner, site_id, context['scope_hash'], at, rules.SNAPSHOT_LIMIT)
    unmapped = [row for row in snapshots if row['unmapped']]
    return {'snapshots': snapshots,
            'visible_storage': {'bytes': sum(row['size_bytes'] for row in snapshots),
                                'unmapped_count': len(unmapped),
                                'unmapped_bytes': sum(row['size_bytes'] for row in unmapped)},
            'rules': visible, 'schedule_monitor': timing.monitor(visible, at),
            # Only opaque IDs/revisions of the actor's own old rules are exposed
            # so the owner can delete unusable rules without reading old data.
            'unavailable_rules': [{**_view(row, ('id', 'revision')),
                'schedule_revision': schedules[row['id']]['revision'] if row['id'] in schedules else None}
                for row in saved_rules if row['scope_hash'] != context['scope_hash']],
            'events': _visible_events(tx, context, at),
            'limits': {'snapshot_count': rules.SNAPSHOT_LIMIT, 'snapshot_days': rules.SNAPSHOT_DAYS,
                       'snapshot_max_bytes': rules.SNAPSHOT_MAX_BYTES, 'rule_count': rules.RULE_LIMIT,
                       'snooze_min': review.MIN_MINUTES, 'snooze_max': review.MAX_MINUTES,
                       'event_count': rules.EVENT_LIMIT, 'event_days': rules.EVENT_DAYS,
                       'schedule_interval_min': timing.MIN_INTERVAL_MINUTES,
                       'schedule_interval_max': timing.MAX_INTERVAL_MINUTES,
                       'schedule_batch_max': timing.MAX_BATCH},
            'retention': 'expire_after_30_days_and_evict_oldest_beyond_20_unless_legal_hold',
            'snapshot_retention': _retention(tx, context),
            'evaluation_mode': 'manual_or_explicit_opt_in_one_shot', 'schedule_consent_version': timing.CONSENT_VERSION,
            'handoff_configured': _configured_for(adapter, site_id, owner),
            'receipt_sync': _configured_for(adapter, site_id, owner) and callable(getattr(adapter,'confirmed',None)),
            'schedule_execution': 'operator_one_shot_only', 'delivery': 'in_app_only', 'generated_at': at}


def create_snapshot(tx, user, site_id, body):
    request = rules.snapshot_request(body)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    sequence = repository.lock(tx, user['id'], site_id)
    request_hash = rules.fingerprint(request)
    existing = policy.replay(repository.snapshot_by_key(tx, user['id'], site_id, request['request_key']), context, request_hash)
    at = now()
    if existing:
        policy.require_snapshot_current(existing, at)
        return {'snapshot': _view(existing, SNAPSHOT_VIEW), 'replayed': True}
    _require_new(tx, context, ('export_jobs', 'storage_bytes'))
    _prune(tx, context, at)
    retention = _retention(tx, context)
    policy.require_capacity(retention)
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
        tenant_usage.check_retained_capacity(tx, context['tenant_id'], operation='storage_bytes', category='analytics_snapshots')
    write_audit(tx, user, site_id, 'metrics_snapshot_created', {**_audit_tenant(context), 'snapshot_id': row['id'], 'size_bytes': size,
                'expires_at': row['expires_at'], 'sensitive_fields_included': False})
    return {'snapshot': _view({**row, 'legal_hold': retention['current_tenant_held']}, SNAPSHOT_VIEW), 'replayed': False}


def _read_snapshot(tx, context, ident):
    row = policy.owned(persistence.analytics_history.snapshot(tx, context['owner_id'], context['site_id'], ident), context)
    return {'snapshot': _view(row, SNAPSHOT_VIEW), 'report': policy.snapshot_report(row, now())}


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
    policy.require_deletable(row)
    policy.require_removed(repository.delete_snapshot(tx, user['id'], site_id, ident))
    write_audit(tx, user, site_id, 'metrics_snapshot_deleted', {**_audit_tenant(context), 'snapshot_id': ident})
    return {'deleted': True}


def create_rule(tx, user, site_id, body):
    request = rules.rule_request(body)
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    request_hash = rules.fingerprint(request)
    existing = policy.replay(repository.rule_by_key(tx, user['id'], site_id, request['request_key']), context, request_hash)
    if existing:
        return {'rule': _view(existing, RULE_VIEW), 'replayed': True}
    _require_new(tx, context, ('reports',))
    policy.require_rule_capacity(repository.rules(tx, user['id'], site_id))
    at = now()
    report = metrics_for_actor(tx, user, site_id, filters=rules.rolling_filters(request, at), aggregate_only=True)
    _unchanged(tx, user, context)
    definition = policy.metric_definition(report, request['metric_id'])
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
    row = policy.owned(repository.rule(tx, user['id'], site_id, ident), context)
    if not (set(body) <= {'revision', 'enabled'} and body.get('enabled') is False):
        _require_new(tx, context, ('reports',))
    values = rules.rule_values({**row, **body})
    changes = {**values, 'updated_at': now()}
    policy.require_rule_write(repository.update_rule(tx, user['id'], site_id, ident, revision, changes))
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
    policy.require_item(repository.rule(tx, user['id'], site_id, ident))
    policy.require_rule_write(repository.delete_rule(tx, user['id'], site_id, ident, revision))
    repository.remove_schedule(tx, user['id'], site_id, ident)
    write_audit(tx, user, site_id, 'metrics_local_rule_deleted', {**_audit_tenant(context), 'rule_id': ident})
    return {'deleted': True}


def evaluate_rule(tx, user, site_id, ident):
    context = _context(tx, user, site_id)
    repository = persistence.analytics_history
    sequence = repository.lock(tx, user['id'], site_id)
    row = policy.owned(repository.rule(tx, user['id'], site_id, ident), context)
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
    policy.require_incrementable(row)
    policy.require_rule_write(repository.update_rule(tx, user['id'], site_id, ident, row['revision'], changes))
    if evaluation['status'] == 'triggered':
        repository.add_event(tx, {**context, 'id': new_id(), 'rule_id': ident, 'title': row['title'], 'sequence': sequence,
                                'definition': {**row['definition'], 'operator': row['operator'], 'threshold': row['threshold']},
                                'evaluation': evaluation, 'created_at': at})
    _prune(tx, context, at)
    write_audit(tx, user, site_id, 'metrics_local_rule_evaluated', {**_audit_tenant(context), 'rule_id': ident, 'status': evaluation['status'], 'delivery': 'in_app_only'})
    return {'rule': _view({**row, **changes, 'revision': row['revision'] + 1}, RULE_VIEW), 'evaluation': evaluation}


def authorize_delivery(tx, user, site_id, ident, body):
    """Resolve exactly one still-visible aggregate event at the time of handoff."""
    rules.delivery_consent(body)
    context = _context(tx, user, site_id)
    _require_new(tx, context, ['reports'])
    repository = persistence.analytics_history
    repository.lock(tx, user['id'], site_id)
    cutoff = (rules.instant(now()) - timedelta(days=rules.EVENT_DAYS)).isoformat()
    candidates = repository.events(tx, user['id'], site_id, context['scope_hash'], cutoff, rules.EVENT_LIMIT)
    rules.require_visible_event(candidates, ident)
    write_audit(tx, user, site_id, 'metrics_alert_delivery_requested',
                {**_audit_tenant(context), 'event_id': ident})
    return dict(event_id=ident, owner_id=user['id'], site_id=site_id, kind='rule_trigger_v1')


def handoff(envelope, adapter):
    """No destination or callback comes from a browser. Adapter must deduplicate by event."""
    if adapter is None:
        return {'status': 'unconfigured'}
    try:
        accepted = adapter.deliver(dict(envelope), idempotency_key='metrics:' + envelope['event_id'])
    except Exception:
        accepted = False
    return {'status': 'accepted' if accepted is True else 'retry_required'}


def review_event(tx, user, site_id, ident, body):
    context = _context(tx, user, site_id)
    owner, repository = context['owner_id'], persistence.analytics_history
    repository.lock(tx, owner, site_id)
    at = now()
    _prune(tx, context, at)
    cutoff = (rules.instant(at) - timedelta(days=rules.EVENT_DAYS)).isoformat()
    visible = repository.events(tx, owner, site_id, context['scope_hash'], cutoff, rules.EVENT_LIMIT)
    row = policy.owned(next((event for event in visible if event['id']==ident), None), context)
    changes = review.change(row, body, at)
    _unchanged(tx, user, context)
    if changes:
        review.require_write(repository.update_review(tx, owner, site_id, ident, context['scope_hash'],
                                                    row['review_revision'], changes))
        write_audit(tx, user, site_id, 'metrics_local_event_reviewed',
                    {**_audit_tenant(context), 'revision': changes['review_revision']})
    return {'review': review.view({**row, **(changes or {})}, at), 'changed': bool(changes)}


def prepare_handoff(tx, user, site_id, ident, body, adapter):
    envelope = authorize_delivery(tx, user, site_id, ident, body)
    if not _configured_for(adapter, site_id, envelope['owner_id']):
        return envelope, 'unconfigured', None
    at = rules.instant(now())
    status, attempt = persistence.analytics_history.reserve_handoff(
        tx, ident, at.isoformat(), (at - HANDOFF_LEASE).isoformat())
    return envelope, status, attempt


def dispatch_handoff(engine, adapter, envelope, status, attempt):
    if attempt is None:
        return dict(status=status, replayed=status == 'accepted')
    result = handoff(envelope, adapter)
    with persistence.transactions.write(engine) as tx:
        saved = persistence.analytics_history.finish_handoff(
            tx, envelope['event_id'], attempt, result['status'], rules.instant(now()).isoformat())
    return dict(status=result['status'] if saved else 'superseded', replayed=False)
