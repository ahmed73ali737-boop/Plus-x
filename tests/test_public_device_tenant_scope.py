"""Application boundary tests with two explicit ownership mappings.

The ownership lookup is stubbed here; integration tests cover its SQL lifecycle
locks. These tests exercise real guest/device persistence and mutation ordering.
"""
import pytest
from sqlalchemy import insert, select
from app.application import access, device_service, guest_service, invitation_service
from app.application.event_visibility import is_public_event, require_public_event
from app.domain import DomainError, default_config
from app.db import metadata, make_engine, sites, devices, guests, users
from app.infrastructure.persistence.device_tenant_tables import device_tenant_bindings
from app.infrastructure.persistence.tenant_tables import tenants


@pytest.fixture
def scope(monkeypatch):
    mapping = {'event-a': 'tenant-a', 'event-b': 'tenant-b'}
    suspended = set()
    monkeypatch.setattr(access, 'resource_tenant', lambda tx, kind, rid: mapping.get(rid), raising=False)
    monkeypatch.setattr(access, 'resource_active', lambda tx, kind, rid: rid in mapping and mapping[rid] not in suspended, raising=False)
    # Billing integration is verified by the billing suite; isolate this guard.
    import sys, types
    monkeypatch.setitem(sys.modules, 'app.application.tenant_billing', types.SimpleNamespace(reserve=lambda *args: None, release=lambda *args: None))
    engine = make_engine('sqlite:///:memory:')
    metadata.create_all(engine)
    with engine.begin() as tx:
        tx.execute(insert(users).values(id='owner', email='owner@test.local', name='Owner', role='platform_admin', password_hash='unused', active=1))
        for tenant in mapping.values():
            tx.execute(insert(tenants).values(id=tenant, owner_user_id='owner', request_key=tenant, name=tenant, created_at='2026-12-03'))
        for event in mapping:
            tx.execute(insert(sites).values(id=event, slug=event, kind='event', event_id=event,
                draft=default_config(event, 'event'), draft_rev=1, published_version=0))
        yield tx, mapping, suspended
    engine.dispose()


def test_device_cannot_cross_event_or_follow_reassignment(scope):
    tx, mapping, _ = scope
    device_service.create_device(tx, 'event-a', 'Gate', 'operator', 'secret-a')
    assert device_service.authenticate_gate_device(tx, 'secret-a', 'event-a')['site_id'] == 'event-a'
    with pytest.raises(DomainError):
        device_service.authenticate_gate_device(tx, 'secret-a', 'event-b')
    mapping['event-a'] = 'tenant-b'
    with pytest.raises(DomainError, match='DEVICE_TENANT_SCOPE'):
        device_service.authenticate_device(tx, 'secret-a')


def test_suspension_and_revocation_block_heartbeat_without_write(scope):
    tx, _, suspended = scope
    did = device_service.create_device(tx, 'event-a', 'Gate', 'operator', 'secret-a')
    suspended.add('tenant-a')
    with pytest.raises(DomainError):
        device_service.heartbeat(tx, 'secret-a', {'pending_count': 9})
    assert tx.execute(select(devices.c.pending_count).where(devices.c.id == did)).scalar_one() == 0
    suspended.clear()
    device_service.update_device(tx, did, status='disabled')
    with pytest.raises(DomainError):
        device_service.authenticate_device(tx, 'secret-a')


def test_missing_binding_never_adopts_current_mapping(scope):
    tx, _, _ = scope
    did = device_service.create_device(tx, 'event-a', 'Gate', 'operator', 'secret-a')
    tx.execute(device_tenant_bindings.delete().where(device_tenant_bindings.c.device_id == did))
    with pytest.raises(DomainError, match='DEVICE_TENANT_SCOPE'):
        device_service.authenticate_device(tx, 'secret-a')


def test_active_anonymous_access_and_suspended_public_writes(scope):
    tx, _, suspended = scope
    require_public_event(tx, 'event-a')
    assert is_public_event(tx, 'event-a')
    event = dict(tx.execute(select(sites).where(sites.c.id == 'event-a')).mappings().one())
    suspended.add('tenant-a')
    assert not is_public_event(tx, 'event-a')
    for operation in (
        lambda: require_public_event(tx, 'event-a'),
        lambda: guest_service.register_guest(tx, event, {'phone': '+966500000001', 'consent': True}),
        lambda: invitation_service.create_invitation(tx, 'event-a', {'name': 'Guest', 'phone': '+966500000001'}),
        lambda: invitation_service.register_publicly(tx, event, {'phone': '+966500000001'}),
    ):
        with pytest.raises(DomainError):
            operation()
    assert tx.execute(select(guests)).first() is None
    require_public_event(tx, 'event-b')


def test_same_phone_keeps_event_profiles_and_passes_separate(scope):
    tx, _, _ = scope
    events = {row['id']: dict(row) for row in tx.execute(select(sites)).mappings()}
    a = guest_service.register_guest(tx, events['event-a'], {'phone': '+966500000001', 'name': 'Alpha', 'consent': True})
    b = guest_service.register_guest(tx, events['event-b'], {'phone': '+966500000001', 'name': 'Beta', 'consent': True})
    assert a['id'] == b['id']
    assert a['guest_number'] != b['guest_number']
    assert guest_service.event_guest_by_number(tx, 'event-b', a['guest_number']) is None
    assert guest_service.event_guest_by_number(tx, 'event-a', a['guest_number'])['name'] == 'Alpha'
    assert guest_service.event_guest_by_number(tx, 'event-b', b['guest_number'])['name'] == 'Beta'


def test_device_quota_follows_active_status_and_retirement_is_final(scope, monkeypatch):
    tx, _, _ = scope
    import sys
    billing = sys.modules['app.application.tenant_billing']
    calls = []
    monkeypatch.setattr(billing, 'reserve', lambda tx, tenant, resource, key: calls.append(('reserve', tenant, resource, key)))
    monkeypatch.setattr(billing, 'release', lambda tx, tenant, resource, key: calls.append(('release', tenant, resource, key)))
    did = device_service.create_device(tx, 'event-a', 'Gate', 'operator', 'secret-a')
    device_service.update_device(tx, did, status='disabled')
    device_service.update_device(tx, did, status='active')
    device_service.update_device(tx, did, status='retired')
    with pytest.raises(DomainError, match='DEVICE_RETIRED'):
        device_service.update_device(tx, did, status='active')
    assert [call[0] for call in calls] == ['reserve', 'release', 'reserve', 'release']
    assert all(call[1:] == ('tenant-a', 'devices', did) for call in calls)


def test_heartbeat_and_admin_lock_tenant_before_device(scope, monkeypatch):
    tx, _, _ = scope
    did = device_service.create_device(tx, 'event-a', 'Gate', 'operator', 'secret-a')
    from app.application.ports import persistence
    original = persistence.devices.get
    events = []
    monkeypatch.setattr(access, 'resource_active', lambda *args: events.append('tenant') or True)
    def get(tx, device_id, *, for_update=False):
        if for_update:
            events.append('device')
        return original(tx, device_id, for_update=for_update)
    monkeypatch.setattr(persistence.devices, 'get', get)
    for operation in (lambda: device_service.heartbeat(tx, 'secret-a', {}),
                      lambda: device_service.update_device(tx, did, name='Renamed')):
        events.clear()
        operation()
        assert events.index('tenant') < events.index('device')
