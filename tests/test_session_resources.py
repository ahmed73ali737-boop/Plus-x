"""Real session boundaries, importer and publication. No external identity provider or attendee data."""
import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain import DomainError, default_config, normalize_config, normalize_record
from app.domain.sites import publish
from app.domain.site_config import public_config_without_answer_keys
from app.imports import parse
from app.server import create_app

TEMPLATES = Path(__file__).resolve().parents[1] / 'templates'


def session(code='demo', **fields):
    return dict(dict(kind='session', code=code, title=code, room='قاعة أ١',
                     speakers=['علِي سالم', 'Speaker Two'], start='2030-01-01T23:30:00+03:00',
                     end='2030-01-02T00:45:00+03:00'), **fields)


def config(*records):
    return dict(default_config('Demo', 'event'), records=list(records))


@pytest.mark.parametrize('changes,reason', [
    ({'start': ''}, 'SESSION_RESOURCE_TIMES_REQUIRED'),
    ({'end': ''}, 'SESSION_RESOURCE_TIMES_REQUIRED'),
    ({'room': True}, 'SESSION_RESOURCE_INVALID'),
    ({'room': ' '}, 'SESSION_RESOURCE_INVALID'),
    ({'room': 'a' * 101}, 'SESSION_RESOURCE_INVALID'),
    ({'room': 'A\nB'}, 'SESSION_RESOURCE_INVALID'),
    ({'room': 'قاعة\u202e١'}, 'SESSION_RESOURCE_INVALID'),
    ({'speakers': ['  ']}, 'SESSION_RESOURCE_INVALID'),
    ({'speakers': ['أحمد', 'اَحـمد']}, 'SESSION_SPEAKER_DUPLICATE'),
    ({'speakers': ['A', 'a']}, 'SESSION_SPEAKER_DUPLICATE'),
    ({'speakers': ['A|B']}, 'SESSION_RESOURCE_INVALID'),
    ({'speakers': 'one'}, 'SESSION_SPEAKERS_INVALID'),
    ({'speakers': [str(i) for i in range(13)]}, 'SESSION_SPEAKERS_INVALID'),
])
def test_resource_values(changes, reason):
    with pytest.raises(DomainError, match=reason):
        normalize_config(config(session(**changes)))


@pytest.mark.parametrize('room,names,reason', [
    ('قـاعة   ا1', [], 'SESSION_ROOM_BUSY'),
    ('قاعة أ۱', ['C'], 'SESSION_ROOM_BUSY'),
    ('New', ['علي سالم'], 'SESSION_SPEAKER_BUSY'),
    ('New', ['Other', 'SPEAKER   TWO'], 'SESSION_SPEAKER_BUSY'),
])
def test_conflicts_across_midnight_and_offsets_block_draft_and_publish(room, names, reason):
    nested = session('second', room=room, speakers=names,
                     start='2030-01-01T21:00:00Z', end='2030-01-01T21:05:00Z')
    draft = config(nested, session())
    with pytest.raises(DomainError, match=reason):
        normalize_config(draft)
    with pytest.raises(DomainError, match=reason):
        publish(dict(id='test', published_version=5, draft=draft))


def test_adjacent_and_parallel_sessions_distinct_namespaces_and_hidden_data():
    draft = normalize_config(config(
        session(), session('adjacent', start='2030-01-01T21:45:00Z', end='2030-01-01T22:00:00Z'),
        session('parallel', room='علِي سالم', speakers=['قاعة أ١']),
        session('private', enabled=False, end='', speakers=['غير معلن']),
        session('legacy', room='', speakers=[], start='', end='')))
    assert draft == normalize_config(draft)
    assert 'resource_revision' not in draft['records'][-1]
    assert 'غير معلن' not in str(public_config_without_answer_keys(draft))
    assert draft['records'][3]['speakers'] == ['غير معلن']
    assert len(normalize_config(config(session()))['records']) == 1


