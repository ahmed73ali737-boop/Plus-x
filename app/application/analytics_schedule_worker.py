"""One bounded local pass; metrics, cooldown, event and due advancement commit together."""
from app.application import analytics_history_service as history
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain import DomainError, analytics_policy as policy, now
from app.domain import analytics_schedule as rules
from app.domain.analytics_history import instant


def _recorded_locks(tx, hint):
    tenants = set(persistence.analytics_history.snapshot_tenant_ids(tx, hint['owner_id'], hint['site_id']))
    if hint['tenant_id']:
        tenants.add(hint['tenant_id'])
    for tenant_id in sorted(tenants):
        persistence.tenants.lock_owner(tx, tenant_id)


def _stop(tx, actor, row, at, state, code):
    changes = {'state': state, 'next_due_at': None, 'last_attempted_at': at,
               'updated_at': at, 'last_error_code': code}
    updated = persistence.analytics_history.update_schedule(tx, row['owner_id'], row['site_id'],
                                                            row['rule_id'], row['revision'], changes)
    policy.require_schedule_write(updated, worker=True)
    write_audit(tx, actor, row['site_id'], 'metrics_local_schedule_stopped', {
        **history._audit_tenant(row), 'rule_id': row['rule_id'], 'revision': row['revision'] + 1,
        'state': state, 'reason': code})
    return {'code': code, 'result': 'failed' if state == 'error' else 'blocked'}


def _execute(tx, hint):
    repository, at = persistence.analytics_history, now()
    # Identity comes first, matching revocation and password-change lock order.
    actor = persistence.identity.user(tx, hint['owner_id'], for_update=True)
    context, unavailable = None, None
    if actor is None or not actor.get('active') or actor.get('must_change_password'):
        unavailable = 'owner_unavailable'
    else:
        try:
            context = history._context(tx, actor, hint['site_id'])
        except DomainError:
            unavailable = 'authority_unavailable'
    if context is None:
        _recorded_locks(tx, hint)
    sequence = repository.lock(tx, hint['owner_id'], hint['site_id'])
    saved = repository.schedule(tx, hint['owner_id'], hint['site_id'], hint['rule_id'])
    if not rules.unchanged_hint(saved, hint, at):
        return {'code': 'changed_or_not_due', 'result': 'skipped'}
    if unavailable:
        return _stop(tx, actor, saved, at, 'blocked', unavailable)
    rule = repository.rule(tx, hint['owner_id'], hint['site_id'], hint['rule_id'])
    if rule is None:
        return _stop(tx, actor, saved, at, 'cancelled', 'rule_unavailable')
    if saved['scope_hash'] != context['scope_hash'] or rule['scope_hash'] != context['scope_hash']:
        return _stop(tx, actor, saved, at, 'blocked', 'authority_changed')
    if saved['consent_version'] != rules.CONSENT_VERSION:
        return _stop(tx, actor, saved, at, 'blocked', 'consent_changed')
    try:
        credentials = rules.credential_hash(actor)
    except DomainError:
        return _stop(tx, actor, saved, at, 'blocked', 'owner_unavailable')
    if saved['credential_hash'] != credentials:
        return _stop(tx, actor, saved, at, 'blocked', 'owner_credentials_changed')
    if not rule['enabled'] or saved['definition_hash'] != rules.definition_hash(rule):
        return _stop(tx, actor, saved, at, 'paused', 'rule_disabled' if not rule['enabled'] else 'rule_changed')
    try:
        # Any failed evaluation rolls back its event/cooldown/pruning/audit writes
        # before persisting a fixed non-retrying error state in the outer transaction.
        with persistence.transactions.savepoint(tx):
            outcome = history._evaluate_locked(tx, actor, context, rule, sequence, at,
                                               evaluation_mode='periodic_local_opt_in')
            completed_at = max(instant(now()), instant(at)).isoformat()
            changes = rules.advance(saved, completed_at, outcome['evaluation']['status'])
            changes.update(last_attempted_at=at, last_evaluated_at=outcome['evaluation']['at'])
            updated = repository.update_schedule(tx, actor['id'], hint['site_id'], hint['rule_id'], saved['revision'], changes)
            policy.require_schedule_write(updated, worker=True)
            write_audit(tx, actor, hint['site_id'], 'metrics_local_schedule_evaluated', {
                **history._audit_tenant(context), 'rule_id': hint['rule_id'], 'revision': saved['revision'] + 1,
                'status': outcome['evaluation']['status']})
        return {'code': outcome['evaluation']['status'], 'result': 'evaluated',
                'triggered': outcome['evaluation']['status'] == 'triggered'}
    except DomainError:
        return _stop(tx, actor, saved, at, 'blocked', 'evaluation_admission_blocked')
    except Exception:
        return _stop(tx, actor, saved, at, 'error', 'evaluation_failed')


