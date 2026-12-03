"""Account approval use cases. All writes run inside the caller's transaction.

No route may insert a login identity. Guest/RSVP/QR paths never call this module.
A tracking capability is returned only to its holder, never to reviewers.
The rules live in app.domain.account_requests.
"""
import os
import secrets

from app.application.access import (active_window, event_permissions, organization_visible,
    resource_allowed, resource_tenant, require_resource_scope, bind_resource)
from app.application.audit_service import new_id, write_audit
from app.application.phone_accounts import bind_phone, contact_identity, find_contact_user
from app.application.ports import persistence
from app.core.security import digest, hash_password
from app.domain import now, text
from app.domain.account_requests import (
    SETUP_DAYS,
    SOURCES,
    assignment_window,
    check_person_link,
    check_reviewer,
    check_roles,
    check_target,
    decision_reason,
    delegated_grant_allowed,
    expires,
    granted_assignment_role,
    is_replay,
    may_supervise,
    new_login,
    organizer_may_submit_for_platform,
    payload_fingerprint_source,
    public_account_request,
    request_key,
    require_active_actor,
    require_active_target,
    require_invitation_usable,
    require_new_account,
    require_password_setup,
    require_platform_inviter,
    require_request,
    require_setup_activated,
    require_setup_renewable,
    require_submitter_in_scope,
    require_supervision,
    require_supervisor,
    require_tracking_token,
    require_unclaimed_identity,
    requests_accepting,
    review_disposition,
    signup_entities as new_signup_entities,
    submitted_password,
    submitter_in_scope,
    supervisor_preference,
)

__all__ = [
    'accept_platform_invite', 'active_window', 'authorized', 'cancel', 'expire_pending', 'expires',
    'inspect_platform_invite', 'invite_platform_candidate', 'list_for_reviewer', 'list_submitted', 'org_reviewer',
    'organization_visible', 'renew_setup', 'request_scope_id', 'review', 'setup_password', 'status', 'submit', 'view',
]


def _requests():
    return persistence.account_requests


def _close(tx, request_id, status, *, only_pending=False, **extra):
    values = {'status': status, 'password_hash': None, 'reviewed_at': now(), **extra}
    _requests().close(tx, request_id, values, only_pending=only_pending)
    sync_legacy(tx, request_id, status)
    return values


def expire_pending(tx):
    ids = _requests().expired_pending_ids(tx, now())
    for request_id in ids:
        _close(tx, request_id, 'expired', only_pending=True)
        write_audit(tx, None, None, 'account_request_expired', {'request_id': request_id})
    return len(ids)


def org_reviewer(tx, actor, organization_id, sensitive=False):
    if not resource_allowed(tx, actor, 'organization', organization_id):
        return False
    if actor['role'] == 'platform':
        return True
    if actor['role'] == 'organizer' and _requests().organizer_runs_organization(tx, organization_id, actor['scope_id']):
        return True
    return not sensitive and persistence.site_admin.is_active_owner(tx, actor['id'], organization_id)


def authorized(tx, actor, record):
    if not actor or not actor['active']:
        return False
    if record['scope_type'] == 'organization':
        return org_reviewer(tx, actor, record['scope_id'], record.get('membership_role') in ('owner', 'admin'))
    site = persistence.sites.get(tx, record['scope_id'])
    if not site or not resource_allowed(tx, actor, site['kind'], site['id']):
        return False
    if record['requested_role'] in ('platform', 'organizer') or site['kind'] == 'platform':
        return actor['role'] == 'platform'
    event_id = site['id'] if site['kind'] == 'event' else site['event_id']
    if actor['role'] == 'platform':
        return True
    if record.get('assignment_role'):
        return delegated_grant_allowed(record['assignment_role'], event_permissions(tx, actor, event_id))
    return actor['role'] == 'organizer' and actor['scope_id'] == event_id


def _supervises(tx, actor, record):
    return bool(record) and record['supervisor_id'] == actor['id'] and authorized(tx, actor, record)


def choose_supervisor(tx, record, actor=None):
    actor_id = (actor or {}).get('id')
    candidates = sorted(_requests().active_users(tx), key=supervisor_preference(actor_id))
    chosen = next((candidate['id'] for candidate in candidates
                   if may_supervise(candidate, record, actor_id) and authorized(tx, candidate, record)), None)
    return require_supervisor(chosen)


