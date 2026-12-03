"""Scoped diagnostics, one-time credential rotation and human acceptance records."""
import secrets

from app.application import access
from app.application.audit_service import write_audit
from app.application.device_service import _site_binding
from app.application.ports import persistence
from app.core.security import digest
from app.domain.devices import require_device_of_site, require_device_tenant_binding
from app.domain.device_acceptance import (CHECKS, _hash, _fingerprint, build_report, request_key,
    require_same_request, require_expected, require_rotatable, validated_checks)

def _locked(tx,user,sid,did):
    access.require_scope(tx,user,sid)
    tenant,event = _site_binding(tx,sid)
    device = require_device_of_site(persistence.devices.get(tx,did,for_update=True),sid)
    require_device_tenant_binding(persistence.devices.binding(tx,did),tenant,event)
    return device,persistence.devices.acceptance_state(tx,did)


def _report(device,state):
    return build_report(device,state,access.now())


def report(tx,user,sid,did):
    return _report(*_locked(tx,user,sid,did))


def _request(tx,user,device,state,body,operation):
    key=request_key(body)
    payload={k:v for k,v in body.items() if k != 'request_key'}
    request_hash=_hash({'actor':user['id'],'operation':operation,'payload':payload})
    previous=persistence.devices.acceptance_request(tx,device['id'],key)
    if previous:
        require_same_request(previous,request_hash)
        return key,request_hash,{**previous['result'],'replayed':True}
    require_expected(device,state,body)
    return key,request_hash,None


def _receipt(tx,user,sid,did,key,request_hash,result,action):
    persistence.devices.acceptance_add_request(tx,{'device_id':did,'request_key':key,'request_hash':request_hash,'result':result})
    write_audit(tx,user,sid,action,{'device_id':did,'revision':result['revision']})


def rotate(tx,user,sid,did,body):
    device,state=_locked(tx,user,sid,did)
    key,request_hash,replay=_request(tx,user,device,state,body,'rotate')
    if replay is not None: return replay
    require_rotatable(device)
    token=secrets.token_urlsafe(32)
    persistence.devices.update(tx,did,{'token_hash':digest(token),'last_seen_at':None,'last_sync_at':None})
    persistence.devices.invalidate_acceptance(tx,did)
    result={'device_id':did,'revision':state['revision']+1,'token_shown_once':True,'replayed':False}
    _receipt(tx,user,sid,did,key,request_hash,result,'device_token_rotated')
    return {**result,'device_token':token}


def record(tx,user,sid,did,body):
    device,state=_locked(tx,user,sid,did)
    key,request_hash,replay=_request(tx,user,device,state,body,'acceptance')
    if replay is not None: return {**_report(device,state),'replayed':True}
    if body.get('reset') is True:
        evidence=None
    else:
        clean=validated_checks(body.get('checks'))
        evidence={'fingerprint':_fingerprint(device,state),'generation':state['generation'],'actor_id':user['id'],
            'recorded_at':access.now(),'source':'operator_reported','checks':clean}
    state={**state,'revision':state['revision']+1,'evidence':evidence}
    persistence.devices.acceptance_save(tx,state)
    result=_report(device,state)
    _receipt(tx,user,sid,did,key,request_hash,result,'device_acceptance_reset' if evidence is None else 'device_acceptance_recorded')
    return result
