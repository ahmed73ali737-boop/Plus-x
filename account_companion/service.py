"""Same-origin WSGI application. One installation and identity authority per system."""
from contextlib import contextmanager
from http import HTTPStatus
from http.client import HTTPConnection, HTTPSConnection
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlsplit
import uuid

from .model import Advisor

ROOT = Path(__file__).parent
GUIDE = json.loads((ROOT / 'guide.json').read_text(encoding='utf-8'))
MOUNT = '/_companion/v1/'
FIELDS = dict(language=('ar', 'en'), font=('default', 'sans', 'system', 'serif'),
              color=('default', 'teal', 'blue', 'plum', 'clay'),
              size=('90', '100', '110', '120', '135'),
              theme=('native', 'day', 'night', 'paper', 'system'))
DDL = (
    """CREATE TABLE IF NOT EXISTS companion_profiles(
         product TEXT NOT NULL, tenant TEXT NOT NULL, subject TEXT NOT NULL,
         room TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, display TEXT,
         UNIQUE(product,tenant,subject))""",
    """CREATE TABLE IF NOT EXISTS companion_messages(
         id INTEGER PRIMARY KEY, room TEXT NOT NULL REFERENCES companion_profiles(room) ON DELETE CASCADE,
         sender TEXT NOT NULL REFERENCES companion_profiles(room),
         client_id TEXT NOT NULL, body TEXT NOT NULL, sent BIGINT NOT NULL,
         UNIQUE(sender,client_id))""",
    "CREATE INDEX IF NOT EXISTS companion_room ON companion_messages(room,id)",
    """CREATE TABLE IF NOT EXISTS companion_limits(
         actor TEXT PRIMARY KEY, period BIGINT NOT NULL, hits INTEGER NOT NULL)"""
)


class Failure(Exception):
    def __init__(self, status):
        self.status = status


def require(condition, status=400):
    if not condition:
        raise Failure(status)


def identity(value):
    require(type(value) in (str, int) and 0 < len(str(value)) <= 256, 401)
    require(str(value).strip() == str(value) and value not in ('*', 'anonymous', 'guest'), 401)
    return str(value)


def nested(data, path):
    for key in path.split('.'):
        require(isinstance(data, dict) and key in data, 401)
        data = data[key]
    return identity(data)


