"""End-to-end profile edits and public directory privacy on the real HTTP app.

The shared fixture runs SQLite by default and a disposable PostgreSQL schema
when PX_TENANT_TEST_DATABASE_URL is supplied. All people here are synthetic.
"""
from copy import deepcopy

import pytest
from sqlalchemy import select, update

from test_organization_scope import app, login
from app.db import event_participations, memberships, organizations, sites, versions


def add_person(client, *, visible=True, organization='org-01', name='Directory Person'):
    response = client.post(f'/api/admin/organizations/{organization}/people', json={
        'name': name, 'job_title': 'Public role', 'person_role': 'speaker',
        'email': 'private-directory@example.test', 'phone': '+967700001234',
        'public_visible': visible,
    })
    assert response.status_code == 200, response.text
    return response.json()['id']


def set_event_policy(client, policy):
    site = client.get('/api/admin/sites/event-demo').json()
    config = deepcopy(site['draft'])
    config['public_participation_policy'] = policy
    saved = client.put('/api/admin/sites/event-demo', json={'draft_rev': site['draft_rev'], 'config': config})
    assert saved.status_code == 200, saved.text
    published = client.post('/api/admin/sites/event-demo/publish', json={'draft_rev': saved.json()['draft_rev']})
    assert published.status_code == 200, published.text


def test_profile_edit_requires_revision_and_preserves_published_snapshots(app):
    platform, _ = login(app, 0)
    owner, _ = login(app, 2)
    original = owner.get('/api/admin/organizations/org-01').json()
    assert original['can_manage_profile'] is True
    with app.state.engine.connect() as tx:
        before = deepcopy(tx.execute(select(versions.c.config).where(versions.c.site_id == 'agency-01')).scalars().all())
        draft = deepcopy(tx.scalar(select(sites.c.draft).where(sites.c.id == 'agency-01')))
    assert owner.patch('/api/admin/organizations/org-01', json={'name': 'Lost update'}).status_code == 409
    changed = owner.patch('/api/admin/organizations/org-01', json={
        'expected_profile_revision': original['profile_revision'], 'name': 'Updated organization',
        'profile': {'description': 'New profile', 'logo': '/media/logo.png', 'primary': '#204060',
                    'website': 'https://example.test/about'},
    })
    assert changed.status_code == 200, changed.text
    assert changed.json()['profile_revision'] != original['profile_revision']
    assert platform.patch('/api/admin/organizations/org-01', json={
        'expected_profile_revision': original['profile_revision'], 'name': 'Stale writer',
    }).status_code == 409
    assert owner.get('/api/admin/organizations/org-01').json()['name'] == 'Updated organization'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(versions.c.config).where(versions.c.site_id == 'agency-01')).scalars().all() == before
        assert tx.scalar(select(sites.c.draft).where(sites.c.id == 'agency-01')) == draft


@pytest.mark.parametrize('change,code', [
    ({'slug': 'different'}, 'ORGANIZATION_SLUG_IMMUTABLE'),
    ({'profile': {'website': 'http://example.test'}}, 'HTTPS_URL_REQUIRED'),
    ({'profile': {'logo': 'javascript:alert(1)'}}, 'HTTPS_URL_REQUIRED'),
    ({'profile': {'primary': 'red'}}, 'COLOR_INVALID'),
    ({'profile': {'unknown_field': 'private'}}, 'ORGANIZATION_PROFILE_INVALID'),
    ({'status': 'deleted'}, 'ORGANIZATION_STATUS_INVALID'),
])
def test_profile_rejects_invalid_values_without_mutation(app, change, code):
    owner, _ = login(app, 2)
    original = owner.get('/api/admin/organizations/org-01').json()
    response = owner.patch('/api/admin/organizations/org-01', json={
        **change, 'expected_profile_revision': original['profile_revision'],
    })
    assert response.status_code == 422, response.text
    assert response.json()['detail'] == code
    assert owner.get('/api/admin/organizations/org-01').json()['profile_revision'] == original['profile_revision']


def test_incidental_event_organizer_can_manage_people_but_not_global_profile(app):
    organizer, _ = login(app, 1)
    original = organizer.get('/api/admin/organizations/org-01').json()
    assert original['can_manage_people'] is True
    assert original['can_manage_profile'] is False
    assert original['participations'][0]['can_manage'] is True
    response = organizer.patch('/api/admin/organizations/org-01', json={
        'name': 'Unauthorized profile change', 'expected_profile_revision': original['profile_revision'],
    })
    assert response.status_code == 403
    owner, _ = login(app, 2)
    assert owner.get('/api/admin/organizations/org-01').json()['participations'][0]['can_manage'] is False


