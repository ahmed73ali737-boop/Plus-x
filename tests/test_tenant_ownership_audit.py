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

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/tenant_ownership_audit.py'

# Include columns that the tool must never read or emit.
DDL = (
    'CREATE TABLE px_sites (id TEXT PRIMARY KEY, kind TEXT, parent_id TEXT, event_id TEXT, draft TEXT)',
    'CREATE TABLE px_organizations (id TEXT PRIMARY KEY, name TEXT)',
    'CREATE TABLE px_event_participations (id TEXT PRIMARY KEY, event_id TEXT, organization_id TEXT, agency_site_id TEXT)',
    'CREATE TABLE px_users (id TEXT PRIMARY KEY, scope_id TEXT, email TEXT, password_hash TEXT)',
    'CREATE TABLE px_devices (id TEXT PRIMARY KEY, site_id TEXT, token_hash TEXT)',
    'CREATE TABLE px_self_certificates (id TEXT PRIMARY KEY, owner_account_id TEXT, participant_name TEXT)',
)
DATA = (
    """INSERT INTO px_sites VALUES ('p','platform',NULL,NULL,NULL),
    ('e1','event','p','e1','private-draft'),('e2','event','p','e2',NULL),('e3','event','p','e3',NULL),
    ('a1','agency','e1','e1',NULL),('a2','agency','e2','e2',NULL),('a3','agency','missing','missing',NULL)""",
    "INSERT INTO px_organizations VALUES ('o','private-company-name'),('solo',NULL)",
    """INSERT INTO px_event_participations VALUES ('q1','e1','o','a1'),('q2','e2','o','a2'),
    ('q3','missing','lost-org','missing-agency')""",
    "INSERT INTO px_users VALUES ('u1','e1','secret@example.invalid','dummy-password-hash'),('u2',NULL,NULL,NULL)",
    "INSERT INTO px_devices VALUES ('d1','missing','dummy-token-hash')",
    "INSERT INTO px_self_certificates VALUES ('private-cert-id','u1','private-recipient')",
)


def populate(engine):
    with engine.begin() as conn:
        for sql in DDL + DATA:
            conn.exec_driver_sql(sql)


def run(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str,args)], env=env,
                          text=True, capture_output=True, timeout=45)


def check_report(result):
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['schema'] == 'plusx.tenant-ownership-audit/1'
    assert data['counts']['sites'] == 7 and data['counts']['personal_certificates'] == 1
    assert data['multi_event_organizations'] == [{'organization_id':'o','event_ids':['e1','e2']}]
    assert {'event_ids':['e1','e2'],'agency_ids':['a1','a2'],'organization_ids':['o']} in data['components']
    assert {'event_ids':['e3'],'agency_ids':[],'organization_ids':[]} in data['components']
    assert data['standalone']['organization_ids'] == ['solo']
    assert data['standalone']['agency_ids'] == ['a3']
    assert {r['source_id'] for r in data['reference_issues']} == {'a3','d1','q3'}
    assert data['platform_site_ids'] == ['p']
    assert data['users'] == [{'id':'u1','scope_id':'e1'},{'id':'u2','scope_id':None}]
    for secret in ('private-draft','private-company-name','secret@example.invalid','dummy-password-hash',
                   'dummy-token-hash','private-cert-id','private-recipient'):
        assert secret not in result.stdout + result.stderr
    return data


def test_sqlite_snapshot_assessment_has_no_file_effects(tmp_path):
    path = tmp_path / 'copy with # in name.sqlite'
    engine=create_engine('sqlite:///'+str(path))
    populate(engine)
    engine.dispose()
    before=hashlib.sha256(path.read_bytes()).digest()
    first=run('--sqlite-snapshot',path)
    check_report(first)
    assert run('--sqlite-snapshot',path).stdout == first.stdout
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert list(tmp_path.iterdir()) == [path]
    absent=tmp_path/'missing.sqlite'
    assert run('--sqlite-snapshot',absent).returncode != 0 and not absent.exists()
    Path(str(path)+'-wal').touch()
    assert run('--sqlite-snapshot',path).returncode != 0


def test_postgresql_readonly_snapshot_when_available():
    raw=os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    if not raw:
        pytest.skip('requires disposable PostgreSQL test database')
    engine=create_engine(raw)
    schema='px_ownership_'+uuid4().hex
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE SCHEMA '+schema)
    url=make_url(raw)
    scoped=url.set(query={**url.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    local=create_engine(scoped)
    try:
        populate(local)
        check_report(run('--postgres',env={**os.environ,'DATABASE_URL':scoped}))
    finally:
        local.dispose()
        with engine.begin() as conn:
            conn.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
        engine.dispose()


def test_conflicting_references_and_absent_optional_table(tmp_path):
    path = tmp_path / 'conflicts.sqlite'
    engine = create_engine('sqlite:///' + str(path))
    populate(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE px_sites SET event_id='e3' WHERE id='a1'")
        conn.exec_driver_sql("UPDATE px_sites SET parent_id='e1' WHERE id='e3'")
        conn.exec_driver_sql("UPDATE px_sites SET event_id='e2' WHERE id='e3'")
        conn.exec_driver_sql('DROP TABLE px_self_certificates')
    engine.dispose()
    result = run('--sqlite-snapshot', path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['counts']['personal_certificates'] is None
    assert {(issue['source_id'], issue['reason']) for issue in data['reference_issues']} >= {
        ('a1', 'parent_event_mismatch'), ('e3', 'wrong_site_kind'),
        ('e3', 'event_self_mismatch'), ('q1', 'agency_event_mismatch')
    }
    assert any(group['event_ids'] == ['e1', 'e2', 'e3'] for group in data['components'])
