"""Device enrolment, administration, authentication and heartbeat use cases."""
from __future__ import annotations

from app.application import access
from app.application.audit_service import new_id
from app.application.ports import persistence
from app.core.security import digest
from app.domain import now, text
from app.application.event_visibility import event_id_for_site, require_active_event
from app.domain.devices import (
    require_device_tenant_binding, require_device_site, require_device_tenant_active, require_device_event_tenant,
    DEVICE_STATUSES,
    DEVICE_TYPES,
    device_changes,
    device_type,
    heartbeat_values,
    require_device,
    require_device_of_site,
    require_device_token, require_current_device_token,
    require_gate_device,
    require_usable,
    validate_device_metadata,
)

__all__ = [
    'DEVICE_STATUSES', 'DEVICE_TYPES', 'authenticate_device', 'authenticate_gate_device', 'create_device',
    'heartbeat', 'list_devices', 'site_device', 'update_device', 'validate_device_metadata',
]


def create_device(tx, site_id: str, name: str, kind: str, token: str, app_version: str = '',
                  metadata_json: dict | None = None):
    kind = device_type(kind)
    tenant_id, event_id = _site_binding(tx, site_id)
    device_id = new_id()
    if tenant_id:
        from app.application.tenant_billing import reserve
        reserve(tx, tenant_id, 'devices', device_id)
    persistence.devices.add(tx, {
        'id': device_id,
        'site_id': site_id,
        'name': text(name, 160, True),
        'device_type': kind,
        'token_hash': digest(token),
        'status': 'active',
        'last_seen_at': None,
        'last_sync_at': None,
        'pending_count': 0,
        'app_version': text(app_version, 40),
        'metadata_json': validate_device_metadata({} if metadata_json is None else metadata_json),
        'created_at': now(),
    })
    persistence.devices.bind(tx, device_id, tenant_id, event_id)
    return device_id


def list_devices(tx, site_id: str):
    return [{key: value for key, value in row.items() if key != 'token_hash'}
            for row in persistence.devices.for_site(tx, site_id)]


def site_device(tx, site_id: str, device_id: str) -> dict:
    return require_device_of_site(persistence.devices.get(tx, device_id), site_id)


def update_device(tx, device_id: str, *, status=None, name=None, app_version=None, metadata_json=None):
    initial = require_device(persistence.devices.get(tx, device_id))
    tenant_id, event_id = _site_binding(tx, initial['site_id'])
    device = require_device_of_site(persistence.devices.get(tx, device_id, for_update=True), initial['site_id'])
    require_device_tenant_binding(persistence.devices.binding(tx, device_id), tenant_id, event_id)
    values = device_changes(current_status=device['status'], status=status, name=name, app_version=app_version, metadata_json=metadata_json)
    new_status = values.get('status', device['status'])
    if tenant_id and new_status != device['status']:
        from app.application.tenant_billing import reserve, release
        if new_status == 'active':
            reserve(tx, tenant_id, 'devices', device_id)
        elif device['status'] == 'active':
            release(tx, tenant_id, 'devices', device_id)
    persistence.devices.update(tx, device_id, values)
    if any(device.get(key) != value for key, value in values.items()):
        persistence.devices.invalidate_acceptance(tx, device_id)
    return {**device, **values}


def authenticate_device(tx, raw_token: str, *, for_update: bool = False):
    device = persistence.devices.by_token_hash(tx, digest(require_device_token(raw_token)))
    # Shift windows use the same authorization clock as staff assignments.
    device = require_usable(device, access.now())
    tenant_id, event_id = _site_binding(tx, device['site_id'])
    # Tenant ownership locks precede device locks on every mutation path.
    # Even read authentication must refresh after waiting for tenant authority:
    # rotation, revocation or shift changes may have committed during that wait.
    device = require_usable(require_device_of_site(
        persistence.devices.get(tx, device['id'], for_update=for_update), device['site_id']), access.now())
    # A rotation may have committed after the initial token lookup.
    require_current_device_token(device, digest(raw_token))
    require_device_tenant_binding(persistence.devices.binding(tx, device['id']), tenant_id, event_id)
    return device


def authenticate_gate_device(tx, raw_token: str, event_id: str, *, for_update: bool = False):
    return require_gate_device(authenticate_device(tx, raw_token, for_update=for_update), event_id)


def heartbeat(tx, raw_token: str, body: dict):
    device = authenticate_device(tx, raw_token, for_update=True)
    values = heartbeat_values(device, body, now())
    persistence.devices.update(tx, device['id'], values)
    return {'id': device['id'], 'site_id': device['site_id'], 'status': 'ok', **values}


def _site_binding(tx, site_id):
    site = require_device_site(persistence.sites.get(tx, site_id))
    event_id = event_id_for_site(tx, site)
    require_active_event(tx, event_id)
    kind = site['kind']
    if kind in ('event', 'agency'):
        require_device_tenant_active(access.resource_active(tx, kind, site_id))
        tenant_id = access.resource_tenant(tx, kind, site_id)
    else:
        tenant_id = None
    if event_id:
        require_device_event_tenant(tenant_id, access.resource_tenant(tx, 'event', event_id))
    return tenant_id, event_id
