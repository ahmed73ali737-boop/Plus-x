"""Publish a site's draft as an immutable version; read published versions."""
from __future__ import annotations

from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain import now
from app.domain.sites import publish, require_publication_advanced, require_site_version


def check_workspace_schedule(tx, site, config):
    from app.application.access import resource_tenant
    from app.domain import fail
    from app.domain.session_resources import check_workspace_availability, workspace_slots
    if not workspace_slots(config['records']):
        return
    tenant_id = resource_tenant(tx, site['kind'], site['id'])
    if not tenant_id or site['kind'] != 'event':
        fail('SESSION_WORKSPACE_REQUIRED')
    check_workspace_availability(config['records'], persistence.sites.peer_event_configs(tx, tenant_id, site['id']))


def publish_site_version(tx, site, user) -> int:
    from app.application.access import resource_tenant
    from app.application.unsubscribed_policy import require_new
    tenant_id = resource_tenant(tx, site['kind'], site['id'])
    if tenant_id:
        persistence.tenants.lock_owner(tx, tenant_id)
        require_new(tx, tenant_id, 'publish')
    publication = publish(site)
    # The tenant row lock above serializes simultaneous publications of distinct events.
    check_workspace_schedule(tx, site, publication.config)
    # Optimistic concurrency: the draft revision and version must be unchanged.
    require_publication_advanced(persistence.sites.advance_published_version(tx, site, publication.version))
    persistence.sites.add_version(tx, site['id'], publication.version, publication.config, now())
    write_audit(tx, user, site['id'], 'publish', {'version': publication.version})
    return publication.version


def get_site_version(tx, site, version=None):
    wanted = site['published_version'] if version is None else version
    return require_site_version(persistence.sites.get_version(tx, site['id'], wanted))
