from datetime import datetime
from app.domain.errors import fail, Conflict


def revision(body):
    value=body.get('revision')
    if type(value) is not int or not 0<=value<2147483647:
        fail('TENANT_CLOSURE_INVALID')
    return value


def retention(body):
    value=body.get('retention_days')
    if type(value) is not int or not 1<=value<=36500:
        fail('TENANT_RETENTION_INVALID')
    return value


def hold(body):
    value=body.get('enabled')
    if type(value) is not bool:
        fail('TENANT_HOLD_INVALID')
    return value


def check_revision(current,expected):
    if current!=expected:
        fail('TENANT_CLOSURE_CONFLICT',Conflict)


def require_open(row):
    if row and row['closed_at']:
        fail('TENANT_CLOSED',Conflict)


def view(row,at):
    result=dict(row) if row else dict(revision=0,closed_at=None,retain_until=None,retention_days=None,legal_hold=False)
    result['legal_hold']=bool(result['legal_hold'])
    result['retention_elapsed']=bool(result['closed_at'] and datetime.fromisoformat(result['retain_until']) <= datetime.fromisoformat(at))
    result['destruction_authorized']=False
    return result


def review(closure, inventory, at):
    # Time remaining is derived for display and never grants erasure authority.
    days = None
    if closure['closed_at']:
        delta = datetime.fromisoformat(closure['retain_until']) - datetime.fromisoformat(at)
        days = max(0, delta.days + int(bool(delta.seconds or delta.microseconds)))
    totals = dict(preserve_financial=0, preserve_evidence=0, review_required=0)
    for row in inventory['categories']:
        totals[row['treatment']] += row['records']
    return {'remaining_days_ceiling': days, 'treatment_counts': totals,
            'nonempty_categories': sum(row['records'] > 0 for row in inventory['categories'])}
