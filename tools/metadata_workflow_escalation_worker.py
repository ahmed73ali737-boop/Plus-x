#!/usr/bin/env python3
"""Finite bounded SLA escalation pass for overdue parallel metadata workflows.

Dry-run by default; pass --execute to commit escalations. Never runs a daemon.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.application.metadata_extensions import run_workflow_escalation_batch
from app.infrastructure.persistence.tables import make_engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--tenant-limit', '--limit', dest='tenant_limit', type=int, default=25,
                        help='1..100 tenants per pass')
    parser.add_argument('--pages', type=int, default=1, help='1..10 finite passes')
    parser.add_argument('--execute', action='store_true', help='Apply escalations instead of dry-run preview')
    args = parser.parse_args(argv)
    if not (1 <= args.tenant_limit <= 100):
        parser.error('--tenant-limit must be 1..100')
    if not (1 <= args.pages <= 10):
        parser.error('--pages must be 1..10')
    url = os.environ.get('DATABASE_URL')
    if not url:
        parser.error('DATABASE_URL is required')
    engine = make_engine(url)
    try:
        aggregate = {
            'mode': 'execute' if args.execute else 'dry_run',
            'passes': 0,
            'checked_tenants': 0,
            'overdue_runs': 0,
            'escalated_runs': 0,
            'errors': 0,
        }
        for _ in range(args.pages):
            batch = run_workflow_escalation_batch(engine, tenant_limit=args.tenant_limit, execute=args.execute)
            aggregate['passes'] += 1
            aggregate['checked_tenants'] += batch['checked_tenants']
            aggregate['overdue_runs'] += batch['overdue_runs']
            aggregate['escalated_runs'] += batch['escalated_runs']
            aggregate['errors'] += batch['errors']
            if not args.execute or batch['escalated_runs'] == 0:
                break
        print(json.dumps(aggregate))
        return 1 if aggregate['errors'] else 0
    finally:
        engine.dispose()


if __name__ == '__main__':
    sys.exit(main())
