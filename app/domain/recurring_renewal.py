"""Finite, explicitly consented calendar series; all dates use the original UTC anchor."""
import calendar
from datetime import datetime, timezone
from app.domain.tenant_billing import check
from app.domain.commercial_plans import MAX_SAFE_INTEGER


def boundary(anchor, interval, index):
    start=datetime.fromisoformat(anchor).astimezone(timezone.utc)
    months=index*(12 if interval=='year' else 1)
    year=start.year+(start.month-1+months)//12;month=(start.month-1+months)%12+1
    check(year<=9999,'RENEWAL_SERIES_DATE_INVALID')
    return start.replace(year=year,month=month,day=min(start.day,calendar.monthrange(year,month)[1])).isoformat()


def configuration(value, data, definition):
    if value is None:return None
    check(isinstance(value,dict) and set(value)=={'consent','cycles','amount_cap_minor','late_policy'},'RENEWAL_SERIES_INVALID')
    check(value['consent'] is True,'RENEWAL_SERIES_CONSENT_REQUIRED')
    count=value['cycles'];cap=value['amount_cap_minor']
    check(type(count) is int and 2<=count<=24,'RENEWAL_SERIES_CYCLES_INVALID')
    check(type(cap) is int and 0<=cap<=MAX_SAFE_INTEGER,'RENEWAL_SERIES_CAP_INVALID')
    check(definition['price']['amount_minor']*count<=cap,'RENEWAL_SERIES_CAP_EXCEEDED')
    check(value['late_policy'] in ('reject_expired','skip_expired'),'RENEWAL_SERIES_LATE_POLICY_REQUIRED')
    boundary(data['period_start'],definition['price']['interval'],count)
    return dict(value)


def command(row,index,revision):
    data=dict(row['request']);interval=row['definition']['price']['interval'];anchor=row['recurrence']['anchor'];index+=row['recurrence'].get('start_index',1)
    data.update(period_start=boundary(anchor,interval,index),period_end=boundary(anchor,interval,index+1),revision=revision)
    return data


def validate_period(row,index,data,definition):
    expected=command(row,index,data['revision'])
    check(data['period_start']==expected['period_start'] and data['period_end']==expected['period_end'] and definition==row['definition'],'RENEWAL_SERIES_PERIOD_CHANGED')
