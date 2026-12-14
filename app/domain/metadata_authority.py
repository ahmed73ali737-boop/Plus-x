"""Pure authority, session and new-work eligibility rules for metadata."""
import hmac

from app.domain.errors import Conflict, Forbidden, NotFound, Unauthenticated, fail
from app.domain import metadata_values as values
from app.domain.metadata_definitions import roles_allow
from app.domain.tenant_billing import access_contract

MAX_LOCKED_ACTORS = 256


def session_actor(user, session):
    if (not user or not session or not isinstance(session.get('token_hash'), str)
            or not isinstance(session.get('csrf'), str)):
        fail('LOGIN_REQUIRED', Unauthenticated)
    return {**user, '_metadata_session': {'token_hash': session['token_hash'], 'csrf': session['csrf']}}


def identity_set(user, write, actor_ids):
    if type(write) is not bool or not isinstance(user, dict) or not user.get('id'):
        fail('METADATA_CONTEXT_INVALID')
    if not isinstance(actor_ids, (list, tuple, set, frozenset)) or len(actor_ids) > MAX_LOCKED_ACTORS:
        fail('METADATA_AUTHORITY_LIMIT')
    identities = sorted({values.identifier(user['id']), *(values.identifier(ident) for ident in actor_ids)})
    if len(identities) > MAX_LOCKED_ACTORS:
        fail('METADATA_AUTHORITY_LIMIT')
    return identities


def require_current_actor(user, actor):
    if not actor or not actor.get('active'):
        fail('LOGIN_REQUIRED', Unauthenticated)
    if ('password_hash' in user and actor.get('password_hash') != user['password_hash']
            or actor.get('must_change_password')):
        fail('METADATA_ACCOUNT_CHANGED', Unauthenticated)


def require_session(actor, locator, session, at):
    if (not session or session['user_id'] != actor['id'] or session['expires_at'] <= at
            or not hmac.compare_digest(session['csrf'], locator['csrf'])):
        fail('LOGIN_REQUIRED', Unauthenticated)


def require_tenant_scope(actor, ownership, facts, tenant_rows):
    if ownership is None or not facts.get(actor['id'], {}).get('membership_stamp') or not tenant_rows:
        fail('METADATA_TENANT_UNAVAILABLE', NotFound)


def principal(ctx, actor_id):
    actor_id = values.identifier(actor_id)
    if actor_id not in ctx['_locked_actor_ids']:
        fail('METADATA_AUTHORITY_CHANGED', Conflict)
    principal = ctx['_principals'].get(actor_id)
    if principal is None:
        fail('METADATA_PRINCIPAL_UNAVAILABLE', Forbidden)
    return {**principal, '_principals': ctx['_principals'], '_locked_actor_ids': ctx['_locked_actor_ids'],
            '_authority_fingerprints': ctx['_authority_fingerprints']}


def allowed(ctx, definition, action, record=None):
    if (not definition or definition.get('tenant_id') != ctx.get('tenant_id') or action not in values.ACTIONS
            or not definition.get('published_schema')):
        return False
    if record is not None and (record.get('tenant_id') != ctx['tenant_id'] or record.get('definition_id') != definition['id']):
        return False
    if action not in ('read', 'export') and not ctx.get('write_allowed'):
        return False
    if definition['status'] == 'archived' and action not in ('read', 'export', 'archive'):
        return False
    return roles_allow(definition['published_schema']['access'].get(action, []), ctx, record)


def require(ctx, definition, action, record=None):
    if not allowed(ctx, definition, action, record):
        fail('METADATA_PERMISSION_DENIED', Forbidden)
    return definition


def require_operation(operation):
    if operation not in ('metadata_records', 'metadata_actions'):
        fail('ACCESS_POLICY_OPERATION_INVALID')


def require_subscription(subscription, at):
    if access_contract(subscription, at) is None:
        fail('SUBSCRIPTION_INACTIVE', Forbidden)
