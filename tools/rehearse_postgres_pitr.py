"""Run a disposable Linux PITR rehearsal against the real service ledger.

Use the QA + PostgreSQL Python dependencies and a trusted local PostgreSQL 16+
bin directory. Example:
  python tools/rehearse_postgres_pitr.py --pg-bin /usr/lib/postgresql/16/bin \
      --visitors 100 --workers 8 --pool-size 4 --output /tmp/pitr-evidence.json

This tool never consumes a database URL, starts no TCP listener, and only
restores to a new disposable data directory. Evidence omits all guest data.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import monotonic, sleep
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BINARIES = ('initdb', 'postgres', 'pg_ctl', 'pg_basebackup', 'pg_verifybackup', 'pg_waldump')
TARGET = 'after_synthetic_admissions'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def source_digest():
    """Identify the code and migrations actually rehearsed, including local changes."""
    sources = [Path(__file__).resolve(), ROOT / 'tests/postgres_mixed_load.py',
               ROOT / 'tools/migrate_postgres.py', ROOT / 'tools/upgrade_inventory.py']
    sources.extend((ROOT / 'app').rglob('*.py'))
    from app.core.migrations import MIGRATION_PATHS
    sources.extend(MIGRATION_PATHS)
    entries = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sources}
    return {'files': len(entries), 'sha256': hashlib.sha256(
        json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}


def confirm_recovery(expected, actual, revision, replayed, promoted):
    require(promoted, 'RECOVERY_NOT_PROMOTED')
    require(replayed, 'RESTORE_POINT_NOT_REPLAYED')
    require(revision == 1, 'POST_TARGET_WRITE_PRESENT')
    require(expected and expected == actual, 'RESTORED_APPLICATION_STATE_MISMATCH')


def validate_workload(stats, visitors):
    require(stats['status'] == 'passed' and stats['ledger_matches'] and stats['error_rate'] == 0
            and stats['completed_journeys'] == visitors
            and set(stats['operations']) == {'invite', 'rsvp', 'pass', 'lookup', 'entry', 'replay'}
            and all(op['operation_ms']['count'] == visitors for op in stats['operations'].values()),
            'INCOMPLETE_BENCHMARK_OR_LEDGER')


def run(args, root):
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL
    sys.path.insert(0, str(ROOT))
    from tests.postgres_mixed_load import measure
    from tools.migrate_postgres import apply_migrations
    from tools.upgrade_inventory import state_fingerprints
    from app.infrastructure.persistence import install_sql_persistence
    install_sql_persistence()

    def pg(binary, *params):
        proc = subprocess.run([str(args.pg_bin / binary), *map(str, params)],
                              cwd=root, capture_output=True, text=True, timeout=120)
        if proc.returncode:
            raise RuntimeError(f'{binary} failed ({proc.returncode}) {proc.stderr[-320:]}')
        return proc.stdout.strip()

    @contextmanager
    def cluster(data):
        engine = create_engine(URL.create('postgresql+psycopg', username='rehearsal', database='postgres',
                                          query={'host': str(root), 'connect_timeout': '5'}),
                               pool_size=args.pool_size, max_overflow=0, pool_pre_ping=True)
        try:
            pg('pg_ctl', '-D', data, '-l', root / (data.name + '.log'), '-w', '-t', 60, 'start')
            with engine.connect() as conn:
                require(conn.exec_driver_sql('SHOW data_directory').scalar_one() == str(data)
                        and conn.exec_driver_sql('SHOW listen_addresses').scalar_one() == '',
                        'CLUSTER_IDENTITY_MISMATCH')
            yield engine
        finally:
            engine.dispose()
            if (data / 'postmaster.pid').exists():
                pg('pg_ctl', '-D', data, '-w', '-t', 60, 'stop', '-m', 'fast')

    source = root / 'source'
    backup = root / 'backup'
    restored = root / 'restored'
    archive = root / 'archive'
    archive.mkdir(mode=0o700)
    digest = source_digest()
    pg('initdb', '-D', source, '-U', 'rehearsal', '--auth-local=trust', '--auth-host=reject',
       '--locale=C', '--encoding=UTF8', '--data-checksums')
    with (source / 'postgresql.conf').open('a') as f:
        f.write(f"""
