"""Apply a complete operator-authored ownership plan atomically (never infer owners)."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sys

# Executable as a script from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, insert, select
from sqlalchemy.exc import SQLAlchemyError
from app.domain.errors import DomainError
from tools.tenant_ownership_plan import canonical, parse_plan, validate, PlanError
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships, resource_cutover


class ApplyError(ValueError):
    pass


def apply(tx, assignments, expected_fingerprint):
    """Caller owns transaction. Failure must roll it back, including any bindings.

    PostgreSQL locks prevent inventory/authority changes between validation and
    commit. SQLite callers MUST acquire BEGIN IMMEDIATE before calling.
    """
    assignments = parse_plan(canonical({'schema': 'plusx.tenant-ownership-plan/1', 'assignments': assignments}))
    if tx.dialect.name == 'postgresql':
        tx.exec_driver_sql('LOCK TABLE px_sites, px_organizations, px_event_participations, px_users, '
            'px_devices, px_tenants, px_tenant_ownerships, px_tenant_memberships, '
            'px_resource_ownerships, px_resource_cutover, px_device_tenant_bindings IN EXCLUSIVE MODE')
    plan_hash = hashlib.sha256(canonical(assignments).encode()).hexdigest()
    receipt = tx.execute(select(resource_cutover)).mappings().first()
    if receipt:
        if receipt['plan_sha256'] != plan_hash or receipt['snapshot_plan_sha256'] != expected_fingerprint:
            raise ApplyError('CUTOVER_ALREADY_APPLIED_DIFFERENT_PLAN')
        # Replay is a receipt lookup, not an attempt to remigrate post-cutover data.
        for row in assignments:
            actual = tx.execute(select(resource_ownerships.c.tenant_id).where(
                resource_ownerships.c.kind == row['kind'], resource_ownerships.c.resource_id == row['id'])).scalar()
            if actual != row['tenant_id']:
                raise ApplyError('CUTOVER_MAPPING_CHANGED')
        return {**dict(receipt), 'already_applied': True}
    report = validate(tx, assignments)
    if not report['valid']:
        raise ApplyError('INVALID_PLAN:' + ','.join(sorted({b['code'] for b in report['blockers']})))
    if report['snapshot_plan_sha256'] != expected_fingerprint:
        raise ApplyError('PREFLIGHT_CHANGED')
    existing = {(r['kind'], r['resource_id']): r['tenant_id']
                for r in tx.execute(select(resource_ownerships)).mappings()}
    proposed = {(r['kind'], r['id']): r['tenant_id'] for r in assignments}
    if any(proposed.get(key) != tenant for key, tenant in existing.items()):
        raise ApplyError('EXISTING_RESOURCE_MAPPING_CONFLICT')
    for row in assignments:
        if (row['kind'], row['id']) not in existing:
            tx.execute(insert(resource_ownerships).values(kind=row['kind'],resource_id=row['id'],tenant_id=row['tenant_id']))
    tx.exec_driver_sql("INSERT INTO px_device_tenant_bindings (device_id,tenant_id,event_id) "
        "SELECT d.id,r.tenant_id,CASE WHEN s.kind='event' THEN s.id ELSE s.event_id END "
        "FROM px_devices d JOIN px_sites s ON s.id=d.site_id "
        "LEFT JOIN px_resource_ownerships r ON r.kind=s.kind AND r.resource_id=s.id WHERE true "
        "ON CONFLICT (device_id) DO UPDATE SET tenant_id=excluded.tenant_id,event_id=excluded.event_id")
    from app.application.tenant_billing import baseline
    for tenant_id in sorted({row['tenant_id'] for row in assignments}):
        baseline(tx,tenant_id)
    receipt = dict(id='active', snapshot_plan_sha256=expected_fingerprint, plan_sha256=plan_hash,
                   applied_at=datetime.now(timezone.utc).isoformat())
    tx.execute(insert(resource_cutover).values(**receipt))
    return {**receipt, 'already_applied': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--expected-fingerprint', required=True)
    args = parser.parse_args(argv)
    engine = None
    try:
        assignments = parse_plan(args.plan.read_text())
        from app.infrastructure.persistence import install_sql_persistence
        install_sql_persistence()
        engine = create_engine(os.environ['DATABASE_URL'])
        with engine.connect() as tx:
            if tx.dialect.name == 'sqlite':
                tx.exec_driver_sql('BEGIN IMMEDIATE')
            else:
                tx.begin()
            try:
                receipt = apply(tx, assignments, args.expected_fingerprint)
                tx.commit()
            except Exception:
                tx.rollback()
                raise
        print(canonical({'applied': True, 'receipt': receipt}))
        return 0
    except (PlanError, ApplyError, DomainError) as error:
        print(canonical({'applied': False, 'error': str(error)}))
    except (SQLAlchemyError, OSError, ValueError, KeyError, ImportError):
        print(canonical({'applied': False, 'error': 'OWNERSHIP_APPLY_UNAVAILABLE'}))
    finally:
        if engine:
            engine.dispose()
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
