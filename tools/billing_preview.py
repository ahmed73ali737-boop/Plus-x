"""Portable one-shot preview. One timeout per stream, never runs --execute."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def preview(env, execute=subprocess.run):
    budget = env.get('PX_QUEUE_SECONDS') or '100'
    if not re.fullmatch('[1-9][0-9]{0,2}', budget) or int(budget) > 105:
        print(json.dumps({'error':'INVALID_QUEUE_TIMEOUT'}))
        return 2
    args = [sys.executable, str(Path(__file__).with_name('tenant_renewal_worker.py')),
            '--resume', '--minimum-interval='+env.get('PX_MIN_SECONDS','240'),
            '--limit='+env.get('PX_LIMIT','25'), '--pages='+env.get('PX_PAGES','2')]
    status = 0
    for queue, extra in [('renewals', []), ('cancellations', ['--cancellations'])]:
        try:
            code = execute(args+extra, env=env, timeout=int(budget)).returncode
        except subprocess.TimeoutExpired:
            code = 124
        except OSError:
            code = 1
        if code:
            print(json.dumps(dict(queue=queue, error='PREVIEW_FAILED', exit=code)))
            status = code
    return status


if __name__ == '__main__':
    sys.exit(preview(os.environ))
