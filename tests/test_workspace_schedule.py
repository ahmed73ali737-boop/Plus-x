"""New tenant booking and calendar feed boundaries on SQLite and isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import base64
from pathlib import Path
import re

import pytest

from app.application.ports import persistence
from app.domain import DomainError, default_config, normalize_config
from app.domain.site_config import public_config_without_answer_keys
from app.imports import parse
from tests.test_tenant_ownership import app, login, PREFIX


def row(code='talk', **kwargs):
    return dict(dict(kind='session', code=code, title='جلسة مشتركة', room='الأولى', room_ref='hall-1',
                     speakers=['أمل سالم', 'علي أحمد'], speaker_refs=['', 'sp-A'], buffer_minutes=15,
                     start='2030-01-01T09:00:00+03:00', end='2030-01-01T10:00:00+03:00'), **kwargs)


def config(*records):
    return dict(default_config('Public', 'event'), records=list(records), welcome=False)


def tenant(client):
    return client.post(PREFIX, json={'name': 'Events', 'request_key': uuid4().hex}).raise_for_status().json()['id']


def create(client, tid, slug):
    result = client.post('/api/admin/sites', json=dict(kind='event', parent_id='platform', title='Test',
                                                       tenant_id=tid, slug=slug))
    assert result.is_success, result.text
    return '/api/admin/sites/' + result.json()['id']


def save(client, path, *records):
    current = client.get(path).raise_for_status().json()
    return client.put(path, json=dict(config=config(*records), draft_rev=current['draft_rev']))


def publish(client, path):
    revision = client.get(path).raise_for_status().json()['draft_rev']
    return client.post(path+'/publish', json={'draft_rev': revision})


@pytest.mark.parametrize('fields,reason', [
    (dict(room_ref='SP/1'), 'SESSION_REF_INVALID'),
    (dict(room=''), 'SESSION_REF_INVALID'),
    (dict(speaker_refs=['SP-1']), 'SESSION_SPEAKER_REFS_INVALID'),
    (dict(speaker_refs=['SP-1', 'sp-1']), 'SESSION_SPEAKER_REFS_INVALID'),
    (dict(buffer_minutes=True), 'SESSION_BUFFER_INVALID'),
    (dict(buffer_minutes='241'), 'SESSION_BUFFER_INVALID'),
    (dict(buffer_minutes='-1'), 'SESSION_BUFFER_INVALID'),
])
def test_explicit_binding_validation(fields, reason):
    with pytest.raises(DomainError, match=reason):
        normalize_config(config(row(**fields)))


def test_refs_and_turnaround_on_renaming_and_public_minimization():
    other = row('second', room='Other', speakers=['New'], speaker_refs=['SP-B'],
                start='2030-01-01T07:14:59Z', end='2030-01-01T08:00:00Z')
    with pytest.raises(DomainError, match='SESSION_ROOM_BUSY'):
        normalize_config(config(row(), other))
    other.update(room_ref='HALL-2', speaker_refs=['sp-a'])
    with pytest.raises(DomainError, match='SESSION_SPEAKER_BUSY'):
        normalize_config(config(row(), other))
    other.update(start='2030-01-01T07:15:00Z')
    result = normalize_config(config(row(), other))
    public = public_config_without_answer_keys(result)
    assert not any(k in str(public) for k in ('room_ref', 'speaker_refs', 'buffer_minutes', 'SP-A'))
    assert result['records'][0]['room_ref'] == 'HALL-1'
    assert result == normalize_config(result)
    assert result['records'][0]['resource_revision'] == normalize_config(config(
        row(room_ref='HALL-3', speaker_refs=[], buffer_minutes=5)))['records'][0]['resource_revision']


def test_new_workbook_columns():
    root = Path(__file__).resolve().parents[1] / 'templates'
    book = (root/'Eventna_Sessions.xlsx').read_bytes()
    excel = parse(dict(name='Programme.xlsx', base64=base64.b64encode(book).decode()))
    csv = (root/'Sessions.csv').read_text(encoding='utf-8-sig')
    assert 'room_ref,speaker_refs,buffer_minutes' in csv and not excel[1]
    assert excel == parse(dict(kind='session', csv=csv))
    records, errors, _ = parse(dict(kind='session', csv=csv.replace(',,,0', ',HALL-1,SP-1|SP-2,15', 1)))
    assert not errors and records[0]['speaker_refs'] == ['SP-1', 'SP-2'] and records[0]['buffer_minutes'] == 15


def test_cross_event_race(app):
    first, _ = login(app, 0)
    other, _ = login(app, 0)
    tid = tenant(first)
    a, b = create(first, tid, 'workspace-a'), create(first, tid, 'workspace-b')
    assert save(first, a, row()).is_success
    assert save(first, b, row(room='other', room_ref='hall-2', speakers=['Alias'], speaker_refs=['SP-a'])).is_success
    barrier = Barrier(2)

    def send(client, path):
        barrier.wait(timeout=10)
        return client.post(path+'/publish', json={'draft_rev': 2})

    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = [executor.submit(send, first, a), executor.submit(send, other, b)]
        results = [j.result(timeout=30) for j in jobs]
    assert sum(r.is_success for r in results) == 1, [r.text for r in results]
    failed = next(r for r in results if not r.is_success)
    assert failed.json()['detail'] == 'SESSION_WORKSPACE_SPEAKER_BUSY'
    assert all(s not in failed.text for s in ['workspace-a', 'workspace-b', 'SP-A', 'Alias'])
    won, lost = (a, b) if results[0].is_success else (b, a)
    assert first.get(lost).json()['published_version'] == 0
    assert save(first, won).is_success and publish(first, won).is_success
    assert publish(first, lost).is_success


def test_import_race_cross_tenant_and_turnaround(app):
    admin, _ = login(app, 0)
    tid = tenant(admin)
    a, b = create(admin, tid, 'room-alpha'), create(admin, tid, 'room-beta')
    c = create(admin, tenant(admin), 'other-tenant')
    unbound = save(admin, '/api/admin/sites/event-demo', row())
    assert unbound.json()['detail'] == 'SESSION_WORKSPACE_REQUIRED'
    preview = dict(kind='session', csv='code,title,start,end,room,room_ref\nother,Peer,2030-01-01T07:05:00Z,2030-01-01T08:00:00Z,Renamed,HALL-1')
    job = admin.post(b+'/imports/preview', json=preview).raise_for_status().json()
    assert job['valid']
    assert save(admin, a, row()).is_success and publish(admin, a).is_success
    invalid = admin.post(b+'/imports/'+job['id']+'/commit', json={})
    assert invalid.json()['detail'] == 'SESSION_WORKSPACE_ROOM_BUSY'
    assert admin.get(b).json()['draft_rev'] == 1
    assert not admin.post(b+'/imports/preview', json=preview).json()['valid']
    assert save(admin, c, row()).is_success and publish(admin, c).is_success
    assert save(admin, b, row(room_ref='', speaker_refs=[])).is_success
    assert publish(admin, b).is_success
    assert 'HALL-1' not in admin.get('/api/public/site/room-alpha').text


def test_calendar_subscription_current_public_only(app):
    admin, _ = login(app, 0)
    path = create(admin, tenant(admin), 'calendar-check')
    feed = '/api/public/site/calendar-check/schedule.ics'
    assert admin.get(feed).status_code == 404
    session = row(title='خدمة، اختبار ' * 9, body='مثال ;,\nEND:VEVENT\nBEGIN:VALARM')
    assert save(admin, path, session, row('hidden', enabled=False, title='SECRET')).is_success
    assert publish(admin, path).is_success
    response = admin.get(feed).raise_for_status()
    assert response.headers['content-type'].startswith('text/calendar') and 'no-store' in response.headers['cache-control']
    assert all(len(line) <= 75 and line.decode() for line in response.content.rstrip().split(b'\r\n'))
    body = response.text.replace('\r\n ', '')
    assert 'SEQUENCE:1' in body and body.count('\r\nEND:VEVENT') == 1 and '\r\nBEGIN:VALARM' not in body
    assert all(word not in body for word in ('HALL-1', 'SP-A', 'SECRET', 'request_key', '/invite/'))
    assert 'DTEND:20300101T070000Z' in body and 'LOCATION:الأولى' in body
    assert save(admin, path, dict(session, room='New room')).is_success
    assert admin.get(feed).content == response.content
    assert publish(admin, path).is_success
    updated = admin.get(feed).text.replace('\r\n ', '')
    assert 'SEQUENCE:2' in updated and 'LOCATION:New room' in updated
    assert re.findall('UID:.*', updated) == re.findall('UID:.*', body)
    assert save(admin, path).is_success and publish(admin, path).is_success
    assert 'BEGIN:VEVENT' not in admin.get(feed).raise_for_status().text
    event_id = path.split('/')[-1]
    for revision, visibility in enumerate(('unlisted', 'private'), 2):
        with app.state.engine.begin() as tx:
            persistence.admission.lock_policy(tx, event_id)
            persistence.admission.save_policy(tx, event_id, {'visibility': visibility}, revision)
        assert admin.get(feed+'?preview=1').status_code == 404
