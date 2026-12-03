import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from tools.tenant_ownership_plan import PLAN_SCHEMA, PlanError, parse_plan

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/tenant_ownership_plan.py'
DDL = (
    'CREATE TABLE px_sites (id TEXT PRIMARY KEY, kind TEXT, parent_id TEXT, event_id TEXT, draft TEXT)',
    'CREATE TABLE px_organizations (id TEXT PRIMARY KEY, name TEXT)',
    'CREATE TABLE px_event_participations (id TEXT PRIMARY KEY, event_id TEXT, organization_id TEXT, agency_site_id TEXT)',
    'CREATE TABLE px_users (id TEXT PRIMARY KEY, scope_id TEXT, active INTEGER, email TEXT)',
    'CREATE TABLE px_devices (id TEXT PRIMARY KEY, site_id TEXT, token_hash TEXT)',
    'CREATE TABLE px_tenants (id TEXT PRIMARY KEY, name TEXT, owner_user_id TEXT)',
    'CREATE TABLE px_tenant_ownerships (tenant_id TEXT PRIMARY KEY, user_id TEXT, revision INTEGER, state TEXT, state_revision INTEGER)',
    'CREATE TABLE px_tenant_memberships (tenant_id TEXT, user_id TEXT, joined_at TEXT)',
    "INSERT INTO px_sites VALUES ('p','platform',NULL,NULL,NULL),('e','event','p','e','SECRET_DRAFT'),('a','agency','e','e',NULL)",
    "INSERT INTO px_organizations VALUES ('o','SECRET_ORG')",
    "INSERT INTO px_event_participations VALUES ('q','e','o','a')",
    "INSERT INTO px_users VALUES ('u','e',1,'SECRET_EMAIL')",
    "INSERT INTO px_devices VALUES ('d','a','SECRET_TOKEN')",
    "INSERT INTO px_tenants VALUES ('t','SECRET_TENANT','old-owner'),('t2',NULL,NULL)",
    "INSERT INTO px_tenant_ownerships VALUES ('t','u',2,'active',1),('t2','u',1,'active',1)",
    "INSERT INTO px_tenant_memberships VALUES ('t','u','joined'),('t2','u','joined')",
)


def populate(engine):
    with engine.begin() as conn:
        for statement in DDL:
            conn.exec_driver_sql(statement)


def proposal():
    return {'schema': PLAN_SCHEMA, 'assignments': [
        {'kind': kind, 'id': ident, 'tenant_id': 't'}
        for kind, ident in [('event', 'e'), ('agency', 'a'), ('organization', 'o')]]}


def run(path, plan, *, env=None, postgres=False):
    args = ['--postgres'] if postgres else ['--sqlite-snapshot', str(path)]
    result = subprocess.run([sys.executable, str(SCRIPT), *args, '--plan', str(plan)],
                            capture_output=True, text=True, env=env, timeout=30)
    assert not result.stderr
    assert 'SECRET' not in result.stdout
    report = json.loads(result.stdout)
    assert result.returncode == (0 if report['valid'] else 2)
    assert report['mode'] == 'preflight_only'
    assert not report['migration_applied'] and not report['enforcement_applied']
    return report


@pytest.fixture
def snapshot(tmp_path):
    path = tmp_path / 'snapshot.sqlite'
    engine = create_engine('sqlite:///' + str(path))
    populate(engine)
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps(proposal()))
    yield path, plan, engine
    engine.dispose()


def test_valid_readonly_deterministic_and_order_independent(snapshot):
    path, plan, engine = snapshot
    before = hashlib.sha256(path.read_bytes()).digest()
    first = run(path, plan)
    assert first['valid'] and first['blockers'] == []
    assert first == run(path, plan)
    data = proposal()
    data['assignments'].reverse()
    plan.write_text(json.dumps(data))
    assert first == run(path, plan)
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert set(p.name for p in path.parent.iterdir()) == {'snapshot.sqlite', 'plan.json'}


@pytest.mark.parametrize('change,code', [
    ('missing', 'MISSING_ASSIGNMENT'), ('duplicate', 'DUPLICATE_ASSIGNMENT'),
    ('split', 'SPLIT_COMPONENT'), ('unknown', 'UNKNOWN_RESOURCE'), ('target', 'UNKNOWN_TENANT'),
])
def test_mapping_blockers(snapshot, change, code):
    path, plan, _ = snapshot
    data = proposal()
    if change == 'missing':
        data['assignments'].pop()
    elif change == 'duplicate':
        data['assignments'].append(dict(data['assignments'][0]))
    elif change == 'split':
        data['assignments'][0]['tenant_id'] = 't2'
    elif change == 'unknown':
        data['assignments'][0]['id'] = 'missing'
    else:
        for row in data['assignments']:
            row['tenant_id'] = 'missing'
    plan.write_text(json.dumps(data))
    assert code in {b['code'] for b in run(path, plan)['blockers']}


