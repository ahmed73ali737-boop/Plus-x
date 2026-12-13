"""Opt-in operational usage policy; not a price or a financial charge."""
import hashlib
import json
from app.domain.tenant_billing import check

METRICS = ('chat_messages', 'export_jobs', 'storage_bytes')
MAX_LIMIT = 2**53 - 1


def policy(value):
    check(isinstance(value, dict) and set(value)=={'enabled','limits'}, 'PLAN_USAGE_POLICY_INVALID')
    check(type(value['enabled']) is bool, 'PLAN_USAGE_POLICY_INVALID')
    limits=value['limits']
    check(isinstance(limits,dict) and set(limits)==set(METRICS), 'PLAN_USAGE_POLICY_INVALID')
    check(all(v is None or type(v) is int and 0<=v<=MAX_LIMIT for v in limits.values()), 'PLAN_USAGE_LIMIT_INVALID')
    return {'enabled':value['enabled'],'limits':dict(limits)}


def period(contract):
    # Same-period plan changes share counters. Renewal gets a distinct period;
    # previous-contract grace retains its original bucket rather than sliding UTC dates.
    return hashlib.sha256(json.dumps([contract['period_start'],contract['period_end']],separators=(',',':')).encode()).hexdigest()


def operation(value):
    return hashlib.sha256(value.encode()).hexdigest()


def capacity(metric,used,amount,limit):
    check(metric in METRICS and type(amount) is int and 0<amount<=MAX_LIMIT, 'USAGE_AMOUNT_INVALID')
    check(limit is None or used+amount<=limit, 'TENANT_USAGE_'+metric.upper()+'_EXCEEDED')
