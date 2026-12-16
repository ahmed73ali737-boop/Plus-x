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


def isolated_windows(scopes=4, count=125, workers=4):
    """Reuse event keys across site/owner pairs. A receipt belongs to one route only."""
    if not (2 <= scopes <= 20 and 1 <= count <= 1000 and 1 <= workers <= 16):
        raise ValueError('invalid synthetic workload')
    with tempfile.TemporaryDirectory() as tmp:
        routes = []
        for index in range(scopes):
            path = Path(tmp) / str(index)
            path.mkdir(mode=0o700)
            routes.append(dict(site_id=f'site-{index//2}', owner_id=f'owner-{index%2}', directory=str(path)))
        with patch.dict(os.environ, {'PX_ANALYTICS_LOCAL_ROUTES': json.dumps(routes)}):
            relay = AnalyticsRelay.configured()
            def deliver(pair):
                index, event = pair
                payload = dict(site_id=routes[index]['site_id'], owner_id=routes[index]['owner_id'],
                               event_id=str(event), kind='rule_trigger_v1')
                return relay.deliver(payload, idempotency_key='metrics:'+str(event))

            def collect(route):
                digests, after = [], ''
                while True:
                    page = inbox(route['site_id'], route['owner_id'], after=after, limit=100)
                    assert all(row['state']=='pending' for row in page['items'])
                    digests.extend(row['digest'] for row in page['items'])
                    after = page['next_after']
                    if not after:
                        return digests

            def accept(pair):
                index, digest = pair
                route = routes[index]
                return inbox(route['site_id'], route['owner_id'], accept=digest)['already_present']

            start = time.monotonic()
            jobs = [(i,n) for n in range(count) for i in range(scopes)]
            with ThreadPoolExecutor(workers) as pool:
                assert not any(pool.map(deliver, jobs))
                pending = list(pool.map(collect, routes))
                assert len(set(pending[0])) == len(pending[0]) == count
                assert all(group == pending[0] for group in pending)
                for parity in (0,1):
                    confirmations = [(i,d) for d in pending[0] for i in range(parity,scopes,2)]
                    assert not any(pool.map(accept, confirmations))
                    assert all(pool.map(accept, confirmations))
                    assert list(pool.map(deliver,jobs)) == [parity==1 or i%2==0 for i,_ in jobs]
                assert all(len(list(Path(route['directory']).iterdir()))==count*2 for route in routes)
            return dict(synthetic=True,local_only=True,scopes=scopes,workers=workers,
                        unique_per_scope=count,requests=len(jobs),receipts=len(jobs),
                        replayed_receipts=len(jobs),pending_after_first_wave=(scopes//2)*count,
                        elapsed_seconds=round(time.monotonic()-start,3))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--scopes',type=int,default=1)
    parser.add_argument('--per-scope',type=int,default=1000)
    args=parser.parse_args()
    if not 1<=args.scopes<=20 or not 1<=args.per_scope<=1000:
        parser.error('Expected 1..20 scopes and 1..1000 requests per scope')
    print(json.dumps(exercise(args.per_scope) if args.scopes==1 else isolated_windows(args.scopes,args.per_scope)))
