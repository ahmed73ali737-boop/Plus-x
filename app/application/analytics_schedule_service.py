"""Owner-consented local schedules, without a daemon or implicit job activation."""
from app.application import analytics_history_service as history
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain import Conflict, Forbidden, NotFound, fail, now
from app.domain import analytics_history as reports
from app.domain import analytics_schedule as rules


def fresh_owner(tx, owner_id):
    user = persistence.identity.user(tx, owner_id, for_update=True)
    if user is None or not user.get('active'):
        fail('ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE', Forbidden)
    return user


def _reply(schedule, context, at, replayed):
    public = rules.view(schedule, at) if schedule['scope_hash'] == context['scope_hash'] else {
        'revision': schedule['revision'], 'state': schedule['state'], 'status': schedule['state'], 'next_due_at': None}
    return {'schedule': public, 'replayed': replayed}


def change(tx, user, site_id, rule_id, body):
    request = rules.request(body)
    actor = fresh_owner(tx, user['id'])
    context = history._context(tx, actor, site_id)
    repository = persistence.analytics_history
    repository.lock(tx, actor['id'], site_id)
    rule = repository.rule(tx, actor['id'], site_id, rule_id)
    if rule is None:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)
    saved = repository.schedule(tx, actor['id'], site_id, rule_id)
    digest, at = reports.fingerprint(request), now()
    if request['mode'] == 'enable':
        history._owned(rule, context)
        if actor.get('must_change_password'):
            fail('ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE', Forbidden)
        credential = rules.credential_hash(actor)
    if saved and saved['request_key'] == request['request_key']:
        if saved['request_hash'] != digest:
            fail('ANALYTICS_REQUEST_KEY_REUSED', Conflict)
        if request['mode'] == 'enable' and saved['credential_hash'] != credential:
            fail('ANALYTICS_SCHEDULE_RECONFIRM_REQUIRED', Conflict)
        return _reply(saved, context, at, True)
    if (saved['revision'] if saved else 0) != request['revision']:
        fail('ANALYTICS_SCHEDULE_CHANGED', Conflict)
    changes = {'updated_at': at, 'request_key': request['request_key'], 'request_hash': digest}
    if request['mode'] == 'enable':
        history._require_new(tx, context, ('reports',))
        if not rule['enabled']:
            fail('ANALYTICS_SCHEDULE_RULE_DISABLED', Conflict)
        if rule['revision'] != request['rule_revision']:
            fail('ANALYTICS_RULE_CHANGED', Conflict)
        changes.update(scope_hash=context['scope_hash'], tenant_id=context['tenant_id'],
            definition_hash=rules.definition_hash(rule), credential_hash=credential,
            interval_minutes=request['interval_minutes'], state='active', consent_version=rules.CONSENT_VERSION,
            consented_at=at, consented_rule_revision=rule['revision'],
            next_due_at=rules.next_due(at, request['interval_minutes']), last_error_code=None)
    else:
        if saved is None:
            fail('ANALYTICS_SCHEDULE_NOT_FOUND', NotFound)
        changes.update(state='paused' if request['mode'] == 'pause' else 'cancelled', next_due_at=None,
                       last_error_code=None)
    if saved:
        if not repository.update_schedule(tx, actor['id'], site_id, rule_id, saved['revision'], changes):
            fail('ANALYTICS_SCHEDULE_CHANGED', Conflict)
        row = {**saved, **changes, 'revision': saved['revision'] + 1}
    else:
        row = {**changes, 'rule_id': rule_id, 'owner_id': actor['id'], 'site_id': site_id, 'revision': 1,
               'last_due_at': None, 'last_attempted_at': None, 'last_evaluated_at': None,
               'last_outcome': None, 'skipped_intervals': 0}
        repository.add_schedule(tx, row)
    write_audit(tx, actor, site_id, 'metrics_local_schedule_changed', {**history._audit_tenant(context),
        'rule_id': rule_id, 'revision': row['revision'], 'mode': request['mode']})
    return _reply(row, context, at, False)
