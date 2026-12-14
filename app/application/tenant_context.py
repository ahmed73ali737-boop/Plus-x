"""Account navigation preference. Never consulted by any authorization decision."""
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member
from app.domain import Conflict, fail, now
from app.domain.tenants import require_active


def current(tx, user):
    row = persistence.tenant_context.get(tx, user['id'])
    result = {'tenant': None, 'revision': row['revision'] if row else 0,
              'preference_only': True, 'unavailable': False}
    if not row or not row['tenant_id']:
        return result
    scope = persistence.tenants.scope(tx, user['id'], row['tenant_id'])
    if (not scope or scope[0]['state'] != 'active'
            or persistence.tenants.membership_stamp(tx, row['tenant_id'], user['id']) != row['membership_stamp']):
        return {**result, 'unavailable': True}
    return {**result, 'tenant': dict(scope[0])}


def choose(tx, user, body):
    if set(body) - {'tenant_id', 'revision'}:
        fail('TENANT_CONTEXT_INVALID')
    expected = body.get('revision')
    ident = body.get('tenant_id')
    if type(expected) is not int or not 0 <= expected < 2147483647:
        fail('TENANT_CONTEXT_REVISION_INVALID')
    if ident is not None and (not isinstance(ident, str) or not ident or len(ident) > 64):
        fail('TENANT_CONTEXT_INVALID')
    stamp = None
    if ident:
        # Removal, rejoin and ownership transfer serialize on this existing lock.
        require_active(require_tenant_member(tx, user, ident, lock=True))
        stamp = persistence.tenants.membership_stamp(tx, ident, user['id'])
        if not stamp:
            fail('TENANT_CONTEXT_UNAVAILABLE')
    old = persistence.tenant_context.get(tx, user['id'])
    if old and old['tenant_id'] == ident and old['membership_stamp'] == stamp:
        return current(tx, user)
    if not persistence.tenant_context.save(tx, user['id'], expected,
        {'tenant_id': ident, 'membership_stamp': stamp, 'changed_at': now()}):
        fail('TENANT_CONTEXT_CHANGED', Conflict)
    write_audit(tx, user, None, 'tenant_context_selected', {'tenant_id': ident, 'preference_only': True})
    return current(tx, user)
