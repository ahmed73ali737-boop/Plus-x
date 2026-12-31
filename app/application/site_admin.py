"""Site administration use cases: sites, drafts, publishing, content imports,
organizations, people, memberships, participations, requests and audit views.
"""
from __future__ import annotations

import secrets

from app.application import account_requests as account_request_service
from app.application.access import (can_manage, can_read, get_site, organization_visible, require_read_scope, require_scope,
    resource_allowed, resource_tenant, creation_tenant, bind_resource, require_same_resource_tenant)
from app.application.access_request_service import list_requests
from app.application.audit_service import new_id, write_audit
from app.application.event_visibility import event_id_for_site, require_public_event
from app.application.phone_accounts import contact_identity
from app.application.ports import persistence
from app.application.publishing import check_workspace_schedule, publish_site_version
from app.domain import DomainError, normalize_config, now, text
from app.domain.session_resources import SessionConflict
from app.domain.organizations import (
    may_manage_people,
    may_manage_profile,
    may_link_participation,
    require_participation_linker,
    organization_participation_scope,
    membership_changes,
    new_organization,
    new_participation,
    organization_changes,
    organization_profile_revision,
    participation_changes,
    person_changes,
    person_values,
    require_event_operator,
    require_free_organization_slug,
    require_manageable_person,
    require_membership,
    require_membership_manager,
    require_new_participation,
    require_participation,
    require_participation_event,
    require_people_manager,
    require_profile_manager,
    require_profile_revision,
    require_organization,
    require_person_of_visible_organization,
    require_unlinked_person,
    require_visible_organization,
    requested_membership_role,
    signup_role,
    signup_values,
)
from app.domain.site_config import KINDS, QTYPES, SECTIONS
from app.domain.sites import (
    ContentImport,
    agency_draft,
    agency_slug,
    authorize_new_site,
    fallback_agency_slug,
    new_site,
    new_site_draft,
    public_path,
    require_draft_revision,
    require_draft_saved,
    require_event_site,
    require_free_slug,
    require_not_agency,
    require_platform_or_organizer,
    require_publish_revision,
    require_request_in_scope,
    require_requestable_target,
    require_site,
    require_workflow_request,
    requested_role_for,
    site_slug,
)

AUDIT_PAGE_MAX = 500


# Public requests ------------------------------------------------------------

def request_access(tx, body: dict) -> dict:
    site_id = text(body.get('site_id'), 64, True)
    target = get_site(tx, site_id)
    require_public_event(tx, event_id_for_site(tx, target))
    require_requestable_target(target)
    role = requested_role_for(target)
    request_id = new_id()
    email, _phone = contact_identity(body, preserve_email=True)
    persistence.site_admin.add_access_request(tx, {
        'id': request_id, 'site_id': site_id, 'email': email, 'name': text(body.get('name'), 160, True),
        'created_at': now(), 'status': 'pending',
    })
    result = account_request_service.submit(tx, actor=None, body=body, purpose='access', scope_type='site',
                                            scope_id=site_id, role=role, access_id=request_id)
    if result.get('already_pending'):
        persistence.site_admin.delete_access_request(tx, request_id)
    return result


def request_signup(tx, body: dict) -> dict:
    site_id = text(body.get('site_id'), 64, True)
    site = get_site(tx, site_id)
    require_public_event(tx, event_id_for_site(tx, site))
    role = signup_role(body.get('requested_role'), site)
    event_id = event_id_for_site(tx, site)
    require_participation_event(role, event_id)
    email, phone = contact_identity(body, preserve_email=True)
    request_id = new_id()
    row = signup_values(request_id, site_id, event_id, role, email, phone, body, now())
    persistence.site_admin.add_signup_request(tx, row)
    result = account_request_service.submit(
        tx, actor=None, body={**body, 'name': row['contact_name']}, purpose='signup', scope_type='site',
        scope_id=event_id if role == 'participant' else site_id,
        role='organizer' if role == 'organizer' else 'agency', membership_role='owner', signup_id=request_id)
    if result.get('already_pending'):
        persistence.site_admin.delete_signup_request(tx, request_id)
    return result


def signup_requests_for(tx, user, site_id: str | None) -> list[dict]:
    require_platform_or_organizer(user)
    rows = persistence.site_admin.signup_requests(tx)
    if user['role'] == 'organizer':
        rows = [row for row in rows if row.get('event_id') == user['scope_id']]
    if site_id:
        rows = [row for row in rows if row.get('site_id') == site_id or row.get('event_id') == site_id]
    return [row for row in rows if resource_allowed(tx, user, "event" if row.get("event_id") else "platform", row.get("event_id") or row.get("site_id"))]


