"""Prepared preference isolation and removal/rejoin acceptance; not executed yet."""
from uuid import uuid4
from tests.test_tenants import app, login, PREFIX

PATH = '/api/account/tenant-context'


def test_context_is_personal_and_never_grants_membership(app):
    owner, _ = login(app, 1)
    outsider, _ = login(app, 0)
    tenant = owner.post(PREFIX, json={'name': 'Context space', 'request_key': uuid4().hex}).json()
    assert owner.get(PATH).json()['revision'] == 0
    result = owner.put(PATH, json={'tenant_id': tenant['id'], 'revision': 0})
    assert result.json()['tenant']['id'] == tenant['id'] and result.json()['preference_only'] is True
    assert outsider.get(PATH).json()['tenant'] is None
    assert outsider.put(PATH, json={'tenant_id': tenant['id'], 'revision': 0}).status_code == 404
    assert outsider.get(PREFIX + '/' + tenant['id']).status_code == 404


def test_removal_and_rejoin_do_not_reactivate_old_context(app):
    owner, _ = login(app, 1)
    member, member_id = login(app, 2)
    tenant = owner.post(PREFIX, json={'name': 'Membership generation', 'request_key': uuid4().hex}).json()
    path = PREFIX + '/' + tenant['id']
    def join():
        invitation = owner.post(path + '/invitations', json={}).json()
        member.post(PREFIX + '/invitations/accept', json={'token': invitation['token']}).raise_for_status()
    join()
    member.put(PATH, json={'tenant_id': tenant['id'], 'revision': 0}).raise_for_status()
    owner.delete(path + '/members/' + member_id).raise_for_status()
    result = member.get(PATH).json()
    assert result['tenant'] is None and result['unavailable']
    join()
    assert member.get(PATH).json()['unavailable']
    chosen = member.put(PATH, json={'tenant_id': tenant['id'], 'revision': result['revision']})
    assert chosen.json()['tenant']['id'] == tenant['id']


def test_stale_selection_cannot_overwrite_another_window(app):
    owner, _ = login(app, 1)
    first = owner.post(PREFIX, json={'name': 'First', 'request_key': uuid4().hex}).json()
    second = owner.post(PREFIX, json={'name': 'Second', 'request_key': uuid4().hex}).json()
    body = {'tenant_id': first['id'], 'revision': 0}
    owner.put(PATH, json=body).raise_for_status()
    assert owner.put(PATH, json=body).json()['revision'] == 1
    owner.put(PATH, json={'tenant_id': second['id'], 'revision': 1}).raise_for_status()
    assert owner.put(PATH, json=body).status_code == 409
    assert owner.get(PATH).json()['tenant']['id'] == second['id']
