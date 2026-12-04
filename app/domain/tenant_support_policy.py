"""Weekly elapsed working-minute deadlines, anchored to ticket creation.

UTC traversal skips nonexistent local minutes and counts both folds of repeated
minutes. Deadlines round creation up to a whole minute, never shortening the SLA.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from app.domain.errors import InvalidInput, Conflict

PRIORITIES=('low','normal','high','urgent')


def default():
    return dict(revision=0,timezone='UTC',week=[[540,1020] for _ in range(5)]+[None,None],
                minutes=dict(low=2400,normal=480,high=120,urgent=60))


def validate(body):
    zone=body.get('timezone')
    try:
        if not isinstance(zone,str) or len(zone)>64: raise ValueError()
        ZoneInfo(zone)
    except (ValueError,ZoneInfoNotFoundError):
        raise InvalidInput('SUPPORT_POLICY_TIMEZONE_INVALID') from None
    week=body.get('week')
    if not isinstance(week,list) or len(week)!=7:
        raise InvalidInput('SUPPORT_POLICY_WEEK_INVALID')
    total=0
    for interval in week:
        if interval is None: continue
        if (not isinstance(interval,list) or len(interval)!=2 or
            any(type(n) is not int for n in interval) or not 0<=interval[0]<interval[1]<=1440):
            raise InvalidInput('SUPPORT_POLICY_WEEK_INVALID')
        total+=interval[1]-interval[0]
    if total<60:
        raise InvalidInput('SUPPORT_POLICY_WEEK_INVALID')
    minutes=body.get('minutes')
    if (not isinstance(minutes,dict) or set(minutes)!=set(PRIORITIES) or
        any(type(n) is not int or not 1<=n<=2400 for n in minutes.values())):
        raise InvalidInput('SUPPORT_POLICY_MINUTES_INVALID')
    if any(minutes[a]<minutes[b] for a,b in zip(PRIORITIES,PRIORITIES[1:])):
        raise InvalidInput('SUPPORT_POLICY_PRIORITY_ORDER_INVALID')
    return dict(timezone=zone,week=week,minutes=minutes)


def revision(supplied, actual):
    if type(supplied) is not int or supplied!=actual:
        raise Conflict('SUPPORT_POLICY_REVISION_CONFLICT')


def deadline(policy,created_at,priority):
    current=datetime.fromisoformat(created_at.replace('Z','+00:00')).astimezone(timezone.utc)
    if current.second or current.microsecond:
        current=current.replace(second=0,microsecond=0)+timedelta(minutes=1)
    zone=ZoneInfo(policy['timezone']); remaining=policy['minutes'][priority]
    # Minimum weekly availability and bounded SLA keep normal calendars below a year.
    for _ in range(366*1440):
        local=current.astimezone(zone)
        interval=policy['week'][local.weekday()]
        working=interval is not None and interval[0]<=local.hour*60+local.minute<interval[1]
        current+=timedelta(minutes=1)
        if working:
            remaining-=1
            if remaining==0: return current.isoformat(timespec='microseconds')
    raise InvalidInput('SUPPORT_POLICY_CALENDAR_HORIZON')
