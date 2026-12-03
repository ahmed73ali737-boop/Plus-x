"""Operational safety bounds for durable private audit snapshots."""
import re
from app.domain.errors import fail, Conflict
from app.domain.tenant_audit import filters

DEFAULT_TTL = 86400
MAX_BYTES = 10 * 1024 ** 3  # 10 GiB per artifact, not an unlimited export claim
MAX_ROWS = 10_000_000
MAX_JOBS = 4  # retained jobs per tenant (also reserves disk budget)
MAX_GLOBAL_JOBS = 32
MAX_ATTEMPTS = 5
LEASE_SECONDS = 120
PAGE_SIZE = 250


def request_fields(body):
    key = body.get('request_key')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', key):
        fail('AUDIT_EXPORT_REQUEST_KEY_INVALID')
    action, actor = body.get('action'), body.get('actor_id')
    filters(action, None, None)
    if actor is not None and (not isinstance(actor, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', actor)):
        fail('AUDIT_EXPORT_ACTOR_INVALID')
    ttl = body.get('ttl_seconds', DEFAULT_TTL)
    if type(ttl) is not int or not 3600 <= ttl <= 604800:
        fail('AUDIT_EXPORT_TTL_INVALID')
    return key, {k:v for k,v in [('action',action),('actor_id',actor)] if v is not None}, ttl


def bounded(size, count):
    if size > MAX_BYTES or count > MAX_ROWS:
        fail('AUDIT_EXPORT_SAFETY_LIMIT', Conflict)


def view(row, at):
    result = {k:row[k] for k in ('id','tenant_id','state','created_at','expires_at','attempt','count','size_bytes','sha256','error','filters')}
    if row['expires_at'] <= at:
        result['state'] = 'expired'
    return result


def require_account(user):
    from app.domain.errors import Forbidden
    if not user or not user['active']: fail('AUDIT_EXPORT_ACCOUNT_UNAVAILABLE',Forbidden)
    return user


def require_job(job,tenant_id):
    from app.domain.errors import NotFound
    if not job or job['tenant_id'] != tenant_id: fail('AUDIT_EXPORT_NOT_FOUND',NotFound)
    return job


def require_same(previous,filters,ttl):
    if previous['filters'] != filters or previous['ttl_seconds'] != ttl:
        fail('AUDIT_EXPORT_REQUEST_CONFLICT',Conflict)


def require_capacity(tenant_count,global_count):
    from app.domain.errors import RateLimited
    if tenant_count >= MAX_JOBS or global_count >= MAX_GLOBAL_JOBS: fail('AUDIT_EXPORT_QUOTA',RateLimited)


def require_unexpired(job,at):
    from app.domain.errors import Gone
    if job['expires_at'] <= at: fail('AUDIT_EXPORT_EXPIRED',Gone)


def transition(job,user_id,operation):
    if operation == 'cancel':
        if job['state'] not in ('queued','running','cancelled'): fail('AUDIT_EXPORT_STATE_CONFLICT',Conflict)
        return dict(state='cancelled',lease_token=None,lease_until=None)
    if job['state'] == 'queued': return {}
    if job['state'] not in ('failed','cancelled') or job['attempt'] >= MAX_ATTEMPTS:
        fail('AUDIT_EXPORT_RETRY_UNAVAILABLE',Conflict)
    if job['requester_id'] != user_id: fail('AUDIT_EXPORT_REQUESTER_CHANGED',Conflict)
    return dict(state='queued',error=None,lease_token=None,lease_until=None)


def require_fence(ok):
    if not ok: fail('AUDIT_EXPORT_LEASE_LOST',Conflict)


def require_publish(current,job,at):
    require_fence(current and current['state']=='running' and current['lease_token']==job['lease_token']
                  and current['attempt']==job['attempt'] and current['lease_until']>at and current['expires_at']>at)


def require_complete(job):
    if job['state'] != 'complete': fail('AUDIT_EXPORT_NOT_COMPLETE',Conflict)


def artifact_unavailable():
    from app.domain.errors import Gone
    fail('AUDIT_EXPORT_ARTIFACT_UNAVAILABLE',Gone)