def review_signup_request(tx, user, signup_id: str, status, reason):
    linked = require_workflow_request(persistence.site_admin.workflow_request_id(tx, signup_id=signup_id))
    return account_request_service.review(tx, user, linked, status, reason)


def review_access_request(tx, user, site_id: str, access_id: str, status, reason):
    require_scope(tx, user, site_id)
    linked = require_workflow_request(persistence.site_admin.workflow_request_id(tx, access_id=access_id))
    require_request_in_scope(account_request_service.request_scope_id(tx, linked), site_id)
    return account_request_service.review(tx, user, linked, status, reason)


# Sites -------------------------------------------------------------------------

def readable_sites(tx, user) -> dict:
    sites = [
        {'id': site['id'], 'slug': site['slug'], 'kind': site['kind'], 'event_id': site['event_id'],
         'title': site['draft']['title'], 'draft_rev': site['draft_rev'], 'published_version': site['published_version']}
        for site in persistence.sites.list_all(tx) if can_read(tx, user, site)
    ]
    return {'sites': sites, 'types': QTYPES, 'kinds': KINDS, 'sections': SECTIONS}


def create_site(tx, user, body: dict) -> dict:
    kind = body.get('kind')
    parent = require_scope(tx, user, body.get('parent_id'))
    authorize_new_site(user['role'], parent, kind)
    tenant_id = creation_tenant(tx, user, body.get('tenant_id'), parent)
    slug = site_slug(body.get('slug'))
    require_free_slug(persistence.sites.get_by_slug(tx, slug))
    site_id = new_id()
    persistence.sites.add(tx, new_site(site_id, parent, kind, slug, new_site_draft(body, kind)))
    _bind_site(tx, kind, site_id, tenant_id)
    write_audit(tx, user, site_id, 'site_created')
    return {'id': site_id, 'draft_rev': 1}


def admin_site_view(tx, user, site_id: str) -> dict:
    site = dict(require_read_scope(tx, user, site_id))
    site['can_manage'] = can_manage(tx, user, site)
    site['workspace_schedule'] = bool(site['kind'] == 'event' and resource_tenant(tx, 'event', site_id))
    site['event_slug'] = get_site(tx, site['event_id'])['slug'] if site['event_id'] else None
    return site


def save_draft(tx, user, site_id: str, revision, config: dict, authorize) -> dict:
    site = require_scope(tx, user, site_id)
    authorize(user, site, 'event.configure')
    revision = require_draft_revision(site, revision)
    check_workspace_schedule(tx, site, config)
    require_draft_saved(persistence.sites.save_draft(tx, site_id, revision, config))
    write_audit(tx, user, site_id, 'draft_saved', {'revision': revision + 1})
    return {'draft_rev': revision + 1}


def publish(tx, user, site_id: str, revision, authorize) -> dict:
    site = require_scope(tx, user, site_id)
    authorize(user, site, 'event.publish')
    require_publish_revision(site, revision)
    return {'published_version': publish_site_version(tx, site, user)}


def site_by_slug(tx, slug: str) -> dict:
    return require_site(persistence.sites.get_by_slug(tx, slug))


def site_users(tx, user, site_id: str) -> dict:
    require_scope(tx, user, site_id)
    require_not_agency(user)
    awaiting_setup = persistence.identity.users_awaiting_setup(tx, site_id)
    rows = [{**row, 'setup_required': row['id'] in awaiting_setup,
             'email': None if row['email'].startswith('tel:') else row['email']}
            for row in persistence.identity.users_in_scope(tx, site_id)]
    return {'users': rows, 'requests': list_requests(tx, site_id)}


def request_site_user(tx, user, site_id: str, body: dict) -> dict:
    site = require_scope(tx, user, site_id)
    require_not_agency(user, site)
    return account_request_service.submit(tx, actor=user, body=body, purpose='site', scope_type='site',
                                          scope_id=site_id, role='organizer' if site['kind'] == 'event' else 'agency')


def qr_path(tx, user, site_id: str) -> str:
    site = require_scope(tx, user, site_id)
    event_slug = get_site(tx, site['event_id'])['slug'] if site['kind'] == 'agency' else None
    return public_path(site, event_slug)


# Content imports ----------------------------------------------------------

