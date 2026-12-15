"""Explicit single renewal or finite owner-consented anchored renewal series.

Bounded worker execution has separate consent; no provider action or settlement.
All reads of fences and mutations occur under the existing tenant lock.
"""
from hashlib import sha256
from app.application import tenant_billing as billing
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain.tenant_billing import check
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.errors import NotFound
from app.domain.values import new_id
from app.domain import recurring_renewal as series

repository=None  # Bound by the API composition installer; replaceable in tests.


def _authority(tx,user,tenant_id):
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    require_tenant_owner(tx,user,tenant_id)
    return ownership


def _fence(tx,user,tenant_id,ownership):
    closure=persistence.tenant_closure.get(tx,tenant_id)
    require_active(ownership)
    require_open(closure)
    return dict(owner_id=user['id'],owner_revision=ownership['revision'],state_revision=ownership['state_revision'],
                membership_stamp=persistence.tenants.membership_stamp(tx,tenant_id,user['id']),
                closure_revision=closure['revision'] if closure else 0)


def status(tx,user,tenant_id):
    _authority(tx,user,tenant_id)
    observed = billing.now()
    rows = [{**row, 'progress': series.progress(row, observed)} for row in repository.list(tx, tenant_id)]
    return {'renewals':rows,'observed_at':observed,'application':'explicit_or_single_worker_consent'}


