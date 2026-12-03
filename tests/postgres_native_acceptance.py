"""Destructive native PostgreSQL acceptance for a dedicated TEST database only.
Requires PX_POSTGRES_TEST_URL and PX_ALLOW_POSTGRES_TEST_RESET=YES.
Never point this script at production.
"""
from __future__ import annotations
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json, os, sys, uuid
from sqlalchemy import text
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.db import make_engine, metadata
from tools.migrate_postgres import MIGRATIONS, apply_migrations, execute_script
from app.server import create_app

url=os.environ.get('PX_POSTGRES_TEST_URL','')
allow=os.environ.get('PX_ALLOW_POSTGRES_TEST_RESET','')=='YES'
if not url.startswith('postgresql+psycopg://') or not allow:
    print(json.dumps({'status':'blocked','reason':'Set PX_POSTGRES_TEST_URL to a dedicated PostgreSQL test DB and PX_ALLOW_POSTGRES_TEST_RESET=YES.'},indent=2))
    raise SystemExit(3)

engine=make_engine(url)
if engine.dialect.name!='postgresql': raise SystemExit('POSTGRESQL_REQUIRED')
metadata.drop_all(engine)
with engine.begin() as con:
    con.exec_driver_sql('DROP TABLE IF EXISTS px_schema_migrations')
    execute_script(con,(ROOT/'ops/001_full_schema_postgres.sql').read_text(encoding='utf-8'))
migration_result=apply_migrations(engine)
assert '004_windows12_guest_identity.sql' in migration_result['applied']
assert '005_guest_presence.sql' in migration_result['applied']
assert '006_guest_pass_token.sql' in migration_result['applied']
assert '007_event_guest_pass_number.sql' in migration_result['applied']
migration_repeat=apply_migrations(engine)
assert not migration_repeat['applied'] and len(migration_repeat['skipped'])==len(MIGRATIONS)
app=create_app(url,origin='http://testserver',seed_demo=True)
c=TestClient(app)
checks=[]
def ok(name,cond=True):
    assert cond,name; checks.append(name)

ok('postgres_dialect',app.state.engine.dialect.name=='postgresql')
ready=c.get('/api/health/ready')
ok('postgres_readiness_http_200',ready.status_code==200)
ok('postgres_readiness_migrations_current',ready.json().get('schema_migrations_current') is True and ready.json().get('migration_count')==len(MIGRATIONS))
ok('migration_runner_applied_guest_schema','004_windows12_guest_identity.sql' in migration_result['applied'])
ok('migration_runner_007_applied','007_event_guest_pass_number.sql' in migration_result['applied'])
ok('migration_runner_idempotent',not migration_repeat['applied'] and len(migration_repeat['skipped'])==len(MIGRATIONS))
with engine.connect() as con:
    ok('database_roundtrip',con.execute(text('select 1')).scalar_one()==1)
    tables=set(con.execute(text("select tablename from pg_tables where schemaname='public' and tablename like 'px_%'")).scalars())
    ok('all_metadata_tables_created',set(metadata.tables)<=tables)
accounts=app.state.seed_credentials
r=c.post('/api/auth/login',json={'email':accounts[1]['email'],'password':accounts[1]['password']});ok('organizer_login',r.status_code==200);c.headers['X-CSRF']=r.json()['csrf']
created=c.post('/api/admin/sites/agency-01/devices',json={'name':'Postgres Kiosk','device_type':'kiosk'});ok('device_insert',created.status_code==200)
token=created.json()['device_token']; hb=c.post('/api/device/heartbeat',headers={'X-PulseX-Device-Token':token},json={'pending_count':2,'synced':True});ok('device_heartbeat',hb.status_code==200)
site=c.get('/api/public/site/agency-01').json(); env={'id':str(uuid.uuid4()),'site_id':'agency-01','version':site['version'],'kind':'survey','visitor_id':str(uuid.uuid4()),'session_id':str(uuid.uuid4()),'source':'web','target':'main','payload':{'answers':{'q-interest':'o1','q-rate':5}},'client_time':'2026-09-29T12:00:00+03:00'}
rec=c.post('/api/collect',json={'items':[env]}).json()['receipts'][0];ok('submission_insert',rec['status']=='accepted')
rec2=c.post('/api/collect',json={'items':[env]}).json()['receipts'][0];ok('idempotent_replay',rec2['status']=='duplicate')
with engine.connect() as con:
    ok('foreign_keys_present',con.execute(text("select count(*) from information_schema.table_constraints where constraint_type='FOREIGN KEY' and table_schema='public'")).scalar_one()>0)
    cols={row['column_name'] for row in con.execute(text("select column_name from information_schema.columns where table_schema='public' and table_name='px_event_guests'")).mappings()}
    ok('pass_token_hash_column_present','pass_token_hash' in cols)
    ok('pass_number_column_present','pass_number' in cols)

