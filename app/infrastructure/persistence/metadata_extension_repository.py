"""SQLAlchemy Core repository for tenant departments, custom business roles,
private metadata attachments, schema migrations, computed fields, and
parallel timed approval workflows."""
from __future__ import annotations

from sqlalchemy import and_, delete, func, insert, select, update

from app.infrastructure.persistence import metadata_extension_tables as tables
from app.infrastructure.persistence import metadata_record_tables as record_tables


def _rows(tx, stmt) -> list[dict]:
    return [dict(r) for r in tx.execute(stmt).mappings().all()]


def _one(tx, stmt) -> dict | None:
    row = tx.execute(stmt).mappings().first()
    return dict(row) if row is not None else None


class SqlMetadataExtensions:
    # ---- Departments ----
    def list_departments(self, tx, tenant_id: str) -> list[dict]:
        t = tables.tenant_departments
        return _rows(tx, select(t).where(t.c.tenant_id == tenant_id).order_by(t.c.active.desc(), t.c.code))

    def get_department(self, tx, tenant_id: str, dept_id: str) -> dict | None:
        t = tables.tenant_departments
        return _one(tx, select(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == dept_id)))

    def department_code_exists(self, tx, tenant_id: str, code: str) -> bool:
        t = tables.tenant_departments
        return tx.execute(select(t.c.id).where(and_(t.c.tenant_id == tenant_id, t.c.code == code))).first() is not None

    def insert_department(self, tx, row: dict) -> None:
        tx.execute(insert(tables.tenant_departments).values(**row))

    def update_department(self, tx, tenant_id: str, dept_id: str, values: dict) -> None:
        t = tables.tenant_departments
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == dept_id)).values(**values))

    def delete_department(self, tx, tenant_id: str, dept_id: str) -> None:
        t = tables.tenant_departments
        # Clear references on child departments, roles, and assignments before deleting
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.parent_id == dept_id)).values(parent_id=None))
        r = tables.tenant_business_roles
        tx.execute(update(r).where(and_(r.c.tenant_id == tenant_id, r.c.department_id == dept_id)).values(department_id=None))
        a = tables.tenant_business_role_assignments
        tx.execute(update(a).where(and_(a.c.tenant_id == tenant_id, a.c.department_id == dept_id)).values(department_id=None))
        tx.execute(delete(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == dept_id)))

    # ---- Custom Business Roles ----
    def list_business_roles(self, tx, tenant_id: str) -> list[dict]:
        t = tables.tenant_business_roles
        return _rows(tx, select(t).where(t.c.tenant_id == tenant_id).order_by(t.c.active.desc(), t.c.code))

    def get_business_role(self, tx, tenant_id: str, role_id: str) -> dict | None:
        t = tables.tenant_business_roles
        return _one(tx, select(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == role_id)))

    def business_role_code_exists(self, tx, tenant_id: str, code: str) -> bool:
        t = tables.tenant_business_roles
        return tx.execute(select(t.c.id).where(and_(t.c.tenant_id == tenant_id, t.c.code == code))).first() is not None

    def insert_business_role(self, tx, row: dict) -> None:
        tx.execute(insert(tables.tenant_business_roles).values(**row))

    def update_business_role(self, tx, tenant_id: str, role_id: str, values: dict) -> None:
        t = tables.tenant_business_roles
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == role_id)).values(**values))

    def delete_business_role(self, tx, tenant_id: str, role_id: str) -> None:
        a = tables.tenant_business_role_assignments
        tx.execute(delete(a).where(and_(a.c.tenant_id == tenant_id, a.c.role_id == role_id)))
        t = tables.tenant_business_roles
        tx.execute(delete(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == role_id)))

    def list_role_assignments(self, tx, tenant_id: str, *, role_id: str | None = None, user_id: str | None = None) -> list[dict]:
        t = tables.tenant_business_role_assignments
        conds = [t.c.tenant_id == tenant_id, t.c.revoked_at.is_(None)]
        if role_id is not None:
            conds.append(t.c.role_id == role_id)
        if user_id is not None:
            conds.append(t.c.user_id == user_id)
        return _rows(tx, select(t).where(and_(*conds)).order_by(t.c.assigned_at.desc()))

    def get_role_assignment(self, tx, tenant_id: str, assignment_id: str) -> dict | None:
        t = tables.tenant_business_role_assignments
        return _one(tx, select(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == assignment_id)))

    def active_assignment_exists(self, tx, tenant_id: str, role_id: str, user_id: str) -> bool:
        t = tables.tenant_business_role_assignments
        return tx.execute(select(t.c.id).where(and_(
            t.c.tenant_id == tenant_id, t.c.role_id == role_id, t.c.user_id == user_id, t.c.revoked_at.is_(None),
        ))).first() is not None

    def insert_role_assignment(self, tx, row: dict) -> None:
        tx.execute(insert(tables.tenant_business_role_assignments).values(**row))

    def revoke_role_assignment(self, tx, tenant_id: str, assignment_id: str, revoked_by: str, revoked_at: str) -> None:
        t = tables.tenant_business_role_assignments
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == assignment_id)).values(
            revoked_by=revoked_by, revoked_at=revoked_at,
        ))

    # ---- Private Record Attachments ----
    def list_attachments(self, tx, tenant_id: str, record_id: str) -> list[dict]:
        t = tables.record_attachments
        return _rows(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.record_id == record_id, t.c.deleted_at.is_(None),
        )).order_by(t.c.uploaded_at.desc()))

    def get_attachment(self, tx, tenant_id: str, record_id: str, attachment_id: str) -> dict | None:
        t = tables.record_attachments
        return _one(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.record_id == record_id, t.c.id == attachment_id, t.c.deleted_at.is_(None),
        )))

    def insert_attachment(self, tx, row: dict) -> None:
        tx.execute(insert(tables.record_attachments).values(**row))

    def soft_delete_attachment(self, tx, tenant_id: str, record_id: str, attachment_id: str, deleted_by: str, deleted_at: str) -> None:
        t = tables.record_attachments
        tx.execute(update(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.record_id == record_id, t.c.id == attachment_id,
        )).values(deleted_by=deleted_by, deleted_at=deleted_at))

    def tenant_attachments_bytes(self, tx, tenant_id: str) -> int:
        t = tables.record_attachments
        total = tx.execute(select(func.coalesce(func.sum(t.c.size_bytes), 0)).where(and_(
            t.c.tenant_id == tenant_id, t.c.deleted_at.is_(None),
        ))).scalar_one()
        return int(total or 0)

    # ---- Schema Migrations ----
    def list_migrations(self, tx, tenant_id: str, definition_id: str) -> list[dict]:
        t = tables.schema_migrations
        return _rows(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id,
        )).order_by(t.c.created_at.desc()))

    def get_migration(self, tx, tenant_id: str, definition_id: str, migration_id: str) -> dict | None:
        t = tables.schema_migrations
        return _one(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == migration_id,
        )))

    def records_by_version(self, tx, tenant_id: str, definition_id: str, version: int, limit: int) -> list[dict]:
        r = record_tables.records
        return _rows(tx, select(r).where(and_(
            r.c.tenant_id == tenant_id, r.c.definition_id == definition_id, r.c.definition_version == version,
        )).order_by(r.c.number.asc()).limit(limit))

    def insert_migration(self, tx, row: dict) -> None:
        tx.execute(insert(tables.schema_migrations).values(**row))

    def mark_migration_rolled_back(self, tx, tenant_id: str, migration_id: str, values: dict) -> None:
        t = tables.schema_migrations
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == migration_id)).values(**values))

    def update_record_schema_version(self, tx, tenant_id: str, record_id: str, expected_rev: int, values: dict) -> bool:
        r = record_tables.records
        res = tx.execute(update(r).where(and_(
            r.c.tenant_id == tenant_id, r.c.id == record_id, r.c.revision == expected_rev,
        )).values(**values))
        return res.rowcount == 1

    # ---- Computed Fields ----
    def list_computed_fields(self, tx, tenant_id: str, definition_id: str) -> list[dict]:
        t = tables.computed_fields
        return _rows(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.active == 1,
        )).order_by(t.c.field_key.asc()))

    def get_computed_field(self, tx, tenant_id: str, definition_id: str, field_id: str) -> dict | None:
        t = tables.computed_fields
        return _one(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == field_id,
        )))

    def insert_computed_field(self, tx, row: dict) -> None:
        tx.execute(insert(tables.computed_fields).values(**row))

    def update_computed_field(self, tx, tenant_id: str, definition_id: str, field_id: str, values: dict) -> None:
        t = tables.computed_fields
        tx.execute(update(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == field_id,
        )).values(**values))

    def delete_computed_field(self, tx, tenant_id: str, definition_id: str, field_id: str) -> None:
        t = tables.computed_fields
        tx.execute(delete(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == field_id,
        )))

    # ---- Parallel Timed Workflows ----
    def list_workflow_policies(self, tx, tenant_id: str, definition_id: str) -> list[dict]:
        t = tables.workflow_policies
        return _rows(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.active == 1,
        )).order_by(t.c.created_at.desc()))

    def get_workflow_policy(self, tx, tenant_id: str, policy_id: str) -> dict | None:
        t = tables.workflow_policies
        return _one(tx, select(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == policy_id)))

    def insert_workflow_policy(self, tx, row: dict) -> None:
        tx.execute(insert(tables.workflow_policies).values(**row))

    def update_workflow_policy(self, tx, tenant_id: str, definition_id: str, policy_id: str, values: dict) -> None:
        t = tables.workflow_policies
        tx.execute(update(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == policy_id,
        )).values(**values))

    def delete_workflow_policy(self, tx, tenant_id: str, definition_id: str, policy_id: str) -> None:
        t = tables.workflow_policies
        tx.execute(update(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.definition_id == definition_id, t.c.id == policy_id,
        )).values(active=0))

    def list_workflow_runs(self, tx, tenant_id: str, *, record_id: str | None = None, statuses: tuple[str, ...] = ()) -> list[dict]:
        t = tables.workflow_runs
        conds = [t.c.tenant_id == tenant_id]
        if record_id is not None:
            conds.append(t.c.record_id == record_id)
        if statuses:
            conds.append(t.c.status.in_(statuses))
        return _rows(tx, select(t).where(and_(*conds)).order_by(t.c.created_at.desc()).limit(200))

    def get_workflow_run(self, tx, tenant_id: str, run_id: str) -> dict | None:
        t = tables.workflow_runs
        return _one(tx, select(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == run_id)))

    def insert_workflow_run(self, tx, row: dict) -> None:
        tx.execute(insert(tables.workflow_runs).values(**row))

    def update_workflow_run(self, tx, tenant_id: str, run_id: str, values: dict) -> None:
        t = tables.workflow_runs
        tx.execute(update(t).where(and_(t.c.tenant_id == tenant_id, t.c.id == run_id)).values(**values))

    def list_workflow_votes(self, tx, tenant_id: str, run_id: str) -> list[dict]:
        t = tables.workflow_votes
        return _rows(tx, select(t).where(and_(
            t.c.tenant_id == tenant_id, t.c.run_id == run_id,
        )).order_by(t.c.voted_at.asc()))

    def insert_workflow_vote(self, tx, row: dict) -> None:
        tx.execute(insert(tables.workflow_votes).values(**row))

    def overdue_open_workflow_tenants(self, tx, now_iso: str, limit: int) -> list[str]:
        from app.infrastructure.persistence.tenant_closure_tables import closures
        from app.infrastructure.persistence.tenant_tables import tenant_ownerships
        r = tables.workflow_runs
        stmt = (
            select(r.c.tenant_id)
            .join(tenant_ownerships, tenant_ownerships.c.tenant_id == r.c.tenant_id)
            .outerjoin(closures, closures.c.tenant_id == r.c.tenant_id)
            .where(and_(
                r.c.status == 'open',
                r.c.due_at <= now_iso,
                tenant_ownerships.c.state == 'active',
                closures.c.closed_at.is_(None),
            ))
            .group_by(r.c.tenant_id)
            .order_by(r.c.tenant_id.asc())
            .limit(limit)
        )
        return list(tx.execute(stmt).scalars().all())
