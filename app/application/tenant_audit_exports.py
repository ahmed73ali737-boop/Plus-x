"""Durable jobs orchestrated through repository and private-artifact ports."""
from datetime import datetime, timedelta
import hashlib
import json
import os
from uuid import uuid4

from app.application.ports import persistence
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


def authority(tx, user_id, tenant_id, active=False, lock=False):
    if lock:
        persistence.tenants.lock_owner(tx,tenant_id)
    user = persistence.identity.user(tx,user_id,for_update=lock)
    rules.require_account(user)
    tenant = require_tenant_owner(tx,user,tenant_id,lock=lock)
    if active: tenant_rules.require_active(tenant)
    return user


def owned(tx, user, tenant_id, ident, lock=False):
    authority(tx,user['id'],tenant_id)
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
    repo.update(tx,ident,changes)
    return rules.view({**job,**changes},now())


def claim(database):
    repo = persistence.tenant_audit_exports
    with persistence.transactions.write(database) as tx:
        at = now()
        job = repo.candidate(tx,at)
        if not job: return None
        try: authority(tx,job['requester_id'],job['tenant_id'],active=True,lock=True)
        except DomainError:
            repo.update(tx,job['id'],dict(state='failed',error='AUDIT_EXPORT_AUTHORITY_CHANGED',lease_token=None,lease_until=None))
            return None
        if job['attempt'] >= rules.MAX_ATTEMPTS:
            repo.update(tx,job['id'],dict(state='failed',error='AUDIT_EXPORT_ATTEMPTS_EXHAUSTED',lease_token=None,lease_until=None))
            return None
        changes = dict(state='running',attempt=job['attempt']+1,lease_token=uuid4().hex,
                       lease_until=later(at,rules.LEASE_SECONDS),error=None)
        repo.update(tx,job['id'],changes)
        return {**job,**changes}


def renew(database,job):
    with persistence.transactions.write(database) as tx:
        authority(tx,job['requester_id'],job['tenant_id'],active=True)
        at = now()
        rules.require_fence(persistence.tenant_audit_exports.fenced(tx,job,at,dict(lease_until=later(at,rules.LEASE_SECONDS))))


def build(database, artifacts, job, *, heartbeat=True):
    """One REPEATABLE READ snapshot; retries restart a fresh snapshot, never append."""
    repo = persistence.tenant_audit_exports
    try:
        # Create under the job row lock: expiry cleanup cannot finish and then
        # have a delayed stale worker recreate an untracked orphan afterwards.
        with persistence.transactions.write(database) as tx:
            current = repo.get(tx,job['id'],lock=True)
            rules.require_publish(current,job,now())
            authority(tx,job['requester_id'],job['tenant_id'],active=True)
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
            current = repo.get(tx,job['id'],lock=True)
            authority(tx,job['requester_id'],job['tenant_id'],active=True,lock=True)
            at = now()
            rules.require_publish(current,job,at)
            final = artifacts.publish(name)
            rules.require_fence(repo.fenced(tx,job,at,dict(state='complete',artifact=final,count=count,size_bytes=size,
                    sha256=checksum.hexdigest(),lease_token=None,lease_until=None,error=None)))
        return True
    except Exception as error:
        # Never expose file paths, credentials, or arbitrary exception text.
        code = error.code if isinstance(error,DomainError) else 'AUDIT_EXPORT_BUILD_FAILED'
        with persistence.transactions.write(database) as tx:
            repo.fenced(tx,job,now(),dict(state='failed',error=code,lease_token=None,lease_until=None))
        return False


def cleanup(database,artifacts):
    with persistence.transactions.write(database) as tx:
        repo = persistence.tenant_audit_exports
        repo.lock_quota(tx)
        rows = repo.expired(tx,now())
        for job in rows:
            artifacts.cleanup(job)
            repo.update(tx,job['id'],dict(state='expired',artifact=None,lease_token=None,lease_until=None))
        return len(rows)


def download(tx,user,tenant_id,ident,artifacts):
    job = owned(tx,user,tenant_id,ident)
    rules.require_unexpired(job,now())
    rules.require_complete(job)
    try: stream = artifacts.open(job['artifact'],job['size_bytes'])
    except (OSError,ValueError): rules.artifact_unavailable()
    return job, stream
