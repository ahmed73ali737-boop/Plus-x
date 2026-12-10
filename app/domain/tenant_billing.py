"""Explicit-period subscription rules; no provider or calendar billing policy."""
from datetime import datetime, timezone, timedelta
from app.domain.errors import Conflict, NotFound, Unavailable, fail
from app.domain.commercial_plans import plan_code, revision


def check(condition, code='BILLING_CONFLICT', kind=Conflict):
    if not condition:
        fail(code, kind)


def key(value):
    check(isinstance(value,str) and 1 <= len(value) <= 140, 'BILLING_KEY_INVALID')
    check(bool(value.strip()) and not any(ord(c)<32 or ord(c)==127 for c in value), 'BILLING_KEY_INVALID')
    try:
        value.encode('utf-8')
    except UnicodeError:
        check(False,'BILLING_KEY_INVALID')
    return value


def fields(action, body):
    check(action in ('enroll','change','renew','cancel','withdraw_cancel'), 'BILLING_ACTION_INVALID')
    result = {'request_key':key(body.get('request_key')), 'revision':revision(body.get('revision'))}
    if action=='cancel':
        timing=body.get('timing','immediate')
        check(timing in ('immediate','period_end'),'BILLING_CANCELLATION_TIMING_INVALID')
        if timing!='immediate':result['timing']=timing
    if action not in ('cancel','withdraw_cancel'):
        result.update(plan_code=plan_code(body.get('plan_code')), version=revision(body.get('version')))
        check(result['version']>0, 'PLAN_VERSION_NOT_FOUND', NotFound)
        dates=[]
        for name in ('period_start','period_end'):
            try:
                value=datetime.fromisoformat(body[name].replace('Z','+00:00'))
                check(value.tzinfo is not None,'BILLING_PERIOD_INVALID')
                dates.append(value.astimezone(timezone.utc))
            except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
                fail('BILLING_PERIOD_INVALID')
        check(dates[0]<dates[1], 'BILLING_PERIOD_INVALID')
        result.update(period_start=dates[0].isoformat(),period_end=dates[1].isoformat())
    return result


def transition(current, action, data):
    check((current['revision'] if current else 0)==data['revision'], 'BILLING_REVISION_CONFLICT')
    check((current is None)==(action=='enroll'), 'BILLING_STATE_CONFLICT')
    if action in ('renew','change'):
        check(not current.get('cancellation'),'BILLING_CANCELLATION_PENDING')
    if action=='renew':
        check(current['status'] in ('active','cancelled'), 'BILLING_STATE_CONFLICT')
        check(data['period_start']>=current['period_end'], 'BILLING_PERIOD_OVERLAP')
    if action=='change':
        check(current['status'] in ('active','pending'), 'BILLING_STATE_CONFLICT')
        # Full-price replacement is explicit. Never infer credits or proration.
        check(data['period_start']==current['period_start'] and data['period_end']==current['period_end'], 'BILLING_PERIOD_CHANGE')
    if action=='cancel':
        check(current['status']!='cancelled','BILLING_STATE_CONFLICT')


def require_capacity(subscription, resource, count, at):
    check(resource in ('sites','devices','users'), 'QUOTA_RESOURCE_INVALID')
    check(access_contract(subscription,at) is not None, 'SUBSCRIPTION_INACTIVE')
    limit=capacity_limits(subscription,at)[resource]
    check(limit is None or count < limit,'TENANT_QUOTA_EXCEEDED')


def provider_unavailable():
    fail('PAYMENT_PROVIDER_DISABLED', Unavailable)


def require_plan_period(data, plan):
    """One published calendar interval, clamping a missing month-end day.

    Both dates remain explicit inputs; this validates, never silently chooses
    dates or invents trial/grace periods. UTC anchors make DST irrelevant.
    """
    import calendar
    start=datetime.fromisoformat(data['period_start'])
    months=1 if plan['price']['interval']=='month' else 12
    year=start.year+(start.month-1+months)//12
    month=(start.month-1+months)%12+1
    check(year<=9999,'BILLING_PERIOD_INVALID')
    day=min(start.day,calendar.monthrange(year,month)[1])
    check(start.replace(year=year,month=month,day=day).isoformat()==data['period_end'],'BILLING_PERIOD_INTERVAL_MISMATCH')


def require_feature(subscription, feature, at):
    from app.domain.errors import Forbidden
    check(feature in ('certificates','invitations','reports'),'PLAN_FEATURE_INVALID')
    if subscription is None:
        return  # Explicit unsubscribed/unmetered compatibility.
    contract=access_contract(subscription,at)
    check(contract is not None,'SUBSCRIPTION_INACTIVE',Forbidden)
    check(contract['features'].get(feature) is True,'TENANT_FEATURE_DISABLED',Forbidden)


