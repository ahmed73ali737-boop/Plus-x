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


WORKER_ATTEMPT_LIMIT = 5


def cycle_attempts(row):
    cycle = len(row.get('cycles', []))
    return sum(item.get('cycle', 0) == cycle for item in row.get('worker_attempts', []))


def progress(row, at):
    """Describe the current cycle, without granting authority to execute it."""
    cycles = row.get('cycles', [])
    pending = row['status'] == 'scheduled'
    due = pending and row['due_at'] <= at
    automatic = pending and row.get('worker_consent') is True
    attempts = cycle_attempts(row) if automatic else 0
    issued = sum(item['status'] == 'applied' for item in cycles)
    skipped = sum(item['status'] == 'skipped_expired' for item in cycles)
    return {'due': due, 'observed_at': at,
            'attempts_remaining': max(0, WORKER_ATTEMPT_LIMIT - attempts) if automatic else None,
            'issued_cycles': issued, 'skipped_cycles': skipped,
            'completed_without_invoice': row['status'] == 'applied' and skipped > 0 and not issued}
