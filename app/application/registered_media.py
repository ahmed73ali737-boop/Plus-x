"""Public media registrations, deduplicated per explicit tenant and SHA-256.

Actor -> tenant lock order, current site-management authorization, and membership
generation receipts are shared with existing Plus-x editorial operations.
"""
from app.application.access import require_scope, resource_tenant
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member, require_tenant_owner
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.application import tenant_usage
from app.domain import registered_media as rules, tenant_usage as usage_rules
from app.domain.errors import Conflict, Forbidden
from app.domain.media import MEDIA_MAX_BYTES
from app.domain.values import now


def _scope(tx,user,site_id):
    site=require_scope(tx,user,site_id)
    tid=resource_tenant(tx,site['kind'],site['id'])
    if site['kind'] not in ('event','agency') or not tid:
        raise Conflict('MEDIA_TENANT_MAPPING_REQUIRED')
    tenant=persistence.tenants.lock_owner(tx,tid)
    return site,tid,tenant


def scope(tx,user,site_id):
    site,tid,tenant=_scope(tx,user,site_id)
    ctx=tenant_usage.context(tx,tid)
    value=ctx['policy'] if ctx else None
    member=require_tenant_member(tx,user,tid)
    name=member['name']
    return {'may_adopt':member['role']=='owner','site_id':site['id'],'site_name':site['draft']['title'],'tenant_id':tid,'tenant_name':name,
            'max_bytes':MEDIA_MAX_BYTES,'deduplication':'tenant_sha256','public':True,
            'storage_scope':usage_rules.storage_scope(value),
            'storage_metered':bool(value and usage_rules.storage_scope(value)=='registered-v2')}


def upload(tx,user,body,artifacts):
    key,value,fingerprint,data=rules.fields(body)
    actor=persistence.identity.user(tx,user['id'],for_update=True)
    if not actor or not actor['active']:raise Forbidden('ACCOUNT_UNAVAILABLE')
    site,tid,_tenant=_scope(tx,actor,value['site_id'])
    if tid!=value['tenant_id']:raise Conflict('MEDIA_SCOPE_CHANGED')
    stamp=persistence.tenants.membership_stamp(tx,tid,actor['id'])
    if not stamp:raise Forbidden('FORBIDDEN_SCOPE')
    repo=persistence.tenant_usage
    previous=repo.media_receipt(tx,tid,site['id'],actor['id'],stamp,key)
    rules.same_receipt(previous,fingerprint)
    if previous:return previous['result']
    return _register(tx,actor,site,tid,stamp,key,value,fingerprint,artifacts,data)


def _register(tx,actor,site,tid,stamp,key,value,fingerprint,artifacts=None,data=None):
    repo=persistence.tenant_usage
    existing=repo.media_asset(tx,tid,value['sha256'])
    rules.same_asset(existing,value)
    at=now()
    if not existing:
        repo.add_media_asset(tx,{key:value[key] for key in ('tenant_id','sha256','asset_name','size_bytes','media_type')}|
                             {'created_by':actor['id'],'created_at':at})
    binding=repo.media_site(tx,tid,value['sha256'],site['id'])
    if not binding:
        repo.add_media_site(tx,{'tenant_id':tid,'sha256':value['sha256'],'site_id':site['id'],
                               'created_by':actor['id'],'created_at':at})
    admission=tenant_usage.check_retained_capacity(tx,tid,category=None if existing else 'public_media')
    # The file is immutable and globally content-addressed, while logical bytes
    # are charged once per tenant. A rolled-back transaction may leave an
    # unregistered file; it never creates guessed ownership or a quota receipt.
    if artifacts is not None:
        artifacts.write(value['asset_name'],data)
    result={'url':'/media/'+value['asset_name'],'bytes':value['size_bytes'],'type':value['media_type'],
            'site_id':site['id'],'tenant_id':tid,'sha256':value['sha256'],
            'storage':{'scope':admission['storage_scope'],'metered':admission['metered'],
                       'logical_added_bytes':0 if existing else value['size_bytes'],
                       'tenant_deduplicated':bool(existing),'admission':admission['admission'],
                       'financial_effect':'none'}}
    repo.add_media_receipt(tx,{'tenant_id':tid,'site_id':site['id'],'user_id':actor['id'],
        'membership_stamp':stamp,'request_key':key,'fingerprint':fingerprint,'result':result,'created_at':at})
    if not existing or not binding:
        write_audit(tx,actor,None,'tenant_media_registered' if not existing else 'tenant_media_linked',
                    {'tenant_id':tid,'site_id':site['id'],'media_id':value['sha256']})
    if artifacts is None:
        write_audit(tx,actor,None,'tenant_media_adopted',
                    {'tenant_id':tid,'site_id':site['id'],'media_id':value['sha256']})
    return result


def _owner(tx,user,site_id,expected_tid):
    site,tid,tenant=_scope(tx,user,site_id)
    if tid!=expected_tid:
        raise Conflict('MEDIA_SCOPE_CHANGED')
    require_tenant_owner(tx,user,tid)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx,tid))
    return site


def candidates(tx,user,site_id,tid,offset,revision,verifier):
    site=_owner(tx,user,site_id,tid)
    if (offset or revision is not None) and revision!=site['draft_rev']:
        raise Conflict('MEDIA_DRAFT_CHANGED')
    names=rules.draft_names(site['draft'])
    repo=persistence.tenant_usage
    items=[]
    for name in names[offset:offset+5]:
        digest=name.split('.')[0]
        status,size=verifier.public_candidate(name)
        existing=repo.media_asset(tx,tid,digest)
        linked=repo.media_site(tx,tid,digest,site_id)
        if status=='verified':
            state='linked' if linked else ('shared' if existing else 'new')
        else:
            state='unavailable'
        items.append(dict(name=name,state=state,bytes=size if status=='verified' else None,
                          added_bytes=None if state=='unavailable' else size if not existing else 0))
    return dict(items=items,revision=site['draft_rev'],total=len(names),
                next_offset=offset+5 if len(names)>offset+5 else None,financial_effect='none')


def adopt(tx,user,body,verifier):
    if body.get('confirmed') is not True:
        raise Forbidden('MEDIA_CONFIRM_REQUIRED')
    actor=persistence.identity.user(tx,user['id'],for_update=True)
    if not actor or not actor['active']:
        raise Forbidden('ACCOUNT_UNAVAILABLE')
    tid,sid,key=body['tenant_id'],body['site_id'],body['request_key']
    site=_owner(tx,actor,sid,tid)
    stamp=persistence.tenants.membership_stamp(tx,tid,actor['id'])
    if not stamp:
        raise Forbidden('FORBIDDEN_SCOPE')
    fingerprint=rules.adoption_fingerprint(body)
    previous=persistence.tenant_usage.media_receipt(tx,tid,sid,actor['id'],stamp,key)
    rules.same_receipt(previous,fingerprint)
    if previous:
        return previous['result']
    persistence.sites.lock_for_consent(tx,[sid])
    site=require_scope(tx,actor,sid)
    name=body['name']
    if site['draft_rev']!=body['revision'] or name not in rules.draft_names(site['draft']):
        raise Conflict('MEDIA_DRAFT_CHANGED')
    state,size=verifier.public_candidate(name)
    if state!='verified' or size!=body['bytes']:
        raise Conflict('MEDIA_CANDIDATE_CHANGED')
    value=dict(tenant_id=tid,site_id=sid,sha256=name.split('.')[0],size_bytes=size,
               asset_name=name,media_type='video' if name.endswith('.mp4') else 'image')
    return _register(tx,actor,site,tid,stamp,key,value,fingerprint)
