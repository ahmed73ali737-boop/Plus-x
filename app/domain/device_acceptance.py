"""Device acceptance policy; operator testimony is distinct from automatic telemetry."""
import hashlib
import json
from datetime import datetime
from app.domain.authorization import active_window
from app.domain.devices import TELEMETRY_TEXT_FIELDS
from app.domain.errors import Conflict, fail

CHECKS = ('camera', 'printer', 'offline_recovery')


def _hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _fingerprint(device,state):
    telemetry = {key for key,_ in TELEMETRY_TEXT_FIELDS} | {'kiosk'}
    policy = {key:value for key,value in device['metadata_json'].items() if key not in telemetry}
    return _hash({'id':device['id'],'site_id':device['site_id'],'status':device['status'],
        'type':device['device_type'],'policy':policy,'token':device['token_hash'],'generation':state['generation']})


def _fresh(value,at,seconds):
    try:
        age = (datetime.fromisoformat(at.replace('Z','+00:00'))-datetime.fromisoformat(value.replace('Z','+00:00'))).total_seconds()
        return 0 <= age <= seconds
    except (ValueError,TypeError,AttributeError):
        return False


def build_report(device,state,at):
    fp = _fingerprint(device,state)
    policy = device['metadata_json']
    automatic = {'active':device['status']=='active','tenant_binding_valid':True,
        'shift_active':active_window({'status':'active','valid_from':policy.get('valid_from'),'valid_until':policy.get('valid_until')},at),
        'heartbeat_fresh':_fresh(device['last_seen_at'],at,300),
        'sync_fresh':_fresh(device['last_sync_at'],at,900),'backlog_empty':device['pending_count']==0}
    automatic['ready'] = all(automatic.values())
    evidence=state['evidence']
    acceptance = {'status':'not_recorded','source':'operator_reported','evidence':evidence}
    if evidence:
        acceptance['status']='recorded' if evidence['fingerprint']==fp else 'stale'
    return {'device_id':device['id'],'revision':state['revision'],'generation':state['generation'],
        'fingerprint':fp,'checked_at':at,'automatic':automatic,'acceptance':acceptance,
        'last_seen_at':device['last_seen_at'],'last_sync_at':device['last_sync_at'],'pending_count':device['pending_count'],
        'heartbeat_max_age_seconds':300,'sync_max_age_seconds':900}


def request_key(body):
    key=body.get('request_key')
    if not isinstance(key,str) or not 8 <= len(key) <= 80 or not key.isascii() or not all(c.isalnum() or c in '-_' for c in key):
        fail('DEVICE_REQUEST_KEY_INVALID')
    return key


def require_same_request(previous, request_hash):
    if previous['request_hash'] != request_hash:
        fail('DEVICE_REQUEST_KEY_CONFLICT',Conflict)


def require_expected(device,state,body):
    if type(body.get('expected_revision')) is not int or body['expected_revision'] != state['revision'] or body.get('expected_fingerprint') != _fingerprint(device,state):
        fail('DEVICE_REVISION_CONFLICT',Conflict)


def require_rotatable(device):
    if device['status']=='retired': fail('DEVICE_RETIRED',Conflict)


def validated_checks(checks):
    if not isinstance(checks,dict) or set(checks) != set(CHECKS): fail('DEVICE_CHECKLIST_REQUIRED')
    clean={}
    for name,item in checks.items():
        if not isinstance(item,dict) or item.get('result') not in ('pass','fail','not_applicable','not_tested'): fail('DEVICE_CHECK_RESULT_INVALID')
        notes=item.get('notes','')
        if not isinstance(notes,str) or len(notes)>2000 or (item['result'] != 'not_tested' and not notes.strip()): fail('DEVICE_CHECK_NOTES_REQUIRED')
        clean[name]={'result':item['result'],'notes':notes.strip()}
    return clean
