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
    result['retention_elapsed']=bool(result['closed_at'] and result['retain_until']<=at)
    result['destruction_authorized']=False
    return result
