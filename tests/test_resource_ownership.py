"""Atomic cutover and HTTP evidence for durable tenant boundaries."""
import json
import pytest
from sqlalchemy import select, update, insert, delete
from tests.test_tenant_ownership import app, login, PREFIX
from tools.tenant_ownership_plan import validate
from tools.tenant_ownership_apply import apply, ApplyError
from tools.tenant_ownership_audit import inventory, BUCKETS
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships, resource_cutover
from app.infrastructure.persistence.tenant_tables import tenant_ownerships, tenant_memberships


def prepare(app):
    owner, uid = login(app, 1)
    outsider, xid = login(app, 0)  # platform authority must not bypass membership
    tenant = owner.post(PREFIX, json={'name':'Resource owner','request_key':'resources-owner-0001000000000000'}).json()['id']
    with app.state.engine.begin() as tx:
        # Companion migration 038 is installed by the integrated app. Keep this
        # unit fixture runnable on this isolated ownership branch as well.
        tx.exec_driver_sql('CREATE TABLE IF NOT EXISTS px_device_tenant_bindings '
            '(device_id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64), event_id VARCHAR(64))')
        snapshot = inventory(tx)
        rows = [{'kind':kind,'id':ident,'tenant_id':tenant} for group in snapshot['components']
                for kind,bucket in BUCKETS.items() for ident in group[bucket]]
        rows.sort(key=lambda row: (row['kind'], row['id'], row['tenant_id']))
        digest = validate(tx, rows)['snapshot_plan_sha256']
    return owner, uid, outsider, xid, tenant, rows, digest


def test_atomic_cutover_replay_fingerprint_and_rollback(app):
    owner,uid,other,xid,tenant,rows,digest=prepare(app)
    with pytest.raises(ApplyError,match='PREFLIGHT_CHANGED'):
        with app.state.engine.begin() as tx:
            apply(tx,rows,'0'*64)
    with app.state.engine.begin() as tx:
        assert tx.execute(select(resource_ownerships)).first() is None
        assert tx.execute(select(resource_cutover)).first() is None
    with pytest.raises(RuntimeError):
        with app.state.engine.begin() as tx:
            apply(tx,rows,digest)
            raise RuntimeError('operator transaction aborted')
    with app.state.engine.begin() as tx:
        assert tx.execute(select(resource_cutover)).first() is None
        receipt=apply(tx,rows,digest)
    with app.state.engine.begin() as tx:
        replay=apply(tx,list(reversed(rows)),digest)
        assert replay['already_applied'] and replay['applied_at']==receipt['applied_at']
    with pytest.raises(ApplyError,match='DIFFERENT_PLAN'):
        with app.state.engine.begin() as tx:
            apply(tx,rows[:-1],digest)


def test_http_platform_cannot_read_write_export_after_mapping(app):
    owner,uid,other,xid,tenant,rows,digest=prepare(app)
    event=owner.get('/api/admin/sites').json()['sites'][0]
    event=next(s for s in owner.get('/api/admin/sites').json()['sites'] if s['kind']=='event')
    sid=event['id']
    before=owner.get('/api/admin/sites/'+sid).json()
    with app.state.engine.begin() as tx:
        apply(tx,rows,digest)
    assert owner.get('/api/admin/sites/'+sid).status_code==200
    assert other.get('/api/admin/sites/'+sid).status_code==403
    assert other.get('/api/admin/sites/'+sid+'/export').status_code==403
    assert other.put('/api/admin/sites/'+sid,json={'draft_rev':before['draft_rev'],'config':before['draft']}).status_code==403
    assert sid not in {s['id'] for s in other.get('/api/admin/sites').json()['sites']}
    orgs=other.get('/api/admin/organizations').json()['organizations']
    assert orgs==[]
    assert other.get('/api/admin/sites/'+sid+'/users').status_code==403
    with app.state.engine.begin() as tx:
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(state='suspended'))
    assert owner.get('/api/admin/sites/'+sid).status_code==403
    assert owner.get('/api/admin/sites/'+sid+'/export').status_code==403


