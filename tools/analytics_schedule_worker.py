#!/usr/bin/env python3
"""Preview one bounded due selection; --execute performs owner-consented local evaluations only.

No host schedule, daemon, schema migration, catch-up replay or external delivery
is installed or started. A preview does not calculate values or promise eligibility.
"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.application.analytics_schedule_worker import run_batch, run_window
from app.infrastructure.persistence.tables import make_engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=25, help='Technical bound: 1..100 selected rules; default 25')
    parser.add_argument('--execute', action='store_true', help='Explicit operator action: reauthorize opted-in owners and evaluate due rules')
    parser.add_argument("--summary", action="store_true", help="Omit identifiers from host logs")
    parser.add_argument('--pages', type=int, default=1, help='1..100 pages per invocation, multiple pages require --summary')
    args = parser.parse_args()
    if not 1 <= args.pages <= 100 or (args.pages > 1 and not args.summary):
        parser.error('Supply 1..100 pages and --summary for multiple pages')
    if not 1 <= args.limit <= 100:
        parser.error('--limit must be 1..100')
    if not os.environ.get('DATABASE_URL'):
        parser.error('DATABASE_URL is required; apply approved schema migrations separately')
    try:
        engine = make_engine(os.environ['DATABASE_URL'])
        try:
            if args.pages == 1:
                result = run_batch(engine, limit=args.limit, dry_run=not args.execute)
            else:
                result = run_window(engine, limit=args.limit, pages=args.pages, dry_run=not args.execute)
        finally:
            engine.dispose()
    except Exception:
        # Driver errors may include connection details or SQL parameters.
        print(json.dumps({'error': 'ANALYTICS_SCHEDULE_STORAGE_UNAVAILABLE',
                          'execution': 'bounded_one_shot_only'}))
        return 1
    if args.summary:
        result.pop("outcomes", None)
    print(json.dumps(result, ensure_ascii=False))
    return int(bool(result['failed']))


if __name__ == '__main__':
    sys.exit(main())