def test_revoked_membership_cannot_update_profile(app):
    owner, uid = login(app, 2)
    original = owner.get('/api/admin/organizations/org-01').json()
    with app.state.engine.begin() as tx:
        tx.execute(update(memberships).where(memberships.c.user_id == uid,
                    memberships.c.organization_id == 'org-01').values(status='suspended'))
    response = owner.patch('/api/admin/organizations/org-01', json={
        'name': 'Revoked writer', 'expected_profile_revision': original['profile_revision'],
    })
    assert response.status_code in (403, 404)
    with app.state.engine.connect() as tx:
        assert tx.scalar(select(organizations.c.name).where(organizations.c.id == 'org-01')) == original['name']


def test_public_people_are_allowlisted_scoped_and_opted_in(app):
    platform, _ = login(app, 0)
    visible = add_person(platform)
    add_person(platform, visible=False, name='Hidden Person')
    elsewhere = add_person(platform, organization='org-02', name='Other Agency Person')
    event = platform.get('/api/public/site/demo').json()
    assert {p['id'] for p in event['people']} == {visible, elsewhere}
    response = platform.get('/api/public/site/agency-01')
    assert response.status_code == 200
    people = response.json()['people']
    assert [p['id'] for p in people] == [visible]
    person = people[0]
    assert set(person) == {'id', 'name', 'job_title', 'person_role', 'organization', 'agency', 'participation', 'detail_path'}
    assert set(person['organization']) == {'id', 'slug', 'name'}
    assert set(person['agency']) == {'id', 'slug', 'title', 'logo', 'primary'}
    assert set(person['participation']) == {'id', 'event_id', 'participation_type', 'booth', 'summary'}
    assert person['detail_path'] == f'/e/demo/p/agency-01#person/{visible}'
    assert 'private-directory@example.test' not in response.text
    assert '+967700001234' not in response.text
    assert platform.patch(f'/api/admin/organizations/org-01/people/{visible}', json={'public_visible': False}).status_code == 200
    assert platform.get('/api/public/site/agency-01').json()['people'] == []


@pytest.mark.parametrize('field,value', [('status', 'inactive'), ('status', 'archived')])
def test_person_status_withdraws_public_display(app, field, value):
    platform, _ = login(app, 0)
    person = add_person(platform)
    assert platform.patch(f'/api/admin/organizations/org-01/people/{person}', json={field: value}).status_code == 200
    assert platform.get('/api/public/site/demo').json()['people'] == []


def test_archive_policy_retains_upcoming_people_and_explicit_active_policy_gates_page_and_results(app, monkeypatch):
    platform, _ = login(app, 0)
    person = add_person(platform)
    monkeypatch.setattr('app.application.public_service.now', lambda: '2026-12-14T09:00:00+00:00')
    with app.state.engine.begin() as tx:
        tx.execute(update(event_participations).where(event_participations.c.agency_site_id == 'agency-01')
                   .values(valid_from='2026-12-15T12:00:00+03:00', valid_until='2026-12-16T12:00:00+03:00'))
    assert [p['id'] for p in platform.get('/api/public/site/agency-01').json()['people']] == [person]
    set_event_policy(platform, 'active-v1')
    assert platform.get('/api/public/site/agency-01').status_code == 404
    assert platform.get('/api/public/site/agency-01/results').status_code == 404
    preview = platform.get('/api/admin/sites/agency-01/preview')
    assert preview.status_code == 200, preview.text
    assert preview.json()['public_visibility'] == {'visible': False, 'reason': 'PARTICIPATION_NOT_PUBLIC'}
    assert preview.json()['people'] == []
    monkeypatch.setattr('app.application.public_service.now', lambda: '2026-12-15T09:00:00+00:00')
    assert platform.get('/api/public/site/agency-01').status_code == 200
    assert platform.get('/api/public/site/agency-01/results').status_code == 200
    monkeypatch.setattr('app.application.public_service.now', lambda: '2026-12-16T09:00:00+00:00')
    assert platform.get('/api/public/site/agency-01').status_code == 404


def test_inactive_organization_hides_people_without_rewriting_archive_page(app):
    platform, _ = login(app, 0)
    add_person(platform)
    organization = platform.get('/api/admin/organizations/org-01').json()
    changed = platform.patch('/api/admin/organizations/org-01', json={
        'expected_profile_revision': organization['profile_revision'], 'status': 'inactive',
    })
    assert changed.status_code == 200
    page = platform.get('/api/public/site/agency-01')
    assert page.status_code == 200
    assert page.json()['people'] == []
