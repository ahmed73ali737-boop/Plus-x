"""Direct phone/password registration and scoped recovery, with no OTP at all."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.engine import make_url

from app.core.security import verify_password
from app.db import audit, metadata, user_phones, users
from app.server import create_app
from account_approval_support import prepare_review_admin, approve_request, register_approved

PASSWORD = 'My-Personal-Password-2026!'
PHONE = '+967777123456'


@pytest.fixture
def system(monkeypatch, tmp_path):
    monkeypatch.setenv('PULSEX_ENV', 'test')
    monkeypatch.setenv('REQUIRE_POSTGRES', 'false')
    # An old environment flag must not restore the superseded OTP behavior.
    monkeypatch.setenv('PULSEX_OTP_MODE', 'mock')
    url = 'sqlite:///' + str(tmp_path / 'phone.sqlite')
    admin_engine = None
    native = os.environ.get('PX_ACCOUNT_TEST_DATABASE_URL')
    if native:
        admin_engine = create_engine(native)
        schema = 'px_phone_qa_' + uuid.uuid4().hex
        with admin_engine.begin() as conn:
            conn.exec_driver_sql('CREATE SCHEMA ' + schema)
        parsed = make_url(native)
        url = parsed.set(query={**parsed.query, 'options': '-csearch_path=' + schema}).render_as_string(hide_password=False)
    try:
        app = create_app(url, origin='http://testserver', seed_demo=True)
        with TestClient(app) as client:
            prepare_review_admin(app)
            yield app, client
    finally:
        if admin_engine:
            with admin_engine.begin() as conn:
                conn.exec_driver_sql('DROP SCHEMA ' + schema + ' CASCADE')
            admin_engine.dispose()


def register(client, phone=PHONE, **extra):
    return client.post('/api/auth/register', json={
        'name': 'New Phone User', 'phone': phone, 'password': PASSWORD,
        'confirmation': PASSWORD, **extra})


def login_as(client, account):
    response = client.post('/api/auth/login', json=account)
    assert response.status_code == 200, response.text
    client.headers['X-CSRF'] = response.json()['csrf']
    return response.json()


def admin(client, app):
    return login_as(client, app.state.seed_credentials[0])


def test_register_phone_waits_for_approval_without_granting_admin(system):
    app,client=system
    response=register(client,role='platform',scope_id='platform',active=0,email='attacker@example.test')
    assert response.status_code==200,response.text
    assert response.json()['status']=='pending' and 'user' not in response.json() and 'csrf' not in response.json()
    assert client.get('/api/auth/me').status_code==401
    assert client.post('/api/auth/login',json={'phone':PHONE,'password':PASSWORD}).status_code==401
    approve_request(app,response.json())
    data=login_as(client,{'phone':PHONE,'password':PASSWORD})
    assert data['user']['phone']==PHONE and data['user']['email'] is None
    assert data['user']['role']=='attendee' and data['user']['scope_id'] is None
    for path in ('/api/admin/sites','/api/admin/signup-requests','/api/admin/organizations','/api/admin/admission/events'):
        assert client.get(path).status_code==403
    with app.state.engine.connect() as conn:
        saved=conn.execute(select(users).where(users.c.id==data['user']['id'])).mappings().one()
        assert verify_password(PASSWORD,saved['password_hash'])


@pytest.mark.parametrize('phone', ['777123456', '0777123456', '967777123456', '00967777123456', '+967 777 123 456', '٧٧٧١٢٣٤٥٦'])
def test_phone_normalization_prevents_duplicate_accounts(system, phone):
    app, client = system
    register_approved(app,client,phone=PHONE,password=PASSWORD)
    assert register(client, phone).status_code == 409
    assert client.post('/api/auth/login', json={'phone': phone, 'password': PASSWORD}).status_code == 200


@pytest.mark.parametrize('phone', ['', 'abc777123456', '+967123456789', '+000777123456', '123', '0000'])
def test_invalid_phone_fails_without_creating_a_user(system, phone):
    app, client = system
    with app.state.engine.connect() as conn:
        before = len(conn.execute(select(users)).all())
    assert register(client, phone).status_code == 422
    with app.state.engine.connect() as conn:
        assert len(conn.execute(select(users)).all()) == before


def test_confirmation_short_password_and_wrong_login_are_rejected(system):
    _, client = system
    assert register(client, confirmation='Different-Password-2026!').status_code == 422
    assert register(client, password='0000', confirmation='0000').status_code == 422
    assert register(client).status_code == 200
    assert client.post('/api/auth/login', json={'phone': PHONE, 'password': '0000'}).status_code == 401
    assert client.post('/api/auth/login', json={'email': 'tel:' + PHONE, 'password': PASSWORD}).status_code == 401


def test_no_otp_routes_even_with_old_mock_environment_flag(system):
    _, client = system
    options = client.get('/api/auth/options').json()
    assert options['verification_required'] is False
    for path in ('/api/auth/otp/request', '/api/auth/otp/verify'):
        assert client.post(path, json={'phone': PHONE, 'code': '0000'}).status_code in (404,405)
    assert client.post('/api/auth/password/reset', json={'phone': PHONE, 'password': PASSWORD}).status_code == 403


def test_legacy_account_adds_phone_with_current_password_and_keeps_identity(system):
    app, client = system
    legacy = app.state.seed_credentials[1]
    old = login_as(client, legacy)['user']
    assert client.post('/api/auth/phone', json={'phone': PHONE, 'current': 'wrong'}).status_code == 401
    assert client.post('/api/auth/phone', json={'phone': PHONE, 'current': legacy['password']}).status_code == 200
    assert client.get('/api/auth/me').status_code == 401
    current = login_as(client, {'phone': PHONE, 'password': legacy['password']})['user']
    assert (current['id'], current['role'], current['scope_id']) == (old['id'], old['role'], old['scope_id'])
    assert current['email'] == legacy['email']
    assert client.post('/api/auth/phone', json={'phone': '+967777123457', 'current': legacy['password']}).status_code == 409
    assert client.post('/api/auth/login', json=legacy).status_code == 200


def test_phone_cannot_be_taken_from_an_existing_account(system):
    app, client = system
    register_approved(app,client,phone=PHONE,password=PASSWORD)
    admin(client, app)
    assert client.post('/api/auth/phone', json={'phone': PHONE, 'current': app.state.seed_credentials[0]['password']}).status_code == 409


def test_self_password_change_revokes_every_session(system):
    app, client = system
    registered = register_approved(app,client,phone=PHONE,password=PASSWORD)
    client.headers['X-CSRF'] = registered['csrf']
    with TestClient(app) as other:
        login_as(other, {'phone': PHONE, 'password': PASSWORD})
        response = client.post('/api/auth/password', json={'current': PASSWORD, 'password': 'Changed-By-Me-2026!', 'confirmation': 'Changed-By-Me-2026!'})
        assert response.status_code == 200
        assert other.get('/api/auth/me').status_code == 401
        assert client.get('/api/auth/me').status_code == 401
        assert client.post('/api/auth/login', json={'phone': PHONE, 'password': PASSWORD}).status_code == 401
        assert client.post('/api/auth/login', json={'phone': PHONE, 'password': 'Changed-By-Me-2026!'}).status_code == 200


def test_assisted_recovery_requires_staff_acknowledgment_and_single_use(system):
    from app.core.security import digest
    from app.application.account_service import open_session
    from app.domain import Unauthenticated
    app, client = system
    data = register_approved(app, client, phone=PHONE, password=PASSWORD)
    user_id = data['user']['id']
    with app.state.engine.connect() as db:
        prior = dict(db.execute(select(users).where(users.c.id==user_id)).mappings().one())
    issue = '/api/admin/users/'+user_id+'/password/reset'
    consume = '/api/auth/recovery/complete'
    with TestClient(app) as staff:
        admin(staff, app)
        assert staff.post(issue, json={}).status_code == 422
        assert staff.post(issue, json={'identity_checked': True}, headers={'X-CSRF':'wrong'}).status_code == 403
        assert client.get('/api/auth/me').is_success
        issued = staff.post(issue, json={'identity_checked': True})
        assert issued.is_success and 'temporary_password' not in issued.json()
        token = issued.json()['recovery_token']
        replacement = staff.post(issue, json={'identity_checked': True}).json()['recovery_token']
    # A login that verified the previous hash before staff committed cannot create a late session.
    with pytest.raises(Unauthenticated), app.state.engine.begin() as db:
        open_session(db,prior)
    new_password = 'Recovered-By-Owner-2026!'
    def body(secret):
        return {'token':secret, 'password':new_password, 'confirmation':new_password}
    assert client.get('/api/auth/me').status_code == 401
    assert client.post('/api/auth/login',json={'phone': PHONE,'password': PASSWORD}).status_code == 401
    with app.state.engine.connect() as db:
        row = db.execute(select(users).where(users.c.id==user_id)).mappings().one()
        assert row['recovery_digest'] == digest(replacement) and replacement not in str(row)
        records=db.execute(select(audit).where(audit.c.action=='admin_password_reset')).mappings().all()
        assert len(records)==2 and replacement not in str(records)
        assert all(record['details']=={'target_user_id':user_id,'staff_identity_check_acknowledged':True}
                   for record in records)
    assert client.post(consume, json=body(token)).status_code == 403
    assert client.post(consume, json=body(replacement),headers={'Origin':'https://unrelated.invalid'}).status_code == 403
    assert client.post(consume,json={**body(replacement),'confirmation':'mismatch'}).status_code == 422
    def redeem(_):
        with TestClient(app) as recipient:
            return recipient.post(consume,json=body(replacement)).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(redeem,range(2))) == [200,403]
    assert client.post(consume, json=body(replacement)).status_code == 403
    assert client.get('/api/auth/me').status_code == 401
    login_as(client,{'phone':PHONE,'password':new_password})
    alerts=client.get('/api/account/notifications').json()['items']
    assert alerts and replacement not in str(alerts) and new_password not in str(alerts)
    assert client.post('/api/auth/logout').is_success
    with app.state.engine.connect() as db:
        signed_out = db.execute(select(audit).where(audit.c.action=='logout',audit.c.user_id==user_id)).mappings().all()
        assert signed_out and all(row['details']=={} for row in signed_out)


def test_suspended_user_cannot_login_or_reset(system):
    app, client = system
    target = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']['id']
    with app.state.engine.begin() as conn:
        conn.execute(update(users).where(users.c.id == target).values(active=0))
    assert client.get('/api/auth/me').status_code == 401
    assert client.post('/api/auth/login', json={'phone': PHONE, 'password': PASSWORD}).status_code == 401
    admin(client, app)
    assert client.post('/api/admin/users/' + target + '/password/reset', json={}).status_code == 409


def test_phone_only_business_request_is_pending_and_approval_is_not_replayed(system):
    app, client = system
    registered = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']
    payload = {'site_id': 'event-demo', 'requested_role': 'participant', 'organization_name': 'Phone Org', 'contact_name': 'Owner', 'phone': PHONE}
    response = client.post('/api/signup-request', json=payload)
    assert response.status_code == 200, response.text
    pending=response.json()
    assert pending['grants_access'] is False
    assert client.get('/api/admin/signup-requests').status_code==403
    reviewed=approve_request(app,pending)
    signed_in=login_as(client,{'phone':PHONE,'password':PASSWORD})['user']
    assert signed_in['id']==registered['id'] and signed_in['role']=='attendee' and signed_in['management_access']
    assert client.get('/api/admin/sites/'+reviewed['result_site_id']).status_code==200
    assert client.get('/api/admin/signup-requests').status_code==403


def test_operator_can_create_phone_staff_and_reset_only_in_scope(system):
    app, client = system
    platform_user = admin(client, app)['user']['id']
    created = client.post('/api/admin/sites/agency-01/users', json={'name': 'Phone Staff', 'phone': PHONE})
    assert created.status_code == 200, created.text
    approve_request(app,created.json())
    user = next(row for row in client.get('/api/admin/sites/agency-01/users').json()['users'] if row['phone'] == PHONE)
    assert user['email'] is None
    login_as(client, app.state.seed_credentials[1])
    assert client.post('/api/admin/users/' + user['id'] + '/password/reset', json={'identity_checked':True}).status_code == 200
    assert client.post('/api/admin/users/' + platform_user + '/password/reset', json={}).status_code == 403


def test_denied_admin_recovery_is_generic_audited_and_has_no_effect(system):
    app, client = system
    with TestClient(app) as target:
        platform = admin(target, app)['user']['id']
        actor = login_as(client, app.state.seed_credentials[1])['user']['id']
        denied = []
        for user_id in [platform, 'unknown-private-account-id']:
            response = client.post(f'/api/admin/users/{user_id}/password/reset', json={})
            denied.append((response.status_code, response.json()))
        assert denied == [(403, {'detail': 'FORBIDDEN_SCOPE'})] * 2
        assert target.get('/api/auth/me').json()['user']['id'] == platform
        assert target.get('/api/account/notifications').json()['items'] == []
    with app.state.engine.connect() as conn:
        events = conn.execute(select(audit).where(audit.c.action == 'admin_password_reset_denied')).mappings().all()
        assert len(events) == 2
        assert all(e['user_id'] == actor and e['site_id'] is None
                   and e['details'] == {'reason': 'FORBIDDEN_SCOPE'} for e in events)
        assert conn.execute(select(audit.c.id).where(audit.c.action == 'admin_password_reset')).first() is None


def test_concurrent_registration_creates_exactly_one_phone_account(system):
    app, _ = system
    def attempt(_):
        with TestClient(app) as client:
            return register(client).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [200, 409]
    with app.state.engine.connect() as conn:
        assert len(conn.execute(select(user_phones)).all()) == 0
        from app.account_requests_db import account_requests
        assert len(conn.execute(select(account_requests)).all()) == 1


def test_additive_phone_migration_replays_and_preserves_legacy_users(system):
    from tools.migrate_postgres import execute_script
    app, _ = system
    source = (Path(__file__).resolve().parents[1] / 'ops/011_phone_accounts.sql').read_text()
    with app.state.engine.begin() as conn:
        before = list(conn.execute(select(users)).mappings())
        user_phones.drop(conn)
        execute_script(conn, source)
        execute_script(conn, source)
        assert list(conn.execute(select(users)).mappings()) == before


def test_cross_origin_registration_rejected(system):
    _, client = system
    response = client.post('/api/auth/register', headers={'Origin': 'https://other.example'}, json={'phone': PHONE})
    assert response.status_code == 403


def test_platform_can_suspend_and_reactivate_phone_account(system):
    app, client = system
    target = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']['id']
    client.headers['X-CSRF'] = client.get('/api/auth/me').json()['csrf']
    assert client.patch('/api/admin/users/' + target, json={'active': False}).status_code == 403
    platform = admin(client, app)['user']['id']
    assert client.patch('/api/admin/users/' + platform, json={'active': False}).status_code == 409
    assert client.patch('/api/admin/users/' + target, json={'active': 'false'}).status_code == 422
    assert client.patch('/api/admin/users/' + target, json={'active': False}).status_code == 200
    with TestClient(app) as other:
        assert other.post('/api/auth/login', json={'phone': PHONE, 'password': PASSWORD}).status_code == 401
        assert client.patch('/api/admin/users/' + target, json={'active': True}).status_code == 200
        assert other.post('/api/auth/login', json={'phone': PHONE, 'password': PASSWORD}).status_code == 200


def test_phone_committee_account_and_registered_attendee_keep_scoped_roles(system):
    app, client = system
    target = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']['id']
    admin(client, app)
    assigned = client.post('/api/admin/events/event-demo/committee', json={'phone': PHONE, 'role': 'scanner'})
    assert assigned.status_code == 200, assigned.text
    assert approve_request(app,assigned.json())['user_id'] == target
    login_as(client, {'phone': PHONE, 'password': PASSWORD})
    permissions = client.get('/api/admin/events/event-demo/permissions').json()['permissions']
    assert 'guests.checkin' in permissions and 'committee.manage' not in permissions
    assert client.get('/api/admin/sites/event-demo').status_code == 403
    assert client.get('/api/admin/signup-requests').status_code == 403
    admin(client, app)
    created = client.post('/api/admin/events/event-demo/committee', json={'phone': '+967777123458', 'role': 'reception', 'name': 'Phone Crew', 'create_account': True})
    assert created.status_code == 200, created.text
    assert created.json()['phone'] == '+967777123458' and created.json()['email'] is None
    approve_request(app,created.json())
    rows = client.get('/api/admin/events/event-demo/committee').json()['assignments']
    assert any(row['phone'] == '+967777123458' and row['email'] is None for row in rows)


def test_real_http_registration_waits_for_approval_without_verification(tmp_path):
    import json
    from test_admission_http_ack import running_server
    with running_server(tmp_path) as (_, client):
        response=register(client);assert response.status_code==200,response.text
        assert client.get('/api/auth/me').status_code==401
        accounts=json.loads((tmp_path/'accounts.json').read_text())
        credential=next(a for a in accounts if a['role']=='platform')
        auth=client.post('/api/auth/login',json=credential);client.headers['X-CSRF']=auth.json()['csrf']
        reviewed=client.patch('/api/admin/account-requests/'+response.json()['id'],json={'status':'approved'})
        assert reviewed.status_code==200,reviewed.text
        assert client.post('/api/auth/logout',json={}).status_code==200
        assert client.post('/api/auth/login',json={'phone':PHONE,'password':PASSWORD}).status_code==200


def test_organization_user_creation_and_existing_phone_membership(system):
    app, client = system
    registered = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']['id']
    admin(client, app)
    linked = client.post('/api/admin/organizations/org-01/users', json={'name': 'Existing owner', 'phone': PHONE, 'role': 'editor'})
    assert linked.status_code == 200, linked.text
    approve_request(app,linked.json())
    signed = login_as(client, {'phone': PHONE, 'password': PASSWORD})['user']
    assert signed['id'] == registered and signed['role'] == 'attendee'
    assert client.get('/api/admin/sites/agency-01').status_code == 200
    admin(client, app)
    created = client.post('/api/admin/organizations/org-01/users', json={'name': 'New owner', 'phone': '+967777123459', 'role': 'editor'})
    assert created.status_code == 200, created.text
    assert created.json()['email'] is None
    approve_request(app,created.json(),password=PASSWORD)
    signed = login_as(client, {'phone': '+967777123459', 'password': PASSWORD})
    assert signed['user']['must_change_password'] is False


def test_organization_person_can_get_phone_account_without_email(system):
    app, client = system
    admin(client, app)
    person = client.post('/api/admin/organizations/org-01/people', json={'name': 'Phone Person', 'phone': PHONE})
    assert person.status_code == 200, person.text
    result = client.post('/api/admin/organizations/org-01/people/' + person.json()['id'] + '/account', json={'role': 'editor'})
    assert result.status_code == 200, result.text
    assert result.json()['phone'] == PHONE and result.json()['email'] is None
    approve_request(app,result.json(),password=PASSWORD)
    state = login_as(client, {'phone': PHONE, 'password': PASSWORD})
    assert state['user']['must_change_password'] is False


def test_registered_phone_user_receives_private_admin_notifications_and_saves_preferences(system):
    app, client = system
    registered = register_approved(app,client,phone=PHONE,password=PASSWORD)
    client.headers['X-CSRF'] = registered['csrf']
    preferences = {'theme':'dark','text_size':'large','reduce_motion':True,'notifications_enabled':True}
    assert client.put('/api/account/preferences',json=preferences).status_code == 200
    with TestClient(app) as staff:
        admin(staff, app)
        sent = staff.post('/api/admin/notifications',json={'phone':PHONE,'title':'Welcome','body':'Private phone account message'})
        assert sent.status_code == 200, sent.text
        assert staff.get('/api/account/notifications').json()['items'] == []
    assert client.get('/api/account/preferences').json() == preferences
    message = client.get('/api/account/notifications').json()['items'][0]
    assert message['body'] == 'Private phone account message'
    assert client.post('/api/account/notifications/'+message['id']+'/read',json={}).status_code == 200

def test_expiry_and_suspension_permanently_invalidate_assisted_recovery(system):
    app, client = system
    user_id = register_approved(app,client,phone=PHONE,password=PASSWORD)['user']['id']
    admin(client, app)
    issue = '/api/admin/users/'+user_id+'/password/reset'
    complete = '/api/auth/recovery/complete'
    for expired in (True, False):
        token = client.post(issue,json={'identity_checked':True}).json()['recovery_token']
        if expired:
            with app.state.engine.begin() as db:
                db.execute(update(users).where(users.c.id==user_id).values(recovery_expires_at='2000-01-01T00:00:00+00:00'))
        else:
            for active in (False,True):
                assert client.patch('/api/admin/users/'+user_id,json={'active':active}).is_success
        assert client.post(complete,json={'token':token,'password':PASSWORD,'confirmation':PASSWORD}).json()=={'detail':'RECOVERY_UNAVAILABLE'}
