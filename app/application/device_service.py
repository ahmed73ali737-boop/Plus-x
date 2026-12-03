"""Device enrolment, administration, authentication and heartbeat use cases."""
from __future__ import annotations

from app.application import access
from app.application.audit_service import new_id
from app.application.ports import persistence
from app.core.security import digest
from app.domain import now, text, fail
from app.domain.errors import Unauthenticated
from app.application.event_visibility import event_id_for_site, require_active_event
from app.domain.devices import (
    DEVICE_STATUSES,
    DEVICE_TYPES,
    device_changes,
    device_type,
    heartbeat_values,
    require_device,
    require_device_of_site,
    require_device_token,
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
    device = require_device(persistence.devices.get(tx, device_id, for_update=True))
    values = device_changes(current_status=device['status'], status=status, name=name, app_version=app_version, metadata_json=metadata_json)
    persistence.devices.update(tx, device_id, values)
    return {**device, **values}


def authenticate_device(tx, raw_token: str, *, for_update: bool = False):
    device = persistence.devices.by_token_hash(tx, digest(require_device_token(raw_token)), for_update=for_update)
    # Shift windows use the same authorization clock as staff assignments.
    device = require_usable(device, access.now())
    tenant_id, event_id = _site_binding(tx, device['site_id'])
    binding = persistence.devices.binding(tx, device['id'])
    if ((not binding and tenant_id is not None) or
            (binding and (binding['tenant_id'] != tenant_id or binding['event_id'] != event_id))):
        fail('DEVICE_TENANT_SCOPE', Unauthenticated)
    return device


def authenticate_gate_device(tx, raw_token: str, event_id: str, *, for_update: bool = False):
    return require_gate_device(authenticate_device(tx, raw_token, for_update=for_update), event_id)


def heartbeat(tx, raw_token: str, body: dict):
    device = authenticate_device(tx, raw_token, for_update=True)
    values = heartbeat_values(device, body, now())
    persistence.devices.update(tx, device['id'], values)
    return {'id': device['id'], 'site_id': device['site_id'], 'status': 'ok', **values}


def _site_binding(tx, site_id):
    site = persistence.sites.get(tx, site_id)
    if not site:
        fail('DEVICE_SITE_INVALID', Unauthenticated)
    event_id = event_id_for_site(tx, site)
    require_active_event(tx, event_id)
    kind = site['kind']
    if kind in ('event', 'agency'):
        if not access.resource_active(tx, kind, site_id):
            fail('DEVICE_TENANT_INACTIVE', Unauthenticated)
        tenant_id = access.resource_tenant(tx, kind, site_id)
    else:
        tenant_id = None
    if event_id and tenant_id != access.resource_tenant(tx, 'event', event_id):
        fail('DEVICE_TENANT_SCOPE', Unauthenticated)
    return tenant_id, event_id