def check_submitter(tx, actor, record):
    if actor is None:
        return
    require_active_actor(actor)
    if record['scope_type'] == 'organization':
        require_resource_scope(tx, actor, 'organization', record['scope_id'])
    else:
        site = persistence.sites.get(tx, record['scope_id'])
        if site:
            require_resource_scope(tx, actor, site['kind'], site['id'])
    require_submitter_in_scope(submitter_in_scope(
        record['scope_type'],
        lambda: org_reviewer(tx, actor, record['scope_id'], False),
        lambda: authorized(tx, actor, record),
        # An organizer may submit organizer requests for platform review in their event.
        lambda: organizer_may_submit_for_platform(actor, record)))


def submit(tx, *, actor, body, purpose, scope_type, scope_id, role, membership_role=None,
           assignment_role=None, person_id=None, signup_id=None, access_id=None):
    requests_accepting(os.environ.get('ACCOUNT_REQUESTS_ACCEPTING', 'true'))
    expire_pending(tx)
    email, phone = contact_identity(body, preserve_email=True)
    initial_target = find_contact_user(tx, email, phone)
    name = text(body.get('name') or body.get('contact_name') or (initial_target['name'] if initial_target else None),
                160, True)
    check_roles(role, membership_role, assignment_role)
    record = dict(email=email, requested_role=role, scope_type=scope_type, scope_id=scope_id,
                  membership_role=membership_role, assignment_role=assignment_role)
    check_submitter(tx, actor, record)
    target = find_contact_user(tx, email, phone)
    check_target(purpose, role, target, body)
    password = submitted_password(actor, body)
    token = request_key(body.get('request_key'), secrets.token_urlsafe(32))
    key = digest(token)
    fingerprint = digest(payload_fingerprint_source(email, phone, name, purpose, scope_type, scope_id, role,
                                                    membership_role, assignment_role, person_id, body))
    old = _requests().by_request_key(tx, key)
    if is_replay(old, fingerprint):
        return {**view(tx, old), 'tracking_token': token, 'already_pending': True, 'grants_access': False}
    start, end = assignment_window(body)
    supervisor = choose_supervisor(tx, {**record, 'existing_user_id': target['id'] if target else None}, actor)
    saved = _requests().add_pending(
        tx, **record, name=name, phone=phone, supervisor_id=supervisor, requested_by=actor['id'] if actor else None,
        expires_at=expires(), request_key=key, source=SOURCES[purpose],
        password=password if not target else None, person_id=person_id, allow_existing=True)
    _requests().add_workflow(tx, {
        'request_id': saved['id'], 'purpose': purpose, 'tracking_hash': key, 'payload_hash': fingerprint,
        'existing_user_id': target['id'] if target else None, 'signup_id': signup_id, 'access_id': access_id,
        'valid_from': start or None, 'valid_until': end or None,
    })
    write_audit(tx, actor, scope_id if scope_type == 'site' else None, 'account_request_submitted',
                {'request_id': saved['id'], 'scope_type': scope_type, 'scope_id': scope_id})
    return {**view(tx, saved), 'tracking_token': token, 'grants_access': False}


def context(tx, request_id):
    return require_request(_requests().workflow(tx, request_id))


def request_scope_id(tx, request_id):
    return _requests().request(tx, request_id)['scope_id']


def view(tx, record):
    result = public_account_request(record)
    workflow = context(tx, record['id'])
    signup = _requests().signup(tx, workflow['signup_id']) if workflow['signup_id'] else None
    if record['scope_type'] == 'organization':
        scope_name = _requests().organization_name(tx, record['scope_id'])
    else:
        scope_name = _requests().site_title(tx, record['scope_id'])
    setup_expires_at = workflow['setup_expires_at']
    result.update(
        account_requested=bool(signup['wants_account']) if signup else True,
        organization_name=signup['organization_name'] if signup else None,
        scope_name=scope_name or record['scope_id'],
        purpose=workflow['purpose'], user_id=workflow['user_id'],
        supervisor_name=_requests().user_name(tx, record['supervisor_id']),
        setup_required=bool(setup_expires_at and record['status'] == 'approved'),
        setup_expired=bool(setup_expires_at and setup_expires_at <= now()),
        setup_expires_at=setup_expires_at, result_site_id=workflow['result_site_id'],
        result_organization_id=workflow['result_organization_id'],
    )
    if result['email'].startswith('tel:'):
        result['email'] = None
    return result


def list_for_reviewer(tx, actor, status=None, scope_id=None):
    expire_pending(tx)
    return [view(tx, record) for record in _requests().supervised_by(tx, actor['id'], status, scope_id)
            if authorized(tx, actor, record)]


