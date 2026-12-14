"""Live tenant authority shared by metadata governance and record workflows."""
from __future__ import annotations

from app.domain import metadata_authority as authority_rules

from app.application.ports import persistence
from app.domain.values import now
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain import metadata_values as values
from app.domain.metadata_authority import MAX_LOCKED_ACTORS, allowed, require


def request_actor(identify, request, tx, write=False):
    """Carry a server-resolved session locator to the post-lock authorization step."""
    user, session = identify(request, tx, write)
    return authority_rules.session_actor(user, session)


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
    identities = authority_rules.identity_set(user, write, actor_ids)
    actors = {ident: persistence.identity.user(tx, ident, for_update=True) for ident in identities}
    actor = actors[user['id']]
    authority_rules.require_current_actor(user, actor)
    locator = user.get('_metadata_session')
    if locator is not None:
        session = persistence.metadata_definitions.lock_session(tx, locator['token_hash'])
        authority_rules.require_session(actor, locator, session, now())
    ownership = persistence.tenants.lock_owner(tx, tenant_id)
    facts = persistence.metadata_definitions.authority_facts(tx, tenant_id, identities)
    tenant_rows = persistence.tenants.scope(tx, actor['id'], tenant_id)
    authority_rules.require_tenant_scope(actor, ownership, facts, tenant_rows)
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
    return authority_rules.principal(ctx, actor_id)
