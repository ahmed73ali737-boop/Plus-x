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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=25)
    parser.add_argument('--after',default='')
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--cancellations',action='store_true',help='Materialize due period-end cancellations; separate bounded cursor')
    args=parser.parse_args()
    if not 1<=args.limit<=100:parser.error('--limit must be 1..100')
    if not os.environ.get('DATABASE_URL'):parser.error('DATABASE_URL is required')
    engine=make_engine(os.environ['DATABASE_URL'])
    try:
        if args.cancellations:
            from app.application.subscription_cancellation import run_batch as cancel_batch
            result=cancel_batch(engine,limit=args.limit,after=args.after,dry_run=not args.execute)
        else:
            result=run_batch(engine,SqlTenantRenewals(),limit=args.limit,after=args.after,dry_run=not args.execute)
        print(json.dumps(result));return int(bool(result['errors']))
    finally:engine.dispose()


if __name__=='__main__':sys.exit(main())
