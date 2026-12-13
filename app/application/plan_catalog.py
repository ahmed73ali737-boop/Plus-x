from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain.commercial_plans import definition, plan_code, require_current_revision, revision, require_access_policy_preserved
from app.domain.guards import require_found
from app.domain.values import now


def save_draft(tx, actor, code, body):
    code = plan_code(code)
    expected = revision(body.get('revision'))
    draft = definition(body.get('definition'))
    catalog = persistence.plan_catalog
    created = expected == 0 and catalog.create(tx, code, draft)
    row = require_found(catalog.locked(tx, code), 'PLAN_NOT_FOUND')
    if not created:
        if row['draft'] == draft and expected in (row['revision'], row['revision']-1):
            return row
        require_current_revision(row, expected)
        require_access_policy_preserved(row['draft'],draft)
        catalog.update(tx, code, revision=expected+1, draft=draft)
    write_audit(tx, actor, None, 'plan_draft_saved', {'code':code,'revision':expected+1})
    return dict(row, revision=expected+1, draft=draft)


def publish(tx, actor, code, body):
    code = plan_code(code)
    expected = revision(body.get('revision'))
    catalog = persistence.plan_catalog
    row = require_found(catalog.locked(tx, code), 'PLAN_NOT_FOUND')
    previous = catalog.by_source(tx, code, expected)
    if previous is not None:
        return previous
    require_current_revision(row, expected)
    version = row['published_version']+1
    snapshot = {'plan_code':code, 'version':version, 'source_revision':expected,
                'definition':row['draft'], 'published_at':now()}
    catalog.append(tx, snapshot)
    catalog.update(tx, code, published_version=version)
    write_audit(tx, actor, None, 'plan_published', {'code':code,'version':version})
    return snapshot


def public_catalog(tx, *, limit=20, after=''):
    """Published-only allowlist; draft and internal metadata never cross this boundary."""
    rows = persistence.plan_catalog.published(tx, limit+1, after)
    result = []
    for row in rows[:limit]:
        definition = row['definition']
        result.append({
            'plan_code': row['plan_code'], 'version': row['version'],
            'published_at': row['published_at'],
            'definition': {
                **({'usage_policy':definition['usage_policy']} if 'usage_policy' in definition else {}),
                **({'access_policy':dict(definition['access_policy'])} if 'access_policy' in definition else {}),
                **({'proration_preview':dict(definition['proration_preview'])} if 'proration_preview' in definition else {}),
                'name': definition['name'],
                'limits': {key: definition['limits'][key] for key in ('sites', 'devices', 'users')},
                'features': {key: definition['features'][key] for key in ('certificates', 'invitations', 'reports')},
                'price': {key: definition['price'][key] for key in
                          ('amount_minor', 'currency', 'interval', 'minor_unit_exponent')},
            },
        })
    return {'plans': result, 'next_after': result[-1]['plan_code'] if len(rows) > limit else None}