def preview_import(tx, user, site: dict, records: list, errors: list, ignored_sheets) -> dict:
    """Validate parsed records against the current draft; ``site`` is already scope-checked."""
    site_id = site['id']
    existing = {record['code'] for record in site['draft']['records']}
    for record in records:
        if record['code'] in existing:
            errors.append({'sheet': '', 'row': 0, 'error': 'CODE_EXISTS:' + record['code']})
    if not errors:
        try:
            candidate = normalize_config({**site['draft'], 'records': site['draft']['records'] + records})
            check_workspace_schedule(tx, site, candidate)
        except SessionConflict as error:
            errors.append({'sheet': 'Sessions', 'row': 0, 'error': error.code, 'sessions': error.sessions})
        except DomainError as error:
            errors.append({'sheet': '', 'row': 0, 'error': error.code})
    import_id = new_id()
    persistence.site_admin.add_import(tx, {
        'id': import_id, 'site_id': site_id, 'user_id': user['id'], 'base_rev': site['draft_rev'],
        'records': records, 'errors': errors, 'state': 'preview', 'created_at': now(),
    })
    return {'id': import_id, 'records': records, 'errors': errors, 'ignored_sheets': ignored_sheets,
            'base_rev': site['draft_rev'], 'valid': not errors}


def commit_import(tx, user, site_id: str, import_id: str) -> dict:
    site = require_scope(tx, user, site_id)
    job = ContentImport.require_owned(persistence.site_admin.content_import(tx, import_id), site_id, user['id'])
    if job['state'] == 'committed':
        return {'status': 'already_committed', 'added': len(job['records'])}
    ContentImport.require_committable(job, site['draft_rev'])
    config = normalize_config({**site['draft'], 'records': site['draft']['records'] + job['records']})
    check_workspace_schedule(tx, site, config)
    if not persistence.sites.save_draft(tx, site_id, job['base_rev'], config):
        ContentImport.stale_draft()
    persistence.site_admin.mark_import_committed(tx, import_id)
    write_audit(tx, user, site_id, 'import_committed', {'job': import_id, 'records': len(job['records'])})
    return {'status': 'committed', 'added': len(job['records'])}


# Organizations, people and memberships -----------------------------------

def organizations_for(tx, user) -> list[dict]:
    result = []
    for organization in persistence.site_admin.organizations(tx):
        if not organization_visible(tx, user, organization['id']):
            continue
        result.append(_organization_view(tx, user, organization))
    return result


def _organization_view(tx, user, organization: dict) -> dict:
    """Read model for an organization whose visibility has already been checked."""
    organization_id = organization['id']
    membership_role = persistence.access.membership_role(tx, user['id'], organization_id)
    event_scope = organization_participation_scope(user, membership_role is not None)
    participations = persistence.site_admin.participations_of_organization(tx, organization_id, event_id=event_scope)
    return {
        **organization,
        'profile_revision': organization_profile_revision(organization),
        'can_manage_profile': may_manage_profile(user, membership_role),
        'can_manage_people': may_manage_people(user, lambda: True, lambda: membership_role),
        'can_link_participation': may_link_participation(user, membership_role),
        'can_request_account': account_request_service.org_reviewer(tx, user, organization_id, False),
        'participations': [{**participation, 'can_manage': _can_manage_participation(tx, user, participation)}
                           for participation in participations],
    }


def _can_manage_participation(tx, user, participation: dict) -> bool:
    """Mirror the event and resource authority used by update_participation."""
    if user['role'] not in ('platform', 'organizer'):
        return False
    if user['role'] == 'organizer' and user.get('scope_id') != participation['event_id']:
        return False
    event = persistence.sites.get(tx, participation['event_id'])
    return bool(event and event['kind'] == 'event' and can_manage(tx, user, event)
                and resource_allowed(tx, user, 'organization', participation['organization_id'])
                and resource_tenant(tx, 'event', event['id'])
                == resource_tenant(tx, 'organization', participation['organization_id']))


def read_organization(tx, user, organization_id: str) -> dict:
    return _organization_view(tx, user, _visible_organization(tx, user, organization_id))


def update_organization(tx, user, organization_id: str, body: dict) -> dict:
    _visible_organization(tx, user, organization_id)
    membership_role = (None if user['role'] == 'platform' else
                       persistence.access.membership_role(tx, user['id'], organization_id, for_update=True))
    require_profile_manager(may_manage_profile(user, membership_role))
    organization = require_organization(persistence.site_admin.organization(tx, organization_id, for_update=True))
    require_profile_revision(organization, body.get('expected_profile_revision'))
    values = organization_changes(organization, body)
    persistence.site_admin.update_organization(tx, organization_id, values)
    write_audit(tx, user, user.get('scope_id'), 'organization_updated', {
        'organization_id': organization_id, 'fields': sorted(values),
        'profile_fields': sorted(body.get('profile', {})),
        'status': values.get('status', organization['status']),
    })
    return _organization_view(tx, user, {**organization, **values})


