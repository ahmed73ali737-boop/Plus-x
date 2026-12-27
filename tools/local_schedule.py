"""Explicit, bounded execution profile. No daemon, schema creation or provider setup."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def launch(env, queue, execute=subprocess.run):
    if env.get('PX_APPROVED_SCHEDULE') != queue or not env.get('DATABASE_URL'):
        print(json.dumps({'error':'SCHEDULE_NOT_CONFIGURED'}))
        return 2
    if queue == 'billing':
        streams = [('renewals', []), ('cancellations', ['--cancellations'])]
        worker = 'tenant_renewal_worker.py'
        common = ['--resume', '--minimum-interval=240']
        max_pages = 10
    elif queue == 'receipts':
        if not env.get('PX_ANALYTICS_LOCAL_ROUTES'):
            print(json.dumps({'error':'SCHEDULE_NOT_CONFIGURED'}))
            return 2
        streams = [('receipts', [])]
        worker = 'analytics_receipts.py'
        common = ['--require-complete']
        max_pages = 100
    elif queue == 'analytics':
        streams = [('analytics', [])]
        worker = 'analytics_schedule_worker.py'
        common = ['--summary']
        max_pages = 100
    elif queue == 'workflows':
        streams = [('workflows', [])]
        worker = 'metadata_workflow_escalation_worker.py'
        common = []
        max_pages = 10
    else:
        return 2
    # Validate the complete configuration before starting either billing stream.
    numbers = []
    for name, default, maximum in [('PX_QUEUE_SECONDS','100',105),('PX_PAGES','2',max_pages),
                                    ('PX_LIMIT','25',100)]:
        raw = env.get(name, default)
        if not re.fullmatch('[1-9][0-9]{0,2}',raw) or int(raw)>maximum:
            print(json.dumps({'error':'INVALID_SCHEDULE_BOUND','setting':name}))
            return 2
        numbers.append(int(raw))
    timeout, pages, limit = numbers
    args = [sys.executable, str(Path(__file__).with_name(worker)), '--execute',
            f'--limit={limit}', f'--pages={pages}', *common]
    status = 0
    for name, extra in streams:
        try:
            code = execute(args+extra, env=env, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            code = 124
        except OSError:
            code = 1
        if code:
            print(json.dumps(dict(queue=name, error='LOCAL_SCHEDULE_INCOMPLETE', exit=code)))
            status = code
    return status


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--execute',required=True,choices=('billing','analytics','receipts','workflows'))
    sys.exit(launch(os.environ, parser.parse_args().execute))
