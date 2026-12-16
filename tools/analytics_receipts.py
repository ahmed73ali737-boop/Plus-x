"""Bounded local receipt scan. No new deliveries, network or implicit acknowledgment."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.application.analytics_receipts import reconcile
from app.domain import DomainError
from app.infrastructure.analytics_relay import AnalyticsRelay
from app.infrastructure.persistence.tables import make_engine


def scan(engine, adapter, offset, limit, execute):
    routes = sorted(adapter.routes)
    batch = routes[offset:offset+limit]
    totals = dict(scopes=len(batch), blocked=0, failed=0, eligible=0, matched=0, accepted=0,
                  superseded=0, dry_run=not execute, sent=0,
                  next_offset=offset+limit if len(routes)>offset+limit else None)
    for site, uid in batch:
        try:
            result = reconcile(engine, adapter, uid, site, execute=execute)
            for key in ('eligible','failed','matched','accepted','superseded'):
                totals[key] += result[key]
        except DomainError:
            totals['blocked'] += 1
        except Exception:
            totals['failed'] += 1
    return totals


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--offset',type=int,default=0)
    parser.add_argument('--limit',type=int,default=25)
    parser.add_argument('--pages',type=int,default=1)
    parser.add_argument('--require-complete',action='store_true')
    args=parser.parse_args()
    if not 1<=args.pages<=100:
        parser.error('pages must be 1..100')
    if not 0<=args.offset<=999 or not 1<=args.limit<=100:
        parser.error('offset 0..999 and limit 1..100 required')
    try:
        relay=AnalyticsRelay.configured()
        if not relay or not os.getenv('DATABASE_URL'):
            parser.error('Configure DATABASE_URL and PX_ANALYTICS_LOCAL_ROUTES first')
        if args.require_complete and (args.offset or len(relay.routes)>args.limit*args.pages):
            parser.error('Increase receipt window to cover all configured routes')
        engine=make_engine(os.environ['DATABASE_URL'])
        try:
            result=scan(engine,relay,args.offset,args.limit*args.pages,args.execute)
        finally:
            engine.dispose()
    except Exception:
        print(json.dumps(dict(error='ANALYTICS_RECEIPTS_UNAVAILABLE')))
        return 1
    print(json.dumps(result))
    return int(bool(result['failed'] or result['blocked']))


if __name__=='__main__':
    sys.exit(main())
