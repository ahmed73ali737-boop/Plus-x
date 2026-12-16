"""Transactional subscriptions and quota leases. All mutations share tenant lock."""
from app.application.tenant_notifications import billing_event
from app.application import tenant_billing_ports as ports
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain import tenant_billing as rules
from app.domain.tenants import require_active
from app.domain.errors import NotFound
from app.domain.values import now, new_id


def status(tx,user,tenant_id):
    from app.application.billing_party import require_reader
    tenant,permissions=require_reader(tx,user,tenant_id)
    return {**summary(tx,tenant_id,tenant),'billing_permissions':permissions}


def history(tx,user,tenant_id,after='',limit=25):
    from app.application.billing_party import require_reader
    require_reader(tx,user,tenant_id)
    rules.check(type(limit) is int and 1<=limit<=100,'BILLING_HISTORY_LIMIT_INVALID')
    rules.check(isinstance(after,str) and len(after)<=160,'BILLING_HISTORY_CURSOR_INVALID')
    rules.check(not any(ord(c)<32 or ord(c)==127 or 0xD800<=ord(c)<=0xDFFF for c in after),'BILLING_HISTORY_CURSOR_INVALID')
    from app.application.proration_preview import compare_history
    page = persistence.tenant_billing.history(tx,tenant_id,after,limit)
    return compare_history(tx, tenant_id, page)


def summary(tx,tenant_id,tenant):
    subscription=persistence.tenant_billing.get(tx,tenant_id)
    at=now()
    return {'subscription':subscription,'effective_status':rules.effective_status(subscription,at),'access':rules.access_view(subscription,at,tenant['state']=='active'),'metering':'contract' if subscription else 'unsubscribed_unmetered',
            'usage':{resource:persistence.tenant_billing.usage(tx,tenant_id,resource) for resource in ('users','sites','devices')},
            'invoices':persistence.tenant_billing.invoices(tx,tenant_id),'payments':ports.payments.capability}