def test_change_marker_is_derived_and_ignores_unrelated_fields():
    record = normalize_record(session(resource_revision='untrusted'))
    assert len(record['resource_revision']) == 64
    assert normalize_record(session(body='تفاصيل'))['resource_revision'] == record['resource_revision']
    assert normalize_record(session(room='Room B'))['resource_revision'] != record['resource_revision']
    assert normalize_record(session(speakers=['B']))['resource_revision'] != record['resource_revision']


def test_templates_round_trip_and_failures_have_physical_rows():
    csv = (TEMPLATES / 'Sessions.csv').read_text(encoding='utf-8-sig')
    sample = TEMPLATES / 'Eventna_Sessions.xlsx'
    table = dict(name=sample.name, base64=base64.b64encode(sample.read_bytes()).decode())
    records, errors, _ = parse(table)
    assert not errors and records == parse(dict(kind='session', csv=csv))[0]
    assert normalize_config(config(*records))['records'][0]['speakers'] == ['ريم سالم', 'مازن سليم']
    _, errors, _ = parse(dict(kind='session', csv='code,title,speakers\n\nitem,Title,Alex|alex'))
    assert errors == [dict(sheet='Sessions', row=3, error='SESSION_SPEAKER_DUPLICATE')]
    _, errors, _ = parse(dict(kind='news', csv='code,title,room\nx,Test,Hall'))
    assert errors[0]['error'] == 'UNKNOWN_COLUMN:room'


def test_preview_conflict_commit_permissions_and_atomicity(monkeypatch, tmp_path):
    class Port:
        allowed = True

        def allow(self, decision):
            assert decision.action in ('event.configure', 'event.publish')
            return self.allowed

    port = Port()
    monkeypatch.setenv('PULSEX_SHARED_AUTHORIZATION_MODE', 'Enforce')
    app = create_app('sqlite:///' + str(tmp_path / 'resources.sqlite'), origin='http://testserver',
                     seed_demo=True, shared_authorizer=port)
    path = '/api/admin/sites/event-demo'
    with TestClient(app) as client:
        account = app.state.seed_credentials[0]
        login = client.post('/api/auth/login', json={'email': account['email'], 'password': account['password']})
        client.headers['X-CSRF'] = login.raise_for_status().json()['csrf']
        site = client.get(path).raise_for_status().json()
        draft = site['draft']
        draft['records'] = [session()]
        saved = client.put(path, json={'config': draft, 'draft_rev': site['draft_rev']}).raise_for_status().json()
        draft['records'].append(session('overlap'))
        response = client.put(path, json={'config': draft, 'draft_rev': saved['draft_rev']})
        assert response.status_code in (400, 422) and response.json()['detail'] == 'SESSION_ROOM_BUSY'
        csv = 'code,title,start,end,room\nsecond,Second,2030-01-01T21:00:00Z,2030-01-01T21:05:00Z,قاعة ا1'
        preview = path + '/imports/preview'
        job = client.post(preview, json={'kind': 'session', 'csv': csv}).raise_for_status().json()
        assert not job['valid'] and job['errors'][0]['sessions'] == ['demo', 'second']
        assert client.post(path+'/imports/'+job['id']+'/commit', json={}).status_code >= 400
        payload = dict(kind='session', csv=csv.replace('قاعة ا1', 'قاعة ب'))
        approved = client.post(preview, json=payload).raise_for_status().json()
        commit = path+'/imports/'+approved['id']+'/commit'
        port.allowed = False
        assert client.post(preview, json=payload).status_code == 403
        assert client.post(commit, json={}).status_code == 403
        assert client.get(path).json()['draft_rev'] == saved['draft_rev']
        port.allowed = True
        client.post(commit, json={}).raise_for_status()
        assert client.post(commit, json={}).json()['status'] == 'already_committed'
        after = client.get(path).json()
        assert after['draft_rev'] == saved['draft_rev'] + 1 and len(after['draft']['records']) == 2
        assert 'قاعة ب' not in str(client.get('/api/public/site/demo').json()['config']['records'])
        client.post(path+'/publish', json={'draft_rev': after['draft_rev']}).raise_for_status()
        assert client.get('/api/public/site/demo').json()['config']['records'][1]['room'] == 'قاعة ب'