def schedule(tx,user,tenant_id,body):
    ownership=_authority(tx,user,tenant_id)
    fence=_fence(tx,user,tenant_id,ownership)
    check(body.get('consent') is True,'RENEWAL_CONSENT_REQUIRED')
    worker=body.get('worker_consent',False)
    check(type(worker) is bool,'RENEWAL_WORKER_CONSENT_INVALID')
    data=billing.rules.fields('renew',body)
    plan=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
    check(plan is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    recurrence=series.configuration(body.get('recurrence'),data,plan['definition'])
    check(recurrence is None or worker,'RENEWAL_SERIES_WORKER_CONSENT_REQUIRED')
    existing=repository.by_key(tx,tenant_id,data['request_key'])
    if existing:
        check(existing.get('kind')!='plan_change' and existing['request']==data and existing['fence']==fence and existing.get('worker_consent',False)==worker and ({k:v for k,v in existing.get('recurrence',{}).items() if k not in ('anchor','start_index')} if existing.get('recurrence') else None)==recurrence,'RENEWAL_IDEMPOTENCY_CONFLICT')
        return {'renewal':existing}
    current=persistence.tenant_billing.get(tx,tenant_id)
    billing.rules.transition(current,'renew',data)
    plan=persistence.plan_catalog.version(tx,data['plan_code'],data['version'])
    check(plan is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    if recurrence:
        recurrence={**recurrence,'anchor':current.get('cycle_anchor',current['period_start']),'start_index':current.get('cycle_index',0)+1}
        interval=plan['definition']['price']['interval']
        check(data['period_start']==current['period_end']==series.boundary(recurrence['anchor'],interval,recurrence['start_index']),'RENEWAL_SERIES_ANCHOR_MISMATCH')
        check(data['period_end']==series.boundary(recurrence['anchor'],interval,recurrence['start_index']+1),'RENEWAL_SERIES_PERIOD_CHANGED')
        series.boundary(recurrence['anchor'],interval,recurrence['cycles']+recurrence['start_index'])
    else:
        billing.rules.require_plan_period(data,plan['definition'])
    billing.rules.access_deadline({**data,'access_policy':plan['definition'].get('access_policy',{})})
    check(repository.pending(tx,tenant_id) is None,'RENEWAL_ALREADY_SCHEDULED')
    check(data['period_start']>billing.now(),'RENEWAL_START_NOT_FUTURE')
    row=dict(id=new_id(),tenant_id=tenant_id,status='scheduled',request=data,fence=fence,
             worker_consent=worker,worker_attempts=[],recurrence=recurrence,cycles=[],definition=plan['definition'],created_at=billing.now(),due_at=data['period_start'],result=None)
    repository.add(tx,row)
    write_audit(tx,user,None,'tenant_renewal_scheduled',{'tenant_id':tenant_id,'renewal_id':row['id']})
    return {'renewal':row}


def cancel(tx,user,tenant_id,ident):
    _authority(tx,user,tenant_id)
    row=repository.get(tx,tenant_id,ident)
    check(row is not None,'RENEWAL_NOT_FOUND',NotFound)
    if row['status']=='cancelled':
        return {'renewal':row}
    check(row['status']=='scheduled','RENEWAL_STATE_CONFLICT')
    row={**row,'status':'cancelled','cancelled_at':billing.now()}
    repository.save(tx,row)
    write_audit(tx,user,None,'tenant_renewal_cancelled',{'tenant_id':tenant_id,'renewal_id':ident})
    return {'renewal':row}


def apply(tx,user,tenant_id,ident,*,store=None):
    store=store or repository
    ownership=_authority(tx,user,tenant_id)
    row=store.get(tx,tenant_id,ident)
    check(row is not None,'RENEWAL_NOT_FOUND',NotFound)
    fence=_fence(tx,user,tenant_id,ownership)
    check(row['fence']==fence,'RENEWAL_AUTHORITY_CHANGED')
    if row['status']=='applied':
        return {'renewal':row}
    check(row['status']=='scheduled','RENEWAL_STATE_CONFLICT')
    check(row['due_at']<=billing.now(),'RENEWAL_NOT_DUE')
    current=persistence.tenant_billing.get(tx,tenant_id)
    recurrence=row.get('recurrence')
    if row.get('kind')=='plan_change':
        from app.application.scheduled_plan_change import apply as apply_change
        row=apply_change(tx,user,tenant_id,row)
    elif recurrence:
        cycles=list(row.get('cycles',[]));index=len(cycles)
        if cycles:
            issued=[c for c in cycles if c['status']=='applied']
            if issued:
                previous=issued[-1]['result']['subscription']
                check(current['status']=='active' and current['invoice_id']==previous['invoice_id'] and current['plan_code']==previous['plan_code'] and current['version']==previous['version'] and current['period_end']==previous['period_end'] and current['revision']==previous['revision']+(1 if previous['status']=='pending' else 0),'RENEWAL_SERIES_CONTRACT_CHANGED')
            else:
                billing.rules.transition(current,'renew',row['request'])
        else:
            billing.rules.transition(current,'renew',row['request'])
        # Skipped periods consume the finite consent but never create back-bills.
        while index<recurrence['cycles']:
            data=series.command(row,index,current['revision'])
            if data['period_end']>billing.now():break
            check(recurrence['late_policy']=='skip_expired','RENEWAL_PERIOD_EXPIRED')
            cycles.append({'index':index,'status':'skipped_expired','period_start':data['period_start'],'period_end':data['period_end'],'at':billing.now()});index+=1
        if index==recurrence['cycles']:
            row={**row,'status':'applied','cycles':cycles,'completed_at':billing.now()}
        else:
            check(data['period_start']<=billing.now(),'RENEWAL_NOT_DUE')
            spent=sum(c['result']['invoice']['amount_minor'] for c in cycles if c['status']=='applied')
            check(spent+row['definition']['price']['amount_minor']<=recurrence['amount_cap_minor'],'RENEWAL_SERIES_CAP_EXCEEDED')
            result=billing.mutate(tx,user,tenant_id,'renew',{**data,'request_key':'series-renewal:'+ident+':'+str(index)},period_validator=lambda data,definition:series.validate_period(row,index,data,definition),period_context={'cycle_anchor':row['recurrence']['anchor'],'cycle_index':row['recurrence']['start_index']+index,'cycle_interval':row['definition']['price']['interval']})
            cycles.append({'index':index,'status':'applied','result':result,'at':billing.now()})
            complete=len(cycles)==recurrence['cycles']
            row={**row,'cycles':cycles,'status':'applied' if complete else 'scheduled','result':result,'applied_at':billing.now(),
                 'due_at':series.boundary(row['recurrence']['anchor'],row['definition']['price']['interval'],len(cycles)+row['recurrence']['start_index'])}
    else:
        billing.rules.transition(current,'renew',row['request'])
        result=billing.mutate(tx,user,tenant_id,'renew',{**row['request'],'request_key':'scheduled-renewal:'+ident})
        row={**row,'status':'applied','applied_at':billing.now(),'result':result}
    store.save(tx,row)
    return {'renewal':row}


def plan(tx,user,tenant_id,code,version):
    require_tenant_owner(tx,user,tenant_id)
    result=persistence.plan_catalog.version(tx,code,version)
    check(result is not None,'PLAN_VERSION_NOT_FOUND',NotFound)
    return {'plan':result}


def run_batch(engine,store,*,limit=25,after='',dry_run=True):
    """One bounded pass over scheduled rows. Cursor resumes enumeration, not time.

    Existing rows lack consent and are never executed. Each command is committed
    separately; savepoint rollback preserves a failed attempt without partial bills.
    """
    from app.domain.errors import DomainError
    check(type(limit) is int and 1<=limit<=100,'RENEWAL_WORKER_LIMIT_INVALID')
    check(type(dry_run) is bool,'RENEWAL_WORKER_MODE_INVALID')
    check(isinstance(after,str) and len(after)<=64,'RENEWAL_WORKER_CURSOR_INVALID')
    with engine.begin() as tx: candidates=store.candidates(tx,after,limit+1)
    more=len(candidates)>limit
    candidates=candidates[:limit]
    result={'checked':0,'applied':0,'completed_without_application':0,'errors':0,'dry_run':dry_run,'preview_scope':'full_application_rolled_back','blocked':0,'next_after':candidates[-1]['id'] if more else None,'outcomes':[]}
    for candidate in candidates:
        tenant_id,ident=candidate['tenant_id'],candidate['id']
        try:
            with engine.begin() as tx:
                # Match billing readers and party commands: actor before tenant.
                # The unlocked row is only a lock-selection hint, never authority.
                hint=store.get(tx,tenant_id,ident)
                result['checked']+=1
                if not hint or hint['status']!='scheduled' or not hint.get('worker_consent') or hint['due_at']>billing.now():continue
                actor=store.lock_actor(tx,hint['fence']['owner_id'])
                persistence.tenants.lock_owner(tx,tenant_id)
                row=store.get(tx,tenant_id,ident)
                if not row or row['status']!='scheduled' or not row.get('worker_consent') or row['due_at']>billing.now():continue
                attempts=row.get('worker_attempts',[])
                cycle=len(row.get('cycles',[]))
                if series.cycle_attempts(row)>=series.WORKER_ATTEMPT_LIMIT:
                    result['blocked']+=1
                    result['errors']+=1
                    result['outcomes'].append({'id':ident,'code':'RENEWAL_WORKER_ATTEMPTS_EXHAUSTED'})
                    continue
                try:
                    with tx.begin_nested():
                        check(row['fence']['owner_id']==hint['fence']['owner_id'],'RENEWAL_AUTHORITY_CHANGED')
                        check(actor is not None and actor['active']==1,'RENEWAL_WORKER_ACTOR_INACTIVE')
                        check(_fence(tx,actor,tenant_id,_authority(tx,actor,tenant_id))==row['fence'],'RENEWAL_AUTHORITY_CHANGED')
                        if not row.get('recurrence'):
                            check(row['request']['period_end']>billing.now(),'RENEWAL_PERIOD_EXPIRED')
                            billing.rules.transition(persistence.tenant_billing.get(tx,tenant_id),'renew',row['request'])
                        if dry_run:
                            preview=tx.begin_nested()
                            try:
                                apply(tx,actor,tenant_id,ident,store=store)
                            finally:
                                preview.rollback()
                            code='eligible'
                        else:
                            issued_before=sum(c['status']=='applied' for c in row.get('cycles',[]))
                            row=apply(tx,actor,tenant_id,ident,store=store)['renewal']
                            code='completed_without_application' if row.get('recurrence') and sum(c['status']=='applied' for c in row.get('cycles',[]))==issued_before else 'applied'
                except DomainError as error:
                    code=error.code
                except Exception:
                    code='RENEWAL_WORKER_FAILED'
                if not dry_run:
                    row={**store.get(tx,tenant_id,ident),'worker_attempts':[*attempts,{'at':billing.now(),'code':code,'cycle':cycle}]}
                    store.save(tx,row)
            if code=='applied':result['applied']+=1
            elif code=='completed_without_application':result['completed_without_application']+=1
            elif code!='eligible':result['errors']+=1
            outcome = {'id': ident, 'code': code}
            if code == 'applied':
                key = ('series-renewal:' + ident + ':' + str(row['cycles'][-1]['index'])
                       if row.get('recurrence') else 'scheduled-renewal:' + ident)
                outcome['receipt_hash'] = sha256(key.encode()).hexdigest()
            result['outcomes'].append(outcome)
        except Exception:
            result['errors']+=1
            result['outcomes'].append({'id':ident,'code':'RENEWAL_WORKER_STORAGE_FAILED'})
    return result