class NativeAccount:
    """Read a trusted identity endpoint. No redirects, retries, or user-selected destinations."""
    def __init__(self, base, profile):
        parsed = urlsplit(base)
        if not (parsed.scheme == 'https' or
                (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1'))):
            raise ValueError('Use a private loopback service or HTTPS')
        if not parsed.hostname or parsed.username or parsed.path not in ('', '/') or parsed.query or parsed.fragment:
            raise ValueError('Expected an application origin')
        self.base = parsed
        self.path, self.user, self.tenant = profile
        if not re.fullmatch(r'/[a-zA-Z0-9_./-]+', self.path) or self.path.startswith('//'):
            raise ValueError('Invalid account endpoint')

    def __call__(self, env):
        cls = HTTPSConnection if self.base.scheme == 'https' else HTTPConnection
        headers = {'Accept': 'application/json'}
        scoped = {
            '/api/session': ('X-Registry-Session', 'X-Terminal-Id'),
            '/api/v1/me': ('X-SIOP-Session', 'X-SIOP-Membership'),
            '/api/v1/me/companion-identity': ('X-Wathiq-Portal',),
            '/v1/sessions/current/companion-identity': ('X-UCIR-Session-ID', 'X-UCIR-Context-Revision'),
        }
        for key in ('Cookie', 'Authorization', *scoped.get(self.path, ())):
            if value := env.get('HTTP_' + key.upper().replace('-', '_')):
                headers[key] = value
        require(len(headers) > 1, 401)
        if self.path == '/api/v1/auth/me':
            headers['X-Requested-With'] = 'unified'
        conn = cls(self.base.hostname, self.base.port, timeout=4)
        try:
            conn.request('GET', self.path, headers=headers)
            response = conn.getresponse()
            require(response.status == 200, 401 if response.status in (401, 403) else 503)
            data = json.loads(response.read(2_000_000))
            require(type(data) is dict and data.get('authenticated', True) is True, 401)
            require(not (data.get('user') or {}).get('must_change_password', False)
                    if isinstance(data.get('user'), dict) else True, 403)
            return nested(data, self.tenant) if self.tenant else 'global', nested(data, self.user)
        finally:
            conn.close()


def verified_gateway(env):
    # REMOTE_USER is a WSGI variable. Never accept a browser header by default.
    return identity(env.get('COMPANION_TENANT')), identity(env.get('REMOTE_USER'))


def display_valid(data):
    return (type(data) is dict and set(data) == set(FIELDS) | {'motion'}
            and type(data['motion']) is bool and all(data[k] in values for k, values in FIELDS.items()))


def body_text(data, limit):
    text = data.get('text')
    require(type(text) is str and 0 < len(text.strip()) <= limit)
    require(not re.search(r'[\x00-\x08\x0b-\x1f]|(?:\d[ -]?){12,}|(?:password|كلمة المرور)\s*[:=]', text, re.I))
    return text.strip()


class Companion:
    def __init__(self, database, origin, auth=verified_gateway, operators=(), model=None, guide=GUIDE, *, initialize=True):
        self.database, self.origin, self.auth = database, origin, auth
        self.pg = database.startswith(('postgresql://', 'postgres://'))
        self.operators = {(identity(t), identity(u)) for t, u in operators}
        self.guide, self.product = guide, guide['name'][1]
        self.advisor = Advisor(guide, model)
        if not initialize:
            return
        with self.transaction() as execute:
            for statement in DDL:
                if self.pg:
                    statement = statement.replace('id INTEGER PRIMARY KEY', 'id BIGSERIAL PRIMARY KEY')
                execute(statement)

    @contextmanager
    def transaction(self):
        if self.pg:
            import psycopg
            db = psycopg.connect(self.database, connect_timeout=5)
        else:
            db = sqlite3.connect(self.database, timeout=5)
            db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield lambda q, args=(): db.execute(q.replace('?', '%s') if self.pg else q, args)
        finally:
            db.close()

    def handle(self, env, action, data):
        tenant, user = self.auth(env)
        tenant, user = identity(tenant), identity(user)
        staff = (tenant, user) in self.operators
        support = any(t == tenant for t, _ in self.operators)
        scope = self.product, tenant, user
        with self.transaction() as sql:
            if action == 'state':
                sql("""INSERT INTO companion_profiles(product,tenant,subject,room)
                       VALUES(?,?,?,?) ON CONFLICT(product,tenant,subject) DO NOTHING""",
                    (*scope, uuid.uuid4().hex))
            row = sql("""SELECT room,revision,display FROM companion_profiles
                         WHERE product=? AND tenant=? AND subject=?""", scope).fetchone()
            require(row, 401)
            viewer, revision, display = row
            if action == 'state':
                return dict(product=self.product, viewer=viewer, revision=revision,
                            display=json.loads(display) if display else None, staff=staff,
                            support=support, model=bool(self.advisor.path))
            require(data.get('viewer') == viewer, 409)
            if action == 'display':
                require(set(data) == {'viewer', 'revision', 'display'} and display_valid(data['display']))
                require(type(data['revision']) is int and 0 <= data['revision'] < 2147483647)
                saved = sql("""UPDATE companion_profiles SET revision=revision+1,display=?
                               WHERE room=? AND revision=?""",
                            (json.dumps(data['display']), viewer, data['revision']))
                require(saved.rowcount == 1, 409)
                return dict(revision=revision+1, display=data['display'])
            if action == 'inbox':
                require(staff, 403)
                rows = sql("""SELECT p.room, MAX(m.id) AS last_id FROM companion_profiles p
                              JOIN companion_messages m ON p.room=m.room
                              WHERE p.product=? AND p.tenant=? GROUP BY p.room
                              ORDER BY last_id DESC LIMIT 100""", scope[:2])
                return {'rooms': [r[0] for r in rows]}
            if action in ('history', 'message'):
                require(support, 403)
                room = data.get('room')
                require(type(room) is str and (staff or room == viewer), 403)
                require(sql("""SELECT 1 FROM companion_profiles
                               WHERE product=? AND tenant=? AND room=?""", (*scope[:2], room)).fetchone(), 403)
                if action == 'history':
                    rows = sql("""SELECT id,sender,body,sent FROM companion_messages
                                  WHERE room=? ORDER BY id DESC LIMIT 60""", (room,))
                    return {'items': list(reversed([dict(id=i, support=sender != room, text=text,
                                                         sent=sent) for i,sender,text,sent in rows]))}
            require(action in ('message', 'ask'), 404)
            now = int(time.time())
            rate = sql("""INSERT INTO companion_limits(actor,period,hits) VALUES(?,?,1)
                          ON CONFLICT(actor) DO UPDATE SET period=excluded.period,
                          hits=CASE WHEN companion_limits.period=excluded.period
                            THEN companion_limits.hits+1 ELSE 1 END RETURNING hits""",
                       (viewer + action, now // 60)).fetchone()[0]
            require(rate <= (8 if action == 'ask' else 30), 429)
            if action == 'message':
                require(set(data) == {'viewer', 'room', 'clientId', 'text'})
                text = body_text(data, 800)
                key = data['clientId']
                require(type(key) is str and re.fullmatch(r'[0-9a-f-]{32,36}', key))
                sql("""INSERT INTO companion_messages(room,sender,client_id,body,sent) VALUES(?,?,?,?,?)
                       ON CONFLICT(sender,client_id) DO NOTHING""", (room, viewer, key, text, now))
                sent = sql('SELECT id,room,body FROM companion_messages WHERE sender=? AND client_id=?',
                           (viewer, key)).fetchone()
                require(sent[1:] == (room, text), 409)
                return {'id': sent[0]}
        require(set(data) == {'viewer', 'language', 'text'} and data['language'] in ('ar','en'))
        return self.advisor.answer(body_text(data, 320), data['language'])

    def __call__(self, env, respond):
        path = env.get('PATH_INFO', '')
        method = env.get('REQUEST_METHOD')
        headers = [('Cache-Control', 'private, no-store'), ('X-Content-Type-Options','nosniff'),
                   ('Cross-Origin-Resource-Policy','same-origin')]
        if path == MOUNT+'client.mjs' and method == 'GET':
            respond('200 OK', headers+[('Content-Type','text/javascript; charset=utf-8')])
            return [(ROOT/'client.mjs').read_bytes()]
        try:
            require(path.startswith(MOUNT), 404)
            action = path[len(MOUNT):]
            require(action in ('state','display','inbox','history','message','ask'), 404)
            require(method == ('GET' if action == 'state' else 'POST'), 405)
            require(env.get('HTTP_X_COMPANION') == '1', 403)
            require(env.get('HTTP_ORIGIN', self.origin) == self.origin, 403)
            data = {}
            if method == 'POST':
                require(env.get('HTTP_ORIGIN') == self.origin, 403)
                require(env.get('CONTENT_TYPE','').split(';')[0] == 'application/json', 415)
                length = env.get('CONTENT_LENGTH','')
                require(length.isdecimal() and 0 < int(length) <= 8192, 413)
                try:
                    data = json.loads(env['wsgi.input'].read(int(length)))
                except (ValueError, RecursionError, UnicodeError):
                    raise Failure(400) from None
                require(type(data) is dict, 400)
            out = self.handle(env, action, data)
            status = 200
        except Failure as exc:
            status, out = exc.status, {'status': exc.status}
        except Exception as exc:
            # Do not log credentials, questions or SQL arguments.
            print('Account companion unavailable', type(exc).__name__, file=env['wsgi.errors'])
            status, out = 503, {'status': 503}
        respond(str(status)+' '+HTTPStatus(status).phrase, headers+[('Content-Type','application/json')])
        return [json.dumps(out).encode()]


def create_app():
    env = os.environ
    mode = env.get('COMPANION_AUTH', 'wsgi')
    if mode == 'native':
        profile = json.loads(env['COMPANION_PROFILE']) if 'COMPANION_PROFILE' in env else GUIDE['identity']
        auth = NativeAccount(env['COMPANION_UPSTREAM'], profile)
    elif mode == 'gateway':
        # Only behind the supplied private socket + authenticated upstream.
        auth = lambda e: (env['COMPANION_TENANT'], e.get('HTTP_X_VERIFIED_SUBJECT'))
    elif mode == 'wsgi':
        auth = verified_gateway
    else:
        raise ValueError('Unknown account authority')
    return Companion(env['COMPANION_DB'], env['COMPANION_ORIGIN'], auth,
                     json.loads(env.get('COMPANION_OPERATORS','[]')), env.get('COMPANION_MODEL'))