def run_batch(engine, *, limit=25, dry_run=True):
    policy.require_batch(limit, dry_run)
    return _page(engine, now(), None, limit, dry_run)[0]


def _page(engine, at, after, limit, dry_run):
    with persistence.transactions.read(engine) as tx:
        window = persistence.analytics_history.due_schedules(tx, at, limit + 1, after)
    candidates = window[:limit]
    result = {'dry_run': dry_run, 'selected': len(candidates), 'evaluated': 0, 'triggered': 0,
              'blocked': 0, 'failed': 0, 'skipped': 0, 'outcomes': [],
              'observed_at': at, 'more_due_possible': len(window) > limit,
              'oldest_due_lag_seconds': rules.lag_seconds(candidates[0]['next_due_at'], at) if candidates else None,
              'delivery': 'in_app_only',
              'execution': 'bounded_one_shot_only'}
    for hint in candidates:
        diagnostic = {'rule_id': hint['rule_id'], 'site_id': hint['site_id']}
        if dry_run:
            result['outcomes'].append({**diagnostic, 'code': 'due_unverified'})
            continue
        try:
            with persistence.transactions.write(engine) as tx:
                outcome = _execute(tx, hint)
            # Commit must succeed before any effects are reported to the operator.
            result[outcome['result']] += 1
            result['triggered'] += int(outcome.get('triggered', False))
            result['outcomes'].append({**diagnostic, 'code': outcome['code']})
        except Exception:
            # A database/commit failure may not be persistable. No exception text,
            # payload, actor label or metric value crosses the CLI boundary.
            result['failed'] += 1
            result['outcomes'].append({**diagnostic, 'code': 'storage_failed'})
    cursor = (candidates[-1]['next_due_at'],candidates[-1]['rule_id']) if candidates else None
    return result, cursor


def run_window(engine, *, limit=25, pages=1, dry_run=True):
    # Fixed cutoff and strictly increasing key. A failed write cannot monopolize
    # this run. Only the per-rule committed next_due_at survives a restart.
    policy.require_batch(limit, dry_run)
    if type(pages) is not int or not 1 <= pages <= 100:
        raise ValueError('Invalid page count')
    at, after = now(), None
    total = dict(observed_at=at, dry_run=dry_run, delivery='in_app_only', execution='bounded_window',
                 pages=0, oldest_due_lag_seconds=None, more_due_possible=False,
                 selected=0, evaluated=0, triggered=0, blocked=0, failed=0, skipped=0)
    for _ in range(pages):
        page, cursor = _page(engine,at,after,limit,dry_run)
        if not total['pages']:
            total['oldest_due_lag_seconds'] = page['oldest_due_lag_seconds']
        total['pages'] += 1
        for key in ('selected','evaluated','triggered','blocked','failed','skipped'):
            total[key] += page[key]
        total['more_due_possible'] = page['more_due_possible']
        if not page['more_due_possible']:
            break
        if cursor is None or cursor == after:
            raise RuntimeError('Non-advancing schedule selection')
        after = cursor
    total['review_required'] = bool(total['failed'] or total['blocked'])
    return total
