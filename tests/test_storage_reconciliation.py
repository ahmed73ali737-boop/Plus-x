"""Read-only owner checks use disposable storage, never operational roots."""
import hashlib
import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, update

from app.application import tenant_audit_exports as exports
from app.domain.media import MEDIA_MAX_BYTES
from app.infrastructure.persistence.tenant_audit_export_tables import jobs
from app.infrastructure.persistence.tenant_chat_tables import participants
from app.infrastructure.storage_verifier import StorageVerifier
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts
from tests.test_tenant_billing import system
from tests.test_tenant_usage import configure as chat_setup, send
from tests.test_registered_storage_usage import configure, payload, request_export


@pytest.fixture
def isolated(request, monkeypatch, tmp_path):
    monkeypatch.setenv('MEDIA_DIR', str(tmp_path/'media'))
    monkeypatch.setenv('PX_CHAT_FILES_DIR', str(tmp_path/'chat'))
    monkeypatch.setenv('PX_TENANT_EXPORT_ROOT', str(tmp_path/'exports'))
    return request.getfixturevalue('system')


def test_registered_page_drift_scope_and_no_quota_or_file_changes(isolated, tmp_path):
    _, admin, owner, outsider = isolated
    state = configure(isolated, tmp_path)
    url = state['base']+'/usage/reconciliation'
    for client in [admin, outsider]:
        assert client.get(url+'?category=public_media').status_code == 404
    for params in [dict(category='unknown'),dict(category='chat_files',limit=11),
                   dict(category='public_media',after='../'),dict(category='audit_exports',limit=0)]:
        assert owner.get(url, params=params).is_client_error
    paths = {}
    for i in range(4):
        body = payload(state, b'\x89PNG\r\n\x1a\n'+bytes([i])*32)
        result = owner.post('/api/admin/media', json=body)
        assert result.is_success, result.text
        digest = result.json()['sha256']
        paths[digest] = tmp_path/'media'/(digest+'.png')
    # Neither a file without a registration nor another tenant is inferred.
    (tmp_path/'media'/('0'*64+'.png')).write_bytes(b'unknown')
    other = owner.post('/api/account/tenants', json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert owner.get('/api/account/tenants/'+other+'/usage/reconciliation?category=public_media').json()['items'] == []
    usage = state['base']+'/usage'
    baseline = owner.get(usage).json()['storage_inventory']
    good, lost, truncated, changed = sorted(paths)
    paths[lost].unlink()
    paths[truncated].write_bytes(b'x')
    paths[changed].write_bytes(b'x'*40)
    response = owner.get(url+'?category=public_media&limit=2')
    assert 'no-store' in response.headers['cache-control']
    page = response.json()
    assert page['next_after'] == lost
    assert page['financial_effect'] == 'none'
    second = owner.get(url+'?category=public_media&limit=2&after='+lost).json()
    assert second['next_after'] is None
    assert [(r['reference'],r['status'],r['observed_bytes']) for r in page['items']+second['items']] == [
        (good,'verified',40),(lost,'missing',None),(truncated,'size_mismatch',1),(changed,'digest_mismatch',40)]
    assert owner.get(usage).json()['storage_inventory'] == baseline
    assert paths[changed].read_bytes() == b'x'*40 and not paths[lost].exists()
    if os.name == 'posix':
        paths[lost].symlink_to(paths[good])
        assert owner.get(url+'?category=public_media').json()['items'][1]['status'] == 'unavailable'


def test_chat_requires_current_participation_and_hides_private_keys(isolated, tmp_path):
    app, _, owner, _ = isolated
    tid, base, room, _, _ = chat_setup(isolated)
    message = send(owner, room).json()['id']
    upload = owner.post(room+'/messages/'+message+'/files', content=b'abc',
                        params=dict(filename='hidden.txt',media_type='text/plain',request_key=uuid4().hex))
    if os.name != 'posix':
        assert not upload.is_success
        return
    assert upload.is_success, upload.text
    url = base+'/usage/reconciliation?category=chat_files'
    response = owner.get(url)
    assert response.json()['items'] == [dict(reference=upload.json()['id'],registered_bytes=3,
                                              observed_bytes=3,status='verified')]
    assert all(s not in response.text for s in ('hidden.txt','.blob',hashlib.sha256(b'abc').hexdigest()))
    next((tmp_path/'chat').glob('*.blob')).write_bytes(b'bad')
    assert owner.get(url).json()['items'][0]['status'] == 'digest_mismatch'
    with app.state.engine.begin() as tx:
        tx.execute(delete(participants).where(participants.c.tenant_id == tid))
    assert owner.get(url).json()['items'] == []


def test_export_lifetime_and_bounded_read(isolated, tmp_path):
    app, _, owner, _ = isolated
    state = configure(isolated, tmp_path)
    url = state['base']+'/usage/reconciliation?category=audit_exports'
    request_export(state)
    assert owner.get(url).json()['items'] == []
    if os.name != 'posix':
        return
    job = exports.claim(app.state.engine)
    store = PrivateAuditArtifacts(tmp_path/'exports')
    try:
        assert exports.build(app.state.engine,store,job,heartbeat=False)
    finally:
        store.close()
    response = owner.get(url)
    assert response.json()['items'][0]['status'] == 'verified'
    assert '.json' not in response.text
    with app.state.engine.begin() as tx:
        tx.execute(update(jobs).where(jobs.c.id == job['id']).values(expires_at='2000'))
    assert owner.get(url).json()['items'] == []
    path = next((tmp_path/'exports').glob('*.json'))
    with path.open('wb') as stream:
        stream.truncate(MEDIA_MAX_BYTES+1)
    checker = StorageVerifier(tmp_path,tmp_path,tmp_path/'exports')
    row = dict(key=path.name,reference=job['id'],size_bytes=MEDIA_MAX_BYTES+1,sha256='0'*64)
    assert checker.check('audit_exports',row) == ('size_only', MEDIA_MAX_BYTES+1)
    assert checker.check('audit_exports',dict(row,key='../'+path.name)) == ('invalid_record', None)