def test_membership_revocation_and_unmapped_fail_closed(app):
    owner,uid,other,xid,tenant,rows,digest=prepare(app)
    sid=next(s['id'] for s in owner.get('/api/admin/sites').json()['sites'] if s['kind']=='event')
    with app.state.engine.begin() as tx:
        apply(tx,rows,digest)
        tx.execute(insert(tenant_memberships).values(tenant_id=tenant,user_id=xid,joined_at='2026-01-01'))
    assert other.get('/api/admin/sites/'+sid).status_code==200
    assert owner.delete(PREFIX+'/'+tenant+'/members/'+xid).status_code==200
    assert other.get('/api/admin/sites/'+sid).status_code==403
    with app.state.engine.begin() as tx:
        tx.execute(delete(resource_ownerships).where(resource_ownerships.c.kind=='event',resource_ownerships.c.resource_id==sid))
    assert owner.get('/api/admin/sites/'+sid).status_code==403


def test_incomplete_and_changed_inventory_rejected(app):
    *_,rows,digest=prepare(app)
    with pytest.raises(ApplyError,match='INVALID_PLAN'):
        with app.state.engine.begin() as tx:
            apply(tx,rows[:-1],digest)
    with app.state.engine.begin() as tx:
        tx.execute(update(tenant_ownerships).values(revision=tenant_ownerships.c.revision+1))
    with pytest.raises(ApplyError,match='PREFLIGHT_CHANGED'):
        with app.state.engine.begin() as tx:
            apply(tx,rows,digest)


def test_two_tenants_with_shared_actor_cannot_link_resources(app):
    owner,uid,platform,pid,tenant,rows,digest=prepare(app)
    created=platform.post('/api/admin/organizations',json={'name':'Separate organization','slug':'separate-org'})
    assert created.status_code==200,created.text
    oid=created.json()['id']
    second=platform.post(PREFIX,json={'name':'Second','request_key':'second-tenant-0000000000000000000'}).json()['id']
    token=owner.post(PREFIX+'/'+tenant+'/invitations').json()['token']
    assert platform.post(PREFIX+'/invitations/accept',json={'token':token}).status_code==200
    rows.append({'kind':'organization','id':oid,'tenant_id':second})
    rows.sort(key=lambda row:(row['kind'],row['id'],row['tenant_id']))
    with app.state.engine.begin() as tx:
        digest=validate(tx,rows)['snapshot_plan_sha256']
        apply(tx,rows,digest)
    sid=next(s['id'] for s in owner.get('/api/admin/sites').json()['sites'] if s['kind']=='event')
    response=platform.post('/api/admin/events/'+sid+'/participations',json={'organization_id':oid})
    assert response.status_code==403,response.text
    # Membership in both tenants does not make their resource graph mergeable.
    assert platform.get('/api/admin/organizations/'+oid+'/people').status_code==200


def test_native_scope_does_not_lock_global_identity_and_rechecks_active(app):
    if app.state.engine.dialect.name!='postgresql':
        pytest.skip('requires disposable PostgreSQL test database')
    from app.infrastructure.persistence.tables import users
    from app.application.access import resource_allowed
    owner,uid,other,xid,tenant,rows,digest=prepare(app)
    with app.state.engine.begin() as tx:
        apply(tx,rows,digest)
        actor=dict(tx.execute(select(users).where(users.c.id==uid)).mappings().one())
    event=next(r['id'] for r in rows if r['kind']=='event')
    with app.state.engine.begin() as identity_tx:
        identity_tx.execute(select(users).where(users.c.id==uid).with_for_update()).first()
        with app.state.engine.begin() as scope_tx:
            scope_tx.exec_driver_sql("SET LOCAL lock_timeout='700ms'")
            assert resource_allowed(scope_tx,actor,'event',event)
        identity_tx.execute(update(users).where(users.c.id==uid).values(active=0))
    with app.state.engine.begin() as tx:
        assert not resource_allowed(tx,actor,'event',event)
