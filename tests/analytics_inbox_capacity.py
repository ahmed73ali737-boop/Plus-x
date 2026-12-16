"""Disposable same-host file exchange. No live data, configured routes or network."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from app.infrastructure.analytics_relay import AnalyticsRelay
from tools.analytics_inbox import inbox


def exercise(count=1000):
    with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{
            'PX_ANALYTICS_LOCAL_ROUTES':json.dumps([dict(site_id='test',owner_id='owner',directory=root)])}):
        relay=AnalyticsRelay.configured()
        def send(n):
            return relay.deliver(dict(site_id='test',owner_id='owner',event_id=str(n),kind='rule_trigger_v1'),
                                 idempotency_key='metrics:'+str(n))
        def accept(item):
            return inbox('test','owner',accept=item['digest'])['state']
        start=time.monotonic()
        with ThreadPoolExecutor(4) as pool:
            assert not any(pool.map(send,range(count)))
            rows,after=[], ''
            while True:
                page=inbox('test','owner',after=after,limit=100)
                rows.extend(page['items'])
                after=page['next_after']
                if not after:
                    break
            assert len(rows)==len({row['digest'] for row in rows})==count
            assert all(row['state']=='pending' for row in rows)
            assert all(status=='accepted' for status in pool.map(accept,rows))
            assert all(pool.map(send,range(count)))
            assert len(list(Path(root).iterdir()))==count*2
        return dict(synthetic=True,local_only=True,workers=4,requests=count,confirmed=count,
                    elapsed_seconds=round(time.monotonic()-start,3))


if __name__=='__main__':
    print(json.dumps(exercise()))
