#!/usr/bin/env python3
"""Finite pass over separately consented single renewals or bounded series; dry-run default."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=25)
    parser.add_argument('--after',default='')
    parser.add_argument('--pages', type=int, default=1, help='Bounded pages per invocation (1..10)')
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--cancellations',action='store_true',help='Materialize due period-end cancellations; separate bounded cursor')
    args=parser.parse_args()
    if not 1<=args.limit<=100:parser.error('--limit must be 1..100')
    if not os.environ.get('DATABASE_URL'):parser.error('DATABASE_URL is required')
    if not 1 <= args.pages <= 10:parser.error('--pages must be 1..10')
    if len(args.after)>64:parser.error('--after must not exceed 64 characters')
    try:
        engine=make_engine(os.environ['DATABASE_URL'])
    except Exception:
        print(json.dumps({'error':'BILLING_SCAN_STORAGE_FAILED'}))
        return 1
    try:
        if args.cancellations:
            from app.application.subscription_cancellation import run_batch as cancel_batch
            def fetch(cursor):return cancel_batch(engine,limit=args.limit,after=cursor,dry_run=not args.execute)
        else:
            def fetch(cursor):return run_batch(engine,SqlTenantRenewals(),limit=args.limit,after=cursor,dry_run=not args.execute)
        result=scan(fetch,args.after,args.pages)
        result.update(queue='cancellations' if args.cancellations else 'renewals',dry_run=not args.execute)
        print(json.dumps(result));return int(bool(result['errors']))
    finally:engine.dispose()


if __name__=='__main__':sys.exit(main())
