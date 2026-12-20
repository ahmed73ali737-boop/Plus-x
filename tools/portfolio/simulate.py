"""Local Plus-x / renew development adapter. Python 3.10+, standard library.

Run python3 tools/portfolio/simulate.py --check or --serve from the checkout.
Open the printed URL and enable simulation for your synthetic tenant. GET /fixture
gives a POST /fixture example for test clients. POST /lab serves the report.
Use --persist to retain test receipts under your home directory between runs.
The fixture projects selected fields only. IDs and amounts are synthetic, with
no conversions. This single-user tool does not authenticate identities, call
a live provider, run the business service or certify a production result.
"""
import argparse
import tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import closing
import sqlite3, json, re, uuid, time

ROOT = Path(__file__).resolve().parents[2]
REPO = 'Plus-x'
REPORT = ROOT / 'docs/portfolio/01_Plus-x_AR.html'
SOURCE = ROOT / 'app/api/tenant_renewal_routes.py'
SYMBOL = 'install_tenant_renewal_routes'
OP = 'renew'
CONTRACTS = {'renew': {'example': {'subscription': 'subscription-1', 'period': '2026-12', 'amount': 10000, 'currency': 'YER'}, 'out': 'payment', 'name': 'Plus-x', 'i': 0}}
FIELDS = {'subscription_id': 'subscription', 'period': 'period', 'amount': 'amount', 'currency': 'currency'}
DB = None


def init():
    with closing(sqlite3.connect(DB)) as c:
        c.executescript('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,tenant,op,k,actor,action,state,at);\n  CREATE TABLE IF NOT EXISTS config(tenant,op,mode,PRIMARY KEY(tenant,op));\n  CREATE TABLE IF NOT EXISTS calls(tenant,op,k,body,ref,actor,state,effect,PRIMARY KEY(tenant,op,k));')

def valid(v):
    return type(v) == str and bool(re.fullmatch('[a-zA-Z0-9._:-]{1,96}', v))

def call(b):
    if type(b) != dict:
        return (400, {'error': 'object'})
    t, op, k, u, action = [b.get(a) for a in ['tenant', 'op', 'key', 'actor', 'action']]
    if not all(map(valid, [t, op, k, u, action])) or op not in CONTRACTS:
        return (400, {'error': 'scope'})
    if action not in ('submit', 'inquire', 'confirm', 'deny', 'resolve', 'history', 'configure', 'mode'):
        return (400, {'error': 'action'})
    with closing(sqlite3.connect(DB, timeout=10)) as c, c:
        c.execute('BEGIN IMMEDIATE')
        scope = (t, op, k)
        mode = (c.execute('select mode from config where tenant=? and op=?', scope[:2]).fetchone() or ('off',))[0]

        def log(state):
            c.execute('insert into events(tenant,op,k,actor,action,state,at) values(?,?,?,?,?,?,?)', (*scope, u, action, state, int(time.time())))
        if action == 'configure':
            mode = b.get('mode')
            if mode not in ('off', 'simulation'):
                return (400, {'error': 'mode'})
            c.execute('insert or replace into config values(?,?,?)', (t, op, mode))
            log(mode)
        if action in ('mode', 'configure'):
            return (200, {'mode': mode})
        if action == 'history':
            return (200, {'events': c.execute('select id,actor,action,state,at from events where tenant=? and op=? and k=? order by id desc limit 100', scope).fetchall()})
        if mode != 'simulation':
            return (403, {'error': 'disabled'})
        row = c.execute('select body,ref,actor,state,effect from calls where tenant=? and op=? and k=?', scope).fetchone()
        schema = CONTRACTS[op]
        duplicate = False
        code = 200
        if action == 'submit':
            data = b.get('data')
            if type(data) != dict or set(data) != set(schema['example']):
                return (422, {'error': 'fields', 'expected': list(schema['example'])})
            for f, x in data.items():
                if type(x) != type(schema['example'][f]) or (type(x) == int and (not 0 < x < 10 ** 14)) or (type(x) == str and (not valid(x))):
                    return (422, {'error': f})
            if 'currency' in data and (not re.fullmatch('[A-Z]{3}', data['currency'])):
                return (422, {'error': 'currency'})
            body = json.dumps(data, sort_keys=True)
            scenario = b.get('scenario', 'success')
            if row:
                if body != row[0]:
                    log('KEY_CONFLICT')
                    return (409, {'error': 'KEY_CONFLICT'})
                duplicate = True
            else:
                if scenario not in ('success', 'reject', 'lost', 'pending', 'conflict', 'offline'):
                    return (422, {'error': 'scenario'})
                if scenario == 'offline':
                    log('UNAVAILABLE')
                    return (503, {'error': 'UNAVAILABLE'})
                state = {'success': 'ACCEPTED', 'reject': 'REJECTED', 'lost': 'UNKNOWN', 'pending': 'PENDING', 'conflict': 'REVIEW'}[scenario]
                effect = int(scenario in ('success', 'lost', 'conflict'))
                ref = str(uuid.uuid4())
                c.execute('insert into calls values(?,?,?,?,?,?,?,?)', (*scope, body, ref, u, state, effect))
                log(state)
                if scenario == 'lost':
                    return (504, {'state': 'UNKNOWN', 'next': 'inquire', 'simulated': True})
                row = (body, ref, u, state, effect)
                code = 201
        if not row:
            return (404, {'error': 'not found'})
        body, ref, maker, state, effect = row
        if action == 'inquire' and state == 'UNKNOWN':
            state = 'ACCEPTED' if effect else 'REJECTED'
        elif action in ('confirm', 'deny'):
            target = 'ACCEPTED' if action == 'confirm' else 'REJECTED'
            if state in ('PENDING', 'UNKNOWN') and (not (effect and target == 'REJECTED')):
                state = target
                effect = int(state == 'ACCEPTED')
            elif state != target:
                state = 'REVIEW'
        elif action == 'resolve':
            if maker == u:
                log('SELF_REVIEW_DENIED')
                return (403, {'error': 'SELF_REVIEW_DENIED'})
            if state != 'REVIEW':
                return (409, {'error': 'NO_REVIEW'})
            state = 'ACCEPTED' if effect else 'REJECTED'
        if action != 'submit':
            c.execute('update calls set state=?,effect=? where tenant=? and op=? and k=?', (state, effect, *scope))
        if action != 'submit' or duplicate:
            log(('REPLAY_' if duplicate else '') + state)
        return (code, {'simulated': True, 'state': state, 'duplicate': duplicate, schema['out']: ref, 'effects': None if state == 'UNKNOWN' else effect})

