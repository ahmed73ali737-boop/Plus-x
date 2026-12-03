"""Consistent metadata snapshots, with no resource or ownership mutations."""
from contextlib import contextmanager
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from app.domain.errors import Unavailable, fail
from app.infrastructure.tenant_ownership_audit import inventory, AuditInputError
from app.infrastructure.tenant_ownership_plan import authority, canonical, parse_plan, validate, PlanError


class SqlTenantOwnershipSetup:
    @contextmanager
    def snapshot(self, engine):
        with engine.connect() as tx:
            if tx.dialect.name == 'postgresql':
                tx = tx.execution_options(isolation_level='REPEATABLE READ')
            try:
                tx.begin()
                if tx.dialect.name == 'sqlite' and not tx.connection.driver_connection.in_transaction:
                    # Plain CLI/test engines need a real snapshot BEGIN; the app
                    # engine already starts BEGIN IMMEDIATE on this boundary.
                    tx.exec_driver_sql('BEGIN')
                yield tx
            except (SQLAlchemyError, AuditInputError):
                fail('OWNERSHIP_SETUP_UNAVAILABLE', Unavailable)
            finally:
                tx.rollback()

    def receipt(self, tx):
        if 'px_resource_cutover' not in inspect(tx).get_table_names():
            return None
        row = tx.exec_driver_sql('SELECT snapshot_plan_sha256, plan_sha256, applied_at '
                                 'FROM px_resource_cutover WHERE id=\'active\'').mappings().first()
        return dict(row) if row else None

    def inventory(self, tx):
        data = inventory(tx)
        # No user/device IDs, drafts, profiles, names or operational payloads.
        return {'components': data['components'], 'counts': data['counts'],
                'reference_issues': [{'code': 'INVALID_REFERENCE', 'source': issue['source'],
                                      'field': issue['field'], 'reason': issue['reason']}
                                     for issue in data['reference_issues']],
                'unknown_site_ids': data['unknown_site_ids'],
                'tenants': [{'id': row['tenant_id'], 'eligible': bool(
                    row['user_id'] and isinstance(row['revision'], int) and row['revision'] > 0
                    and row['owner_active'] == 1 and row['owner_joined_at']
                    and row['state'] == 'active' and isinstance(row['state_revision'], int)
                    and row['state_revision'] > 0)} for row in authority(tx)]}

    def validate(self, tx, plan):
        try:
            assignments = parse_plan(canonical(plan))
        except (PlanError, TypeError, ValueError):
            fail('INVALID_PLAN')
        report = validate(tx, assignments)
        # Internal audit references can include user/device identifiers. UI only
        # receives resource assignment diagnostics and sanitized reference faults.
        report['blockers'] = [
            {k: v for k, v in issue.items() if k not in ('source_id', 'target_id')}
            if issue['code'] == 'INVALID_REFERENCE' else issue
            for issue in report['blockers']]
        return {'schema': 'plusx.tenant-ownership-plan/1', 'assignments': assignments}, report