def _unique_agency_slug(tx, organization_slug: str, event_slug: str) -> str:
    slug = agency_slug(organization_slug, event_slug)
    if persistence.sites.get_by_slug(tx, slug):
        slug = fallback_agency_slug(organization_slug, secrets.token_hex(3))
    return slug


def _add_agency_participation(tx, event, organization, body, draft) -> tuple[str, str]:
    site_id = new_id()
    slug = _unique_agency_slug(tx, organization['slug'], event['slug'])
    persistence.sites.add(tx, new_site(site_id, event, 'agency', slug, draft))
    _bind_site(tx, "agency", site_id, resource_tenant(tx, "event", event["id"]))
    participation = new_participation(new_id(), event, organization['id'], site_id, body, now())
    persistence.site_admin.add_participation(tx, participation)
    return participation['id'], site_id


def create_organization(tx, user, body: dict) -> dict:
    require_platform_or_organizer(user)
    parent = require_scope(tx, user, user["scope_id"]) if user["role"] == "organizer" else None
    tenant_id = creation_tenant(tx, user, body.get("tenant_id"), parent)
    organization = new_organization(new_id(), body, now())
    require_free_organization_slug(persistence.site_admin.organization_by_slug(tx, organization['slug']))
    persistence.site_admin.add_organization(tx, organization)
    bind_resource(tx, "organization", organization["id"], tenant_id)
    write_audit(tx, user, user['scope_id'], 'organization_created',
                {'organization_id': organization['id'], 'name': organization['name']})
    if user['role'] == 'organizer':
        event = get_site(tx, user['scope_id'])
        _add_agency_participation(tx, event, organization, body, agency_draft(organization, normalized=False))
    return {'id': organization['id'], 'name': organization['name'], 'slug': organization['slug']}


def event_participations(tx, user, event_id: str) -> list[dict]:
    event = require_scope(tx, user, event_id)
    require_event_site(event)
    return persistence.site_admin.participations_of_event(tx, event_id)


def add_participation(tx, user, event_id: str, body: dict) -> dict:
    event = require_scope(tx, user, event_id)
    require_event_operator(user, event)
    organization_id = text(body.get('organization_id'), 64, True)
    require_same_resource_tenant(tx, user, "event", event_id, "organization", organization_id)
    membership_role = (None if user['role'] == 'platform' else
                       persistence.access.membership_role(tx, user['id'], organization_id, for_update=True))
    organization = _visible_organization(tx, user, organization_id)
    require_new_participation(persistence.site_admin.participation_exists(tx, event_id, organization_id))
    require_participation_linker(user, membership_role)
    participation_id, site_id = _add_agency_participation(tx, event, organization, body,
                                                          agency_draft(organization, normalized=True))
    write_audit(tx, user, event_id, 'participation_added', {'organization_id': organization_id, 'agency_site_id': site_id})
    return {'id': participation_id, 'agency_site_id': site_id}


def update_participation(tx, user, participation_id: str, body: dict) -> dict:
    participation = require_participation(persistence.site_admin.participation(tx, participation_id))
    event = require_scope(tx, user, participation['event_id'])
    require_event_operator(user, event)
    require_same_resource_tenant(tx, user, 'event', participation['event_id'], 'organization', participation['organization_id'])
    values = participation_changes(body, participation)
    persistence.site_admin.update_participation(tx, participation_id, values)
    write_audit(tx, user, participation['event_id'], 'participation_updated', {'participation_id': participation_id, **values})
    return {'ok': True, **values}


def _visible_organization(tx, user, organization_id: str, error: str = 'ORGANIZATION_NOT_FOUND') -> dict:
    return require_visible_organization(persistence.site_admin.organization(tx, organization_id),
                                        lambda: organization_visible(tx, user, organization_id), error)


def _can_manage_people(tx, user, organization_id: str) -> bool:
    if not resource_allowed(tx, user, 'organization', organization_id):
        return False
    return may_manage_people(user, lambda: organization_visible(tx, user, organization_id),
                             lambda: persistence.access.membership_role(tx, user['id'], organization_id))


def organization_people(tx, user, organization_id: str) -> list[dict]:
    _visible_organization(tx, user, organization_id)
    return persistence.site_admin.people(tx, organization_id)