def concurrent_guest_register(i):
    phone='0777 909 090' if i%2==0 else '+967 777 909 090'
    with TestClient(app) as client:
        response=client.post('/api/public/events/demo/guests/register',json={
            'phone':phone,'country_code':'+967','consent':True,'name':'Concurrent Guest'
        })
        return response.status_code,response.json()

with ThreadPoolExecutor(max_workers=8) as pool:
    concurrent_results=list(pool.map(concurrent_guest_register,range(16)))
ok('concurrent_guest_requests_all_200',all(code==200 for code,_ in concurrent_results))
owners=[body for _,body in concurrent_results if body.get('guest_number')]
blocked=[body for _,body in concurrent_results if body.get('status')=='verification_required']
ok('concurrent_same_phone_one_pass_owner',len(owners)==1 and len(blocked)==15 and bool(owners[0].get('pass_token')))
with engine.connect() as con:
    ok('concurrent_same_phone_one_guest_row',con.execute(text("select count(*) from px_guests where phone_e164='+967777909090'")).scalar_one()==1)
    ok('concurrent_same_phone_one_event_registration',con.execute(text("select count(*) from px_event_guests eg join px_guests g on g.id=eg.guest_id where eg.event_id='event-demo' and g.phone_e164='+967777909090'")).scalar_one()==1)
    ok('concurrent_same_phone_pass_hash_stored',con.execute(text("select count(*) from px_event_guests eg join px_guests g on g.id=eg.guest_id where eg.event_id='event-demo' and g.phone_e164='+967777909090' and eg.pass_token_hash is not null")).scalar_one()==1)

gate=c.post('/api/admin/sites/event-demo/devices',json={'name':'Concurrent Gate','device_type':'operator'})
ok('event_gate_device_created',gate.status_code==200)
gate_token=gate.json()['device_token']
gate_guest=c.post('/api/public/events/demo/guests/register',json={'phone':'777919191','country_code':'+967','consent':True}).json()

preview_url = f"/api/device/events/event-demo/guests/{gate_guest['guest_number']}/validate"
for _ in range(2):
    preview = c.get(preview_url, params={'view':'status'}, headers={'X-PulseX-Device-Token':gate_token})
    assert preview.status_code == 200 and preview.json() == {'status':'valid'}
with engine.connect() as con:
    ok('repeated_status_preview_does_not_check_in_guest', con.execute(text(
        "select count(*) from px_guest_checkins where guest_number=:n"
    ), {'n':gate_guest['guest_number']}).scalar_one() == 0)

def concurrent_gate_entry(_):
    with TestClient(app) as client:
        response=client.post('/api/device/events/event-demo/guest-checkins',headers={'X-PulseX-Device-Token':gate_token},json={'items':[{
            'scan_id':str(uuid.uuid4()),'guest_number':gate_guest['guest_number'],'direction':'entry','checkpoint':'main'
        }]})
        return response.status_code,response.json()['receipts'][0]['status']

with ThreadPoolExecutor(max_workers=8) as pool:
    gate_results=list(pool.map(concurrent_gate_entry,range(8)))
ok('concurrent_gate_requests_all_200',all(code==200 for code,_ in gate_results))
statuses=[status for _,status in gate_results]
ok('concurrent_gate_single_entry',statuses.count('accepted')==1 and statuses.count('already_inside')==7)
with engine.connect() as con:
    ok('concurrent_gate_one_checkin_row',con.execute(text("select count(*) from px_guest_checkins where guest_number=:n"),{'n':gate_guest['guest_number']}).scalar_one()==1)
device_url='/api/admin/sites/event-demo/devices/'+gate.json()['id']
headers={'X-PulseX-Device-Token':gate_token}
for state in ('disabled', 'active', 'retired'):
    response=c.patch(device_url,json={'status':state})
    assert response.status_code==200
    expected=200 if state=='active' else 401
    assert c.get('/api/device/events/event-demo/guest-manifest',headers=headers).status_code==expected
    assert c.post('/api/device/heartbeat',headers=headers,json={}).status_code==expected
ok('quarantined_and_retired_device_denied_manifest_and_heartbeat')
ok('retired_device_cannot_reactivate',c.patch(device_url,json={'status':'active'}).status_code==409)
late=c.post('/api/device/events/event-demo/guest-checkins',headers=headers,json={'items':[{
    'scan_id':'retired-queue-scan','guest_number':gate_guest['guest_number'],'direction':'exit','checkpoint':'main'}]})
with engine.connect() as con:
    ok('retired_device_denied_pending_scan_without_ledger_write',late.status_code==401 and
       con.execute(text("select count(*) from px_guest_checkins where id='retired-queue-scan'")).scalar_one()==0)
report={'status':'passed','checks':checks,'database':'PostgreSQL','warning':'Application scope isolation was exercised; PostgreSQL RLS policies are not claimed by this script.'}
(ROOT/'qa/postgres-native-acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
