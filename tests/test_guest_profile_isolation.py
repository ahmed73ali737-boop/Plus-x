"""Event-owned profiles never inherit another registration's personal data."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, select, text, update
from sqlalchemy.engine import make_url

from app.application.guest_service import register_guest, list_event_guests, event_guest_by_number
from app.infrastructure.persistence.tables import make_engine, metadata, sites, guests, event_guests


@pytest.fixture(params=['sqlite', 'postgres'])
def engine(request):
    if request.param == 'postgres':
        url = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
        if not url:
            pytest.skip('requires disposable PostgreSQL test database')
        admin = create_engine(url)
        schema = 'guest_profile_' + uuid4().hex
        with admin.begin() as tx:
            tx.execute(text(f'CREATE SCHEMA {schema}'))
        parsed = make_url(url)
        scoped = parsed.set(query={**parsed.query, 'options': '-csearch_path='+schema})
        db = make_engine(scoped.render_as_string(hide_password=False))
    else:
        db = make_engine('sqlite:///:memory:')
    metadata.create_all(db)
    with db.begin() as tx:
        for ident in ('a', 'b'):
            tx.execute(insert(sites).values(id=ident, kind='event', slug=ident, draft={}))
    yield db
    db.dispose()
    if request.param == 'postgres':
        with admin.begin() as tx:
            tx.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def register(tx, event, name='', **kwargs):
    return register_guest(tx, {'id': event, 'kind': 'event', 'draft': {}},
        {'phone': '+967777123999', 'consent': True, 'name': name,
         'job_title': name + ' job' if name else '', 'organization': name + ' org' if name else ''}, **kwargs)


def test_profiles_are_event_owned_and_identity_is_unchanged(engine):
    with engine.begin() as tx:
        a = register(tx, 'a', 'Alpha')
        identity = dict(tx.execute(select(guests)).mappings().one())
        b = register(tx, 'b', 'Beta')
        assert b['name'] == 'Beta'
        changed = register(tx, 'a', 'Alpha2', allow_profile_update=True)
        assert changed['guest_number'] == a['guest_number']
        assert changed['name'] == 'Alpha2'
        assert dict(tx.execute(select(guests)).mappings().one()) == identity
        for event, receipt, expected in [('a', a, 'Alpha2'), ('b', b, 'Beta')]:
            view = event_guest_by_number(tx, event, receipt['guest_number'])
            assert [view[k] for k in ('name', 'job_title', 'organization')] == [expected, expected+' job', expected+' org']
            assert list_event_guests(tx, event)[0]['name'] == expected
        duplicate = register(tx, 'b', 'Attacker')
        assert not duplicate['verified']
        assert list_event_guests(tx, 'b')[0]['name'] == 'Beta'


def test_blank_new_profile_never_falls_back_to_global_identity(engine):
    with engine.begin() as tx:
        register(tx, 'a', 'Alpha')
        tx.execute(update(guests).values(name='Legacy secret', job_title='Secret job', organization='Secret org'))
        b = register(tx, 'b')
        assert [b[k] for k in ('name', 'job_title', 'organization')] == ['', '', '']
        assert list_event_guests(tx, 'b')[0]['name'] == ''


def test_sqlite_upgrade_backfills_once_and_preserves_blank_snapshot():
    db = make_engine('sqlite:///:memory:')
    with db.begin() as tx:
        tx.execute(text('CREATE TABLE px_guests (id VARCHAR(64) PRIMARY KEY, name TEXT, job_title TEXT, organization TEXT)'))
        tx.execute(text("INSERT INTO px_guests VALUES ('g', 'Legacy', 'Job', 'Org')"))
        tx.execute(text('CREATE TABLE px_event_guests (id VARCHAR(64) PRIMARY KEY, guest_id VARCHAR(64), pass_number VARCHAR(32), pass_token_hash VARCHAR(64))'))
        tx.execute(text("INSERT INTO px_event_guests VALUES ('r','g',:pass,NULL)"), {'pass': 'G-'+'A'*30})
    from app.infrastructure.persistence.guest_profile_schema import ensure_sqlite_guest_profiles
    ensure_sqlite_guest_profiles(db)
    with db.begin() as tx:
        assert tx.execute(text('SELECT name,job_title,organization FROM px_event_guests')).one() == ('Legacy', 'Job', 'Org')
        tx.execute(text("UPDATE px_event_guests SET name='', job_title='Local', organization=''"))
        tx.execute(text("UPDATE px_guests SET name='Changed elsewhere',job_title='Foreign',organization='Foreign'"))
    ensure_sqlite_guest_profiles(db)
    with db.connect() as tx:
        assert tx.execute(text('SELECT name,job_title,organization FROM px_event_guests')).one() == ('', 'Local', '')
    db.dispose()


def test_postgres_migration_backfills_only_once():
    url = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    if not url:
        pytest.skip('requires disposable PostgreSQL test database')
    from tools.migrate_postgres import execute_script
    db = create_engine(url)
    schema = 'guest_profile_upgrade_' + uuid4().hex
    try:
        with db.begin() as tx:
            tx.exec_driver_sql(f'CREATE SCHEMA {schema}')
            tx.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
            tx.exec_driver_sql('CREATE TABLE px_guests (id TEXT PRIMARY KEY, name TEXT, job_title TEXT, organization TEXT)')
            tx.exec_driver_sql("INSERT INTO px_guests VALUES ('g','Legacy',NULL,'Org')")
            tx.exec_driver_sql('CREATE TABLE px_event_guests (id TEXT PRIMARY KEY, guest_id TEXT REFERENCES px_guests(id))')
            tx.exec_driver_sql("INSERT INTO px_event_guests VALUES ('r','g')")
            script = (Path(__file__).resolve().parents[1]/'ops/032_event_guest_profiles.sql').read_text()
            execute_script(tx, script)
            assert tx.exec_driver_sql('SELECT name,job_title,organization FROM px_event_guests').one() == ('Legacy','','Org')
            tx.exec_driver_sql("UPDATE px_event_guests SET name='',organization='Local'")
            tx.exec_driver_sql("UPDATE px_guests SET name='Foreign',job_title='Foreign',organization='Foreign'")
            execute_script(tx, script)
            assert tx.exec_driver_sql('SELECT name,job_title,organization FROM px_event_guests').one() == ('','','Local')
            tx.exec_driver_sql("INSERT INTO px_event_guests (id,guest_id) VALUES ('new','g')")
            assert tx.exec_driver_sql("SELECT name FROM px_event_guests WHERE id='new'").scalar_one() == ''
    finally:
        with db.begin() as tx:
            tx.exec_driver_sql(f'DROP SCHEMA IF EXISTS {schema} CASCADE')
        db.dispose()


def test_profile_migration_is_registered_after_lifecycle():
    from app.core.migrations import MIGRATION_PATHS
    names = [path.name for path in MIGRATION_PATHS]
    assert names.index('032_event_guest_profiles.sql') > names.index('031_tenant_lifecycle.sql')


def test_partial_staff_update_and_direct_registration_default_are_scoped(engine):
    with engine.begin() as tx:
        a = register(tx, 'a', 'Alpha')
        register_guest(tx, {'id': 'a', 'kind': 'event', 'draft': {}},
            {'phone': '+967777123999', 'consent': True, 'organization': 'Local org'}, allow_profile_update=True)
        view = list_event_guests(tx, 'a')[0]
        assert (view['name'], view['job_title'], view['organization']) == ('Alpha', 'Alpha job', 'Local org')
        tx.execute(update(guests).values(name='Legacy secret'))
        tx.execute(insert(event_guests).values(id='direct', event_id='b', guest_id=a['id'],
            metadata_json={}, registered_at='now', updated_at='now'))
        assert list_event_guests(tx, 'b')[0]['name'] == ''
