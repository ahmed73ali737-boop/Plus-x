"""Actor-authorized reports and an aggregate-only export.

Read-only analytics grants never grant contact/note or raw-export access.
Event/platform reports stay aggregate-only for every role. Tenant authority is
checked for source sites before the submission repository reads their rows.
"""
from __future__ import annotations

from app.application.access import can_manage, can_read, require_read_scope, resource_allowed, resource_tenant
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenant_billing import require_resource_feature
from app.domain import fail, metrics, now
from app.domain.metrics_export import metrics_csv
from app.domain.metrics_filters import cohort_reference, includes, normalize_filters, previous_filters


def _source_sites(tx, user, site):
    sites = sorted(persistence.sites.list_all(tx), key=lambda item: item['id'])
    if site['kind'] == 'platform':
        return {item['id']: item for item in sites if can_read(tx, user, item)}
    event_id = site['id'] if site['kind'] == 'event' else site.get('event_id')
    tenant_id = resource_tenant(tx, site['kind'], site['id'])
    candidates = [item for item in sites if item['id'] == site['id']
                  or (event_id and (item['id'] == event_id or item.get('event_id') == event_id))]
    return {item['id']: item for item in candidates
            if resource_tenant(tx, item['kind'], item['id']) == tenant_id
            and resource_allowed(tx, user, item['kind'], item['id'])}


def _version_configs(tx, entries, allowed_sites=None):
    references = {(entry['site_id'], entry['version']) for entry in entries}
    for entry in entries:
        if entry['kind'] != 'feedback':
            continue
        saved = (entry.get('payload') or {}).get('rating_context')
        target_site = (entry.get('target') or '').partition(':')[0]
        if (isinstance(saved, dict) and saved.get('site_id') == target_site
                and type(saved.get('version')) is int and saved['version'] > 0
                and (allowed_sites is None or target_site in allowed_sites)):
            references.add((target_site, saved['version']))
    configs = {}
    for site_id, version in sorted(references):
        published = persistence.sites.get_version(tx, site_id, version)
        if published:
            configs[(site_id, version)] = published['config']
    return configs


def _scope(site, aggregate):
    return {
        'kind': site['kind'], 'site_id': site['id'],
        'event_id': site['id'] if site['kind'] == 'event' else site.get('event_id'),
        'aggregate': aggregate,
        'receipt_scope': 'authorized_source_sites' if aggregate else 'site_and_feedback_addressed_to_site',
    }


def _report_entries(tx, site, aggregate, selected, allowed_sites=None):
    """Load both comparison periods through exactly the same authorized scope."""
    prior = previous_filters(selected)
    query_filters = {**selected, 'received_from': prior['received_from']} if prior else selected
    arguments = {'filters': query_filters}
    if allowed_sites is not None:
        arguments['site_ids'] = set(allowed_sites)
    loaded = persistence.submissions.for_metrics(tx, site, aggregate, **arguments)
    current = [entry for entry in loaded if includes(entry, selected)]
    previous = [entry for entry in loaded if includes(entry, prior)] if prior else None
    versions = _version_configs(tx, loaded, allowed_sites)
    if selected.get('cohort'):
        cohort_site, version, _ = cohort_reference(selected['cohort'])
        if ((allowed_sites is not None and cohort_site not in allowed_sites)
                or (not aggregate and cohort_site != site['id'])):
            fail('METRICS_COHORT_UNAVAILABLE')
        if (cohort_site, version) not in versions:
            published = persistence.sites.get_version(tx, cohort_site, version)
            if published:
                versions[(cohort_site, version)] = published['config']
    return current, previous, versions


def build_metrics(tx, site, aggregate=False, *, filters=None) -> dict:
    """Compatibility helper for trusted internal callers: always aggregate-only.

    HTTP adapters must call ``metrics_for_actor`` so they cannot bypass scope
    authorization. No compatibility caller can opt into private rows here.
    """
    require_resource_feature(tx, site['kind'], site['id'], 'reports')
    selected = normalize_filters(filters)
    entries, previous, versions = _report_entries(tx, site, aggregate, selected)
    return metrics.build_metrics(entries, versions, now(), scope=_scope(site, aggregate),
                                 filters=selected, prior_entries=previous)


def metrics_for_actor(tx, user, site_id: str, *, filters=None, aggregate_only=False) -> dict:
    site = require_read_scope(tx, user, site_id)
    require_resource_feature(tx, site['kind'], site['id'], 'reports')
    selected = normalize_filters(filters)
    aggregate = site['kind'] in ('event', 'platform')
    managed = can_manage(tx, user, site)
    private_site_id = site['id'] if managed and not aggregate and not aggregate_only else None
    allowed_sites = _source_sites(tx, user, site)
    entries, previous, versions = _report_entries(tx, site, aggregate, selected, allowed_sites)
    report = metrics.build_metrics(entries, versions, now(), private_site_id=private_site_id,
                                   scope=_scope(site, aggregate), filters=selected, prior_entries=previous)
    report['visibility'] = {
        'aggregate_only': private_site_id is None,
        'contact_details': private_site_id is not None, 'feedback_notes': private_site_id is not None,
        'private_site_id': private_site_id, 'answer_values': 'safe_aggregates_only',
        'sensitive_answer_values': False, 'raw_export_allowed': managed,
        'raw_export_scope': site['id'] if managed else None,
        'restriction': 'aggregate_scope' if aggregate else ('read_only_scope' if not managed else None),
        'private_read_audited': False,
    }
    if report['follow_requests'] or report['feedback_notes']:
        write_audit(tx, user, site['id'], 'metrics_private_read', {
            'contact_rows': len(report['follow_requests']), 'feedback_note_rows': len(report['feedback_notes']),
            'filters': selected,
        })
        report['visibility']['private_read_audited'] = True
    from app.domain.analytics_history import CATALOG_LIMIT, metric_catalog
    catalog = metric_catalog(report)
    report['local_alert_options'] = catalog[:CATALOG_LIMIT]
    report['local_alert_options_omitted_count'] = max(0, len(catalog) - CATALOG_LIMIT)
    return report


def metrics_csv_for_actor(tx, user, site_id: str, *, filters=None) -> str:
    report = metrics_for_actor(tx, user, site_id, filters=filters, aggregate_only=True)
    result = metrics_csv(report)
    write_audit(tx, user, site_id, 'metrics_aggregate_export', {
        'scope': report['scope'], 'filters': report['filters'], 'sensitive_fields_included': False,
    })
    return result