def sync_legacy(tx, request_id, status):
    workflow = _requests().workflow(tx, request_id)
    if workflow:
        _requests().sync_legacy_status(tx, workflow, status)


def signup_entities(tx, record, workflow):
    signup = _requests().signup(tx, workflow['signup_id'])
    organization, site, participation = new_signup_entities(record['id'], signup, new_id(), new_id(), new_id(), now())
    _requests().add_organization(tx, organization)
    _requests().add_site(tx, site)
    tenant_id = resource_tenant(tx, 'event', signup['event_id']) if signup.get('event_id') else None
    # Top-level legacy signup has no explicit reviewed tenant association.
    # After cutover it cannot create unowned operational resources.
    if tenant_id is None and persistence.access.resource_cutover_active(tx):
        from app.domain.resource_ownership import require_owned_creation
        require_owned_creation(tenant_id)
    bind_resource(tx, 'organization', organization['id'], tenant_id)
    bind_resource(tx, site['kind'], site['id'], tenant_id)
    if tenant_id:
        from app.application.tenant_billing import reserve
        reserve(tx, tenant_id, 'sites', site['id'])
    if participation:
        _requests().add_participation(tx, participation)
    return site['id'], organization['id']


def approve_links(tx, record, workflow, target, site_id, organization_id):
    user_id = target['id']
    if organization_id:
        _requests().upsert_membership(tx, user_id, organization_id,
                                      {'role': record['membership_role'] or 'owner', 'status': 'active'}, now())
    assignment_role = granted_assignment_role(record, workflow, organization_id)
    if assignment_role:
        _requests().upsert_assignment(tx, new_id(), user_id, site_id, assignment_role, {
            'status': 'active', 'valid_from': workflow['valid_from'], 'valid_until': workflow['valid_until'],
        }, now())
    if record['person_id']:
        person = _requests().person(tx, record['person_id'])
        check_person_link(person, organization_id, user_id)
        _requests().link_person(tx, person['id'], user_id)


def _approve_identity(tx, record, workflow, request_id):
    _requests().lock_identities(tx, {record['email'], record['phone'] or record['email']})
    target = find_contact_user(tx, record['email'], record['phone'])
    require_unclaimed_identity(workflow, target)
    site_id = record['scope_id'] if record['scope_type'] == 'site' else None
    organization_id = record['organization_id']
    if workflow['purpose'] == 'signup':
        site_id, organization_id = signup_entities(tx, record, workflow)
    if organization_id and not site_id:
        site_id = _requests().latest_active_agency_site(tx, organization_id)
    is_new = not target
    require_active_target(target)
    if not target:
        hashed = record['password_hash'] or hash_password(secrets.token_urlsafe(32))
        target = new_login(new_id(), record, workflow, site_id, hashed)
        _requests().add_user(tx, target)
        if record['phone']:
            bind_phone(tx, target['id'], record['phone'])
    approve_links(tx, record, workflow, target, site_id, organization_id)
    _requests().update_workflow(tx, request_id, {
        'user_id': target['id'], 'result_site_id': site_id, 'result_organization_id': organization_id,
        'setup_expires_at': expires(SETUP_DAYS) if is_new and not record['password_hash'] else None,
    })


def review(tx, actor, request_id, action, reason=None):
    # Resource ownership precedes identity/request locks, matching site-scoped
    # review and membership revocation. Never acquire a new tenant after locking
    # an identity if the request's scope changed while waiting.
    snapshot = _requests().request(tx, request_id)
    require_supervision(_supervises(tx, actor, snapshot))
    actor = persistence.identity.user(tx, actor['id'], for_update=True)
    record = _requests().request(tx, request_id, for_update=True)
    require_supervision(bool(record) and (record['scope_type'], record['scope_id']) ==
                        (snapshot['scope_type'], snapshot['scope_id']))
    require_supervision(_supervises(tx, actor, record))
    workflow = context(tx, request_id)
    check_reviewer(actor, record, workflow, action)
    disposition = review_disposition(record, now())
    if disposition == 'already_reviewed':
        return {**view(tx, record), 'already_reviewed': True}
    if disposition == 'expired':
        values = _close(tx, request_id, 'expired')
        return view(tx, dict(record, **values))
    reason = decision_reason(action, reason)
    if action == 'approved':
        signup = _requests().signup(tx, workflow['signup_id']) if workflow['signup_id'] else None
        if signup is not None and not signup['wants_account']:
            site_id, organization_id = signup_entities(tx, record, workflow)
            _requests().update_workflow(tx, request_id, {'result_site_id': site_id,
                                                         'result_organization_id': organization_id})
        else:
            _approve_identity(tx, record, workflow, request_id)
    values = _close(tx, request_id, action, only_pending=True, reviewed_by=actor['id'], decision_reason=reason)
    write_audit(tx, actor, record['scope_id'] if record['scope_type'] == 'site' else None, 'account_request_' + action,
                {'request_id': request_id, 'scope_type': record['scope_type'], 'scope_id': record['scope_id'],
                 'result': action})
    return view(tx, dict(record, **values))