def add_person(tx, user, organization_id: str, body: dict) -> dict:
    _visible_organization(tx, user, organization_id)
    require_people_manager(_can_manage_people(tx, user, organization_id))
    person = person_values(new_id(), organization_id, body, now())
    persistence.site_admin.add_person(tx, person)
    write_audit(tx, user, user['scope_id'], 'organization_person_added',
                {'organization_id': organization_id, 'person_id': person['id'], 'has_account': False})
    return {'id': person['id'], 'organization_id': organization_id, 'has_account': False}


def update_person(tx, user, organization_id: str, person_id: str, body: dict) -> dict:
    organization = persistence.site_admin.organization(tx, organization_id)
    person = persistence.site_admin.person(tx, person_id)
    require_person_of_visible_organization(organization, person, organization_id,
                                           lambda: organization_visible(tx, user, organization_id))
    require_people_manager(_can_manage_people(tx, user, organization_id))
    values = person_changes(body)
    persistence.site_admin.update_person(tx, person_id, values)
    write_audit(tx, user, user['scope_id'], 'organization_person_updated',
                {'organization_id': organization_id, 'person_id': person_id, **values})
    return {'id': person_id, **values}


def request_person_account(tx, user, organization_id: str, person_id: str, body: dict) -> dict:
    person = require_manageable_person(persistence.site_admin.person(tx, person_id), organization_id,
                                       lambda: _can_manage_people(tx, user, organization_id))
    require_unlinked_person(person)
    contact = {**body, 'name': person['name'], 'email': body.get('email') or person['email'],
               'phone': body.get('phone') or person['phone']}
    return account_request_service.submit(tx, actor=user, body=contact, purpose='organization',
                                          scope_type='organization', scope_id=organization_id, role='agency',
                                          person_id=person_id, membership_role=body.get('role', 'editor'))


def request_organization_user(tx, user, organization_id: str, body: dict) -> dict:
    return account_request_service.submit(tx, actor=user, body=body, purpose='organization', scope_type='organization',
                                          scope_id=organization_id, role='agency',
                                          membership_role=body.get('role', 'editor'))


def organization_members(tx, user, organization_id: str) -> list[dict]:
    _visible_organization(tx, user, organization_id)
    return persistence.site_admin.members(tx, organization_id)


def update_member(tx, user, organization_id: str, member_id: str, body: dict) -> dict:
    _visible_organization(tx, user, organization_id)
    is_owner = persistence.site_admin.is_active_owner(tx, user['id'], organization_id)
    require_membership_manager(user, is_owner)
    membership = require_membership(persistence.site_admin.membership(tx, member_id, organization_id))
    if requested_membership_role(membership, body) is not None:
        # A role change is a new reviewed account request, never a silent update.
        target = persistence.identity.user(tx, member_id)
        contact = {'name': target['name'], 'email': target['email'] if not target['email'].startswith('tel:') else None,
                   'phone': persistence.identity.phone_of(tx, member_id)}
        return account_request_service.submit(tx, actor=user, body=contact, purpose='organization',
                                              scope_type='organization', scope_id=organization_id, role='agency',
                                              membership_role=body['role'])
    values = membership_changes(body)
    persistence.site_admin.update_membership(tx, member_id, organization_id, values)
    write_audit(tx, user, user['scope_id'], 'membership_updated',
                {'organization_id': organization_id, 'member_id': member_id, **values})
    return {'ok': True, **values}


# Audit and exports -----------------------------------------------------------

def audit_entries(tx, user, site_id: str | None, limit: int) -> list[dict]:
    limit = max(1, min(limit, AUDIT_PAGE_MAX))
    if site_id:
        require_scope(tx, user, site_id)
        return persistence.audit.recent(tx, limit, site_id=site_id)
    manageable = [site['id'] for site in persistence.sites.list_all(tx) if can_manage(tx, user, site)]
    return persistence.audit.recent(tx, limit, site_ids=manageable,
        unscoped_actions=('login_failed', 'scope_denied') if user['role'] == 'platform' else ())


def raw_submissions(tx, user, site_id: str) -> list[dict]:
    """Raw responses of one site. Organizer aggregates never imply exhibitors' raw contacts."""
    require_scope(tx, user, site_id)
    entries = persistence.submissions.for_site(tx, site_id)
    write_audit(tx, user, site_id, 'raw_export', {'rows': len(entries)})
    return entries



def _bind_site(tx, kind, site_id, tenant_id):
    bind_resource(tx, kind, site_id, tenant_id)
    if tenant_id:
        from app.application.tenant_billing import reserve
        reserve(tx, tenant_id, 'sites', site_id)
