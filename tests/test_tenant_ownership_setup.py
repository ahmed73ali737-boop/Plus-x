import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from app.api.errors import install_error_handlers
from app.api.tenant_ownership_setup_routes import install_tenant_ownership_setup_routes
from app.domain.errors import Forbidden, Unauthenticated, fail
from app.infrastructure.persistence.tenant_ownership_setup_repository import SqlTenantOwnershipSetup
from test_tenant_ownership_plan import populate, proposal


@pytest.fixture
def setup(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'setup.sqlite'))
    populate(engine)
    with engine.begin() as tx:
        tx.exec_driver_sql('CREATE TABLE px_resource_cutover (id TEXT PRIMARY KEY, '
                          'snapshot_plan_sha256 TEXT, plan_sha256 TEXT, applied_at TEXT)')
    app = FastAPI()
    install_error_handlers(app)
    def identify(request, tx, mutation=False):
        role = request.headers.get('X-Test-Role')
        if not role:
            fail('LOGIN_REQUIRED', Unauthenticated)
        if mutation and request.headers.get('X-CSRF') != 'valid':
            fail('CSRF_INVALID', Forbidden)
        return {'id': 'u', 'role': role}, {}
    install_tenant_ownership_setup_routes(app, engine, identify, SqlTenantOwnershipSetup())
    with TestClient(app) as client:
        client.headers.update({'X-Test-Role': 'platform', 'X-CSRF': 'valid'})
        yield client, engine
    engine.dispose()


PATH = '/api/admin/tenant-ownership-setup'


def test_platform_only_and_csrf(setup):
    client, _ = setup
    for role in ('organizer', 'agency', 'attendee'):
        for suffix, body in (('', None), ('/validate', {'plan': proposal()}),
                             ('/export', {'plan': proposal(), 'expected_fingerprint': 'x'})):
            response = client.get(PATH, headers={'X-Test-Role': role}) if body is None else client.post(
                PATH + suffix, json=body, headers={'X-Test-Role': role})
            assert response.status_code == 403
    client.headers.pop('X-Test-Role')
    assert client.get(PATH).status_code == 401
    client.headers['X-Test-Role'] = 'platform'
    client.headers.pop('X-CSRF')
    assert client.post(PATH + '/validate', json={'plan': proposal()}).status_code == 403


def test_prepare_validate_export_no_writes_no_inferred_owners(setup):
    client, engine = setup
    response = client.get(PATH)
    assert response.headers['cache-control'] == 'no-store'
    data = response.json()
    assert data['mode'] == 'prepare_only' and 'assignments' not in data
    assert data['components'] == [{'event_ids': ['e'], 'agency_ids': ['a'], 'organization_ids': ['o']}]
    assert 'SECRET' not in response.text
    assert not {'users', 'devices', 'sites', 'participations'} & data.keys()
    missing = client.post(PATH + '/validate', json={'plan': {'schema': proposal()['schema'], 'assignments': []}}).json()
    assert not missing['report']['valid']
    assert {b['code'] for b in missing['report']['blockers']} == {'MISSING_ASSIGNMENT'}
    validated = client.post(PATH + '/validate', json={'plan': proposal()}).json()
    assert validated['report']['valid']
    exported = client.post(PATH + '/export', json={'plan': validated['plan'],
                          'expected_fingerprint': validated['report']['snapshot_plan_sha256']})
    assert exported.status_code == 200
    assert not exported.json()['report']['enforcement_applied']
    assert not exported.json()['report']['migration_applied']
    with engine.connect() as tx:
        assert tx.exec_driver_sql('SELECT count(*) FROM px_resource_cutover').scalar() == 0


def test_changed_snapshot_and_invalid_crosslinks_block_export(setup):
    client, engine = setup
    validated = client.post(PATH + '/validate', json={'plan': proposal()}).json()
    body = {'plan': proposal(), 'expected_fingerprint': validated['report']['snapshot_plan_sha256']}
    with engine.begin() as tx:
        tx.exec_driver_sql("UPDATE px_tenant_ownerships SET revision=revision+1 WHERE tenant_id='t'")
    assert client.post(PATH + '/export', json=body).json()['detail'] == 'PREFLIGHT_CHANGED'
    split = proposal()
    split['assignments'][0]['tenant_id'] = 't2'
    assert 'SPLIT_COMPONENT' in {b['code'] for b in client.post(PATH + '/validate', json={'plan': split}).json()['report']['blockers']}
    with engine.begin() as tx:
        tx.exec_driver_sql("UPDATE px_devices SET site_id='private-invalid-site'")
    response = client.post(PATH + '/validate', json={'plan': proposal()})
    assert 'INVALID_REFERENCE' in {b['code'] for b in response.json()['report']['blockers']}
    assert 'private-invalid-site' not in response.text
    assert client.post(PATH + '/export', json=body).json()['detail'] == 'OWNERSHIP_PLAN_INVALID'


def test_after_cutover_receipt_only_even_if_inventory_unavailable(setup):
    client, engine = setup
    with engine.begin() as tx:
        tx.exec_driver_sql("INSERT INTO px_resource_cutover VALUES ('active','fingerprint','plan','today')")
        tx.exec_driver_sql('DROP TABLE px_sites')
    data = client.get(PATH).json()
    assert set(data) == {'mode', 'receipt'} and data['mode'] == 'applied'
    for endpoint in ('validate', 'export'):
        response = client.post(PATH + '/' + endpoint, json={'plan': proposal()})
        assert response.status_code == 409 and response.json()['detail'] == 'OWNERSHIP_SETUP_CLOSED'


@pytest.mark.parametrize('plan', [None, {}, {'schema': 'plusx.tenant-ownership-plan/1', 'assignments': [None]}])
def test_malformed_plan_is_safe_validation_error(setup, plan):
    assert setup[0].post(PATH + '/validate', json={'plan': plan}).json()['detail'] == 'INVALID_PLAN'
