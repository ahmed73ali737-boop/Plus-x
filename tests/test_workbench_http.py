"""End-to-end metadata governance using two independent local HTTP sessions."""
import json
from uuid import uuid4

import httpx

from tests.test_admission_http_ack import running_server


def post(client, path, **body):
    response = client.post(path, json={'request_key': uuid4().hex, **body})
    assert response.is_success, (path, response.text)
    return response.json()


def test_publish_review_transition_replay_and_tenant_isolation(tmp_path):
    tenants = '/api/account/tenants'
    with running_server(tmp_path) as (base, owner), httpx.Client(base_url=base, trust_env=False) as peer:
        accounts = json.loads((tmp_path / 'accounts.json').read_text())
        for client, account in zip((owner, peer), accounts[1:3]):
            login = client.post('/api/auth/login', json=account)
            login.raise_for_status()
            client.headers.update({'X-CSRF': login.json()['csrf'], 'Origin': base})
        tenant = tenants + '/' + post(owner, tenants, name='Workflow')['id']
        other = tenants + '/' + post(peer, tenants, name='Separate')['id'] + '/metadata'
        root = tenant + '/metadata'
        definitions = root + '/definitions'
        assert peer.get(definitions).status_code in (403, 404)
        owner_id = owner.get(definitions).json()['members'][0]['id']
        token = owner.post(tenant + '/invitations', json={}).json()['token']
        peer.post(tenants + '/invitations/accept', json={'token': token}).raise_for_status()
        reviewer, = [u['id'] for u in owner.get(definitions).json()['members'] if u['id'] != owner_id]
        templates = owner.get(root + '/templates').json()['templates']
        schema = next(t['schema'] for t in templates if t['key'] == 'customers')
        schema['access']['read'].append('member')
        schema['access']['transition'].append('member')
        schema['fields'][0]['read_roles'].append('member')
        schema['transitions'][0].update(requires_approval=True, approver_roles=['member'])
        draft = post(owner, definitions, schema=schema)['definition']
        url = definitions + '/' + draft['id']
        submission = post(owner, url + '/submit', reviewer_id=reviewer, revision=draft['revision'])
        decision = dict(decision='approve', reason='Reviewed', revision=submission['definition']['revision'])
        assert owner.post(url + '/decision', json=dict(decision, request_key=uuid4().hex)).status_code in (403, 409)
        published = post(peer, url + '/decision', **decision)
        assert published['definition']['published_version'] == 1
        records = root + '/records'
        command = dict(definition_id=draft['id'], values={'name': 'Customer', 'notes': 'Owner only'},
                       request_key=uuid4().hex)
        record = post(owner, records, **command)['record']
        assert post(owner, records, **command)['record']['id'] == record['id']
        assert owner.get(records).json()['total'] == 1
        detail = records + '/' + record['id']
        assert peer.get(other + '/records/' + record['id']).status_code == 404
        assert peer.get(other + '/definitions/' + draft['id']).status_code == 404
        assert peer.get(detail).json()['record']['values'] == {'name': 'Customer'}
        assert peer.get(records, params={'q': 'Owner only'}).json()['total'] == 0
        proposed = post(owner, detail + '/actions', reviewer_id=reviewer, revision=record['revision'],
                        transition='retire', reason='End of service')['record']
        assert proposed['state'] == 'active'
        pending = peer.get(detail).json()['pending']
        approval = dict(pending_id=pending['id'], decision='approve', revision=proposed['revision'],
                        request_key=uuid4().hex)
        assert owner.post(detail + '/decision', json=approval).status_code in (403, 409)
        approved = post(peer, detail + '/decision', **approval)['record']
        assert approved['state'] == 'retired'
        assert post(peer, detail + '/decision', **approval)['replayed']
        assert owner.get(detail).json()['record']['revision'] == approved['revision']

        batch = dict(request_key=uuid4().hex, definition_id=draft['id'],
                     rows=[{'name': 'First'}, {'name': 'Second'}])
        preview = root + '/records-import-preview'
        apply = root + '/records-import'
        assert not peer.post(preview, json=batch).is_success
        invalid = dict(batch, rows=[{'name': 'Valid'}, {'name': []}])
        assert 'METADATA_ROW_2' in owner.post(preview, json=invalid).text
        quote = post(owner, preview, **batch)
        assert quote['count'] == 2 and owner.get(records).json()['total'] == 1
        batch.update(preview_hash=quote['preview_hash'])
        assert owner.post(apply, json=dict(batch, rows=batch['rows'][::-1])).status_code == 409
        saved = post(owner, apply, **batch)
        retry = post(owner, apply, **batch)
        assert retry['replayed'] and retry['record_ids'] == saved['record_ids']
        assert owner.get(records).json()['total'] == 3
