"""Durable jobs orchestrated through repository and private-artifact ports."""
from datetime import datetime, timedelta
import hashlib
import json
import os
from uuid import uuid4

from app.application.ports import persistence
from app.application import tenant_usage
from app.application.tenants import require_tenant_owner
from app.domain.tenant_audit import safe_details
from app.domain import now
from app.domain import tenants as tenant_rules
from app.domain import tenant_audit_exports as rules
from app.domain.errors import DomainError


def activity(tx,user,tenant_id,limit,**filters):
    rows = persistence.tenant_audit_exports.events(tx,tenant_id,limit+1,**filters)
    page = rows[:limit]
    return {'events':[dict(id=r['id'],actor_id=r['user_id'],action=r['action'],at=r['at'],
                           details=safe_details(r['action'],r['details'])) for r in page],
            'next_cursor':{'before_at':page[-1]['at'],'before_id':page[-1]['id']} if len(rows)>limit else None}


def later(at, seconds):
    return (datetime.fromisoformat(at) + timedelta(seconds=seconds)).isoformat()


def lock_actor_tenant(tx,user_id,tenant_id):
    # Shared with billing delegation: actor -> tenant -> job. Never acquire an
    # actor lock after holding a tenant or job lock. Validate after all waits.
    user=persistence.identity.user(tx,user_id,for_update=True)
    persistence.tenants.lock_owner(tx,tenant_id)
    return user


def authority(tx, user_id, tenant_id, active=False, lock=False):
    user = lock_actor_tenant(tx,user_id,tenant_id) if lock else persistence.identity.user(tx,user_id)
    rules.require_account(user)
    tenant = require_tenant_owner(tx,user,tenant_id,lock=lock)
    if active: tenant_rules.require_active(tenant)
    return user


def owned(tx, user, tenant_id, ident, lock=False):
    authority(tx,user['id'],tenant_id,lock=lock)
    job = persistence.tenant_audit_exports.get(tx,ident,lock)
    rules.require_job(job,tenant_id)
    return job


def request(tx, user, tenant_id, body):
    key, filters, ttl = rules.request_fields(body)
    repo = persistence.tenant_audit_exports
    repo.lock_quota(tx)
    authority(tx,user['id'],tenant_id,active=True,lock=True)
    previous = repo.by_key(tx,tenant_id,user['id'],key)
    if previous:
        rules.require_same(previous,filters,ttl)
        return rules.view(previous,now())
    rules.require_capacity(repo.retained_count(tx,tenant_id),repo.retained_count(tx))
    at = now()
    job = dict(id=uuid4().hex,tenant_id=tenant_id,requester_id=user['id'],request_key=key,
               filters=filters,ttl_seconds=ttl,state='queued',created_at=at,expires_at=later(at,ttl),
               attempt=0,lease_token=None,lease_until=None,artifact=None,count=None,size_bytes=None,sha256=None,error=None)
    tenant_usage.record(tx,tenant_id,'export_jobs',job['id'],reserved=True)
    repo.add(tx,job)
    return rules.view(job,at)


def status(tx,user,tenant_id,ident):
    return rules.view(owned(tx,user,tenant_id,ident),now())


def listing(tx,user,tenant_id):
    authority(tx,user['id'],tenant_id)
    return {'jobs':[rules.view(row,now()) for row in persistence.tenant_audit_exports.list(tx,tenant_id)]}


def change(tx,user,tenant_id,ident,operation):
    repo = persistence.tenant_audit_exports
    job = owned(tx,user,tenant_id,ident,lock=True)
    rules.require_unexpired(job,now())
    if operation != 'cancel': authority(tx,user['id'],tenant_id,active=True)
    changes = rules.transition(job,user['id'],operation)
    if not changes: return rules.view(job,now())
    if operation=='retry':tenant_usage.record(tx,tenant_id,'export_jobs',ident,reserved=True)
    if operation=='cancel':tenant_usage.finish_export(tx,tenant_id,ident,completed=False)
    repo.update(tx,ident,changes)
    return rules.view({**job,**changes},now())


def claim(database):
    repo = persistence.tenant_audit_exports
    # Selection locks are deliberately released before authorization locks. Two
    # workers may select the same row; the second rechecks state under all locks.
    with persistence.transactions.write(database) as tx:
        selected=repo.candidate(tx,now())
    if not selected:return None
    with persistence.transactions.write(database) as tx:
        lock_actor_tenant(tx,selected['requester_id'],selected['tenant_id'])
        job=repo.get(tx,selected['id'],lock=True)
        at=now()
        if not job or job['expires_at']<=at or not (job['state']=='queued' or
                (job['state']=='running' and job['lease_until'] is not None and job['lease_until']<=at)):
            return None
        try:
            authority(tx,job['requester_id'],job['tenant_id'],active=True)
            tenant_usage.require_service(tx,job['tenant_id'])
        except DomainError:
            repo.update(tx,job['id'],dict(state='failed',error='AUDIT_EXPORT_AUTHORITY_CHANGED',lease_token=None,lease_until=None))
            tenant_usage.finish_export(tx,job['tenant_id'],job['id'],completed=False)
            return None
        if job['attempt'] >= rules.MAX_ATTEMPTS:
            repo.update(tx,job['id'],dict(state='failed',error='AUDIT_EXPORT_ATTEMPTS_EXHAUSTED',lease_token=None,lease_until=None))
            tenant_usage.finish_export(tx,job['tenant_id'],job['id'],completed=False)
            return None
        changes = dict(state='running',attempt=job['attempt']+1,lease_token=uuid4().hex,
                       lease_until=later(at,rules.LEASE_SECONDS),error=None)
        repo.update(tx,job['id'],changes)
        return {**job,**changes}


