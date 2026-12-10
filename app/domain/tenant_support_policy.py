"""Weekly elapsed working-minute deadlines, anchored to ticket creation.

UTC traversal skips nonexistent local minutes and counts both folds of repeated
minutes. Deadlines round creation up to a whole minute, never shortening the SLA.
"""
from datetime import date, datetime, timedelta, timezone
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
    version=body.get('calendar_version',1)
    if type(version) is not int or version not in (1,2):
        raise InvalidInput('SUPPORT_POLICY_CALENDAR_VERSION_INVALID')
    normalized=[]
    for day in week:
        ranges=day if version==2 else ([] if day is None else [day])
        normalized.append(validate_ranges(ranges,'SUPPORT_POLICY_WEEK_INVALID'))
    if sum(end-start for day in normalized for start,end in day)<60:
        raise InvalidInput('SUPPORT_POLICY_WEEK_INVALID')
    exceptions=body.get('exceptions',{})
    if not isinstance(exceptions,dict) or len(exceptions)>60 or (version==1 and exceptions):
        raise InvalidInput('SUPPORT_POLICY_EXCEPTIONS_INVALID')
    for day,ranges in exceptions.items():
        try:
            if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:
                raise ValueError()
        except ValueError:
            raise InvalidInput('SUPPORT_POLICY_EXCEPTION_DATE_INVALID') from None
        validate_ranges(ranges,'SUPPORT_POLICY_EXCEPTIONS_INVALID')
    minutes=body.get('minutes')
    if (not isinstance(minutes,dict) or set(minutes)!=set(PRIORITIES) or
        any(type(n) is not int or not 1<=n<=2400 for n in minutes.values())):
        raise InvalidInput('SUPPORT_POLICY_MINUTES_INVALID')
    if any(minutes[a]<minutes[b] for a,b in zip(PRIORITIES,PRIORITIES[1:])):
        raise InvalidInput('SUPPORT_POLICY_PRIORITY_ORDER_INVALID')
    result=dict(timezone=zone,week=week,minutes=minutes)
    if version==2:
        result.update(calendar_version=2,exceptions=dict(sorted(exceptions.items())))
    return result


def validate_ranges(ranges,error):
    if not isinstance(ranges,list) or len(ranges)>4:
        raise InvalidInput(error)
    previous_end=0
    for interval in ranges:
        if (not isinstance(interval,list) or len(interval)!=2 or
            any(type(n) is not int for n in interval) or
            not 0<=interval[0]<interval[1]<=1440 or interval[0]<previous_end):
            raise InvalidInput(error)
        previous_end=interval[1]
    return ranges


def revision(supplied, actual):
    if type(supplied) is not int or supplied!=actual:
        raise Conflict('SUPPORT_POLICY_REVISION_CONFLICT')


def deadline(policy,created_at,priority):
    current=datetime.fromisoformat(created_at.replace('Z','+00:00')).astimezone(timezone.utc)
    if current.second or current.microsecond:
        current=current.replace(second=0,microsecond=0)+timedelta(minutes=1)
    zone=ZoneInfo(policy['timezone']); remaining=policy['minutes'][priority]
    cached_date=None; ranges=[]
    # The regular weekly calendar fits below a year, but validated v2 exceptions
    # can close up to 60 service dates. Each closed date can postpone a weekly
    # opportunity by at most seven days; retain a finite bound for that allowance.
    exception_days=len(policy.get('exceptions',{})) if policy.get('calendar_version',1)==2 else 0
    horizon_days=366+7*exception_days
    for _ in range(horizon_days*1440):
        local=current.astimezone(zone)
        if local.date()!=cached_date:
            cached_date=local.date()
            day=policy['week'][local.weekday()]
            ranges=(policy.get('exceptions',{}).get(cached_date.isoformat(),day)
                    if policy.get('calendar_version',1)==2 else ([] if day is None else [day]))
        minute=local.hour*60+local.minute
        working=any(start<=minute<end for start,end in ranges)
        current+=timedelta(minutes=1)
        if working:
            remaining-=1
            if remaining==0: return current.isoformat(timespec='microseconds')
    raise InvalidInput('SUPPORT_POLICY_CALENDAR_HORIZON')
