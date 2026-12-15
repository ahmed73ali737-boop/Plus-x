"""Owner-selected contract cutoff; no refund, settlement, resource deletion or scheduler daemon."""
from app.application import tenant_billing as billing
from app.application.ports import persistence
from app.application.audit_service import write_audit
from app.application.tenant_notifications import billing_event
from app.domain import tenant_billing as rules


def stop_renewals(tx,user,tenant_id):
    from app.application import tenant_renewal
    store=tenant_renewal.repository
    if store is None:return
    row=store.pending(tx,tenant_id)
    if row:
        store.save(tx,{**row,'status':'cancelled','cancelled_at':billing.now(),'cancellation_reason':'subscription_cancelled'})
        write_audit(tx,user,None,'tenant_renewal_cancelled',{'tenant_id':tenant_id,'renewal_id':row['id']})


def edit(tx,user,tenant_id,current,action,data,fingerprint):
    """Called only after owner/tenant/revision checks under the tenant lock."""
    at=billing.now();store=persistence.tenant_billing
    if action=='withdraw_cancel':
        cancellation=current.get('cancellation')
        rules.check(cancellation is not None and current['status']=='active','BILLING_CANCELLATION_NOT_SCHEDULED')
        rules.check(rules.instant(at)<rules.instant(cancellation['effective_at']),'BILLING_CANCELLATION_ALREADY_EFFECTIVE')
        result={**current,'revision':current['revision']+1}
        result.pop('cancellation')
        kind='cancellation_withdrawn'
    else:
        rules.check(current['status']=='active' and rules.instant(current['period_start'])<=rules.instant(at)<rules.instant(current['period_end']),'BILLING_CANCELLATION_PERIOD_INACTIVE')
        rules.check(not current.get('cancellation'),'BILLING_CANCELLATION_PENDING')
        result={**current,'revision':current['revision']+1,'cancellation':{
            'status':'scheduled','effective_at':current['period_end'],'requested_at':at,
            'requested_by':user['id'],'request_key':data['request_key']}}
        stop_renewals(tx,user,tenant_id)
        kind='cancellation_scheduled'
    store.save(tx,tenant_id,result)
    response={'subscription':result,'invoice':None}
    store.add_receipt(tx,tenant_id,data['request_key'],{'request':fingerprint,'response':response})
    write_audit(tx,user,None,'tenant_subscription_'+kind,{'tenant_id':tenant_id,'revision':result['revision']})
    billing_event(tx,tenant_id,user['id'],'subscription:'+str(result['revision']),'billing_'+kind)
    return response


def run_batch(engine,*,limit=25,after='',dry_run=True):
    """Materialize already-effective contract terms, one transaction per tenant.

    The cutoff applies to authorization independently of worker availability.
    Ownership changes do not erase an existing contract term. No user privilege
    is delegated: this pass changes neither invoices nor financial obligations.
    """
    from app.domain.errors import DomainError
    rules.check(type(limit) is int and 1<=limit<=100,'RENEWAL_WORKER_LIMIT_INVALID')
    rules.check(type(dry_run) is bool,'RENEWAL_WORKER_MODE_INVALID')
    rules.check(isinstance(after,str) and len(after)<=64,'BILLING_CANCELLATION_CURSOR_INVALID')
    store=persistence.tenant_billing
    with engine.begin() as tx:ids=store.cancellation_candidates(tx,after,limit+1)
    more=len(ids)>limit
    ids=ids[:limit]
    output={'checked':0,'applied':0,'errors':0,'dry_run':dry_run,'next_after':ids[-1] if more else None,'outcomes':[]}
    for tenant_id in ids:
        try:
            with engine.begin() as tx:
                persistence.tenants.lock_owner(tx,tenant_id)
                current=store.get(tx,tenant_id);output['checked']+=1
                cancellation=current.get('cancellation') if current else None
                if not cancellation or cancellation['effective_at']>billing.now():continue
                rules.check(current['status']=='active','BILLING_STATE_CONFLICT')
                result={**current,'status':'cancelled','revision':current['revision']+1,'cancelled_at':cancellation['effective_at']}
                result.pop('cancellation');result.pop('previous_access',None)
                if not dry_run:
                    from hashlib import sha256
                    key='cancel-effective:'+sha256(cancellation['request_key'].encode()).hexdigest()*2
                    # Prefix preserves unique receipt identity, independently of invoice/history.
                    store.save(tx,tenant_id,result)
                    store.add_receipt(tx,tenant_id,key,{'request':{'action':'cancel_effective','effective_at':cancellation['effective_at'],'source_request_key':cancellation['request_key']},'response':{'subscription':result,'invoice':None}})
                    write_audit(tx,None,None,'tenant_subscription_cancel_effective',{'tenant_id':tenant_id,'revision':result['revision']})
                    billing_event(tx,tenant_id,cancellation['requested_by'],'subscription:'+str(result['revision']),'billing_cancel')
            output['applied']+=1
            outcome = {'tenant_id': tenant_id, 'status': 'would_apply' if dry_run else 'applied'}
            if not dry_run:
                outcome['receipt_hash'] = sha256(key.encode()).hexdigest()
            output['outcomes'].append(outcome)
        except DomainError as exc:
            output['errors']+=1;output['outcomes'].append({'tenant_id':tenant_id,'code':exc.code})
        except Exception:
            output['errors']+=1
            output['outcomes'].append({'tenant_id':tenant_id,'code':'CANCELLATION_STORAGE_FAILED'})
    return output
