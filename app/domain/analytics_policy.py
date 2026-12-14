"""Authorization, replay and lifecycle invariants for local metrics and alerts."""
import json

from app.domain import Conflict, Forbidden, Gone, NotFound, Unavailable, fail
from app.domain import analytics_history as rules
from app.domain import analytics_schedule as timing


def require_cohort(cohort_site, allowed_sites, aggregate, site_id):
    if ((allowed_sites is not None and cohort_site not in allowed_sites)
            or (not aggregate and cohort_site != site_id)):
        fail('METRICS_COHORT_UNAVAILABLE')


def require_memberships(stamps):
    if any(stamp is None for stamp in stamps.values()):
        fail('ANALYTICS_SCOPE_CHANGED', Conflict)


def require_same_scope(current, original):
    if current['scope_hash'] != original['scope_hash']:
        fail('ANALYTICS_SCOPE_CHANGED', Conflict)


def require_item(row):
    if row is None:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)


def require_request(row, digest):
    if row['request_hash'] != digest:
        fail('ANALYTICS_REQUEST_KEY_REUSED', Conflict)


def require_snapshot_current(row, at):
    if rules.instant(row['expires_at']) <= rules.instant(at):
        fail('ANALYTICS_SNAPSHOT_EXPIRED', Gone)


def snapshot_retention(state):
    return {**state, 'creation_blocked': state['legal_hold'] and state['retained_count'] >= rules.SNAPSHOT_LIMIT}


def require_capacity(retention):
    if retention['creation_blocked']:
        fail('ANALYTICS_SNAPSHOT_HOLD_CAPACITY', Conflict)


def require_deletable(row):
    if row and row['legal_hold']:
        fail('ANALYTICS_SNAPSHOT_LEGAL_HOLD', Conflict)


def require_removed(removed):
    if not removed:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)


def require_rule_capacity(saved):
    if len(saved) >= rules.RULE_LIMIT:
        fail('ANALYTICS_RULE_LIMIT', Conflict)


def require_rule_write(updated):
    if not updated:
        fail('ANALYTICS_RULE_CHANGED', Conflict)


def require_incrementable(rule):
    if rule['revision'] >= 2147483647:
        fail('ANALYTICS_RULE_CHANGED', Conflict)


def require_owner(user, *, enabling=False):
    if user is None or not user.get('active') or (enabling and user.get('must_change_password')):
        fail('ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE', Forbidden)


def schedule_replay(saved, request, digest, credential):
    if saved and saved['request_key'] == request['request_key']:
        require_request(saved, digest)
        if request['mode'] == 'enable' and saved['credential_hash'] != credential:
            fail('ANALYTICS_SCHEDULE_RECONFIRM_REQUIRED', Conflict)
        return True
    if (saved['revision'] if saved else 0) != request['revision']:
        fail('ANALYTICS_SCHEDULE_CHANGED', Conflict)
    if request['mode'] != 'enable' and saved is None:
        fail('ANALYTICS_SCHEDULE_NOT_FOUND', NotFound)
    return False


def require_enabled_revision(rule, revision):
    if not rule['enabled']:
        fail('ANALYTICS_SCHEDULE_RULE_DISABLED', Conflict)
    if rule['revision'] != revision:
        fail('ANALYTICS_RULE_CHANGED', Conflict)


def require_schedule_write(updated, *, worker=False):
    if not updated:
        if worker:
            fail('ANALYTICS_SCHEDULE_CHANGED')
        fail('ANALYTICS_SCHEDULE_CHANGED', Conflict)


def require_batch(limit, dry_run):
    if type(limit) is not int or not 1 <= limit <= timing.MAX_BATCH or type(dry_run) is not bool:
        fail('ANALYTICS_SCHEDULE_BATCH_INVALID')


def owned(row, context):
    if row is None or row['scope_hash'] != context['scope_hash']:
        fail('ANALYTICS_ITEM_NOT_FOUND', NotFound)
    return row


def replay(row, context, request_hash):
    if row is not None:
        owned(row, context)
        require_request(row, request_hash)
    return row


def snapshot_report(row, at):
    require_snapshot_current(row, at)
    if row['schema_version'] != 2:
        fail('ANALYTICS_SNAPSHOT_SCHEMA_UNSUPPORTED', Unavailable)
    if not isinstance(row['payload'], str) or len(row['payload'].encode('utf-8')) > rules.SNAPSHOT_MAX_BYTES:
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    try:
        report = json.loads(row['payload'])
    except (TypeError, ValueError):
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    if not isinstance(report, dict) or report.get('schema_version') != row['schema_version']:
        fail('ANALYTICS_SNAPSHOT_INVALID', Unavailable)
    return {key: report[key] for key in rules.SNAPSHOT_FIELDS if key in report}


def metric_definition(report, metric_id):
    measure = next((item for item in rules.metric_catalog(report) if item['id'] == metric_id), None)
    if measure is None:
        fail('ANALYTICS_METRIC_UNAVAILABLE')
    return {key: value for key, value in measure.items() if key not in ('value', 'denominator')}
