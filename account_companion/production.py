"""Strict Gunicorn entry point. This deployment uses a dedicated, pre-migrated DB."""
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from .service import Companion, GUIDE, NativeAccount, identity

NAME = 'companion00'
ROLE = NAME + '_runtime'
SCHEMA = NAME + '_data'
TABLES = ('companion_profiles', 'companion_messages', 'companion_limits')


def check(ok, label):
    if not ok:
        raise ValueError(label)


def connection(value):
    from psycopg.conninfo import conninfo_to_dict
    check(value.startswith(('postgresql://', 'postgres://')), 'PostgreSQL DSN required')
    info = conninfo_to_dict(value)
    check(info.get('user') == ROLE and info.get('dbname') == NAME, 'Unexpected database identity')
    check(not set(info).difference({'user', 'password', 'host', 'port', 'dbname', 'sslmode',
                                   'sslrootcert', 'sslcert', 'sslkey', 'application_name'}),
          'Unexpected database option')
    host = info.get('host', '')
    check(host and ',' not in host, 'Set one PostgreSQL server')
    if host not in ('127.0.0.1', '::1') and not host.startswith('/'):
        check(info.get('sslmode') == 'verify-full', 'Use verified PostgreSQL TLS')
    return value


def settings(env):
    origin = env['COMPANION_ORIGIN']
    url = urlsplit(origin)
    check(url.scheme == 'https' and url.hostname and not url.username and not url.password
          and origin == 'https://' + url.netloc and not re.search(r'[\s\\@]', origin),
          'Set exact HTTPS application origin')
    auth = NativeAccount(env['COMPANION_UPSTREAM'], GUIDE['identity'])
    check(not any((auth.base.hostname or '').endswith(suffix) or url.hostname.endswith(suffix)
                  for suffix in ('.invalid', '.example')), 'Replace example origins')
    root = Path(env['CREDENTIALS_DIRECTORY'])
    operators = json.loads((root / 'operators').read_text(encoding='utf-8'))
    check(type(operators) is list and operators, 'Support operators required')
    for pair in operators:
        check(type(pair) is list and len(pair) == 2, 'Expected tenant and operator')
        tenant, actor = map(identity, pair)
        check(tenant != 'tenant-id' and actor != 'support-user-id', 'Replace example operators')
        check(bool(GUIDE['identity'][2]) or tenant == 'global', 'Wrong operator scope')
    model = Path(env['COMPANION_MODEL'])
    check(model.is_absolute() and model.is_file(), 'Set absolute local model file')
    digest = env['COMPANION_MODEL_SHA256']
    check(re.fullmatch('[0-9a-f]{64}', digest), 'Set trusted model checksum')
    with model.open('rb') as fp:
        check(fp.read(4) == b'GGUF', 'Invalid model format')
        fp.seek(0)
        check(hashlib.file_digest(fp, 'sha256').hexdigest() == digest, 'Unexpected model file')
    dsn = connection((root / 'database').read_text(encoding='utf-8').strip())
    return dsn, origin, auth, operators, str(model)


def verify_database(app):
    with app.transaction() as sql:
        row = sql("""SELECT current_database(), current_user, current_schema(),
                     rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication,
                     has_schema_privilege(current_schema(),'CREATE')
                     FROM pg_roles WHERE rolname=current_user""").fetchone()
        check(row == (NAME, ROLE, SCHEMA, False, False), 'Wrong database scope or privileged role')
        for table in TABLES:
            flags = sql("""SELECT has_table_privilege(?, 'SELECT') AND has_table_privilege(?, 'INSERT'),
                           has_table_privilege(?, 'UPDATE'), has_table_privilege(?, 'DELETE, TRUNCATE')
                           """, (table, table, table, table)).fetchone()
            check(flags == (True, table != 'companion_messages', False), 'Unexpected table privileges')
        check(sql("SELECT has_sequence_privilege('companion_messages_id_seq','USAGE')").fetchone()[0],
              'No message sequence grant')
        sql('SELECT product,tenant,subject,room,revision,display FROM companion_profiles LIMIT 0')
        sql('SELECT id,room,sender,client_id,body,sent FROM companion_messages LIMIT 0')
        sql('SELECT actor,period,hits FROM companion_limits LIMIT 0')


def create_app():
    try:
        app = Companion(*settings(os.environ), initialize=False)
        verify_database(app)
        # Exercise the real inference path before serving. No customer content.
        app.advisor.answer('Choose the guide for adjusting the font size and theme', 'en')
        check(app.advisor.llm is not None, 'Model not loaded')
    except Exception as error:
        # Never allow a driver error or malformed DSN to print a credential in the journal.
        raise RuntimeError('Companion startup check failed ('+type(error).__name__+')') from None

    def serve(env, respond):
        if env.get('PATH_INFO') == '/internal/ready' and env.get('REQUEST_METHOD') == 'GET':
            try:
                with app.transaction() as sql:
                    sql('SELECT 1 FROM companion_profiles LIMIT 0')
                status = '204 No Content'
            except Exception:
                status = '503 Service Unavailable'
            respond(status, [('Cache-Control', 'no-store')])
            return [b'']
        return app(env, respond)
    return serve


if __name__ == '__main__':
    create_app()
    print('Verified production configuration, restricted PostgreSQL role and local inference')
