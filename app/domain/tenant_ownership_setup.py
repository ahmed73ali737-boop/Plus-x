"""Preparation invariants independent of transport and database technology."""
from app.domain.errors import Conflict, fail


def require_open(receipt):
    if receipt:
        fail('OWNERSHIP_SETUP_CLOSED', Conflict)


def request_plan(body, *, export=False):
    if not isinstance(body, dict) or set(body) != ({'plan', 'expected_fingerprint'} if export else {'plan'}):
        fail('INVALID_PLAN')
    return body['plan']


def require_exportable(report, expected_fingerprint):
    if not report['valid']:
        fail('OWNERSHIP_PLAN_INVALID', Conflict)
    if expected_fingerprint != report['snapshot_plan_sha256']:
        fail('PREFLIGHT_CHANGED', Conflict)
