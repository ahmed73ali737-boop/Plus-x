"""Previewed full-price plan selection for the next original calendar boundary.

Uses the existing renewal command table, tenant lock and bounded worker. A future
intent never mutates current entitlements or invoices. No credit or proration.
"""
import hashlib
import json
import re

from app.application import tenant_billing as billing
from app.application import tenant_renewal as renewal
from app.application.billing_party import invoice_snapshot
from app.application.ports import persistence
from app.application.audit_service import write_audit
from app.domain.commercial_plans import plan_code, revision
from app.domain import recurring_renewal as calendar
from app.domain.errors import NotFound
from app.domain.values import new_id


def request(body, *, confirmation=False):
    allowed={'plan_code','version','revision','request_key','worker_consent','replace_id'}
    if confirmation:allowed|={'consent','preview_token'}
    billing.rules.check(isinstance(body,dict) and not set(body)-allowed,'PLAN_CHANGE_REQUEST_INVALID')
    worker=body.get('worker_consent',False)
    billing.rules.check(type(worker) is bool,'RENEWAL_WORKER_CONSENT_INVALID')
    replacing=body.get('replace_id')
    billing.rules.check(replacing is None or (isinstance(replacing,str) and 1<=len(replacing)<=64 and re.fullmatch(r'[A-Za-z0-9_-]+',replacing)),'PLAN_CHANGE_REPLACEMENT_INVALID')
    result={'plan_code':plan_code(body.get('plan_code')),'version':revision(body.get('version')),
            'revision':revision(body.get('revision')),'request_key':billing.rules.key(body.get('request_key')),
            'worker_consent':worker,'replace_id':replacing}
    billing.rules.check(result['version']>0,'PLAN_VERSION_NOT_FOUND',NotFound)
    if confirmation:
        billing.rules.check(body.get('consent') is True,'RENEWAL_CONSENT_REQUIRED')
        token=body.get('preview_token')
        billing.rules.check(isinstance(token,str) and len(token)==64,'PLAN_CHANGE_PREVIEW_REQUIRED')
        result.update(consent=True,preview_token=token)
    return result