def owned(tx, token, lock=False):
    require_tracking_token(token)
    return require_request(_requests().by_tracking_hash(tx, digest(token), for_update=lock))


def status(tx, token):
    expire_pending(tx)
    return view(tx, owned(tx, token))


def cancel(tx, token):
    expire_pending(tx)
    record = owned(tx, token, True)
    if record['status'] != 'pending':
        return view(tx, record)
    values = _close(tx, record['id'], 'cancelled')
    write_audit(tx, None, None, 'account_request_cancelled', {'request_id': record['id']})
    return view(tx, dict(record, **values))


def setup_password(tx, token, body):
    record = owned(tx, token, True)
    workflow = context(tx, record['id'])
    require_password_setup(record, workflow, now(), body)
    require_setup_activated(_requests().activate_with_password(tx, workflow['user_id'], hash_password(body.get('password'))))
    _requests().update_workflow(tx, record['id'], {'setup_expires_at': None})
    write_audit(tx, None, None, 'account_password_set', {'request_id': record['id']})
    return {'ok': True, 'login_required': True}


def renew_setup(tx, actor, request_id):
    snapshot = _requests().request(tx, request_id)
    require_supervision(_supervises(tx, actor, snapshot))
    record = _requests().request(tx, request_id, for_update=True)
    require_supervision(bool(record) and (record['scope_type'], record['scope_id']) ==
                        (snapshot['scope_type'], snapshot['scope_id']))
    require_supervision(_supervises(tx, actor, record))
    workflow = context(tx, request_id)
    require_setup_renewable(record, workflow, persistence.identity.user(tx, workflow['user_id']), actor)
    _requests().update_workflow(tx, request_id, {'setup_expires_at': expires(SETUP_DAYS)})
    write_audit(tx, actor, None, 'account_setup_renewed', {'request_id': request_id})
    return view(tx, record)


def list_submitted(tx, actor, status=None):
    return [view(tx, record) for record in _requests().submitted_by(tx, actor['id'], status)]


def invite_platform_candidate(tx, actor, body):
    require_platform_inviter(actor)
    email, phone = contact_identity(body, preserve_email=True)
    require_new_account(find_contact_user(tx, email, phone))
    token = secrets.token_urlsafe(32)
    invite_id = new_id()
    expires_at = expires(SETUP_DAYS)
    _requests().add_platform_invite(tx, {
        'id': invite_id, 'token_hash': digest(token), 'email': email, 'phone': phone,
        'name': text(body.get('name'), 160, True), 'created_by': actor['id'], 'created_at': now(),
        'expires_at': expires_at,
    })
    write_audit(tx, actor, 'platform', 'platform_account_invitation_created', {'invitation_id': invite_id})
    return {'id': invite_id, 'status': 'invited', 'invitation_token': token, 'expires_at': expires_at,
            'grants_access': False}


def platform_invite(tx, token, lock=False):
    require_tracking_token(token)
    row = require_request(_requests().platform_invite(tx, digest(token), for_update=lock))
    require_invitation_usable(row, now())
    return row


def inspect_platform_invite(tx, token):
    row = platform_invite(tx, token)
    return {'name': row['name'], 'email': None if row['email'].startswith('tel:') else row['email'],
            'phone': row['phone'], 'expires_at': row['expires_at'], 'submitted': bool(row['request_id'])}


def accept_platform_invite(tx, token, body):
    row = platform_invite(tx, token, True)
    if row['request_id']:
        return {**view(tx, owned(tx, token)), 'tracking_token': token, 'already_pending': True, 'grants_access': False}
    result = submit(tx, actor=None, body={
        'email': None if row['email'].startswith('tel:') else row['email'], 'phone': row['phone'],
        'name': row['name'], 'password': body.get('password'), 'confirmation': body.get('confirmation'),
        'request_key': token,
    }, purpose='site', scope_type='site', scope_id='platform', role='platform')
    _requests().link_platform_invite(tx, row['id'], result['id'])
    return result
