"""SQLAlchemy Core tables for tenant departments, custom business roles,
private metadata attachments, schema version migrations, computed fields,
and parallel timed approval workflows."""
from sqlalchemy import (
    BigInteger, CheckConstraint, Column, ForeignKey, ForeignKeyConstraint,
    Index, Integer, JSON, String, Table, Text, UniqueConstraint,
)
from app.infrastructure.persistence.tables import metadata

tenant_departments = Table(
    'px_tenant_departments', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('code', String(48), nullable=False),
    Column('name_ar', String(120), nullable=False),
    Column('name_en', String(120), nullable=False),
    Column('parent_id', String(64)),
    Column('head_user_id', String(64), ForeignKey('px_users.id')),
    Column('active', Integer, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    UniqueConstraint('tenant_id', 'code', name='px_tenant_dept_code'),
    CheckConstraint('active IN (0, 1)', name='px_tenant_dept_active'),
)
Index('px_tenant_dept_tenant', tenant_departments.c.tenant_id, tenant_departments.c.active, tenant_departments.c.code)

tenant_business_roles = Table(
    'px_tenant_business_roles', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('code', String(48), nullable=False),
    Column('name_ar', String(120), nullable=False),
    Column('name_en', String(120), nullable=False),
    Column('department_id', String(64)),
    Column('capabilities', JSON, nullable=False),
    Column('active', Integer, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    UniqueConstraint('tenant_id', 'code', name='px_tenant_brole_code'),
    CheckConstraint('active IN (0, 1)', name='px_tenant_brole_active'),
)
Index('px_tenant_brole_tenant', tenant_business_roles.c.tenant_id, tenant_business_roles.c.active, tenant_business_roles.c.code)

tenant_business_role_assignments = Table(
    'px_tenant_business_role_assignments', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('role_id', String(64), ForeignKey('px_tenant_business_roles.id'), nullable=False),
    Column('user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('department_id', String(64)),
    Column('assigned_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('assigned_at', String(64), nullable=False),
    Column('revoked_at', String(64)),
    Column('revoked_by', String(64), ForeignKey('px_users.id')),
)
Index('px_tenant_brole_assign_scope', tenant_business_role_assignments.c.tenant_id, tenant_business_role_assignments.c.user_id, tenant_business_role_assignments.c.revoked_at)
Index('px_tenant_brole_assign_role', tenant_business_role_assignments.c.tenant_id, tenant_business_role_assignments.c.role_id, tenant_business_role_assignments.c.revoked_at)

record_attachments = Table(
    'px_metadata_record_attachments', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('record_id', String(64), nullable=False),
    Column('field_key', String(64), nullable=False),
    Column('filename', String(160), nullable=False),
    Column('content_type', String(120), nullable=False),
    Column('size_bytes', BigInteger, nullable=False),
    Column('sha256', String(64), nullable=False),
    Column('storage_key', String(120), nullable=False),
    Column('uploaded_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('uploaded_at', String(64), nullable=False),
    Column('deleted_at', String(64)),
    Column('deleted_by', String(64), ForeignKey('px_users.id')),
    ForeignKeyConstraint(['tenant_id', 'record_id'], ['px_metadata_records.tenant_id', 'px_metadata_records.id']),
    CheckConstraint('size_bytes > 0', name='px_metadata_attach_size'),
)
Index('px_metadata_attach_record', record_attachments.c.tenant_id, record_attachments.c.record_id, record_attachments.c.deleted_at)

schema_migrations = Table(
    'px_metadata_schema_migrations', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('definition_id', String(64), nullable=False),
    Column('from_version', Integer, nullable=False),
    Column('to_version', Integer, nullable=False),
    Column('status', String(20), nullable=False),
    Column('field_mapping', JSON, nullable=False),
    Column('defaults', JSON, nullable=False),
    Column('record_snapshots', JSON, nullable=False),
    Column('migrated_count', Integer, nullable=False),
    Column('reason', Text, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('rolled_back_by', String(64), ForeignKey('px_users.id')),
    Column('rolled_back_at', String(64)),
    Column('rollback_reason', Text),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    CheckConstraint("status IN ('committed', 'rolled_back')", name='px_metadata_mig_status'),
    CheckConstraint('from_version > 0 AND to_version > 0 AND from_version <> to_version', name='px_metadata_mig_versions'),
)
Index('px_metadata_mig_def', schema_migrations.c.tenant_id, schema_migrations.c.definition_id, schema_migrations.c.created_at)

computed_fields = Table(
    'px_metadata_computed_fields', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('definition_id', String(64), nullable=False),
    Column('field_key', String(48), nullable=False),
    Column('label_ar', String(120), nullable=False),
    Column('label_en', String(120), nullable=False),
    Column('expression', String(400), nullable=False),
    Column('precision', Integer, nullable=False),
    Column('unit', String(32), nullable=False),
    Column('active', Integer, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    UniqueConstraint('tenant_id', 'definition_id', 'field_key', name='px_metadata_comp_key'),
    CheckConstraint('active IN (0, 1)', name='px_metadata_comp_active'),
    CheckConstraint('precision >= 0 AND precision <= 6', name='px_metadata_comp_prec'),
)
Index('px_metadata_comp_def', computed_fields.c.tenant_id, computed_fields.c.definition_id, computed_fields.c.active)

workflow_policies = Table(
    'px_metadata_workflow_policies', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('definition_id', String(64), nullable=False),
    Column('transition_key', String(64), nullable=False),
    Column('mode', String(24), nullable=False),
    Column('min_approvals', Integer, nullable=False),
    Column('branches', JSON, nullable=False),
    Column('sla_hours', Integer, nullable=False),
    Column('escalate_to_user_id', String(64), ForeignKey('px_users.id')),
    Column('escalate_to_role_id', String(64)),
    Column('active', Integer, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    CheckConstraint("mode IN ('quorum', 'unanimous', 'parallel_branches')", name='px_metadata_wfp_mode'),
    CheckConstraint('min_approvals >= 1 AND sla_hours >= 1 AND sla_hours <= 720', name='px_metadata_wfp_bounds'),
    CheckConstraint('active IN (0, 1)', name='px_metadata_wfp_active'),
)
Index('px_metadata_wfp_def', workflow_policies.c.tenant_id, workflow_policies.c.definition_id, workflow_policies.c.active)

workflow_runs = Table(
    'px_metadata_workflow_runs', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('record_id', String(64), nullable=False),
    Column('policy_id', String(64), ForeignKey('px_metadata_workflow_policies.id'), nullable=False),
    Column('transition_key', String(64), nullable=False),
    Column('mode', String(24), nullable=False),
    Column('status', String(20), nullable=False),
    Column('required_approvals', Integer, nullable=False),
    Column('branches', JSON, nullable=False),
    Column('approvals_count', Integer, nullable=False),
    Column('rejections_count', Integer, nullable=False),
    Column('due_at', String(64), nullable=False),
    Column('escalated_at', String(64)),
    Column('escalated_to', String(64)),
    Column('initiator_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('reason', Text, nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('closed_at', String(64)),
    ForeignKeyConstraint(['tenant_id', 'record_id'], ['px_metadata_records.tenant_id', 'px_metadata_records.id']),
    CheckConstraint("status IN ('open', 'approved', 'rejected', 'escalated', 'cancelled')", name='px_metadata_wfr_status'),
)
Index('px_metadata_wfr_record', workflow_runs.c.tenant_id, workflow_runs.c.record_id, workflow_runs.c.status)
Index('px_metadata_wfr_inbox', workflow_runs.c.tenant_id, workflow_runs.c.status, workflow_runs.c.due_at)

workflow_votes = Table(
    'px_metadata_workflow_votes', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('run_id', String(64), ForeignKey('px_metadata_workflow_runs.id'), nullable=False),
    Column('branch_key', String(64), nullable=False),
    Column('voter_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('decision', String(16), nullable=False),
    Column('reason', Text, nullable=False),
    Column('voted_at', String(64), nullable=False),
    UniqueConstraint('tenant_id', 'run_id', 'branch_key', 'voter_id', name='px_metadata_wfv_unique'),
    CheckConstraint("decision IN ('approve', 'reject')", name='px_metadata_wfv_decision'),
)
Index('px_metadata_wfv_run', workflow_votes.c.tenant_id, workflow_votes.c.run_id)