class Handler(BaseHTTPRequestHandler):

    def reply(self, status, obj, typ='application/json'):
        payload = json.dumps(obj, ensure_ascii=False).encode() if typ == 'application/json' else obj
        self.send_response(status)
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Content-Type', typ + '; charset=utf-8')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def allowed(self):
        h = f'127.0.0.1:{self.server.server_port}'
        return self.headers.get('Host') == h and self.headers.get('Origin', 'http://' + h) == 'http://' + h

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {})
        if self.path == '/fixture':
            return self.reply(200, example())
        if self.path == '/contracts':
            return self.reply(200, CONTRACTS)
        if self.path == '/':
            return self.reply(200, self.server.page, 'text/html')
        self.reply(404, {})

    def do_POST(self):
        if not self.allowed() or self.headers.get_content_type() != 'application/json':
            return self.reply(403, {})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 16384:
                return self.reply(413, {})
            b = json.loads(self.rfile.read(length))
            if self.path == '/fixture':
                return self.reply(*project(b))
            if self.path == '/lab':
                return self.reply(*call(b))
            self.reply(404, {})
        except sqlite3.OperationalError:
            self.reply(503, {'error': 'storage'})
        except (ValueError, TypeError, RecursionError):
            self.reply(400, {'error': 'invalid JSON'})

def example():
    return dict(tenant='demo', actor='maker', key='case-1', action='submit',
                scenario='lost', payload={key: CONTRACTS[OP]['example'][field]
                                          for key, field in FIELDS.items()})


def project(event):
    """Map a development fixture to the same receipt store the UI queries."""
    if not isinstance(event, dict) or set(event) - (set(example()) | {'mode'}):
        return 400, {'error': 'envelope'}
    body = dict(event, op=OP)
    data = body.pop('payload', None)
    if body.get('action') == 'submit':
        if not isinstance(data, dict) or set(data) != set(FIELDS):
            return 422, {'error': 'payload', 'expected': list(FIELDS)}
        body['data'] = {field: data[name] for name, field in FIELDS.items()}
    return call(body)


def page():
    manifest = json.loads(Path(__file__).with_name('delivery.json').read_text('utf-8'))
    if manifest.get('repository') != REPO or SYMBOL not in SOURCE.read_text('utf-8'):
        raise RuntimeError('Review source binding for ' + REPO)
    html = REPORT.read_text('utf-8')
    replacements = {
        'const online=false,': 'const online=true,',
        ';[code,r]=local(b)': """const h=await fetch('/lab',{method:'POST',
            headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})
            code=h.status
            r=await h.json()""",
    }
    for marker, replacement in replacements.items():
        if html.count(marker) != 1:
            raise RuntimeError('Review report API binding')
        html = html.replace(marker, replacement)
    return html.encode()


def check():
    event = example()

    def expect(status, **patch):
        code, result = project({**event, **patch})
        if code != status:
            raise RuntimeError((status, code, result))
        return result

    expect(403)
    expect(200, action='configure', mode='simulation')
    expect(422, payload={})
    expect(504)
    receipt = expect(200, action='inquire')
    repeated = expect(200)
    ref = CONTRACTS[OP]['out']
    if receipt['state'] != 'ACCEPTED' or repeated[ref] != receipt[ref] or not repeated['duplicate'] or repeated['effects'] != 1:
        raise RuntimeError('Lost acknowledgement or duplicated effect')
    changed = event['payload'].copy()
    field = next(iter(changed))
    changed[field] += '-other'
    expect(409, payload=changed)
    expect(403, tenant='other')
    expect(200, action='configure', mode='simulation', tenant='other')
    expect(404, tenant='other', action='inquire')
    expect(503, key='down', scenario='offline')
    expect(404, key='down', action='inquire')
    expect(201, key='review', scenario='conflict')
    expect(403, key='review', action='resolve')
    expect(200, key='review', actor='checker', action='resolve')
    expect(200, action='configure', mode='off')
    expect(403)
    print('PASS', REPO, OP)


def main():
    global DB
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true')
    action.add_argument('--serve', action='store_true')
    parser.add_argument('--persist', action='store_true')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    html = page()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if args.serve and args.persist:
            folder = Path.home() / '.portfolio-lab' / REPO
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        DB = folder / 'receipts.sqlite3'
        init()
        if args.check:
            return check()
        with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as http:
            http.page = html
            print(f'http://127.0.0.1:{http.server_port}', flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
