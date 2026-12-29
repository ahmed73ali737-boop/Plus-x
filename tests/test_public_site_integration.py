"""Pytest integration suite for the standalone Arabic public site, redirect, and optional PUBLIC_SITE_ORIGIN CORS."""
from __future__ import annotations

import runpy
import unittest
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.settings import load_settings
from app.server import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_root_public_journey_unittest_suite():
    module = runpy.run_path(str(ROOT / 'test_public_journey.py'))
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(module['PublicJourney'])
    result = unittest.TextTestRunner().run(suite)
    assert result.wasSuccessful(), result.failures + result.errors


def test_public_site_routes_and_assets_have_hardened_headers(tmp_path):
    app = create_app('sqlite:///' + str(tmp_path / 'pub.sqlite'), seed_demo=False)
    with TestClient(app) as client:
        redirect = client.get('/assets/public-site', follow_redirects=False)
        assert redirect.status_code == 307
        assert redirect.headers['location'] == '/assets/public-site/'

        home = client.get('/assets/public-site/')
        assert home.status_code == 200
        assert 'إيفنتنا | Eventna' in home.text
        assert "script-src 'self'" in home.headers['content-security-policy']

        for asset in ('index.html', 'site.css', 'site.js', 'experience.js'):
            res = client.get(f'/assets/public-site/{asset}')
            assert res.status_code == 200, asset


def test_public_site_origin_setting_validation(monkeypatch):
    for bad in (
        'http://www.example.org',
        'https://user:pass@www.example.org',
        'https://www.example.org/subpath',
        'https://www.example.org?x=1',
        'https://www.example.org#frag',
    ):
        monkeypatch.setenv('PUBLIC_SITE_ORIGIN', bad)
        with pytest.raises(ValueError, match='INVALID_PUBLIC_SITE_ORIGIN'):
            load_settings(database_url='sqlite:///:memory:', seed_demo=False)

    monkeypatch.setenv('PULSEX_ENV', 'production')
    monkeypatch.setenv('PUBLIC_SITE_ORIGIN', 'http://localhost:4500')
    with pytest.raises(ValueError, match='INVALID_PUBLIC_SITE_ORIGIN'):
        load_settings(database_url='postgresql+psycopg://u:p@127.0.0.1:5432/db', origin='https://app.example.org', seed_demo=False)

    monkeypatch.setenv('PULSEX_ENV', 'local')
    monkeypatch.setenv('PUBLIC_SITE_ORIGIN', 'https://www.example.org/')
    cfg = load_settings(database_url='sqlite:///:memory:', seed_demo=False)
    assert cfg.public_site_origin == 'https://www.example.org'

    monkeypatch.setenv('PUBLIC_SITE_ORIGIN', 'http://127.0.0.1:4500')
    local_cfg = load_settings(database_url='sqlite:///:memory:', seed_demo=False)
    assert local_cfg.public_site_origin == 'http://127.0.0.1:4500'


def test_public_catalog_cors_is_strictly_scoped_to_configured_origin(tmp_path, monkeypatch):
    trusted = 'https://www.example.org'
    monkeypatch.setenv('PUBLIC_SITE_ORIGIN', trusted)
    app = create_app('sqlite:///' + str(tmp_path / 'cors.sqlite'), origin='https://app.example.org', seed_demo=False)
    with TestClient(app, base_url='https://app.example.org') as client:
        ok = client.get('/api/public/commercial/plans?limit=20', headers={'Origin': trusted})
        assert ok.status_code == 200
        assert ok.headers.get('access-control-allow-origin') == trusted
        assert ok.headers.get('vary') == 'Origin'
        assert 'access-control-allow-credentials' not in ok.headers

        preflight = client.options('/api/public/commercial/plans', headers={'Origin': trusted})
        assert preflight.status_code == 204
        assert preflight.headers.get('access-control-allow-origin') == trusted
        assert 'GET' in preflight.headers.get('access-control-allow-methods', '')
        assert 'access-control-allow-credentials' not in preflight.headers

        untrusted = client.get('/api/public/commercial/plans?limit=20', headers={'Origin': 'https://evil.example.org'})
        assert untrusted.status_code == 200
        assert 'access-control-allow-origin' not in untrusted.headers
        assert untrusted.headers.get('vary') == 'Origin'

        private_route = client.get('/api/health', headers={'Origin': trusted})
        assert 'access-control-allow-origin' not in private_route.headers
