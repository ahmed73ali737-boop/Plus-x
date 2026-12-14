"""Live tenant authority shared by metadata governance and record workflows."""
from __future__ import annotations

import hmac

from app.application.ports import persistence
from app.domain.errors import Conflict, Forbidden, NotFound, Unauthenticated, fail
from app.domain.values import now
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain import metadata_values as values
from app.domain.metadata_definitions import roles_allow

MAX_LOCKED_ACTORS = 256


def request_actor(identify, request, tx, write=False):
    """Carry a server-resolved session locator to the post-lock authorization step."""
    user, session = identify(request, tx, write)
    if (not user or not session or not isinstance(session.get('token_hash'), str)
            or not isinstance(session.get('csrf'), str)):
        fail('LOGIN_REQUIRED', Unauthenticated)
    return {**user, '_metadata_session': {'token_hash': session['token_hash'], 'csrf': session['csrf']}}


def _credential(actor):
    return values.digest({'password_hash': actor.get('password_hash'),
                          'must_change_password': bool(actor.get('must_change_password'))})


def context(tx, user, tenant_id, write=False, *, actor_ids=()):
    """Lock all hinted identities, the live HTTP session, then tenant ownership.

    Callers collect any pending proposer/reviewer/contributor IDs before entering
    this method. After tenant/record locking, an unhinted principal is a stale
    context conflict; it must never trigger a second identity lock out of order.
    """
    tenant_id = values.identifier(tenant_id)
    if type(write) is not bool or not isinstance(user, dict) or not user.get('id'):
        fail('METADATA_CONTEXT_INVALID')
    if not isinstance(actor_ids, (list, tuple, set, frozenset)) or len(actor_ids) > MAX_LOCKED_ACTORS:
        fail('METADATA_AUTHORITY_LIMIT')
    identities = sorted({values.identifier(user['id']), *(values.identifier(ident) for ident in actor_ids)})
    if len(identities) > MAX_LOCKED_ACTORS:
        fail('METADATA_AUTHORITY_LIMIT')
    actors = {ident: persistence.identity.user(tx, ident, for_update=True) for ident in identities}
    actor = actors[user['id']]
    if not actor or not actor.get('active'):
        fail('LOGIN_REQUIRED', Unauthenticated)
    if ('password_hash' in user and actor.get('password_hash') != user['password_hash']
            or actor.get('must_change_password')):
        fail('METADATA_ACCOUNT_CHANGED', Unauthenticated)
    locator = user.get('_metadata_session')
    if locator is not None:
        session = persistence.metadata_definitions.lock_session(tx, locator['token_hash'])
        if (not session or session['user_id'] != actor['id'] or session['expires_at'] <= now()
                or not hmac.compare_digest(session['csrf'], locator['csrf'])):
            fail('LOGIN_REQUIRED', Unauthenticated)
    ownership = persistence.tenants.lock_owner(tx, tenant_id)
    if ownership is None:
        fail('METADATA_TENANT_UNAVAILABLE', NotFound)
    facts = persistence.metadata_definitions.authority_facts(tx, tenant_id, identities)
    if not facts.get(actor['id'], {}).get('membership_stamp'):
        fail('METADATA_TENANT_UNAVAILABLE', NotFound)
    tenant_rows = persistence.tenants.scope(tx, actor['id'], tenant_id)
    if not tenant_rows:
        fail('METADATA_TENANT_UNAVAILABLE', NotFound)
    closure = persistence.tenant_closure.get(tx, tenant_id)
    if write:
        require_active(ownership)
        require_open(closure)
    authority = {key: ownership[key] for key in ('user_id', 'revision', 'state_revision', 'state')}
    closure_authority = {'revision': closure['revision'], 'closed_at': closure['closed_at']} if closure else {'revision': 0, 'closed_at': None}
    principals, fingerprints = {}, {}
    for ident in identities:
        person, membership = actors[ident], facts.get(ident, {})
        identity = person or {}
        fingerprint = values.digest({'tenant_id': tenant_id, 'actor_id': ident, 'active': bool(identity.get('active')),
            'role': identity.get('role'), 'scope_id': identity.get('scope_id'), 'credential': _credential(identity),
            'membership': membership, 'ownership': authority, 'closure': closure_authority})
        fingerprints[ident] = fingerprint
        if not person or not person.get('active') or person.get('must_change_password') or not membership.get('membership_stamp'):
            continue
        owner = ownership['user_id'] == ident
        principals[ident] = {'tenant_id': tenant_id, 'actor_id': ident, 'actor': dict(person), 'owner': owner,
            'tenant': {**dict(tenant_rows[0]), 'role': 'owner' if owner else 'member'},
            'owner_id': ownership['user_id'], 'owner_revision': ownership['revision'],
            'state_revision': ownership['state_revision'], 'membership_stamp': membership['membership_stamp'],
            'membership_epoch': membership['membership_epoch'], 'user_epoch': membership['user_epoch'],
            'scope_fingerprint': fingerprint,
            'write_allowed': ownership['state'] == 'active' and not closure_authority['closed_at']}
    return {**principals[actor['id']], '_principals': principals, '_locked_actor_ids': frozenset(identities),
            '_authority_fingerprints': fingerprints}


def principal_context(tx, ctx, actor_id):
    """Return a prelocked current principal; never lock an identity after tenant."""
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