def renew(database,job):
    with persistence.transactions.write(database) as tx:
        authority(tx,job['requester_id'],job['tenant_id'],active=True,lock=True)
        tenant_usage.require_service(tx,job['tenant_id'])
        at = now()
        rules.require_fence(persistence.tenant_audit_exports.fenced(tx,job,at,dict(lease_until=later(at,rules.LEASE_SECONDS))))


def build(database, artifacts, job, *, heartbeat=True):
    """One REPEATABLE READ snapshot; retries restart a fresh snapshot, never append."""
    repo = persistence.tenant_audit_exports
    try:
        # Create under the job row lock: expiry cleanup cannot finish and then
        # have a delayed stale worker recreate an untracked orphan afterwards.
        with persistence.transactions.write(database) as tx:
            authority(tx,job['requester_id'],job['tenant_id'],active=True,lock=True)
            current = repo.get(tx,job['id'],lock=True)
            rules.require_publish(current,job,now())
            tenant_usage.require_service(tx,job['tenant_id'])
            name, stream = artifacts.create(job)
        size = count = 0
        checksum = hashlib.sha256()
        with stream:
            def append(value):
                nonlocal size
                data = value.encode('utf-8')
                rules.bounded(size+len(data),count)
                stream.write(data); checksum.update(data); size += len(data)
            with persistence.transactions.snapshot(database) as tx:
                user = authority(tx,job['requester_id'],job['tenant_id'],active=True)
                header = dict(scope='complete_filtered_snapshot',tenant_id=job['tenant_id'],
                              filters=job['filters'],exported_at=now())
                append(json.dumps(header,ensure_ascii=False)[:-1]+',"events":[')
                cursor = {}
                while True:
                    artifacts.check_capacity()
                    page = activity(tx,user,job['tenant_id'],rules.PAGE_SIZE,**job['filters'],**cursor)
                    for event in page['events']:
                        count += 1
                        append((',' if count > 1 else '')+json.dumps(event,ensure_ascii=False,separators=(',',':')))
                    if heartbeat: renew(database,job)
                    if page['next_cursor'] is None: break
                    cursor = page['next_cursor']
                append('],"count":'+str(count)+'}')
            stream.flush(); os.fsync(stream.fileno())
        # Lock live identity and owner, independently of the export snapshot.
        with persistence.transactions.write(database) as tx:
            authority(tx,job['requester_id'],job['tenant_id'],active=True,lock=True)
            current = repo.get(tx,job['id'],lock=True)
            tenant_usage.require_service(tx,job['tenant_id'])
            at = now()
            rules.require_publish(current,job,at)
            final = artifacts.publish(name)
            rules.require_fence(repo.fenced(tx,job,at,dict(state='complete',artifact=final,count=count,size_bytes=size,
                    sha256=checksum.hexdigest(),lease_token=None,lease_until=None,error=None)))
            tenant_usage.finish_export(tx,job['tenant_id'],job['id'],completed=True)
        return True
    except Exception as error:
        # Never expose file paths, credentials, or arbitrary exception text.
        code = error.code if isinstance(error,DomainError) else 'AUDIT_EXPORT_BUILD_FAILED'
        with persistence.transactions.write(database) as tx:
            # Failure release needs no actor authority; tenant -> job -> receipt.
            persistence.tenants.lock_owner(tx,job['tenant_id'])
            if repo.fenced(tx,job,now(),dict(state='failed',error=code,lease_token=None,lease_until=None)):
                tenant_usage.finish_export(tx,job['tenant_id'],job['id'],completed=False)
        return False


def cleanup(database,artifacts):
    repo = persistence.tenant_audit_exports
    # Enumerate without retaining job locks while later acquiring tenant locks.
    with persistence.transactions.write(database) as tx:
        candidates=repo.expired(tx,now())
    cleaned=0
    for candidate in candidates:
        with persistence.transactions.write(database) as tx:
            repo.lock_quota(tx)
            persistence.tenants.lock_owner(tx,candidate['tenant_id'])
            job=repo.get(tx,candidate['id'],lock=True)
            if not job or job['state']=='expired' or job['expires_at']>now():continue
            artifacts.cleanup(job)
            repo.update(tx,job['id'],dict(state='expired',artifact=None,lease_token=None,lease_until=None))
            tenant_usage.finish_export(tx,job['tenant_id'],job['id'],completed=False)
            cleaned+=1
    return cleaned


def download(tx,user,tenant_id,ident,artifacts):
    job = owned(tx,user,tenant_id,ident)
    rules.require_unexpired(job,now())
    rules.require_complete(job)
    try: stream = artifacts.open(job['artifact'],job['size_bytes'])
    except (OSError,ValueError): rules.artifact_unavailable()
    return job, stream