listen_addresses = ''
unix_socket_directories = '{root}'
unix_socket_permissions = 0700
wal_level = replica
archive_mode = on
archive_command = 'test ! -e ../archive/%f && cp %p ../archive/%f'
""")
    with cluster(source) as engine:
        migrations = apply_migrations(engine)
        with engine.connect() as conn:
            version = conn.exec_driver_sql('SHOW server_version').scalar_one()
            require(conn.exec_driver_sql('SELECT count(*) FROM px_sites').scalar_one() == 0,
                    'BASE_NOT_EMPTY')
        started = monotonic()
        pg('pg_basebackup', '-h', root, '-U', 'rehearsal', '-D', backup,
           '--no-password', '--checkpoint=fast', '--wal-method=stream', '--manifest-checksums=SHA256')
        pg('pg_verifybackup', backup)
        backup_seconds = monotonic() - started
        # Every journey must be reconstructed exclusively from archived WAL.
        benchmark = measure(engine, args, {})
        validate_workload(benchmark, args.visitors)
        with engine.begin() as conn:
            expected = state_fingerprints(conn)
            target_lsn = conn.exec_driver_sql(
                'SELECT pg_create_restore_point(%s)::text', (TARGET,)).scalar_one()
        with engine.begin() as conn:
            require(conn.exec_driver_sql(
                "UPDATE px_sites SET draft_rev=2 WHERE id='perf-event' AND draft_rev=1").rowcount == 1,
                'POST_TARGET_SENTINEL_NOT_WRITTEN')
        with engine.connect() as conn:
            require(conn.exec_driver_sql(
                "SELECT draft_rev FROM px_sites WHERE id='perf-event'").scalar_one() == 2,
                'SENTINEL_NOT_COMMITTED')
            segment = conn.exec_driver_sql('SELECT pg_walfile_name(pg_current_wal_insert_lsn())').scalar_one()
            archive_start = monotonic()
            conn.exec_driver_sql('SELECT pg_switch_wal()')
        while not (source / 'pg_wal/archive_status' / (segment + '.done')).exists():
            require(monotonic() - archive_start < 45, 'WAL_ARCHIVE_TIMEOUT')
            sleep(.1)
        archive_seconds = monotonic() - archive_start
        require((archive / segment).is_file(), 'FINAL_WAL_MISSING')

    started = monotonic()
    shutil.copytree(backup, restored)
    with (restored / 'postgresql.conf').open('a') as f:
        f.write(f"""
archive_mode = off
hot_standby = on
restore_command = 'cp ../archive/%f %p'
recovery_target_name = '{TARGET}'
recovery_target_action = 'promote'
""")
    (restored / 'recovery.signal').touch()
    with cluster(restored) as engine:
        # pg_ctl can report standby readiness while WAL is still replaying.
        while True:
            with engine.connect() as conn:
                if not conn.exec_driver_sql('SELECT pg_is_in_recovery()').scalar_one():
                    break
            require(monotonic() - started < 90, 'PROMOTION_TIMEOUT')
            sleep(.1)
        with engine.connect() as conn:
            promoted, replayed = conn.exec_driver_sql(
                'SELECT NOT pg_is_in_recovery(), pg_last_wal_replay_lsn() >= %s::pg_lsn',
                (target_lsn,)).one()
            revision = conn.exec_driver_sql("SELECT draft_rev FROM px_sites WHERE id='perf-event'").scalar_one()
            restored_seconds = monotonic() - started
            actual = state_fingerprints(conn)
            confirm_recovery(expected, actual, revision, replayed, promoted)
            verified_seconds = monotonic() - started
    require(source_digest() == digest, 'SOURCE_CHANGED_DURING_REHEARSAL')
    return {'status': 'passed', 'postgresql': version, 'source': digest, 'benchmark': benchmark,
            'completed_utc': datetime.now(timezone.utc).isoformat(),
            'recovery': {'base_verified': True, 'target': TARGET, 'target_lsn': target_lsn,
                         'migration_count': len(migrations['applied']), 'verified_tables': len(actual),
                         'archive_contains_post_target_wal': True, 'committed_revision': 2,
                         'restored_revision': revision, 'all_table_fingerprints_match': True,
                         'backup_and_verify_seconds': backup_seconds, 'forced_archive_seconds': archive_seconds,
                         'copy_and_promote_seconds': restored_seconds, 'copy_through_verify_seconds': verified_seconds},
            'limits': 'Single-host disposable synthetic test. No production RPO/RTO or throughput guarantee. '
                      'Backup and archived WAL are local. Service transactions exclude HTTP and client latency.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pg-bin', type=Path, required=True)
    parser.add_argument('--visitors', type=int, default=100)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--pool-size', type=int, default=4)
    parser.add_argument('--output', type=Path, required=True, help='New JSON file, never overwrites prior evidence')
    args = parser.parse_args()
    args.pg_bin = args.pg_bin.resolve()
    if not sys.platform.startswith('linux') or os.geteuid() == 0:
        parser.error('Run under an unprivileged Linux account')
    if not 1 <= args.visitors <= 10000 or not 1 <= args.workers <= 64 or not 1 <= args.pool_size <= 64:
        parser.error('Require 1..10000 visitors and 1..64 workers and pool size')
    if not all(os.access(args.pg_bin / name, os.X_OK) for name in BINARIES):
        parser.error('Required PostgreSQL binaries missing')
    if args.output.exists():
        parser.error('Choose a new evidence file')
    # Do not inherit PGHOSTADDR, PGSERVICE, provider credentials, or application URLs.
    with tempfile.TemporaryDirectory(prefix='px-pitr-', dir='/tmp') as folder:
        with patch.dict(os.environ, {'PATH': '/usr/bin:/bin', 'HOME': folder, 'LC_ALL': 'C',
                                     'PULSEX_ENV': 'test'}, clear=True):
            report = run(args, Path(folder))
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
    print('Verified PITR and mixed workload', args.output)


if __name__ == '__main__':
    main()
