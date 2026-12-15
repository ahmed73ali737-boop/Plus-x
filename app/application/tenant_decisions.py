"""Tenant-owned, append-only controls with replay across later revisions."""
import json

from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain.tenant_billing import check
from app.domain.tenant_closure import require_open
from app.domain.tenant_decisions import validate
from app.domain.tenants import require_active
from app.domain.values import now


def view(row):
    return dict(revision=row['revision'], created_at=row['created_at'], values=json.loads(row['snapshot']))


def history(tx, user, tid, area, before):
    require_tenant_owner(tx, user, tid, lock=True)
    rows = persistence.tenant_service_settings.policy_page(tx, tid, area, before)
    return dict(items=[view(r) for r in rows[:10]], next_before=rows[9]['revision'] if len(rows)>10 else None)


def current(tx, tid, area):
    rows = persistence.tenant_service_settings.policy_page(tx, tid, area, None)
    return view(rows[0]) if rows else None


def active(tx, tid, area):
    policy = current(tx, tid, area)
    return policy if policy and policy['values'] else None


def save(tx, user, tid, area, body):
    persistence.billing_party.lock_users(tx, [user['id']])
    tenant = require_tenant_owner(tx, user, tid, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tid))
    store = persistence.tenant_service_settings
    validate(area, body['values'])
    key = body['request_key']
    revision = body['revision'] + 1
    previous = store.policy_receipt(tx, tid, key)
    if previous:
        check(previous['actor_id'] == user['id'] and previous['area'] == area and
              previous['revision'] == revision and view(previous)['values'] == body['values'], 'DECISION_STALE')
        return dict(item=view(previous), replayed=True)
    latest = current(tx, tid, area)
    check((latest['revision'] if latest else 0) == body['revision'], 'DECISION_STALE')
    row = dict(tenant_id=tid, area=area, revision=revision, actor_id=user['id'], request_key=key,
               created_at=now(), snapshot=json.dumps(body['values'], sort_keys=True))
    check(store.append_policy(tx, row), 'DECISION_STALE')
    write_audit(tx, user, None, 'tenant_decision_policy_saved', dict(tenant_id=tid, revision=revision))
    return dict(item=view(row), replayed=False)
