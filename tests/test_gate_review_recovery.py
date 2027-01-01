"""Graceful shutdown while a local gate acknowledgement is being received."""
import json
import os
import signal
import socket
import subprocess
import sys
import time

import httpx
import pytest

from test_admission_http_ack import ROOT, running_server
from harness_support import stop_process, sqlite_connection


@pytest.mark.skipif(os.name != 'posix', reason='POSIX termination contract')
def test_inflight_review_is_durable_across_sigterm(tmp_path):
    path='/api/device/events/event-demo/gate-reviews'
    with running_server(tmp_path) as (base, staff):
        number=staff.post('/api/public/events/demo/guests/register',json={
            'country_code':'+967','phone':'777111123','consent':True,'name':'اختبار التعافي'
        }).raise_for_status().json()['guest_number']
        admin=next(a for a in json.loads((tmp_path/'accounts.json').read_text()) if a['role']=='platform')
        login=staff.post('/api/auth/login',json=admin).raise_for_status().json()
        token=staff.post('/api/admin/sites/event-demo/devices',headers={'Origin':base,'X-CSRF':login['csrf']},
            json={'device_type':'operator','name':'بوابة محلية'}).raise_for_status().json()['device_token']
        headers={'X-PulseX-Device-Token':token}
        scans=staff.post('/api/device/events/event-demo/guest-checkins',headers=headers,json={'items':[
            {'guest_number':number,'scan_id':'shutdown-'+str(i),'mode':'entry'} for i in range(2)
        ]}).raise_for_status().json()['receipts']
        key=scans[1]['review_id']

    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    env={**os.environ,'PORT':str(port),'HOST':'127.0.0.1','PUBLIC_ORIGIN':base,'PULSEX_ENV':'test',
         'SEED_DEMO':'false','REQUIRE_POSTGRES':'false','WEB_WORKERS':'1','MEDIA_DIR':str(tmp_path/'media'),
         'DATABASE_URL':'sqlite:///'+str(tmp_path/'http.sqlite'),'CREDENTIALS_PATH':str(tmp_path/'accounts.json')}
    log=tmp_path/'shutdown.log'
    payload=json.dumps({'ack':[key]}).encode()
    for shutdown in (True,False):
        with log.open('wb') as output, httpx.Client(base_url=base,trust_env=False) as client:
            proc=subprocess.Popen([sys.executable,'run.py'],cwd=ROOT,env=env,stdout=output,stderr=output)
            try:
                for _ in range(200):
                    try:
                        if client.get('/api/health/ready').status_code==200:
                            break
                    except httpx.HTTPError:
                        pass
                    assert proc.poll() is None
                    time.sleep(.1)
                else:
                    pytest.fail('restart timed out')
                if not shutdown:
                    repeated=client.post(path,headers=headers,json={'ack':[key]}).raise_for_status().json()
                    assert repeated['reviewed'][key]==stamp and not repeated['items']
                    break
                with socket.create_connection(('127.0.0.1',port),timeout=8) as conn:
                    # 100 Continue confirms that the application is waiting for this body.
                    conn.sendall((f'POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
                        f'X-PulseX-Device-Token: {token}\r\nContent-Type: application/json\r\n'
                        f'Content-Length: {len(payload)}\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n').encode())
                    assert b'100 Continue' in conn.recv(1024)
                    proc.send_signal(signal.SIGTERM)
                    for _ in range(80):
                        if b'Shutting down' in log.read_bytes():
                            break
                        time.sleep(.025)
                    else:
                        pytest.fail('shutdown did not start')
                    conn.sendall(payload)
                    result=b''.join(iter(lambda:conn.recv(4096),b''))
                    assert b'200 OK' in result
                    stamp=json.loads(result.split(b'\r\n\r\n',1)[1])['reviewed'][key]
                assert proc.wait(timeout=10) in (0,-signal.SIGTERM)
            finally:
                stop_process(proc)
    with sqlite_connection(tmp_path/'http.sqlite') as db:
        assert db.execute('select count(*) from px_guest_checkins').fetchone()[0]==1
        assert db.execute('select reviewed_at from px_gate_reviews').fetchall()==[(stamp,)]


def test_packaged_build_cannot_mask_a_different_image(tmp_path,monkeypatch):
    from app.core.build_info import check_image_revision
    marker=tmp_path/'revision'
    monkeypatch.setenv('PULSEX_ENV','production')
    marker.write_text('a'*40+'\n')
    check_image_revision(marker,'git-'+'a'*40)
    with pytest.raises(RuntimeError,match='IMAGE_BUILD_LABEL_MISMATCH'):
        check_image_revision(marker,'git-'+'b'*40)
    marker.write_text('unrecorded')
    with pytest.raises(RuntimeError,match='FULL_IMAGE_REVISION_REQUIRED'):
        check_image_revision(marker,'git-unrecorded')