def _quote(tx,user,tenant_id,data,ownership):
    fence=renewal._fence(tx,user,tenant_id,ownership)
    current=persistence.tenant_billing.get(tx,tenant_id)
    billing.rules.check(current is not None and current['revision']==data['revision'],'BILLING_REVISION_CONFLICT')
    at=billing.rules.instant(billing.now())
    billing.rules.check(current['status']=='active' and billing.rules.instant(current['period_start'])<=at<billing.rules.instant(current['period_end']),'PLAN_CHANGE_PERIOD_INACTIVE')
    billing.rules.check(not current.get('cancellation'),'BILLING_CANCELLATION_PENDING')
    target=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
    billing.rules.check(target is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    billing.rules.check((current['plan_code'],current['version'])!=(data['plan_code'],data['version']),'PLAN_CHANGE_TARGET_UNCHANGED')
    source=persistence.plan_catalog.version(tx,current['plan_code'],current['version'])
    billing.rules.check(source is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    interval=source['definition']['price']['interval']
    billing.rules.check(target['definition']['price']['interval']==interval,'PLAN_CHANGE_INTERVAL_MISMATCH')
    anchor=current.get('cycle_anchor',current['period_start'])
    index=current.get('cycle_index',0)+1
    billing.rules.check(current.get('cycle_interval',interval)==interval,'PLAN_CHANGE_ANCHOR_INVALID')
    start=calendar.boundary(anchor,interval,index)
    end=calendar.boundary(anchor,interval,index+1)
    billing.rules.check(start==current['period_end'],'PLAN_CHANGE_ANCHOR_INVALID')
    command={'plan_code':data['plan_code'],'version':data['version'],'revision':data['revision'],
             'request_key':data['request_key'],'period_start':start,'period_end':end}
    billing.rules.transition(current,'renew',command)
    billing.rules.access_deadline({**command,'access_policy':target['definition'].get('access_policy',{})})
    pending=renewal.repository.pending(tx,tenant_id)
    billing.rules.check((pending['id'] if pending else None)==data['replace_id'],'PLAN_CHANGE_PENDING_CHANGED')
    usage={r:persistence.tenant_billing.usage(tx,tenant_id,r) for r in ('users','sites','devices')}
    for resource,limit in target['definition']['limits'].items():
        billing.rules.check(limit is None or usage[resource]<=limit,'TENANT_QUOTA_EXCEEDED')
    pending_view=None if pending is None else {k:pending.get(k) for k in ('id','kind','status','request','fence','recurrence','due_at')}
    quote={'policy':'full_price_at_period_boundary','tenant_id':tenant_id,'request':data,
           'current_subscription':current,'subscriber_party':invoice_snapshot(tx,tenant_id),'target_plan':dict(target),'usage':usage,'price':target['definition']['price'],
           'credit_minor':0,'proration':False,'service_start':start,'period_end':end,
           'activation':'zero_price_at_boundary' if target['definition']['price']['amount_minor']==0 else 'manual_reconciliation_after_boundary',
           'replacing':pending_view,'command':command,'fence':fence,
           'period_context':{'cycle_anchor':anchor,'cycle_index':index,'cycle_interval':interval},
           'notice':'No change to current service; no provider charge; resource limits rechecked at execution.'}
    canonical=json.dumps(quote,sort_keys=True,separators=(',',':'))
    return {**quote,'preview_token':hashlib.sha256(canonical.encode()).hexdigest()}


def preview(tx,user,tenant_id,body):
    ownership=renewal._authority(tx,user,tenant_id)
    return _quote(tx,user,tenant_id,request(body),ownership)


def schedule(tx,user,tenant_id,body):
    ownership=renewal._authority(tx,user,tenant_id)
    fence=renewal._fence(tx,user,tenant_id,ownership)
    data=request(body,confirmation=True)
    existing=renewal.repository.by_key(tx,tenant_id,data['request_key'])
    if existing:
        billing.rules.check(existing.get('schedule_request')==data and existing['fence']==fence,'RENEWAL_IDEMPOTENCY_CONFLICT')
        return {'renewal':existing}
    quote=_quote(tx,user,tenant_id,{k:v for k,v in data.items() if k not in ('consent','preview_token')},ownership)
    billing.rules.check(quote['preview_token']==data['preview_token'],'PLAN_CHANGE_PREVIEW_STALE')
    ident=new_id()
    row=dict(id=ident,tenant_id=tenant_id,kind='plan_change',status='scheduled',request=quote['command'],
             schedule_request=data,fence=fence,worker_consent=data['worker_consent'],worker_attempts=[],recurrence=None,cycles=[],
             definition=quote['target_plan']['definition'],created_at=billing.now(),due_at=quote['service_start'],result=None,
             period_context=quote['period_context'],preview=quote,replaces=data['replace_id'])
    if data['replace_id']:
        old=renewal.repository.get(tx,tenant_id,data['replace_id'])
        renewal.repository.save(tx,{**old,'status':'cancelled','cancelled_at':billing.now(),'cancellation_reason':'plan_change_replaced','replaced_by':ident})
        write_audit(tx,user,None,'tenant_renewal_cancelled',{'tenant_id':tenant_id,'renewal_id':old['id']})
    renewal.repository.add(tx,row)
    write_audit(tx,user,None,'tenant_plan_change_scheduled',{'tenant_id':tenant_id,'renewal_id':ident,'plan_code':data['plan_code'],'revision':data['version']})
    return {'renewal':row}


def apply(tx,user,tenant_id,row):
    """Called within the renewal authority fence and tenant transaction."""
    context=row['period_context']
    billing.rules.check(invoice_snapshot(tx,tenant_id)==row['preview'].get('subscriber_party'),'PLAN_CHANGE_PARTY_CHANGED')
    billing.rules.check(row['request']['period_end']>billing.now(),'RENEWAL_PERIOD_EXPIRED')
    def validate(data,definition):
        billing.rules.check(definition==row['definition'],'PLAN_CHANGE_TERMS_CHANGED')
        billing.rules.check(data['period_start']==calendar.boundary(context['cycle_anchor'],context['cycle_interval'],context['cycle_index']) and data['period_end']==calendar.boundary(context['cycle_anchor'],context['cycle_interval'],context['cycle_index']+1),'PLAN_CHANGE_ANCHOR_INVALID')
    result=billing.mutate(tx,user,tenant_id,'renew',{**row['request'],'request_key':'scheduled-plan-change:'+row['id']},period_validator=validate,period_context=context)
    return {**row,'status':'applied','applied_at':billing.now(),'result':result}
