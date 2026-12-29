"""Verify install manifest, public PNG icons, HTML and offline shell assets."""
from __future__ import annotations
import struct
import pytest
from fastapi.testclient import TestClient
from app.server import create_app
from harness_support import app_client

@pytest.fixture
def client(tmp_path):
    with app_client(create_app('sqlite:///'+str(tmp_path/'pwa.sqlite'),origin='http://testserver',seed_demo=False)) as c:
        yield c

def test_pwa_icons_manifest_are_real_pngs_with_safe_sizes(client):
    response=client.get('/assets/manifest.webmanifest')
    assert response.status_code==200
    manifest=response.json()
    assert manifest['start_url']=='/' and manifest['scope']=='/' and manifest['id']=='/'
    assert manifest['display']=='standalone'
    icons={entry['sizes']:entry for entry in manifest['icons']}
    assert set(icons)>={'192x192','512x512'}
    for size in (192,512):
        icon=icons[f'{size}x{size}']
        assert icon['type']=='image/png'
        assert 'maskable' in icon['purpose'].split()
        r=client.get(icon['src'])
        assert r.status_code==200
        assert r.headers['content-type'].startswith('image/png')
        assert r.content[:8]==b'\x89PNG\r\n\x1a\n'
        assert struct.unpack('>II',r.content[16:24])==(size,size)

def test_pwa_assets_are_precached_and_ios_has_touch_icon(client):
    html=client.get('/').text
    assert '<link rel="manifest" href="/assets/manifest.webmanifest">' in html
    assert 'apple-touch-icon' in html
    js=client.get('/sw.js')
    assert js.status_code==200
    import re
    cache=re.search(r"const CACHE='px-shell-v(\d+)'",js.text)
    assert cache and int(cache.group(1))>=43
    for src in ('/assets/icon-192.png','/assets/icon-512.png',
                '/assets/storyboard-core.mjs','/assets/storyboard.mjs',
                '/assets/storyboard.css','/assets/self-certificates.mjs',
                '/assets/self-certificate-client.mjs','/assets/self-certificate-public.mjs',
                '/assets/self-certificate-editor.mjs','/assets/self-certificates.css'):
        assert src in js.text


def test_all_precache_assets_resolve_with_correct_module_mime(client):
    import re
    script=client.get('/sw.js').text
    assets=re.findall(r"'(/assets/[^']+)'",script)
    assert assets
    for path in set(assets):
        response=client.get(path)
        assert response.status_code==200,path
        if path.endswith('.mjs'):assert 'javascript' in response.headers['content-type']
    assert '/api/' not in re.search(r'const ASSETS=(.*?);',script).group(1)


def test_shell_html_assets_are_all_precached(client):
    import re
    html = client.get('/').text
    script = client.get('/sw.js').text
    precached = set(re.findall(r"'(/assets/[^']+)'", script))
    referenced = set(re.findall(r'(?:src|href)="(/assets/[^"]+)"', html))
    assert referenced, 'expected /assets/ references in index.html'
    missing = sorted(referenced - precached)
    assert missing == [], f'index.html references uncached assets: {missing}'
    for public_asset in (
        '/assets/public-site/index.html',
        '/assets/public-site/site.css',
        '/assets/public-site/site.js',
        '/assets/public-site/experience.js',
    ):
        assert public_asset in precached