def instant(value):
    try:
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        # Legacy stored date-only values are midnight UTC, not machine-local time.
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)
    except (ValueError,TypeError,AttributeError,OverflowError):
        fail('BILLING_ACCESS_PERIOD_INVALID')


def access_deadline(contract):
    try:
        deadline=instant(contract['period_end'])+timedelta(days=contract.get('access_policy',{}).get('grace_days',0))
        if contract.get('cancellation'):deadline=min(deadline,instant(contract['cancellation']['effective_at']))
        return deadline.isoformat()
    except (OverflowError,ValueError,TypeError):
        fail('BILLING_ACCESS_PERIOD_INVALID')


def _usable(contract,at):
    return (contract['status']=='active' and
            instant(contract['period_start'])<=instant(at)<instant(access_deadline(contract)))


def access_contract(subscription,at):
    if subscription is None:return None
    if _usable(subscription,at):return subscription
    previous=subscription.get('previous_access')
    awaiting_target=(subscription['status']=='pending' or
                     (subscription['status']=='active' and instant(at)<instant(subscription['period_start'])))
    if (awaiting_target and previous and
        previous.get('access_policy',{}).get('pending_access')=='previous_contract' and _usable(previous,at)):
        return previous
    return None


def capacity_limits(subscription,at):
    contract=access_contract(subscription,at)
    limits=dict(subscription['limits'])
    if contract is not None and contract is not subscription:
        for resource,value in contract['limits'].items():
            if value is not None:limits[resource]=value if limits[resource] is None else min(value,limits[resource])
    return limits


def effective_status(subscription,at):
    if subscription is None:return 'unsubscribed'
    contract=access_contract(subscription,at)
    if contract is not None and contract is not subscription:
        return 'pending_with_access' if subscription['status']=='pending' else 'scheduled_with_access'
    if subscription.get('cancellation') and instant(at)>=instant(subscription['cancellation']['effective_at']):return 'cancelled'
    if subscription['status']!='active':return subscription['status']
    if instant(at)<instant(subscription['period_start']):return 'not_started'
    if instant(at)>=instant(access_deadline(subscription)):return 'expired'
    return 'grace' if instant(at)>=instant(subscription['period_end']) else 'active'


def access_view(subscription,at,tenant_active=True):
    if subscription is None:
        return {'available':tenant_active,'blocked_by':None if tenant_active else 'tenant_inactive',
                'state':'unsubscribed','source':'unsubscribed','until':None,'plan_code':None,'version':None,'limits':None,'features':None}
    contract=access_contract(subscription,at)
    if contract is None:return {'available':False,'blocked_by':None if tenant_active else 'tenant_inactive','state':'none','source':'none','until':None,'plan_code':None,'version':None,'limits':None,'features':None}
    deadline=instant(access_deadline(contract))
    if contract is not subscription and subscription['status']=='active':
        deadline=min(deadline,instant(subscription['period_start']))
    return {'available':tenant_active,'blocked_by':None if tenant_active else 'tenant_inactive','state':effective_status(contract,at),'source':'current' if contract is subscription else 'previous',
            'until':deadline.isoformat(),'plan_code':contract['plan_code'],'version':contract['version'],
            'limits':capacity_limits(subscription,at),'features':dict(contract['features'])}


def previous_access(current,at):
    if current is None:return None
    contract=current if current['status']=='active' else current.get('previous_access') if current['status']=='pending' else None
    if (contract is None or contract['status']!='active' or instant(at)>=instant(access_deadline(contract)) or
        contract.get('access_policy',{}).get('pending_access')!='previous_contract'):return None
    # Flatten only the activated source. Never carry another pending contract or chain.
    keys=('status','revision','plan_code','version','period_start','period_end','limits','features','access_policy')
    return {key:contract[key] for key in keys if key in contract}


def require_change_period(data, plan, current):
    """Preserve a trusted anchored period when replacing its plan in place."""
    if current and 'cycle_anchor' in current:
        from app.domain.recurring_renewal import boundary
        check(plan['price']['interval']==current['cycle_interval'],'BILLING_PERIOD_INTERVAL_MISMATCH')
        check(data['period_start']==boundary(current['cycle_anchor'],current['cycle_interval'],current['cycle_index']) and data['period_end']==boundary(current['cycle_anchor'],current['cycle_interval'],current['cycle_index']+1),'BILLING_PERIOD_INTERVAL_MISMATCH')
    else:
        require_plan_period(data,plan)
