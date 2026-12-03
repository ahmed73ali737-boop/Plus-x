"""Global expiry releases its locks before scoped HTTP authorization starts."""
import pytest
from sqlalchemy import select, update
from test_account_requests_model import store
from test_account_approval import env, submit_public
from app.account_requests_db import account_requests


@pytest.mark.parametrize('path,body',[
    ('/api/admin/sites/event-one/users',{'name':'Wrong scope','email':'wrong-scope@example.test'}),
    ('/api/admin/organizations/org-one/users',{'name':'Wrong scope','email':'wrong-scope@example.test','role':'editor'}),
    ('/api/admin/events/event-one/committee',{'name':'Wrong scope','email':'wrong-scope@example.test','role':'scanner'}),
])
def test_expiry_commits_before_denied_scoped_operation(env,path,body):
    app,engine,anonymous,login=env
    pending=submit_public(anonymous).json()
    with engine.begin() as tx:
        tx.execute(update(account_requests).where(account_requests.c.id==pending['id']).values(
            expires_at='2000-01-01T00:00:00+00:00',created_at='1999-01-01T00:00:00+00:00'))
    response=login('outsider').post(path,json=body)
    assert response.status_code in (403,404),response.text
    # A failed operational transaction neither retains expiry locks nor rolls
    # back the independent lifecycle change and secret erasure.
    with engine.connect() as tx:
        row=tx.execute(select(account_requests).where(account_requests.c.id==pending['id'])).mappings().one()
        assert row['status']=='expired'
        assert row['password_hash'] is None


def test_expired_request_replacement_and_reviewer_filter_remain_correct(env):
    app,engine,anonymous,login=env
    original=submit_public(anonymous).json()
    with engine.begin() as tx:
        tx.execute(update(account_requests).where(account_requests.c.id==original['id']).values(
            expires_at='2000-01-01T00:00:00+00:00',created_at='1999-01-01T00:00:00+00:00'))
    replacement=submit_public(anonymous)
    assert replacement.status_code==200,replacement.text
    assert replacement.json()['id']!=original['id']
    reviewer=login(original['supervisor_id'])
    expired=reviewer.get('/api/admin/account-requests',params={'status':'expired'}).json()['requests']
    assert original['id'] in {row['id'] for row in expired}
    pending=reviewer.get('/api/admin/account-requests',params={'status':'pending'}).json()['requests']
    assert original['id'] not in {row['id'] for row in pending}
    assert replacement.json()['id'] in {row['id'] for row in pending}