def preview_change(tx,user,tenant_id,body):
    """Current full-price replacement quote; no credit, proration or payment."""
    import hashlib,json
    tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
    require_active(tenant)
    data=rules.fields('change',body)
    store=persistence.tenant_billing
    current=store.get(tx,tenant_id)
    rules.transition(current,'change',data)
    plan=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
    rules.check(plan is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    definition=plan['definition']
    rules.require_change_period(data,definition,current)
    rules.access_deadline({**data,'access_policy':definition.get('access_policy',{})})
    usage={resource:store.usage(tx,tenant_id,resource) for resource in ('users','sites','devices')}
    for resource,limit in definition['limits'].items():
        rules.check(limit is None or usage[resource]<=limit,'TENANT_QUOTA_EXCEEDED')
    at=now()
    if (current['status']=='active' and rules.instant(at)<rules.instant(current['period_start'])
        and rules.access_contract(current,at) is not None):
        rules.check(False,'BILLING_FUTURE_REPLACEMENT_CONFLICT')
    proposed={key:data[key] for key in ('plan_code','version','period_start','period_end')}
    proposed.update(revision=data['revision']+1,limits=definition['limits'],features=definition['features'],
                    status='active' if definition['price']['amount_minor']==0 else 'pending',
                    access_policy=definition.get('access_policy',{}))
    if proposed['status']=='pending' or rules.instant(at)<rules.instant(proposed['period_start']):
        previous=rules.previous_access(current,at)
        if previous is not None:proposed['previous_access']=previous
    from app.application.billing_party import invoice_snapshot
    quote={'subscriber_party':invoice_snapshot(tx,tenant_id),'policy':'full_price_replacement','tenant_id':tenant_id,'request':data,
           'current_subscription':current,'target_plan':plan,'usage':usage,
           'price':definition['price'],'credit_minor':0,'proration':False,
           'activation':'zero_price' if definition['price']['amount_minor']==0 else 'manual_reconciliation',
           'effective_status':rules.effective_status(proposed,at),
           'access':rules.access_view(proposed,at,True),'service_start':data['period_start'],
           'void_invoice_ids':[i['id'] for i in store.invoices(tx,tenant_id) if i['status']=='open']}
    # Include ownership and current counts; a stale quote cannot approve a changed command.
    ownership = persistence.tenants.lock_owner(tx, tenant_id)
    canonical = json.dumps({'quote': quote, 'owner': tenant, 'actor_id': user['id'],
                            'ownership_revision': ownership['revision'], 'owner_id': ownership['user_id']},
                           sort_keys=True, separators=(',', ':'), default=str)
    return {**quote,'preview_token':hashlib.sha256(canonical.encode()).hexdigest()}


def mutate(tx,user,tenant_id,action,body,*,period_validator=None,period_context=None):
    tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
    require_active(tenant)
    data=rules.fields(action,body)
    fingerprint={'action':action,**data}
    if body.get('preview_token') is not None:fingerprint['preview_token']=body['preview_token']
    store=persistence.tenant_billing
    receipt=store.receipt(tx,tenant_id,data['request_key'])
    if receipt:
        rules.check(receipt['request']==fingerprint,'BILLING_IDEMPOTENCY_CONFLICT')
        return receipt['response']
    if body.get('preview_token') is not None:
        rules.check(action=='change','BILLING_PREVIEW_ACTION_INVALID')
        quote=preview_change(tx,user,tenant_id,body)
        rules.check(body['preview_token']==quote['preview_token'],'BILLING_PREVIEW_STALE')
    current=store.get(tx,tenant_id)
    rules.transition(current,action,data)
    if action=='withdraw_cancel' or (action=='cancel' and data.get('timing')=='period_end'):
        from app.application.subscription_cancellation import edit
        return edit(tx,user,tenant_id,current,action,data,fingerprint)
    if action=='renew':
        rules.check(current['period_end']<=now(),'BILLING_RENEWAL_NOT_DUE')
    invoice=None
    if action=='cancel':
        subscription={**current,'status':'cancelled','revision':current['revision']+1}
        subscription.pop('previous_access',None)
        subscription.pop('cancellation',None)
        from app.application.subscription_cancellation import stop_renewals
        stop_renewals(tx,user,tenant_id)
    else:
        plan=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
        rules.check(plan is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
        definition=plan['definition']
        if period_validator:period_validator(data,definition)
        elif action=='change':rules.require_change_period(data,definition,current)
        else:rules.require_plan_period(data,definition)
        if current is None:
            store.seed_usage(tx,tenant_id)
        for resource,limit in definition['limits'].items():
            rules.check(limit is None or store.usage(tx,tenant_id,resource)<=limit,'TENANT_QUOTA_EXCEEDED')
        subscription={key:data[key] for key in ('plan_code','version','period_start','period_end')}
        context=period_context or ({key:current[key] for key in ('cycle_anchor','cycle_index','cycle_interval')} if action=='change' and current and 'cycle_anchor' in current else {})
        subscription.update(context)
        if 'access_policy' in definition:subscription['access_policy']=dict(definition['access_policy'])
        rules.access_deadline(subscription)  # Reject unrepresentable grace end before any write.
        subscription.update(revision=data['revision']+1,limits=definition['limits'],features=definition['features'],
                            status='active' if definition['price']['amount_minor']==0 else 'pending')
        if (current and current['status']=='active' and rules.instant(now())<rules.instant(current['period_start'])
            and rules.access_contract(current,now()) is not None):
            # A single flattened predecessor cannot retain both activated periods.
            rules.check(False,'BILLING_FUTURE_REPLACEMENT_CONFLICT')
        if subscription['status']=='pending' or rules.instant(now())<rules.instant(subscription['period_start']):
            previous=rules.previous_access(current,now())
            if previous is not None:subscription['previous_access']=previous
        invoice=dict(id=new_id(),tenant_id=tenant_id,subscription_revision=subscription['revision'],
                     plan_code=data['plan_code'],plan_version=data['version'],
                     period_start=data['period_start'],period_end=data['period_end'],
                     **definition['price'],status='settled' if definition['price']['amount_minor']==0 else 'open',
                     created_at=now(),settlement='zero_price' if definition['price']['amount_minor']==0 else None)
        invoice.update(context)
        from app.application.billing_party import invoice_snapshot
        party=invoice_snapshot(tx,tenant_id)
        if party is not None:
            invoice['subscriber_party']=party
            subscription['subscriber_party']=party
        subscription['invoice_id']=invoice['id']
    # Superseded or cancelled pending invoices cannot later activate a contract.
    for previous in store.invoices(tx,tenant_id):
        if previous['status']=='open':
            from app.application.payment_evidence import void_pending
            void_pending(tx,user,tenant_id,previous['id'])
            store.save_invoice(tx,{**previous,'status':'void'})
    if invoice:
        store.save_invoice(tx,invoice)
    store.save(tx,tenant_id,subscription)
    response={'subscription':subscription,'invoice':invoice}
    store.add_receipt(tx,tenant_id,data['request_key'],{'request':fingerprint,'response':response})
    write_audit(tx,user,None,'tenant_subscription_'+action,{'tenant_id':tenant_id,'revision':subscription['revision']})
    billing_event(tx,tenant_id,user['id'],f"subscription:{subscription['revision']}",'billing_'+action)
    return response


def reconcile(tx,actor,tenant_id,invoice_id,body):
    """Platform-attested manual settlement; never presented as provider verification."""
    from app.application.payment_evidence import scope
    scope(tx,actor,tenant_id,platform=True)
    request_key=rules.key(body.get('request_key'))
    reference=rules.key(body.get('reference'))
    rules.check(type(body.get('amount_minor')) is int,'BILLING_AMOUNT_INVALID')
    fingerprint={'action':'manual_reconciliation','invoice_id':invoice_id,'reference':reference,
                 'amount_minor':body['amount_minor'],'currency':body.get('currency')}
    store=persistence.tenant_billing
    receipt=store.receipt(tx,tenant_id,'manual:'+request_key)
    if receipt:
        rules.check(receipt['request']==fingerprint,'BILLING_IDEMPOTENCY_CONFLICT')
        return receipt['response']
    invoice=store.invoice(tx,tenant_id,invoice_id)
    rules.check(invoice is not None,'INVOICE_NOT_FOUND',NotFound)
    rules.check(invoice['status']=='open','INVOICE_NOT_OPEN')
    rules.check(invoice['amount_minor']==body['amount_minor'] and invoice['currency']==body.get('currency'),'PAYMENT_AMOUNT_MISMATCH')
    current=store.get(tx,tenant_id)
    rules.check(current and current['status']=='pending' and current['invoice_id']==invoice_id,'BILLING_STATE_CONFLICT')
    for resource,limit in current['limits'].items():
        rules.check(limit is None or store.usage(tx,tenant_id,resource)<=limit,'TENANT_QUOTA_EXCEEDED')
    rules.check(not store.evidence_page(tx,tenant_id,pending=True,invoice=invoice_id),'EVIDENCE_PENDING')
    rules.check(store.claim_manual_ref(tx,tenant_id,invoice_id,reference),'PAYMENT_REFERENCE_ALREADY_USED')
    rules.check(store.claim_settlement(tx,reference,invoice_id),'PAYMENT_REFERENCE_ALREADY_USED')
    invoice={**invoice,'status':'settled','settlement':'manual_platform_attestation','reference':reference,'settled_at':now()}
    current={**current,'status':'active','revision':current['revision']+1}
    store.save_invoice(tx,invoice)
    store.save(tx,tenant_id,current)
    response={'subscription':current,'invoice':invoice}
    store.add_receipt(tx,tenant_id,'manual:'+request_key,{'request':fingerprint,'response':response})
    write_audit(tx,actor,None,'tenant_invoice_manually_reconciled',
                {'tenant_id':tenant_id,'invoice_id':invoice_id,'reference':reference,'amount_minor':invoice['amount_minor'],'currency':invoice['currency']})
    billing_event(tx,tenant_id,actor['id'],'reconciliation:'+invoice_id,'billing_reconciled')
    return response


def reserve(tx,tenant_id,resource,key):
    """Call after authorization, in the SAME transaction as actual creation.

    Unsubscribed legacy tenants are unmetered. Their existing resources are
    baselined at enrollment. Rollback rolls back both ledger and creation.
    """
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    rules.check(ownership is not None,'TENANT_NOT_FOUND',NotFound)
    require_active(ownership)
    rules.key(key)
    rules.check(resource in ('users','sites','devices'),'QUOTA_RESOURCE_INVALID')
    store=persistence.tenant_billing
    subscription=store.get(tx,tenant_id)
    if subscription is None:
        from app.application.unsubscribed_policy import require_new
        require_new(tx,tenant_id,resource)
        return
    if store.reserved(tx,tenant_id,resource,key):
        return
    rules.require_capacity(subscription,resource,store.usage(tx,tenant_id,resource),now())
    store.reserve(tx,tenant_id,resource,key)


def release(tx,tenant_id,resource,key):
    """Call in the same authorized transaction as deletion; repeat-safe."""
    persistence.tenants.lock_owner(tx,tenant_id)
    rules.check(resource in ('users','sites','devices'),'QUOTA_RESOURCE_INVALID')
    persistence.tenant_billing.release(tx,tenant_id,resource,rules.key(key))


def baseline(tx,tenant_id):
    """After an explicit inventory cutover, atomically account existing resources."""
    rules.check(persistence.tenants.lock_owner(tx,tenant_id) is not None,'TENANT_NOT_FOUND',NotFound)
    store=persistence.tenant_billing
    store.seed_usage(tx,tenant_id)
    subscription=store.get(tx,tenant_id)
    if subscription:
        for resource,limit in rules.capacity_limits(subscription,now()).items():
            rules.check(limit is None or store.usage(tx,tenant_id,resource)<=limit,'TENANT_QUOTA_EXCEEDED')


def require_feature(tx,tenant_id,feature):
    """Gate new capability use, preserving historical reads and revocations."""
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    rules.check(ownership is not None,'TENANT_NOT_FOUND',NotFound)
    require_active(ownership)
    rules.require_feature(persistence.tenant_billing.get(tx,tenant_id),feature,now())


def lock_resource_tenant(tx,kind,resource_id):
    """Acquire tenant before invitation policy/import locks, including RSVP declines."""
    from app.application.access import resource_tenant
    tenant_id=resource_tenant(tx,kind,resource_id)
    if tenant_id is not None:
        persistence.tenants.lock_owner(tx,tenant_id)
    return tenant_id


def require_resource_feature(tx,kind,resource_id,feature):
    from app.application.access import resource_tenant
    tenant_id=resource_tenant(tx,kind,resource_id)
    if tenant_id is not None:
        require_feature(tx,tenant_id,feature)
