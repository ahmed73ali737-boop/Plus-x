"""Sensitive response contracts including alias paths and middleware-level denial."""
from hashlib import sha256
from pathlib import Path
import re

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.middleware import install_security_middleware

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def client():
    app = FastAPI()
    install_security_middleware(app, 'https://events.test')

    @app.get('/{path:path}')
    def shell(path):
        return {'ok': True}

    with TestClient(app, base_url='https://events.test') as tests:
        yield tests


@pytest.mark.parametrize('path', [
    '/invite/example', '/invite//example', '/e/demo/guest/token', '/e/demo//guest/token',
    '/e/demo/scan', '/e/demo/register', '/account/recover', '/admin/users',
    '/certificate/test', '/verify/certificate/test', '/certificates/receive/test', '/certificates/verify/test',
    '/api/public/invitations/test', '/api/public/events/demo/guests/abc/qr',
    '/api/device/events/demo/guest-manifest', '/api/public/guests/link-withdrawal',
])
def test_never_cache_or_index_sensitive_responses(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['referrer-policy'] == 'no-referrer'
    assert response.headers['x-robots-tag'] == 'noindex, nofollow'
    assert 'max-age=' in response.headers['strict-transport-security']


def test_blocked_write_has_same_privacy_headers(client):
    response = client.post('/api/public/invitations/test/rsvp', headers={'Origin': 'https://other.test'})
    assert response.status_code == 403
    assert response.headers['referrer-policy'] == 'no-referrer'
    assert response.headers['cache-control'] == 'no-store'


@pytest.mark.parametrize('path', ['/e/demo', '/e/demo/p/agency', '/assets/guest.mjs', '/plans'])
def test_public_page_remains_discoverable(client, path):
    response = client.get(path)
    assert 'x-robots-tag' not in response.headers


def test_scanner_and_agenda_precache_and_provenance():
    shell = (ROOT / 'web/sw.js').read_text()
    assert int(re.search(r"const CACHE='px-shell-v(\d+)'", shell)[1]) >= 134
    for name in ['third-party/jsQR.js', 'qr-reader.js', 'qr-scanner.mjs', 'agenda-privacy.mjs']:
        assert f"'/assets/{name}'" in shell and (ROOT / 'web' / name).is_file()
    raw = (ROOT / 'web/third-party/jsQR.js').read_bytes().split(b'\n', 1)[1]
    assert sha256(raw).hexdigest() == '9fe288a770b80532943291c7f756ad0df4e8e98ad52403f8dd3848260838d090'
    assert 'Apache License' in (ROOT / 'web/third-party/jsQR.LICENSE').read_text()
    assert '<meta name="referrer" content="no-referrer">' in (ROOT / 'web/index.html').read_text()
