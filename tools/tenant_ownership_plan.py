"""Validate explicit legacy ownership proposals; never migrate or grant access."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

try:
    from tools.tenant_ownership_audit import AuditInputError, BUCKETS, inventory, read_snapshot
except ModuleNotFoundError:
    from tenant_ownership_audit import AuditInputError, BUCKETS, inventory, read_snapshot

PLAN_SCHEMA = 'plusx.tenant-ownership-plan/1'
REPORT_SCHEMA = 'plusx.tenant-ownership-preflight/1'


class PlanError(ValueError):
    pass


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanError('INVALID_PLAN')
        result[key] = value
    return result


def parse_plan(raw):
    try:
        plan = json.loads(raw, object_pairs_hook=_object,
                          parse_constant=lambda _: (_ for _ in ()).throw(PlanError('INVALID_PLAN')))
    except (ValueError, TypeError, RecursionError) as error:
        raise PlanError('INVALID_PLAN') from error
    if not isinstance(plan, dict) or set(plan) != {'schema', 'assignments'} or plan['schema'] != PLAN_SCHEMA:
        raise PlanError('INVALID_PLAN')
    if not isinstance(plan['assignments'], list):
        raise PlanError('INVALID_PLAN')
    for row in plan['assignments']:
        if not isinstance(row, dict) or set(row) != {'kind', 'id', 'tenant_id'}:
            raise PlanError('INVALID_PLAN')
        if not isinstance(row['kind'], str) or row['kind'] not in BUCKETS:
            raise PlanError('INVALID_PLAN')
        if any(not isinstance(row[key], str) or not row[key] or len(row[key]) > 64
               or row[key].strip() != row[key] or any(ord(c) < 32 for c in row[key])
               for key in ('id', 'tenant_id')):
            raise PlanError('INVALID_PLAN')
    return sorted(plan['assignments'], key=lambda row: (row['kind'], row['id'], row['tenant_id']))


def authority(conn):
    # Fixed projections exclude names, contacts, tokens and all other profile data.
    query = '''SELECT t.id AS tenant_id, o.user_id, o.revision, o.state, o.state_revision,
                      u.active AS owner_active, m.joined_at AS owner_joined_at
               FROM px_tenants t
               LEFT JOIN px_tenant_ownerships o ON o.tenant_id=t.id
               LEFT JOIN px_users u ON u.id=o.user_id
               LEFT JOIN px_tenant_memberships m ON m.tenant_id=t.id AND m.user_id=o.user_id
               ORDER BY t.id'''
    return [dict(row) for row in conn.exec_driver_sql(query).mappings()]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def validate(conn, assignments):
    snapshot = inventory(conn)
    current = authority(conn)
    targets = {row['tenant_id']: row for row in current}
    known = {(kind, ident) for group in snapshot['components'] for kind, bucket in BUCKETS.items()
             for ident in group[bucket]}
    blockers = []
    assigned = {}
    for row in assignments:
        key = (row['kind'], row['id'])
        if key in assigned:
            blockers.append({'code': 'DUPLICATE_ASSIGNMENT', 'kind': key[0], 'id': key[1]})
        assigned[key] = row['tenant_id']
        if key not in known:
            blockers.append({'code': 'UNKNOWN_RESOURCE', 'kind': key[0], 'id': key[1]})
    for kind, ident in sorted(known-assigned.keys()):
        blockers.append({'code': 'MISSING_ASSIGNMENT', 'kind': kind, 'id': ident})
    for tenant_id in sorted(set(assigned.values())):
        target = targets.get(tenant_id)
        code = None
        if target is None:
            code = 'UNKNOWN_TENANT'
        elif not target['user_id'] or not isinstance(target['revision'], int) or target['revision'] < 1:
            code = 'INVALID_CURRENT_OWNER'
        elif target['owner_active'] != 1:
            code = 'INACTIVE_CURRENT_OWNER'
        elif not target['owner_joined_at']:
            code = 'CURRENT_OWNER_NOT_MEMBER'
        elif target['state'] != 'active' or not isinstance(target['state_revision'], int) or target['state_revision'] < 1:
            code = 'TENANT_NOT_ACTIVE'
        if code:
            blockers.append({'code': code, 'tenant_id': tenant_id})
    for group in snapshot['components']:
        keys = [(kind, ident) for kind, bucket in BUCKETS.items() for ident in group[bucket]]
        if len({assigned[key] for key in keys if key in assigned}) > 1:
            blockers.append({'code': 'SPLIT_COMPONENT', 'resources': group})
    for issue in snapshot['reference_issues']:
        blockers.append({'code': 'INVALID_REFERENCE', **issue})
    for ident in snapshot['unknown_site_ids']:
        blockers.append({'code': 'UNKNOWN_SITE_KIND', 'id': ident})
    existing = []
    if 'px_resource_ownerships' in inspect(conn).get_table_names():
        existing = [dict(row) for row in conn.exec_driver_sql(
            'SELECT kind, resource_id, tenant_id FROM px_resource_ownerships ORDER BY kind, resource_id').mappings()]
        for row in existing:
            if assigned.get((row['kind'], row['resource_id'])) != row['tenant_id']:
                blockers.append({'code': 'EXISTING_RESOURCE_MAPPING_CONFLICT', 'kind': row['kind'], 'id': row['resource_id']})
    digest = hashlib.sha256(canonical({'inventory': snapshot, 'authority': current,
                                        'assignments': assignments, 'existing_ownerships': existing}).encode()).hexdigest()
    return {'schema': REPORT_SCHEMA, 'mode': 'preflight_only', 'valid': not blockers,
            'enforcement_applied': False, 'migration_applied': False,
            'snapshot_plan_sha256': digest, 'assignment_count': len(assignments),
            'blockers': sorted(blockers, key=canonical)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--sqlite-snapshot', type=Path)
    source.add_argument('--postgres', action='store_true')
    parser.add_argument('--plan', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        assignments = parse_plan(args.plan.read_text(encoding='utf-8'))
        with read_snapshot(args.sqlite_snapshot, os.environ.get('DATABASE_URL')) as conn:
            report = validate(conn, assignments)
    except PlanError:
        report = {'schema': REPORT_SCHEMA, 'mode': 'preflight_only', 'valid': False,
                  'enforcement_applied': False, 'migration_applied': False,
                  'blockers': [{'code': 'INVALID_PLAN'}]}
    except (AuditInputError, SQLAlchemyError, sqlite3.Error, OSError, ValueError, ImportError):
        report = {'schema': REPORT_SCHEMA, 'mode': 'preflight_only', 'valid': False,
                  'enforcement_applied': False, 'migration_applied': False,
                  'blockers': [{'code': 'SNAPSHOT_UNAVAILABLE'}]}
    print(canonical(report))
    return 0 if report['valid'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
