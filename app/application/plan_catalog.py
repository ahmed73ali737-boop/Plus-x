from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.domain.commercial_plans import definition, plan_code, require_current_revision, revision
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
