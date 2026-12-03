"""Legacy organization linking and participation visibility boundaries."""
from uuid import uuid4
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select, func
from sqlalchemy.engine import make_url

from app.server import create_app
from app.db import memberships, sites, event_participations, audit


@pytest.fixture
def app(tmp_path):
    native = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    url = 'sqlite:///' + str(tmp_path / 'organizations.sqlite')
    admin = None
    if native:
        admin = create_engine(native)
        schema = 'px_org_qa_' + uuid4().hex
        with admin.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA ' + schema)
        parsed = make_url(native)
        url = parsed.set(query={**parsed.query, 'options': '-csearch_path=' + schema}).render_as_string(hide_password=False)
    instance = None
    try:
        instance = create_app(url, origin='http://testserver', seed_demo=True)
        yield instance
    finally:
        if instance is not None:
            instance.state.engine.dispose()
        if admin is not None:
            with admin.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA ' + schema + ' CASCADE')
            admin.dispose()


def login(app, index):
    client = TestClient(app)
    response = client.post('/api/auth/login', json=app.state.seed_credentials[index])
    assert response.is_success
    client.headers['X-CSRF'] = response.json()['csrf']
    return client, response.json()['user']['id']


def organization(platform):
    response = platform.post('/api/admin/organizations', json={'name': 'Hidden org', 'slug': 'org-' + uuid4().hex})
    assert response.is_success
    return response.json()['id']


def link(client, oid, event='event-demo'):
    return client.post('/api/admin/events/' + event + '/participations', json={'organization_id': oid})


def counts(app):
    with app.state.engine.connect() as tx:
        return [tx.scalar(select(func.count()).select_from(table)) for table in (sites, event_participations, audit)]


def add_membership(app, uid, oid, role, status):
    with app.state.engine.begin() as tx:
        tx.execute(insert(memberships).values(user_id=uid, organization_id=oid, role=role, status=status, created_at='2026-01-01'))


def test_hidden_organization_cannot_be_attached_or_discovered(app):
    platform, _ = login(app, 0)
    organizer, _ = login(app, 1)
    oid = organization(platform)
    before = counts(app)
    missing = link(organizer, 'missing-org')
    hidden = link(organizer, oid)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert counts(app) == before
    assert oid not in {o['id'] for o in organizer.get('/api/admin/organizations').json()['organizations']}


@pytest.mark.parametrize('role,status,expected', [('owner','active',200), ('admin','active',200),
    ('viewer','active',403), ('editor','active',403), ('analyst','active',403),
    ('owner','suspended',404), ('admin','archived',404), ('owner','expired',404), ('owner','revoked',404)])
def test_only_active_organization_managers_can_link(app, role, status, expected):
    platform, _ = login(app, 0)
    organizer, uid = login(app, 1)
    oid = organization(platform)
    add_membership(app, uid, oid, role, status)
    before = counts(app)
    response = link(organizer, oid)
    assert response.status_code == expected, response.text
    if expected != 200:
        assert counts(app) == before
    visible = {o['id']: o for o in organizer.get('/api/admin/organizations').json()['organizations']}
    if status == 'active':
        assert visible[oid]['can_link_participation'] == (role in ('owner', 'admin'))


def test_organization_participations_respect_viewing_authority(app):
    platform, _ = login(app, 0)
    organizer, uid = login(app, 1)
    oid = organization(platform)
    other_event = platform.post('/api/admin/sites', json={'parent_id': 'platform', 'kind': 'event', 'slug': 'other-event', 'title': 'Other'}).json()['id']
    assert link(platform, oid).is_success
    assert link(platform, oid, other_event).is_success
    def view(client):
        return next(o for o in client.get('/api/admin/organizations').json()['organizations'] if o['id'] == oid)
    assert {p['event_id'] for p in view(platform)['participations']} == {'event-demo', other_event}
    assert view(platform)['can_link_participation'] is True
    limited = view(organizer)
    assert [p['event_id'] for p in limited['participations']] == ['event-demo']
    assert limited['can_link_participation'] is False
    assert link(organizer, oid).status_code == 409
    add_membership(app, uid, oid, 'editor', 'active')
    assert {p['event_id'] for p in view(organizer)['participations']} == {'event-demo', other_event}
    assert view(organizer)['can_link_participation'] is False


def test_postgres_revocation_serializes_before_link_authorization(app):
    """A committed revocation wins even when linking began while its row was locked."""
    if app.state.engine.dialect.name != 'postgresql':
        pytest.skip('requires disposable PostgreSQL test database')
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic
    from sqlalchemy import update, text
    from app.application.site_admin import add_participation
    from app.domain import DomainError
    from app.db import users

    platform, _ = login(app, 0)
    organizer, uid = login(app, 1)
    oid = organization(platform)
    add_membership(app, uid, oid, 'owner', 'active')
    before = counts(app)
    started = Event()
    backend = []
    def attempt():
        try:
            with app.state.engine.begin() as tx:
                actor = dict(tx.execute(select(users).where(users.c.id == uid)).mappings().one())
                backend.append(tx.scalar(text('SELECT pg_backend_pid()')))
                started.set()
                add_participation(tx, actor, 'event-demo', {'organization_id': oid})
        except DomainError as error:
            return error.code
        return 'unexpected success'

    with ThreadPoolExecutor(max_workers=1) as pool:
        with app.state.engine.begin() as revoker:
            revoker.execute(update(memberships).where(memberships.c.user_id == uid,
                            memberships.c.organization_id == oid).values(status='archived'))
            future = pool.submit(attempt)
            assert started.wait(5)
            deadline = monotonic() + 5
            blocked = False
            with app.state.engine.connect() as monitor:
                while monotonic() < deadline and not future.done():
                    blocked = monitor.scalar(text('SELECT cardinality(pg_blocking_pids(:pid)) > 0'), {'pid': backend[0]})
                    if blocked:
                        break
                    Event().wait(0.01)
            assert blocked, 'link authorization did not wait for membership revocation lock'
        assert future.result(timeout=5) == 'ORGANIZATION_NOT_FOUND'
    assert counts(app) == before


@pytest.mark.parametrize('role', ['owner', 'admin'])
def test_organization_authority_does_not_grant_other_event(app, role):
    platform, _ = login(app, 0)
    organizer, uid = login(app, 1)
    oid = organization(platform)
    add_membership(app, uid, oid, role, 'active')
    event = platform.post('/api/admin/sites', json={'parent_id':'platform', 'kind':'event', 'slug':'unauthorized-event', 'title':'Other'}).json()['id']
    before = counts(app)
    assert link(organizer, oid, event).status_code == 403
    assert counts(app)[:2] == before[:2]
    with app.state.engine.connect() as tx:
        assert tx.scalar(select(func.count()).select_from(audit).where(audit.c.action == 'participation_added')) == 0
        assert tx.scalar(select(func.count()).select_from(audit).where(audit.c.action == 'scope_denied')) == 1
