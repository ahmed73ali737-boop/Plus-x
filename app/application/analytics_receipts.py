"""Reconcile existing local artifacts outside database locks. Never dispatch or retry."""
from datetime import timedelta
from app.application import analytics_history_service as history
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain import analytics_history as rules, analytics_policy as policy, now


def candidates(tx, uid, site, *, lock=False):
    actor = persistence.identity.user(tx, uid, for_update=lock)
    policy.require_owner(actor, enabling=True)
    context = history._context(tx, actor, site)
    store = persistence.analytics_history
    if lock:
        store.lock(tx, uid, site)
    at = now()
    cutoff = (rules.instant(at)-timedelta(days=rules.EVENT_DAYS)).isoformat()
    rows = store.events(tx, uid, site, context['scope_hash'], cutoff, rules.EVENT_LIMIT)
    due = {row['id']:(row['attempt'], row['handoff_state']) for row in rows
           if history._receipt(row, at).get('handoff',{}).get('retry_due')}
    return context, due


def reconcile(engine, adapter, uid, site, *, execute=False):
    with persistence.transactions.read(engine) as tx:
        original, due = candidates(tx,uid,site)
    configured = (history._configured_for(adapter,site,uid) and callable(getattr(adapter,'confirmed',None)))
    result = dict(configured=configured, eligible=len(due), matched=0, accepted=0, failed=0,
                  superseded=0, dry_run=not execute, sent=0)
    if not configured:
        return result
    matched = {}
    for ident, expected in due.items():
        try:
            if adapter.confirmed(site,uid,ident) is True:
                matched[ident] = expected
        except (OSError, ValueError, RuntimeError):
            result['failed'] += 1
    result['matched'] = len(matched)
    if not execute or not matched:
        return result
    with persistence.transactions.write(engine) as tx:
        current, active = candidates(tx,uid,site,lock=True)
        policy.require_same_scope(current, original)
        at = now()
        for ident, expected in matched.items():
            if active.get(ident) == expected and persistence.analytics_history.confirm_handoff(
                    tx,ident,*expected,at):
                write_audit(tx,{'id':uid},site,'metrics_local_receipt_matched',
                            {**history._audit_tenant(current),'event_id':ident})
                result['accepted'] += 1
            else:
                result['superseded'] += 1
    return result
