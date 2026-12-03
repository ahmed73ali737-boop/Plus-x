"""Real sessions, ownership cutover and optional native PostgreSQL schema fixture."""
from fastapi.testclient import TestClient
from sqlalchemy import update
from test_tenant_ownership import app
from test_resource_ownership import prepare
from tools.tenant_ownership_apply import apply
from app.api.device_acceptance_routes import install_device_acceptance_routes
from app.application.auth_service import identify_request
from app.infrastructure.persistence.tenant_tables import tenant_ownerships
from app.application.device_acceptance import CHECKS
from app.infrastructure.persistence import device_acceptance_tables


def test_device_operations_http_security_rotation_and_evidence(app):
    # Isolated branch installer; integrated app already includes these routes.
    if not any(getattr(route,'path','').endswith('/devices/{did}/operations') for route in app.routes):
        old_count=len(app.router.routes)
        install_device_acceptance_routes(app,app.state.engine,identify_request)
        app.router.routes[:]=app.router.routes[old_count:]+app.router.routes[:old_count]
    owner,uid,outsider,xid,tenant,rows,fingerprint=prepare(app)
    sid=next(s['id'] for s in owner.get('/api/admin/sites').json()['sites'] if s['kind']=='event')
    with app.state.engine.begin() as tx: apply(tx,rows,fingerprint)
    base='/api/admin/sites/'+sid+'/devices'
    enrolled=owner.post(base,json={'name':'Acceptance fixture','device_type':'operator'}).json()
    path=base+'/'+enrolled['id']
    with TestClient(app) as anonymous:
        assert anonymous.get(path+'/operations').status_code==401
        assert anonymous.put(path+'/acceptance',json={}).status_code==401
    assert outsider.get(path+'/operations').status_code==403
    assert outsider.post(path+'/rotate-token',json={}).status_code==403
    report=owner.get(path+'/operations')
    assert report.status_code==200,report.text
    assert report.headers['cache-control']=='no-store'
    report=report.json()
    body={'request_key':'http-rotation-request','expected_revision':report['revision'],'expected_fingerprint':report['fingerprint']}
    assert owner.post(path+'/rotate-token',json=body,headers={'X-CSRF':'bad'}).status_code==403
    rotated=owner.post(path+'/rotate-token',json=body).json()
    assert 'device_token' in rotated
    assert 'device_token' not in owner.post(path+'/rotate-token',json=body).json()
    assert owner.post('/api/device/heartbeat',json={},headers={'X-PulseX-Device-Token':enrolled['device_token']}).status_code==401
    assert owner.post('/api/device/heartbeat',json={'synced':True},headers={'X-PulseX-Device-Token':rotated['device_token']}).status_code==200
    report=owner.get(path+'/operations').json()
    assert report['automatic']['ready'] and report['acceptance']['status']=='not_recorded'
    body={'request_key':'http-acceptance-request','expected_revision':report['revision'],'expected_fingerprint':report['fingerprint'],
          'checks':{key:{'result':'not_tested','notes':''} for key in CHECKS}}
    saved=owner.put(path+'/acceptance',json=body)
    assert saved.status_code==200,saved.text
    assert saved.json()['acceptance']['evidence']['source']=='operator_reported'
    assert owner.patch(path,json={'status':'disabled'}).status_code==200
    assert owner.get(path+'/operations').json()['acceptance']['status']=='stale'
    replay=owner.put(path+'/acceptance',json=body)
    assert replay.json()['acceptance']['status']=='stale'
    with app.state.engine.begin() as tx:
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tenant).values(state='suspended'))
    assert owner.get(path+'/operations').status_code==403
    assert owner.post(path+'/rotate-token',json=body).status_code==403
