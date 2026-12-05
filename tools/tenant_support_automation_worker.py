#!/usr/bin/env python3
"""One finite escalation pass; scheduling remains an operator decision."""
import argparse
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.application.tenant_support_automation import run_batch
from app.infrastructure.persistence.tables import make_engine
from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant-limit',type=int,default=25,help='1..100; at most 20 tickets per tenant')
    args=parser.parse_args()
    if not 1<=args.tenant_limit<=100:parser.error('--tenant-limit must be 1..100')
    url=os.environ.get('DATABASE_URL')
    if not url:parser.error('DATABASE_URL is required')
    engine=make_engine(url)
    try:
        result=run_batch(engine,SqlTenantSupportAutomation(),args.tenant_limit)
        print(json.dumps(result))
        return 1 if result['errors'] else 0
    finally:engine.dispose()


if __name__=='__main__':sys.exit(main())
