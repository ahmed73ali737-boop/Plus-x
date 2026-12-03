"""Measure concurrent service-layer invitation and guest traffic on disposable PostgreSQL.

PX_POSTGRES_TEST_URL must point to a dedicated test database. Set
PX_ALLOW_POSTGRES_TEST_RESET=YES explicitly. The run creates and drops its own
schema. Example: python tests/postgres_mixed_load.py --visitors 100 --workers 8
--pool-size 4 --output /tmp/mixed.json. Optional SLO flags are upper bounds.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import math
import os
from pathlib import Path
import sys
from threading import local
from time import perf_counter
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.application import invitation_service as invitations
from app.application.guest_gate_service import record_checkin
from app.application.guest_service import event_guest_by_number
from app.db import event_guests, guest_checkins, make_engine, sites
from app.domain import default_config
from app.invitations_db import admission_uses, entitlements
from app.invitations_db import invitations as invitation_rows
from tools.migrate_postgres import apply_migrations


def summarize(values):
    ordered = sorted(values)
    def percentile(fraction):
        return ordered[math.ceil(fraction * len(ordered)) - 1] if ordered else None
    return {'count': len(ordered), 'p95_ms': percentile(.95), 'p99_ms': percentile(.99)}


def evaluate(latencies, error_rate, limits):
    observed = {**latencies, 'error_rate': error_rate}
    return {k: observed[k] is not None and observed[k] <= limit for k, limit in limits.items()}


def measure(engine, args, limits):
    date = datetime.now(ZoneInfo('Asia/Aden')).date().isoformat()
    site = dict(id='perf-event', slug='perf-event', kind='event',
                draft=default_config('Synthetic exhibition', 'event'), draft_rev=1, published_version=0)
    with engine.begin() as conn:
        conn.execute(insert(sites).values(**site))
        invitations.save_policy(conn, site['id'], dict(enabled=True, visibility='private',
            registration_mode='auto', entry_mode='daily', days=[dict(date=date, capacity=args.visitors)]))

    current = local()
    @event.listens_for(engine, 'before_cursor_execute')
    def before(conn, cursor, statement, parameters, context, many):
        if getattr(current, 'queries', None) is not None:
            context.px_started = perf_counter()

    @event.listens_for(engine, 'after_cursor_execute')
    def after(conn, cursor, statement, parameters, context, many):
        if hasattr(context, 'px_started'):
            current.queries.append((perf_counter() - context.px_started) * 1000)

    def journey(index):
        samples = []
        def operation(name, call):
            acquired = None
            current.queries = []
            error = None
            started = perf_counter()
            try:
                try:
                    conn = engine.connect()
                finally:
                    acquired = (perf_counter() - started) * 1000
                with conn, conn.begin():
                    return call(conn)
            except Exception as exc:
                error = type(exc).__name__
                raise
            finally:
                samples.append((name, (perf_counter() - started) * 1000, acquired, current.queries, error))
                current.queries = None

        scan_id = str(uuid4())
        try:
            _, token = operation('invite', lambda c: invitations.create_invitation(
                c, site['id'], dict(name='Synthetic guest', phone=f'+96777{index:07d}')))
            approval = operation('rsvp', lambda c: invitations.respond(
                c, site, token, dict(response='accepted', companions=0, days=[date], consent=True)))
            credential = operation('pass', lambda c: invitations.public_view(c, site, approval, '')['guest_number'])
            def lookup(c):
                if not event_guest_by_number(c, site['id'], credential):
                    raise ValueError('missing guest')
            operation('lookup', lookup)
            def scan(c, expected):
                result = record_checkin(c, site, credential, dict(scan_id=scan_id, direction='entry',
                    checkpoint='main', quantity=1), scanner_id='synthetic-gate', source='device')
                if result['status'] != expected:
                    raise ValueError('unexpected scan receipt')
            operation('entry', lambda c: scan(c, 'accepted'))
            operation('replay', lambda c: scan(c, 'duplicate'))
        except Exception:
            return samples, None
        return samples, scan_id

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        journeys = list(pool.map(journey, range(args.visitors)))
    elapsed = perf_counter() - started
    expected_ids = {scan_id for _, scan_id in journeys if scan_id is not None}
    with engine.connect() as c:
        def count(table):
            return c.scalar(select(func.count()).select_from(table))
        uses = set(c.scalars(select(admission_uses.c.scan_id)))
        entries = set(c.scalars(select(guest_checkins.c.id)))
        ledger = {'invitations': count(invitation_rows), 'registrations': count(event_guests),
                  'entitlements': count(entitlements),
                  'one_unit_consumed': c.scalar(select(func.count()).select_from(entitlements).where(
                      entitlements.c.quantity == 1, entitlements.c.consumed == 1)),
                  'unit_admission_uses': c.scalar(select(func.count()).select_from(admission_uses).where(
                      admission_uses.c.quantity == 1)),
                  'admission_uses': len(uses), 'checkins': len(entries)}
        correct = all(n == args.visitors for n in ledger.values()) and uses == entries == expected_ids
        credential = c.scalar(select(event_guests.c.pass_number).limit(1))
        plan = None
        if credential:
            # One representative post-load read. Keep credentials and plan predicates out of the report.
            result = c.exec_driver_sql(
                'EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '
                'SELECT r.id FROM px_event_guests r JOIN px_guests g ON g.id = r.guest_id '
                'WHERE r.event_id = %s AND r.pass_number = %s', (site['id'], credential)).scalar_one()[0]
            root = result['Plan']
            nodes = [root]
            operators = []
            while nodes:
                node = nodes.pop()
                operators.append({'node': node['Node Type'], 'index': node.get('Index Name')})
                nodes.extend(node.get('Plans', []))
            plan = {'query': 'event registration joined to guest by event and pass',
                    'operators': operators, 'actual_rows': root['Actual Rows'],
                    'shared_hit_blocks': root['Shared Hit Blocks'], 'shared_read_blocks': root['Shared Read Blocks'],
                    'planning_ms': result['Planning Time'], 'execution_ms': result['Execution Time']}

    by_op = defaultdict(list)
    for rows, _ in journeys:
        for row in rows:
            by_op[row[0]].append(row)
    def measured(rows):
        return {'operation_ms': summarize([r[1] for r in rows]),
                'connection_acquisition_ms': summarize([r[2] for r in rows]),
                'successful_cursor_execution_ms': summarize([v for r in rows for v in r[3]]),
                'errors': dict(Counter(r[4] for r in rows if r[4]))}
    rows = [row for group in by_op.values() for row in group]
    total = measured(rows)
    error_rate = sum(total['errors'].values()) / len(rows)
    slo = evaluate(total['operation_ms'], error_rate, limits)
    return {'status': 'passed' if correct and not total['errors'] and all(slo.values()) else 'failed',
            'workload': {'visitors': args.visitors, 'workers': args.workers, 'pool_size': args.pool_size,
                         'max_overflow': 0, 'elapsed_seconds': elapsed, 'attempted_operations_per_second': len(rows)/elapsed},
            'post_load_explain': plan, 'completed_journeys': len(expected_ids), 'ledger': ledger, 'ledger_matches': correct,
            'total': total, 'operations': {k: measured(v) for k, v in by_op.items()},
            'error_rate': error_rate, 'slo_limits': limits, 'slo_checks': slo,
            'slo_status': ('met' if all(slo.values()) else 'missed') if limits else 'unspecified',
            'measurement': 'Nearest-rank percentiles. Each attempted service transaction includes SQLAlchemy connection '
            'acquisition (queue, cold connect, pre-ping), execution, commit/rollback and release. '
            'Successful cursor executions measure driver round trips and can include server lock waits. '
            'Client worker queueing and setup are excluded. Error rate is failed attempts / attempted operations. '
            'A failed visitor stops its remaining operations. SLO latency covers the pooled mix of attempted operations.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--visitors', type=int, default=100)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--pool-size', type=int, default=4)
    parser.add_argument('--max-p95-ms', type=float)
    parser.add_argument('--max-p99-ms', type=float)
    parser.add_argument('--max-error-rate', type=float)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.visitors <= 10000 or min(args.workers, args.pool_size) < 1:
        parser.error('require 1..10000 visitors and positive worker/pool sizes')
    limits = {k: v for k, v in dict(p95_ms=args.max_p95_ms, p99_ms=args.max_p99_ms,
                                    error_rate=args.max_error_rate).items() if v is not None}
    if any(not math.isfinite(v) or v < 0 for v in limits.values()) or limits.get('error_rate', 0) > 1:
        parser.error('latency bounds must be finite and nonnegative and error rate must be in [0,1]')
    raw = os.environ.get('PX_POSTGRES_TEST_URL', '')
    if not raw.startswith('postgresql+psycopg://') or os.environ.get('PX_ALLOW_POSTGRES_TEST_RESET') != 'YES':
        parser.error('require dedicated PX_POSTGRES_TEST_URL and PX_ALLOW_POSTGRES_TEST_RESET=YES')
    url = make_url(raw)
    if not url.database or url.database in {'postgres', 'template0', 'template1'}:
        parser.error('require an explicitly named dedicated test database')
    schema = 'px_mixed_' + uuid4().hex
    control = make_engine(raw)
    engine = None
    created = False
    try:
        with control.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        created = True
        engine = create_engine(url.set(query={**url.query, 'options': f'-csearch_path={schema}'}),
                               pool_size=args.pool_size, max_overflow=0, pool_pre_ping=True)
        with engine.connect() as conn:
            if conn.exec_driver_sql('SELECT current_schema()').scalar_one() != schema:
                raise RuntimeError('schema isolation failed')
            version = conn.exec_driver_sql('SHOW server_version').scalar_one()
        apply_migrations(engine)
        report = {**measure(engine, args, limits), 'postgresql': version}
    finally:
        if engine is not None:
            engine.dispose()
        if created:
            with control.begin() as conn:
                conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        control.dispose()
    rendered = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(rendered, encoding='utf-8')
    print(rendered, end='')
    return int(report['status'] != 'passed')


if __name__ == '__main__':
    raise SystemExit(main())
