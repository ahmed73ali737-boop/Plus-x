"""P05/P07 synthetic old-schema -> migration/retry -> dump/restore rehearsal.

Requires an explicitly dedicated test connection, CREATE DATABASE permission,
pg_dump and pg_restore. Creates/drops only random px_rehearsal_* databases.
Never restores over the configured database or an existing application database.
"""
from pathlib import Path
import json, os, shutil, subprocess, sys, tempfile, time, uuid
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sqlalchemy import create_engine, insert, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DataError
from app.db import make_engine, sites, guests, event_guests, guest_checkins
from app.domain import default_config, now
from app.core.migrations import MIGRATION_PATHS, expected_migration_checksums, migration_checksum
from app.application.guest_service import event_guest_by_number
from app.application import invitation_service as svc
from tools import migrate_postgres as runner
from tools.upgrade_inventory import inventory, state_fingerprints


def main():
    output=ROOT/'qa/upgrade-rehearsal.json';output.parent.mkdir(parents=True,exist_ok=True)
    report={'status':'blocked','backend':'PostgreSQL','scope':'synthetic logical restore; not PITR/RPO/field acceptance','checks':[]}
    url=os.environ.get('PX_POSTGRES_TEST_URL','')
    container=os.environ.get('PX_POSTGRES_CONTAINER','')
    tools_available=bool(shutil.which('docker')) if container else all(shutil.which(c) for c in ('pg_dump','pg_restore'))
    if not url.startswith('postgresql+psycopg://') or os.environ.get('PX_ALLOW_POSTGRES_TEST_RESET')!='YES' or not tools_available:
        report['reason']='Dedicated test URL, explicit reset opt-in and pg_dump/pg_restore required'
        output.write_text(json.dumps(report,indent=2)+'\n');return 3
    parsed=make_url(url)
    control=create_engine(url,isolation_level='AUTOCOMMIT')
    names=['px_rehearsal_'+uuid.uuid4().hex for _ in range(2)]
    created=[];engines=[]
    def mark(name,condition=True):
        assert condition,name
        report['checks'].append(name)
    def cli(binary,database,*args,input_bytes=None):
        env={**os.environ,'PGPASSWORD':parsed.password or ''}
        host,port=('127.0.0.1',5432) if container else (parsed.host or 'localhost',parsed.port or 5432)
        cmd=[binary,'--host',host,'--port',str(port),'--username',parsed.username or 'postgres','--dbname',database,*args]
        if container:cmd=['docker','exec','-i','-e','PGPASSWORD',container,*cmd]
        return subprocess.run(cmd,check=True,capture_output=True,timeout=120,env=env,input=input_bytes).stdout
    try:
        for name in names:
            with control.connect() as c:c.exec_driver_sql('CREATE DATABASE "'+name+'"')
            created.append(name)
            engines.append(make_engine(parsed.set(database=name).render_as_string(hide_password=False)))
        source,restored=engines
        with source.begin() as c:
            runner.execute_script(c,(ROOT/'ops/001_full_schema_postgres.sql').read_text())
            for path in MIGRATION_PATHS[:6]:runner.execute_script(c,path.read_text())
            ev={'id':'upgrade-event','slug':'upgrade-event','kind':'event','draft':default_config('Synthetic','event'),'draft_rev':1,'published_version':0}
            c.execute(insert(sites).values(**ev))
            c.execute(insert(guests).values(id='old-guest',phone_e164='+967777991234',phone_hash='a'*64,guest_number='G-1111-2222-3333-4444',name='Synthetic',status='active',created_at=now(),updated_at=now()))
            c.execute(insert(event_guests).values(id='old-registration',event_id=ev['id'],guest_id='old-guest',pass_number='G-1111-2222-3333-4444',metadata_json={},status='registered',guest_type='visitor',registered_at=now(),updated_at=now()))
            c.execute(insert(guest_checkins).values(id='historical-scan',event_id=ev['id'],guest_id='old-guest',guest_number='G-1111-2222-3333-4444',source='device',direction='entry',checkpoint='main',scanned_at=now()))
            before=state_fingerprints(c)
        runner.apply_migrations(source)
        with source.connect() as c:
            after=state_fingerprints(c)
            mark('guest_and_history_unchanged',all(before[t]==after[t] for t in ('px_guests','px_guest_checkins')))
            mark('registration_count_preserved',before['px_event_guests']['rows']==after['px_event_guests']['rows'])
            new_pass=c.execute(select(event_guests.c.pass_number)).scalar_one()
            mark('old_pass_rejected',event_guest_by_number(c,ev['id'],'G-1111-2222-3333-4444') is None)
            mark('new_pass_resolves',bool(event_guest_by_number(c,ev['id'],new_pass)))
            mark('all_expected_migrations',set(c.execute(text('SELECT migration_id FROM px_schema_migrations')).scalars())==set(expected_migration_checksums()) and not inventory(c)['migration_mismatch'])
        again=runner.apply_migrations(source)
        with source.connect() as c:mark('replay_no_rotation_or_effect',state_fingerprints(c)==after and not again['applied'])
        from app.domain import DomainError
        try:
            with source.begin() as c:svc.save_policy(c,ev['id'],{'enabled':True})
        except DomainError as error:mark('legacy_managed_guard_preserved',error.detail=='LEGACY_PASSES_REQUIRE_MIGRATION')
        else:raise AssertionError('Legacy policy guard was bypassed')
        with tempfile.TemporaryDirectory(prefix='px-upgrade-') as folder:
            folder=Path(folder)
            failing=folder/'010_test_failure.sql'
            failing.write_text('CREATE TABLE px_rehearsal_probe(id integer); INSERT INTO px_rehearsal_probe VALUES (1); SELECT 1/0;')
            expected={**expected_migration_checksums(),failing.name:migration_checksum(failing)}
            try:
                with patch.object(runner,'MIGRATIONS',[*MIGRATION_PATHS,failing]),patch.object(runner,'expected_migration_checksums',lambda:expected):runner.apply_migrations(source)
            except DataError as exc:
                mark('failure_injection_reached_division_by_zero',exc.orig.sqlstate=='22012')
                with source.connect() as c:
                    mark('failed_migration_rolls_back_ddl','px_rehearsal_probe' not in inspect(c).get_table_names())
                    mark('failed_migration_not_recorded',c.execute(text('SELECT count(*) FROM px_schema_migrations WHERE migration_id=:id'),{'id':failing.name}).scalar_one()==0)
            else:raise AssertionError('Failure injection did not fail')
            mark('retry_after_failure_idempotent',not runner.apply_migrations(source)['applied'])
            dump=folder/'snapshot.dump'
            dump.write_bytes(cli('pg_dump',names[0],'--format=custom','--no-owner','--no-acl'))
            with source.connect() as c:snapshot=state_fingerprints(c)
            started=time.monotonic()
            cli('pg_restore',names[1],'--exit-on-error','--no-owner','--no-acl',input_bytes=dump.read_bytes())
            report['restore_seconds']=round(time.monotonic()-started,3)
            if parsed.host in ('127.0.0.1','::1') and not parsed.query:
                from tools.restore_postgres_review import compare
                from hashlib import sha256
                clean = compare(restored,[sha256(b'no-such-synthetic-value').hexdigest()])
                mark('isolated_value_scan_completed',not clean['blocked'] and clean['checked_tables']>10)
                matched = compare(restored,[sha256(b'upgrade-event').hexdigest()])
                mark('restored_excluded_value_blocked',matched['blocked'] and matched['reappeared_values']>0
                     and not matched['unresolved'] and matched['deleted_records']==0)
            with restored.connect() as c:
                mark('restored_all_table_fingerprints_match',state_fingerprints(c)==snapshot)
                # Empty tables can have equal fingerprints despite a missing
                # version fence or a missing single-pending-approval index.
                schema=inspect(c)
                mark('restored_scoped_consent_revisions',
                     schema.get_pk_constraint('px_guest_link_choices')['constrained_columns']==['pair_key','revision'])
                mark('restored_meter_scope',all(schema.get_pk_constraint(table)['constrained_columns']
                     ==['tenant_id','source','day_utc'] for table in ('px_tenant_download_totals','px_download_transfers')))
                mark('restored_handoff_event_retention',any(
                    key['referred_table']=='px_analytics_events' and key['options'].get('ondelete')=='CASCADE'
                    for key in schema.get_foreign_keys('px_analytics_handoffs')))
                mark('restored_event_transfer_archive_trigger',c.execute(text(
                    "SELECT count(*) FROM pg_trigger WHERE tgrelid='px_resource_ownerships'::regclass "
                    "AND tgname='px_archive_departing_event_trigger' AND tgenabled='O'")).scalar_one()==1)
                binding='px_tenant_chat_event_rooms'
                mark('restored_single_event_binding_per_room',
                     schema.get_pk_constraint(binding)['constrained_columns']==['tenant_id','room_id'])
                mark('restored_event_room_tenant_reference',any(
                    key['constrained_columns']==['tenant_id','room_id']
                    and key['referred_table']=='px_tenant_chat_rooms'
                    and key['referred_columns']==['tenant_id','id']
                    for key in schema.get_foreign_keys(binding)))
                mark('restored_archive_bound_to_event_room',any(
                    key['constrained_columns']==['tenant_id','room_id']
                    and key['referred_table']==binding and key['referred_columns']==['tenant_id','room_id']
                    for key in schema.get_foreign_keys('px_tenant_chat_event_archives')))
                ledger='px_tenant_proration_trials'
                mark('restored_proration_preview_reference',any(
                    key['constrained_columns']==['tenant_id','preview_receipt']
                    and key['referred_table']=='px_tenant_billing_receipts'
                    and key['referred_columns']==['tenant_id','request_key']
                    for key in schema.get_foreign_keys(ledger)))
                mark('restored_proration_idempotency',{
                    ('tenant_id','request_key'),('tenant_id','preview_receipt','action')
                } <= {tuple(key['column_names']) for key in schema.get_unique_constraints(ledger)})
                policies='px_tenant_decision_policies'
                mark('restored_decision_revision_scope',
                    schema.get_pk_constraint(policies)['constrained_columns']==['tenant_id','area','revision'])
                mark('restored_decision_key_scope',any(
                    key['column_names']==['tenant_id','request_key']
                    for key in schema.get_unique_constraints(policies)))
                mark('restored_reopen_archive_reference',any(
                    key['constrained_columns']==['tenant_id','room_id']
                    and key['referred_table']=='px_tenant_chat_event_archives'
                    for key in schema.get_foreign_keys('px_tenant_chat_event_reopen_delegates')))
                links='px_tenant_chat_successors'
                mark('restored_continuation_keys',
                    schema.get_pk_constraint(links)['constrained_columns']==['tenant_id','source_room_id']
                    and any(key['column_names']==['tenant_id','target_room_id']
                            for key in schema.get_unique_constraints(links)))
                mark('restored_continuation_scope',{
                    (('tenant_id','source_room_id'),'px_tenant_chat_event_archives'),
                    (('tenant_id','target_room_id'),'px_tenant_chat_event_rooms'),
                } <= {(tuple(key['constrained_columns']),key['referred_table'])
                      for key in schema.get_foreign_keys(links)
                      if key['referred_columns']==['tenant_id','room_id']})
                register='px_trial_bank_register'
                mark('restored_bank_replay_and_reversal_keys',{
                    ('tenant_id','request_key'),('tenant_id','reversed_revision')
                } <= {tuple(key['column_names']) for key in schema.get_unique_constraints(register)})
                mark('restored_match_scope',
                    schema.get_pk_constraint('px_trial_bank_claims')['constrained_columns']==['tenant_id','digest']
                    and any(key['constrained_columns']==['tenant_id','revision']
                            and key['referred_table']==register
                            for key in schema.get_foreign_keys('px_trial_bank_claims')))
                mark('restored_participant_continuation',any(
                    key['constrained_columns']==['tenant_id','room_id']
                    and key['referred_table']=='px_tenant_chat_event_archives'
                    for key in schema.get_foreign_keys('px_chat_continuation_requests')))
                mark('restored_withdrawal_code_scope',any(
                    key['constrained_columns']==['pair_key','revision']
                    and key['referred_table']=='px_guest_link_choices'
                    for key in schema.get_foreign_keys('px_link_withdrawal_codes')))
                mark('restored_download_receipt_scope',
                    schema.get_pk_constraint('px_download_receipts')['constrained_columns']==['tenant_id','id'])
                mark('restored_event_review',{'review_revision','review_state','reviewed_at','remind_at'} <=
                    {column['name'] for column in schema.get_columns('px_analytics_events')})
                mark('restored_guest_scope_rotation',c.execute(text(
                    "SELECT count(*) FROM pg_trigger WHERE tgname='px_rotate_guest_scope_trigger' AND tgenabled='O'"
                )).scalar_one()==1)
                mark('restored_settlement_scope', any(
                    key['constrained_columns']==['tenant_id','invoice_id']
                    and key['referred_table']=='px_tenant_invoices'
                    for key in schema.get_foreign_keys('px_settlement_events')))
                mark('restored_chat_recovery_scope',any(
                    key['constrained_columns']==['tenant_id','room_id']
                    and key['referred_table']=='px_tenant_chat_event_archives'
                    for key in schema.get_foreign_keys('px_chat_recovery')))
                mark('restored_link_term_scope',any(
                    key['constrained_columns']==['pair_key','revision']
                    and key['referred_table']=='px_guest_link_choices'
                    for key in schema.get_foreign_keys('px_guest_link_terms')))
                mark('restored_guest_withdrawal_receipts',
                    schema.get_pk_constraint('px_guest_withdrawal_receipts')['constrained_columns']==['request_hash'])
                for table in ('px_payment_evidence','px_manual_references'):
                    mark('restored_'+table+'_scope',any(
                        key['constrained_columns']==['tenant_id','invoice_id']
                        and key['referred_table']=='px_tenant_invoices'
                        and key['referred_columns']==['tenant_id','id']
                        for key in schema.get_foreign_keys(table)))
                mark('restored_pending_payment_unique',any(
                    idx['name']=='px_payment_pending' and idx['unique']
                    and idx['column_names']==['tenant_id','invoice_id']
                    and 'pending' in str(idx.get('dialect_options'))
                    for idx in schema.get_indexes('px_payment_evidence')))
                mark('restored_export_retention',any(
                    key['constrained_columns']==['job_id'] and key['referred_table']=='px_tenant_audit_exports'
                    for key in schema.get_foreign_keys('px_export_retention')))
                mark('restored_credit_draft_scope',any(
                    key['constrained_columns']==['tenant_id','draft_revision'] and
                    key['referred_columns']==['tenant_id','revision'] and
                    key['referred_table']=='px_tenant_tax_drafts'
                    for key in schema.get_foreign_keys('px_tenant_tax_credit_entries')))
                tax_table='px_tenant_tax_drafts'
                mark('restored_tax_draft_revision_scope',
                    schema.get_pk_constraint(tax_table)['constrained_columns']==['tenant_id','revision'])
                mark('restored_tax_draft_replay_scope',any(
                    key['column_names']==['tenant_id','request_key']
                    for key in schema.get_unique_constraints(tax_table)))
                mark('restored_tax_draft_tenant_reference',any(
                    key['constrained_columns']==['tenant_id'] and key['referred_table']=='px_tenants'
                    for key in schema.get_foreign_keys(tax_table)))
                mark('restored_metadata_scope_and_version',any(
                    fk['constrained_columns']==['tenant_id','definition_id','definition_version']
                    and fk['referred_table']=='px_metadata_definition_versions'
                    and fk['referred_columns']==['tenant_id','definition_id','version']
                    for fk in schema.get_foreign_keys('px_metadata_records')))
                mark('restored_one_pending_approval_per_record',any(
                    index['unique'] and index['column_names']==['tenant_id','record_id']
                    and "'pending'" in str(index.get('dialect_options',{}).get('postgresql_where'))
                    for index in schema.get_indexes('px_metadata_record_pending')))
            mark('restored_migrations_idempotent',not runner.apply_migrations(restored)['applied'])
            with source.begin() as c:
                c.execute(insert(guest_checkins).values(id='post-snapshot-scan',event_id=ev['id'],guest_id='old-guest',guest_number=new_pass,source='device',direction='exit',checkpoint='main',scanned_at=now()))
                mark('post_snapshot_ledger_divergence_detected',state_fingerprints(c)!=snapshot)
            # Deliberately never restore that older snapshot over new movements.
        report['status']='passed'
    except Exception as error:report.update(status='failed',error_type=type(error).__name__)
    finally:
        for engine in engines:engine.dispose()
        for name in reversed(created):
            with control.connect() as c:c.exec_driver_sql('DROP DATABASE "'+name+'" WITH (FORCE)')
        control.dispose()
        output.write_text(json.dumps(report,indent=2)+'\n')
    return 0 if report['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
