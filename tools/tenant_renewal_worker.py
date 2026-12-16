#!/usr/bin/env python3
"""Finite pass over separately consented single renewals or bounded series; dry-run default."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools import billing_checkpoint as checkpoint
from app.application.tenant_renewal import run_batch
from app.infrastructure.persistence.tables import make_engine
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals


def scan(fetch, after, pages):
    """Advance monotonically. A failed page resumes at its incoming cursor."""
    combined = {'pages': 0, 'next_after': after, 'errors': 0, 'outcomes': []}
    for _ in range(pages):
        try:
            page = fetch(after)
        except Exception:
            combined['errors'] += 1
            combined['error'] = 'BILLING_SCAN_STORAGE_FAILED'
            break
        combined['pages'] += 1
        for key, value in page.items():
            if key in ('checked', 'applied', 'errors', 'blocked', 'completed_without_application'):
                combined[key] = combined.get(key, 0) + value
            elif key == 'outcomes':
                combined[key].extend(value)
            else:
                combined[key] = value
        after = page['next_after']
        if after is None:
            break
    combined['scan_complete'] = combined['next_after'] is None
    return combined


def run(engine, *, cancellations=False, execute=False, limit=25, pages=1,
        durable=False, after='', minimum_interval=0):
    queue = 'cancellations' if cancellations else 'renewals'
    stream = queue + ('/execute' if execute else '/preview')

    def fetch(database, cursor):
        if cancellations:
            from app.application.subscription_cancellation import run_batch as cancel_batch
            return cancel_batch(database, limit=limit, after=cursor, dry_run=not execute)
        return run_batch(database, SqlTenantRenewals(), limit=limit, after=cursor, dry_run=not execute)

    if durable:
        result = checkpoint.resume(engine, stream, fetch, scan, pages, minimum_interval)
    elif engine.dialect.name == 'sqlite' and (os.name == 'nt' or engine.url.database == ':memory:'):
        result = scan(lambda cursor: fetch(engine, cursor), after, pages)
    else:
        with checkpoint.exclusive(engine) as connection:
            result = scan(lambda cursor: fetch(checkpoint.Manual(connection), cursor), after, pages)
    result.update(queue=queue, dry_run=not execute)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--limit', type=int, default=25)
    parser.add_argument('--pages', type=int, default=1)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--cancellations', action='store_true')
    parser.add_argument('--stale-minutes', type=int, default=30)
    parser.add_argument('--sweep-minutes', type=int, default=120)
    parser.add_argument('--minimum-interval', type=int, default=0, help='Seconds between durable passes')
    parser.add_argument('--cadence-runs', type=int, help='Check the most recent 2..20 durable invocations')
    parser.add_argument('--max-gap-seconds', type=int, help='Max start gap and age, default 420 seconds')
    parser.add_argument('--report-dir', help='Private directory for the atomic health report')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--health', choices=['preview', 'execute'], help='Read-only queue health')
    group.add_argument('--after', default='')
    group.add_argument('--resume', action='store_true', help='Use automatic durable page checkpoints')
    group.add_argument('--init-state', action='store_true', help='Create operator state table only')
    group.add_argument('--dashboard', action='store_true', help='Write private Arabic HTML to stdout')
    args = parser.parse_args()
    if args.cadence_runs is not None and (not args.health or not 2 <= args.cadence_runs <= 20):
        parser.error('cadence requires --health and 2..20 invocations')
    if args.max_gap_seconds is not None and (not args.cadence_runs or not 1 <= args.max_gap_seconds <= 86400):
        parser.error('max gap requires --cadence-runs and 1..86400 seconds')
    if args.report_dir is not None and not args.health:
        parser.error('--report-dir requires --health')
    if not 1 <= args.limit <= 100 or not 1 <= args.pages <= 10:
        parser.error('limit must be 1..100 and pages 1..10')
    if len(args.after) > 64 or args.stale_minutes < 1:
        parser.error('invalid cursor or stale threshold')
    if not 0 <= args.minimum_interval <= 86400 or (args.minimum_interval and not args.resume):
        parser.error('minimum interval requires --resume and 0..86400 seconds')
    if args.sweep_minutes < 1:
        parser.error('invalid sweep threshold')
    if (args.dashboard or args.init_state or args.health) and (args.execute or args.cancellations):
        parser.error('state commands cannot run the worker')
    if not os.environ.get('DATABASE_URL'):
        parser.error('DATABASE_URL is required')
    engine = None
    try:
        engine = make_engine(os.environ['DATABASE_URL'])
        if args.init_state:
            checkpoint.schema.create_all(engine)
            return 0
        if args.health:
            report = checkpoint.health(engine, args.health, args.stale_minutes, args.sweep_minutes,
                                       report_dir=args.report_dir, window=args.cadence_runs or 0,
                                       max_gap=args.max_gap_seconds or 420)
            print(json.dumps(report))
            return 0 if report['healthy'] else 3
        if args.dashboard:
            print(checkpoint.dashboard(engine, args.stale_minutes, args.sweep_minutes))
            return 0
        result = run(engine, cancellations=args.cancellations, execute=args.execute,
                     limit=args.limit, pages=args.pages, durable=args.resume, after=args.after,
                     minimum_interval=args.minimum_interval)
        if args.resume:
            # Scheduled stdout goes to the journal. Keep row details private.
            outcomes = result.pop('outcomes')
            if result['dry_run']:
                result['would_apply'] = sum((row.get('status') == 'would_apply' or
                                             row.get('code') == 'eligible') for row in outcomes)
                result['applied'] = 0
            result['has_more'] = result.pop('next_after') is not None
        print(json.dumps(result))
        return int(bool(result['errors']))
    except checkpoint.Busy:
        print(json.dumps({'error': 'BILLING_SCAN_BUSY'}))
        return 75
    except Exception:
        print(json.dumps({'error': 'BILLING_SCAN_STORAGE_FAILED'}))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == '__main__':
    sys.exit(main())
