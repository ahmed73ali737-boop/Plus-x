#!/usr/bin/env python3
"""One bounded, dry-run-default reminder pass. No provider transport or permanent scheduler."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.application.subscription_reminders import run_batch
from app.infrastructure.persistence.subscription_reminder_repository import SqlSubscriptionReminders
from app.infrastructure.persistence.tables import make_engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=25)
    parser.add_argument('--after', default='')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error('--limit must be 1..100')
    if not os.environ.get('DATABASE_URL'):
        parser.error('DATABASE_URL is required')
    engine = make_engine(os.environ['DATABASE_URL'])
    try:
        result = run_batch(engine, SqlSubscriptionReminders(), limit=args.limit, after=args.after, dry_run=not args.execute)
        print(json.dumps(result))
        return int(bool(result['errors']))
    finally:
        engine.dispose()


if __name__ == '__main__':
    sys.exit(main())
