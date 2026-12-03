"""A tenant owner remains an ordinary global account across feature boundaries."""
from uuid import uuid4

from fastapi.testclient import TestClient

from app.server import create_app
from account_approval_support import prepare_review_admin, register_approved


def test_personal_account_can_own_space_without_global_admin_authority(tmp_path):
    app = create_app('sqlite:///' + str(tmp_path / 'boundaries.sqlite'),
                     origin='http://testserver', seed_demo=True)
    prepare_review_admin(app)
    with TestClient(app) as owner, TestClient(app) as platform:
        auth = register_approved(app, owner, phone='+967777432198',
                                 password='Tenant-Owner-Test-2026!')
        assert auth['user']['role'] == 'attendee'
        created = owner.post('/api/account/tenants', json={
            'name': 'Independent support space', 'request_key': uuid4().hex})
        assert created.status_code == 200, created.text
        tenant_id = created.json()['id']
        assert created.json()['role'] == 'owner'
        path = '/api/account/tenants/' + tenant_id

        assert owner.get('/api/auth/me').json()['user']['role'] == 'attendee'
        assert owner.get('/api/admin/commercial/plans').status_code == 403
        assert owner.post('/api/admin/sites/agency-01/devices', json={
            'name': 'Unauthorized legacy device', 'device_type': 'kiosk'}).status_code == 403

        ticket = owner.post(path + '/support', json={
            'kind': 'request', 'subject': 'Tenant owner support',
            'body': 'Private synthetic conversation', 'request_key': uuid4().hex})
        assert ticket.status_code == 200, ticket.text
        ticket_path = path + '/support/' + ticket.json()['id']
        assert owner.get(ticket_path).status_code == 200

        signed = platform.post('/api/auth/login', json=app.state.seed_credentials[0])
        assert signed.status_code == 200
        platform.headers['X-CSRF'] = signed.json()['csrf']
        assert platform.get('/api/admin/commercial/plans').status_code == 200
        assert platform.get(path).status_code == 404
        assert platform.get(path + '/support').status_code == 404
        assert platform.get(ticket_path).status_code == 404
