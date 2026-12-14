"""Navigation preference rules. Preferences never authorize tenant access."""
from app.domain.errors import Conflict, fail


def preference(body):
    if set(body) - {'tenant_id', 'revision'}:
        fail('TENANT_CONTEXT_INVALID')
    expected = body.get('revision')
    ident = body.get('tenant_id')
    if type(expected) is not int or not 0 <= expected < 2147483647:
        fail('TENANT_CONTEXT_REVISION_INVALID')
    if ident is not None and (not isinstance(ident, str) or not ident or len(ident) > 64):
        fail('TENANT_CONTEXT_INVALID')
    return ident, expected


def require_active_membership(stamp):
    if not stamp:
        fail('TENANT_CONTEXT_UNAVAILABLE')


def require_saved(saved):
    if not saved:
        fail('TENANT_CONTEXT_CHANGED', Conflict)
