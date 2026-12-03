"""Explicit-period subscription rules; no provider or calendar billing policy."""
from datetime import datetime, timezone
from app.domain.errors import Conflict, NotFound, Unavailable, fail
from app.domain.commercial_plans import plan_code, revision


def check(condition, code='BILLING_CONFLICT', kind=Conflict):
    if not condition:
        fail(code, kind)


def key(value):
    check(isinstance(value,str) and 1 <= len(value) <= 140, 'BILLING_KEY_INVALID')
    return value


def fields(action, body):
    check(action in ('enroll','change','renew','cancel'), 'BILLING_ACTION_INVALID')
    result = {'request_key':key(body.get('request_key')), 'revision':revision(body.get('revision'))}
    if action != 'cancel':
        result.update(plan_code=plan_code(body.get('plan_code')), version=revision(body.get('version')))
        check(result['version']>0, 'PLAN_VERSION_NOT_FOUND', NotFound)
        dates=[]
        for name in ('period_start','period_end'):
            try:
                value=datetime.fromisoformat(body[name].replace('Z','+00:00'))
                check(value.tzinfo is not None,'BILLING_PERIOD_INVALID')
                dates.append(value.astimezone(timezone.utc))
            except (KeyError,ValueError,TypeError,AttributeError):
                fail('BILLING_PERIOD_INVALID')
        check(dates[0]<dates[1], 'BILLING_PERIOD_INVALID')
        result.update(period_start=dates[0].isoformat(),period_end=dates[1].isoformat())
    return result


def transition(current, action, data):
    check((current['revision'] if current else 0)==data['revision'], 'BILLING_REVISION_CONFLICT')
    check((current is None)==(action=='enroll'), 'BILLING_STATE_CONFLICT')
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
    check(subscription['status']=='active' and subscription['period_start']<=at<subscription['period_end'], 'SUBSCRIPTION_INACTIVE')
    limit=subscription['limits'][resource]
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
    check(subscription['status']=='active' and subscription['period_start']<=at<subscription['period_end'],
          'SUBSCRIPTION_INACTIVE',Forbidden)
    check(subscription['features'].get(feature) is True,'TENANT_FEATURE_DISABLED',Forbidden)


def effective_status(subscription,at):
    if subscription is None:
        return 'unsubscribed'
    if subscription['status']!='active':
        return subscription['status']
    if at<subscription['period_start']:
        return 'not_started'
    if at>=subscription['period_end']:
        return 'expired'
    return 'active'
