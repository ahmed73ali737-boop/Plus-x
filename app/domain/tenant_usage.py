"""Opt-in operational usage policy; not a price or a financial charge."""
import hashlib
import json
from app.domain.tenant_billing import check

LEGACY_METRICS = ('chat_messages', 'export_jobs', 'storage_bytes')
METRICS = (*LEGACY_METRICS, 'export_bytes')
STORAGE_SCOPES = ('chat_files-v1', 'registered-v2')
MAX_LIMIT = 2**53 - 1


def policy(value):
    check(isinstance(value, dict) and {'enabled','limits'} <= set(value)
          and not set(value)-{'enabled','limits','storage_scope'}, 'PLAN_USAGE_POLICY_INVALID')
    check(type(value['enabled']) is bool, 'PLAN_USAGE_POLICY_INVALID')
    limits=value['limits']
    check(isinstance(limits,dict) and set(LEGACY_METRICS) <= set(limits)
          and not set(limits)-set(METRICS), 'PLAN_USAGE_POLICY_INVALID')
    check(all(v is None or type(v) is int and 0<=v<=MAX_LIMIT for v in limits.values()), 'PLAN_USAGE_LIMIT_INVALID')
    result={'enabled':value['enabled'],'limits':dict(limits)}
    if 'storage_scope' in value:
        check(value['storage_scope'] in STORAGE_SCOPES, 'PLAN_STORAGE_SCOPE_INVALID')
        result['storage_scope']=value['storage_scope']
    # Do not add defaults to historical definitions: their immutable snapshots,
    # hashes, and denominator remain exactly as published.
    return result


def storage_scope(value):
    return (value or {}).get('storage_scope','chat_files-v1')


def metered(value,metric):
    return bool(value and value.get('enabled') and metric in value['limits'])


def period(contract):
    # Same-period plan changes share counters. Renewal gets a distinct period;
    # previous-contract grace retains its original bucket rather than sliding UTC dates.
    return hashlib.sha256(json.dumps([contract['period_start'],contract['period_end']],separators=(',',':')).encode()).hexdigest()


def operation(value):
    return hashlib.sha256(value.encode()).hexdigest()


def capacity(metric,used,amount,limit):
    check(metric in METRICS and type(amount) is int and 0<amount<=MAX_LIMIT, 'USAGE_AMOUNT_INVALID')
    check(limit is None or used+amount<=limit, 'TENANT_USAGE_'+metric.upper()+'_EXCEEDED')


def daily_limit(rows, policy):
    count = sum(row['bytes_admitted'] for row in rows)
    cap = policy['values']['daily_bytes'] if policy else None
    return dict(admitted=count, limit=cap, revision=policy['revision'] if policy else None,
                remaining=max(0,cap-count) if policy else None)


def download_proof(ident, uid, joined_at, challenge):
    return hashlib.sha256(json.dumps([ident,uid,joined_at,challenge],separators=(',',':')).encode()).hexdigest()


def verify_download(row, ident, uid, joined_at, challenge, at):
    import hmac
    from app.domain.tenant_billing import instant
    check(row and instant(at) < instant(row['expires_at']) and
          hmac.compare_digest(row['proof'],download_proof(ident,uid,joined_at,challenge)),
          'DOWNLOAD_RECEIPT_UNAVAILABLE')


def require_download_capacity(quota, size):
    check(size <= quota['remaining'], 'DOWNLOAD_DAILY_LIMIT')


def category_limits(inventory, policy):
    if not policy:
        return None
    rows = {}
    for category, limit in policy['values'].items():
        used = inventory[category]
        if category == 'audit_exports':
            used += inventory['export_reservations']
        rows[category] = dict(used=used, limit=limit, remaining=max(0,limit-used), over_limit=used>limit)
    return dict(revision=policy['revision'], categories=rows)


def require_category_capacity(inventory, policy, category, growth):
    summary = category_limits(inventory, policy)
    if summary:
        row = summary['categories'][category]
        check(row['used'] + growth <= row['limit'], 'STORAGE_CATEGORY_LIMIT')


def utilization(metered, allowance_available, cap, known):
    over_limit = cap is not None and known > cap
    if not metered:
        return ('unmetered', None, over_limit)
    if not allowance_available:
        return ('inactive', None, over_limit)
    if cap is None:
        return ('unlimited', None, over_limit)
    if over_limit:
        return ('over_limit', 100 if cap == 0 else min(999, (known * 100) // cap), True)
    if known == cap:
        return ('exhausted', 100, False)
    if cap > 0 and known * 5 >= cap * 4:
        return ('near_limit', (known * 100) // cap, False)
    return ('ok', 0 if cap == 0 else (known * 100) // cap, False)
