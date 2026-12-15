"""Synthetic private inventory, independent of the optional rendering runtime."""
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, insert

from app.infrastructure.persistence.self_certificate_tables import assets
from tests.test_tenant_billing import system

PATH = '/api/self-certificates/storage'


def test_private_inventory_uses_stored_bytes_and_live_account_only(system):
    app, admin, owner, other = system
    with TestClient(app) as anonymous:
        assert anonymous.get(PATH).status_code == 401
    uid = owner.get('/api/auth/me').json()['user']['id']
    assert owner.get(PATH).json()['by_kind'] == {}
    with app.state.engine.begin() as tx:
        for kind, size in [('background', 70), ('stamp', 15), ('final', 300),
                           ('thumbnail', 10), ('export', 20), ('final', 400)]:
            tx.execute(insert(assets).values(
                id=uuid4().hex, owner_account_id=uid, kind=kind, size_bytes=size,
                storage_key='private-'+uuid4().hex, sha256='a'*64, mime='image/png',
                source_kind='test', original_size_bytes=1000, source_metadata={'private': True},
                created_at='2026-12-01T00:00:00Z'))
    response = owner.get(PATH)
    assert 'no-store' in response.headers['cache-control']
    data = response.json()
    assert data['asset_count'] == 6 and data['retained_bytes'] == 815
    assert data['by_kind']['final'] == {'count': 2, 'bytes': 700}
    assert data['tenant_metered'] is False and data['financial_effect'] == 'none'
    assert uid not in response.text and 'private' not in response.text
    for viewer in (admin, other):
        assert viewer.get(PATH, params={'owner_account_id': uid}).json()['asset_count'] == 0
    with app.state.engine.begin() as tx:
        tx.execute(delete(assets).where(assets.c.owner_account_id == uid, assets.c.kind == 'export'))
    assert owner.get(PATH).json()['retained_bytes'] == 795