@pytest.mark.parametrize('sql,code', [
    ("DELETE FROM px_tenant_memberships WHERE tenant_id='t'", 'CURRENT_OWNER_NOT_MEMBER'),
    ("UPDATE px_users SET active=0", 'INACTIVE_CURRENT_OWNER'),
    ("UPDATE px_tenant_ownerships SET user_id='lost' WHERE tenant_id='t'", 'INACTIVE_CURRENT_OWNER'),
    ("UPDATE px_tenant_ownerships SET state='suspended' WHERE tenant_id='t'", 'TENANT_NOT_ACTIVE'),
    ("DELETE FROM px_tenant_ownerships WHERE tenant_id='t'", 'INVALID_CURRENT_OWNER'),
    ("UPDATE px_sites SET parent_id='lost' WHERE id='a'", 'INVALID_REFERENCE'),
    ("INSERT INTO px_sites VALUES ('bad','unknown',NULL,NULL,NULL)", 'UNKNOWN_SITE_KIND'),
])
def test_snapshot_blockers_and_changed_digest(snapshot, sql, code):
    path, plan, engine = snapshot
    original = run(path, plan)
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)
    changed = run(path, plan)
    assert changed['snapshot_plan_sha256'] != original['snapshot_plan_sha256']
    assert code in {b['code'] for b in changed['blockers']}


def test_authority_revision_and_mapping_bind_digest(snapshot):
    path, plan, engine = snapshot
    original = run(path, plan)['snapshot_plan_sha256']
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE px_tenant_ownerships SET revision=revision+1 WHERE tenant_id='t'")
    revised = run(path, plan)
    assert revised['valid'] and revised['snapshot_plan_sha256'] != original
    data = proposal()
    for row in data['assignments']:
        row['tenant_id'] = 't2'
    plan.write_text(json.dumps(data))
    assert run(path, plan)['snapshot_plan_sha256'] != revised['snapshot_plan_sha256']


@pytest.mark.parametrize('raw', ['null', '[]', '{}', '{"schema":1,"schema":2}',
    '{"schema":"plusx.tenant-ownership-plan/1","assignments":NaN}',
    '{"schema":"plusx.tenant-ownership-plan/1","assignments":[],"extra":1}',
    '{"schema":"plusx.tenant-ownership-plan/2","assignments":[]}',
    '{"schema":"plusx.tenant-ownership-plan/1","assignments":[{"kind":[],"id":"e","tenant_id":"t"}]}',
    '{"schema":"plusx.tenant-ownership-plan/1","assignments":[{"kind":"event","id":"e","tenant_id":null}]}'])
def test_strict_parse(raw):
    with pytest.raises(PlanError):
        parse_plan(raw)


def test_private_errors_and_missing_snapshot(snapshot):
    path, plan, _ = snapshot
    plan.write_text('{"SECRET_BAD_JSON":')
    assert run(path, plan)['blockers'] == [{'code': 'INVALID_PLAN'}]
    plan.write_text(json.dumps(proposal()))
    missing = path.parent / 'missing.sqlite'
    assert run(missing, plan)['blockers'] == [{'code': 'SNAPSHOT_UNAVAILABLE'}]
    assert not missing.exists()


def test_postgresql_when_available(tmp_path):
    raw = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    if not raw:
        pytest.skip('requires disposable PostgreSQL test database')
    engine = create_engine(raw)
    schema = 'px_plan_' + uuid4().hex
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE SCHEMA ' + schema)
    url = make_url(raw)
    scoped = url.set(query={**url.query, 'options': '-csearch_path=' + schema}).render_as_string(hide_password=False)
    local = create_engine(scoped)
    try:
        populate(local)
        plan = tmp_path / 'plan.json'
        plan.write_text(json.dumps(proposal()))
        result = run(None, plan, postgres=True, env={**os.environ, 'DATABASE_URL': scoped})
        assert result['valid']
    finally:
        local.dispose()
        with engine.begin() as conn:
            conn.exec_driver_sql('DROP SCHEMA ' + schema + ' CASCADE')
        engine.dispose()
