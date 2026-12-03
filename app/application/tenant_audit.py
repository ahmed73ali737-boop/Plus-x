"""Current owners may inspect an explicitly scoped, bounded metadata view."""
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain import tenant_audit as rules


def activity(tx, user, tenant_id, limit, action=None, actor_id=None, before_at=None, before_id=None):
    require_tenant_owner(tx, user, tenant_id)
    rules.filters(action, before_at, before_id)
    rows = persistence.audit.tenant_activity(tx, tenant_id, tuple(rules.DETAILS), limit + 1,
                                           action, actor_id, before_at, before_id)
    page = rows[:limit]
    return {'events': [dict(id=r['id'], actor_id=r['user_id'], action=r['action'], at=r['at'],
                            details=rules.safe_details(r['action'], r['details'])) for r in page],
            'next_cursor': {'before_at':page[-1]['at'], 'before_id':page[-1]['id']}
            if len(rows) > limit else None}
