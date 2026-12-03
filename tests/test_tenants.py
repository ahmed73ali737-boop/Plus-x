from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from fastapi.testclient import TestClient
from app.server import create_app

PREFIX = '/api/account/tenants'


def login(app, index):
    client = TestClient(app)
    auth = client.post('/api/auth/login', json=app.state.seed_credentials[index])
    assert auth.is_success
    client.headers['X-CSRF'] = auth.json()['csrf']
    return client, auth.json()['user']['id']


@pytest.fixture
def app(tmp_path):
    native = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    url = 'sqlite:///'+str(tmp_path/'tenant.sqlite')
    admin_engine = None
    if native:
        admin_engine = create_engine(native)
        schema = 'px_tenant_qa_'+uuid4().hex
        with admin_engine.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA '+schema)
        parsed = make_url(native)
        url = parsed.set(query={**parsed.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    try:
        yield create_app(url,origin='http://testserver',seed_demo=True)
    finally:
        if admin_engine is not None:
            with admin_engine.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
            admin_engine.dispose()


def test_creation_retries_and_cross_tenant_controls(app):
    owner, owner_id = login(app, 1)
    member, member_id = login(app, 2)
    outsider, _ = login(app, 0)  # Platform role has no implicit workspace membership.
    payload = {'name':'Exhibition team','request_key':uuid4().hex}
    assert owner.post(PREFIX,json=payload,headers={'X-CSRF':'wrong'}).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _:owner.post(PREFIX,json=payload),range(2)))
    assert all(r.is_success for r in results)
    tenant = results[0].json()
    assert results[1].json() == tenant
    assert owner.post(PREFIX,json={**payload,'name':'Another'}).status_code == 409
    path = PREFIX+'/'+tenant['id']
    assert owner.get(PREFIX).json()['tenants'] == [tenant]
    assert outsider.get(path).status_code == 404
    assert outsider.get(PREFIX).json()['tenants'] == []
    assert outsider.post(path+'/invitations',json={}).status_code == 404
    invite = owner.post(path+'/invitations',json={}).json()
    assert invite['token'] not in owner.get(path).text
    token = {'token':invite['token']}
    assert member.post(PREFIX+'/invitations/inspect',json=token).json()['name'] == tenant['name']
    assert member.get(path).status_code == 404
    assert member.post(PREFIX+'/invitations/accept',json=token,headers={'X-CSRF':'wrong'}).status_code==403
    assert member.post(PREFIX+'/invitations/accept',json=token).is_success
    assert outsider.post(PREFIX+'/invitations/accept',json=token).status_code == 404
    assert member.get(path).json()['tenant']['role'] == 'member'
    assert member.post(path+'/invitations',json={}).status_code == 403
    assert member.delete(path+'/members/'+owner_id).status_code == 403
    assert owner.delete(path+'/members/'+owner_id).status_code == 409
    second = member.post(PREFIX,json={**payload,'name':'Second space'}).json()
    assert len(member.get(PREFIX).json()['tenants']) == 2
    assert member.delete(path+'/members/'+member_id).is_success
    assert member.get(path).status_code == 404
    assert member.get(PREFIX+'/'+second['id']).is_success
    cancelled = owner.post(path+'/invitations',json={}).json()
    assert owner.delete(path+'/invitations/'+cancelled['id'],headers={'X-CSRF':'wrong'}).status_code==403
    assert owner.delete(path+'/invitations/'+cancelled['id']).is_success
    assert member.post(PREFIX+'/invitations/accept',json={'token':cancelled['token']}).status_code == 404
    owner.close(); member.close(); outsider.close()


def test_invitation_claim_race_expiry_and_session_restrictions(app):
    from sqlalchemy import select, update
    from app.db import users
    from app.infrastructure.persistence.tenant_tables import tenant_invitations as invitations
    from app.core.security import digest
    owner, owner_id = login(app,0)
    first, first_id = login(app,1)
    second, second_id = login(app,2)
    payload = {'name':'Private space','request_key':uuid4().hex}
    path = PREFIX+'/'+owner.post(PREFIX,json=payload).json()['id']
    invite = owner.post(path+'/invitations').json()
    with app.state.engine.begin() as tx:
        row = tx.execute(select(invitations).where(invitations.c.id==invite['id'])).mappings().one()
        assert row['token_digest']==digest(invite['token']) and invite['token'] not in str(row)
    token = {'token':invite['token']}
    def accept(client):
        return client.post(PREFIX+'/invitations/accept',json=token).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(accept,[first,second]))
    assert sorted(codes)==[200,404]
    winner, winner_id = (first, first_id) if codes[0]==200 else (second,second_id)
    assert accept(winner)==200
    assert owner.delete(path+'/members/'+winner_id).is_success
    assert accept(winner)==404
    expired = owner.post(path+'/invitations').json()
    with app.state.engine.begin() as tx:
        tx.execute(update(invitations).where(invitations.c.id==expired['id']).values(expires_at='2000-01-01T00:00:00+00:00'))
    assert first.post(PREFIX+'/invitations/accept',json={'token':expired['token']}).status_code==404
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==owner_id).values(must_change_password=1))
    assert owner.get(path).status_code==428
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==owner_id).values(active=0))
    assert owner.get(path).status_code==401
    owner.close(); first.close(); second.close()
