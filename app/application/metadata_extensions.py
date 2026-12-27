"""Application use cases for tenant departments, custom business roles,
private record attachments, bulk schema version migrations, computed fields,
business aggregates, and parallel timed approval workflows.

Strictly follows Clean Architecture: delegates every domain rule to
app.domain.metadata_extensions and app.domain.metadata_formulas, and uses
persistence ports only.
"""
from __future__ import annotations

from uuid import uuid4

from app.application import metadata_access, metadata_records as records_service
from app.application.ports import persistence
from app.domain import metadata_extensions as rules
from app.domain import metadata_formulas as formulas
from app.domain import metadata_records as record_rules
from app.domain import metadata_values as mvalues
from app.domain.values import now


def _uid(prefix: str) -> str:
    return f'{prefix}_{uuid4().hex[:16]}'


def _audit(tx, tenant_id: str, actor_id: str, action: str, details: dict) -> None:
    persistence.audit.add(tx, {
        'id': _uid('aud'),
        'user_id': actor_id,
        'site_id': None,
        'action': action,
        'details': {'tenant_id': tenant_id, **details},
        'at': now(),
    })


def _active_members(tx, tenant_id: str) -> list[dict]:
    return persistence.tenants.members(tx, tenant_id)


def _definition_with_version(tx, tenant_id: str, definition_id: str, version: int | None = None) -> tuple[dict, dict]:
    definition = rules.require_found(
        persistence.metadata_definitions.get(tx, tenant_id, definition_id),
        'METADATA_DEFINITION_NOT_FOUND',
    )
    target_version = version if version is not None else definition.get('published_version')
    ver_row = rules.require_found(
        persistence.metadata_definitions.version(tx, tenant_id, definition_id, target_version) if target_version else None,
        'METADATA_VERSION_NOT_FOUND',
    )
    return definition, ver_row['schema']


def _user_business_context(tx, tenant_id: str, user_id: str) -> dict:
    assignments = persistence.metadata_extensions.list_role_assignments(tx, tenant_id, user_id=user_id)
    roles_by_id = {r['id']: r for r in persistence.metadata_extensions.list_business_roles(tx, tenant_id) if r['active']}
    depts_by_id = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, tenant_id) if d['active']}
    role_ids: set[str] = set()
    dept_ids: set[str] = {d['id'] for d in depts_by_id.values() if d.get('head_user_id') == user_id}
    role_dept_pairs: set[tuple[str, str | None]] = set()
    capabilities: set[str] = set()
    for a in assignments:
        role = roles_by_id.get(a['role_id'])
        if not role:
            continue
        role_ids.add(role['id'])
        capabilities.update(role.get('capabilities') or [])
        did = a.get('department_id') or role.get('department_id')
        if did and did in depts_by_id:
            dept_ids.add(did)
            role_dept_pairs.add((role['id'], did))
        else:
            role_dept_pairs.add((role['id'], None))
    return {
        'role_ids': role_ids,
        'dept_ids': dept_ids,
        'role_dept_pairs': role_dept_pairs,
        'capabilities': capabilities,
        'roles_by_id': roles_by_id,
        'depts_by_id': depts_by_id,
    }


# =====================================================================
# R04: Departments & Custom Business Roles (Tenant-scoped, preserves B02)
# =====================================================================

def list_departments(tx, user, tenant_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    depts = persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])
    members = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    items = []
    for d in depts:
        head = members.get(d['head_user_id']) if d.get('head_user_id') else None
        items.append({
            **d,
            'active': bool(d['active']),
            'head_name': head['name'] if head else None,
        })
    return {
        'departments': items,
        'can_manage': bool(ctx['owner']) or ('department.manage' in uctx['capabilities']),
        'members': [{'user_id': m['user_id'], 'name': m['name'], 'role': m['role']} for m in members.values()],
    }


def create_department(tx, user, tenant_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_department_manage_allowed(bool(ctx['owner']), uctx['capabilities'])
    existing = persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])
    spec = rules.validate_department_create(body, len(existing))
    rules.require_unique_code(
        persistence.metadata_extensions.department_code_exists(tx, ctx['tenant_id'], spec['code']),
        'TENANT_DEPARTMENT_CODE_EXISTS',
    )
    by_id = {d['id']: d for d in existing}
    rules.require_department_exists(spec['parent_id'], by_id)
    member_ids = {m['user_id'] for m in _active_members(tx, ctx['tenant_id'])}
    rules.require_active_member(spec['head_user_id'], member_ids)
    at = now()
    row = {
        'id': _uid('dept'),
        'tenant_id': ctx['tenant_id'],
        'code': spec['code'],
        'name_ar': spec['name_ar'],
        'name_en': spec['name_en'],
        'parent_id': spec['parent_id'],
        'head_user_id': spec['head_user_id'],
        'active': 1,
        'created_by': ctx['actor_id'],
        'created_at': at,
        'updated_at': at,
    }
    persistence.metadata_extensions.insert_department(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_department_created', {'department_id': row['id'], 'code': row['code']})
    return {'department': {**row, 'active': True}}


def update_department(tx, user, tenant_id: str, dept_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_department_manage_allowed(bool(ctx['owner']), uctx['capabilities'])
    dept = rules.require_found(persistence.metadata_extensions.get_department(tx, ctx['tenant_id'], dept_id), 'TENANT_DEPARTMENT_NOT_FOUND')
    changes = rules.validate_department_update(body)
    all_depts = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
    if 'parent_id' in changes:
        rules.ensure_department_acyclic(dept_id, changes['parent_id'], all_depts)
    if 'head_user_id' in changes:
        member_ids = {m['user_id'] for m in _active_members(tx, ctx['tenant_id'])}
        rules.require_active_member(changes['head_user_id'], member_ids)
    changes['updated_at'] = now()
    persistence.metadata_extensions.update_department(tx, ctx['tenant_id'], dept_id, changes)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_department_updated', {'department_id': dept_id})
    updated = {**dept, **changes}
    return {'department': {**updated, 'active': bool(updated['active'])}}


def delete_department(tx, user, tenant_id: str, dept_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_department_manage_allowed(bool(ctx['owner']), uctx['capabilities'])
    rules.require_found(persistence.metadata_extensions.get_department(tx, ctx['tenant_id'], dept_id), 'TENANT_DEPARTMENT_NOT_FOUND')
    persistence.metadata_extensions.delete_department(tx, ctx['tenant_id'], dept_id)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_department_deleted', {'department_id': dept_id})
    return {'deleted': True, 'department_id': dept_id}


def list_business_roles(tx, user, tenant_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    roles = persistence.metadata_extensions.list_business_roles(tx, ctx['tenant_id'])
    assignments = persistence.metadata_extensions.list_role_assignments(tx, ctx['tenant_id'])
    depts = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
    members = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    by_role: dict[str, list[dict]] = {}
    for a in assignments:
        person = members.get(a['user_id'])
        dept = depts.get(a['department_id']) if a.get('department_id') else None
        by_role.setdefault(a['role_id'], []).append({
            **a,
            'user_name': person['name'] if person else a['user_id'],
            'department_name_ar': dept['name_ar'] if dept else None,
        })
    items = []
    for r in roles:
        dept = depts.get(r['department_id']) if r.get('department_id') else None
        items.append({
            **r,
            'active': bool(r['active']),
            'department_name_ar': dept['name_ar'] if dept else None,
            'assignments': by_role.get(r['id'], []),
        })
    return {
        'roles': items,
        'available_capabilities': list(rules.BUSINESS_CAPABILITIES),
        'can_manage': bool(ctx['owner']),
        'boundary_notice': 'الأدوار المخصصة محلية داخل مساحة العمل فقط ولا تغيّر أدوار المنصة أو صلاحيات الدخول.',
    }


def create_business_role(tx, user, tenant_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    existing = persistence.metadata_extensions.list_business_roles(tx, ctx['tenant_id'])
    spec = rules.validate_business_role_create(body, len(existing))
    rules.require_unique_code(
        persistence.metadata_extensions.business_role_code_exists(tx, ctx['tenant_id'], spec['code']),
        'TENANT_BUSINESS_ROLE_CODE_EXISTS',
    )
    depts = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
    rules.require_department_exists(spec['department_id'], depts)
    at = now()
    row = {
        'id': _uid('brole'),
        'tenant_id': ctx['tenant_id'],
        'code': spec['code'],
        'name_ar': spec['name_ar'],
        'name_en': spec['name_en'],
        'department_id': spec['department_id'],
        'capabilities': spec['capabilities'],
        'active': 1,
        'created_by': ctx['actor_id'],
        'created_at': at,
        'updated_at': at,
    }
    persistence.metadata_extensions.insert_business_role(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_business_role_created', {'role_id': row['id'], 'code': row['code']})
    return {'role': {**row, 'active': True, 'assignments': []}}


def update_business_role(tx, user, tenant_id: str, role_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    role = rules.require_found(persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], role_id), 'TENANT_BUSINESS_ROLE_NOT_FOUND')
    changes = rules.validate_business_role_update(body)
    if 'department_id' in changes:
        depts = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
        rules.require_department_exists(changes['department_id'], depts)
    changes['updated_at'] = now()
    persistence.metadata_extensions.update_business_role(tx, ctx['tenant_id'], role_id, changes)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_business_role_updated', {'role_id': role_id})
    updated = {**role, **changes}
    return {'role': {**updated, 'active': bool(updated['active'])}}


def delete_business_role(tx, user, tenant_id: str, role_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    rules.require_found(persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], role_id), 'TENANT_BUSINESS_ROLE_NOT_FOUND')
    persistence.metadata_extensions.delete_business_role(tx, ctx['tenant_id'], role_id)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_business_role_deleted', {'role_id': role_id})
    return {'deleted': True, 'role_id': role_id}


def assign_business_role(tx, user, tenant_id: str, role_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    role = rules.require_found(persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], role_id), 'TENANT_BUSINESS_ROLE_NOT_FOUND')
    rules.require_role_active(role)
    spec = rules.validate_role_assignment(body)
    member_ids = {m['user_id'] for m in _active_members(tx, ctx['tenant_id'])}
    rules.require_active_member(spec['user_id'], member_ids)
    dept_id = spec['department_id'] or role.get('department_id')
    if dept_id:
        depts = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
        rules.require_department_exists(dept_id, depts)
    rules.require_not_already_assigned(
        persistence.metadata_extensions.active_assignment_exists(tx, ctx['tenant_id'], role_id, spec['user_id'])
    )
    row = {
        'id': _uid('brassign'),
        'tenant_id': ctx['tenant_id'],
        'role_id': role_id,
        'user_id': spec['user_id'],
        'department_id': dept_id,
        'assigned_by': ctx['actor_id'],
        'assigned_at': now(),
        'revoked_at': None,
        'revoked_by': None,
    }
    persistence.metadata_extensions.insert_role_assignment(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_business_role_assigned', {'role_id': role_id, 'user_id': spec['user_id']})
    return {'assignment': row}


def revoke_business_role(tx, user, tenant_id: str, assignment_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    item = rules.require_found(persistence.metadata_extensions.get_role_assignment(tx, ctx['tenant_id'], assignment_id), 'TENANT_ROLE_ASSIGNMENT_NOT_FOUND')
    persistence.metadata_extensions.revoke_role_assignment(tx, ctx['tenant_id'], assignment_id, ctx['actor_id'], now())
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'tenant_business_role_revoked', {'assignment_id': assignment_id, 'role_id': item['role_id'], 'user_id': item['user_id']})
    return {'revoked': True, 'assignment_id': assignment_id}


def my_business_roles(tx, user, tenant_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    assignments = persistence.metadata_extensions.list_role_assignments(tx, ctx['tenant_id'], user_id=ctx['actor_id'])
    roles_by_id = {r['id']: r for r in persistence.metadata_extensions.list_business_roles(tx, ctx['tenant_id']) if r['active']}
    depts_by_id = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id']) if d['active']}
    effective_caps: set[str] = set()
    assigned_roles = []
    for a in assignments:
        role = roles_by_id.get(a['role_id'])
        if not role:
            continue
        effective_caps.update(role.get('capabilities') or [])
        dept = depts_by_id.get(a['department_id']) if a.get('department_id') else None
        assigned_roles.append({
            'assignment_id': a['id'],
            'role_id': role['id'],
            'code': role['code'],
            'name_ar': role['name_ar'],
            'name_en': role['name_en'],
            'capabilities': role['capabilities'],
            'department_id': dept['id'] if dept else None,
            'department_name_ar': dept['name_ar'] if dept else None,
        })
    return {
        'user_id': ctx['actor_id'],
        'owner': bool(ctx['owner']),
        'roles': assigned_roles,
        'effective_capabilities': sorted(effective_caps),
    }


# =====================================================================
# R03: Private Metadata Record Attachments
# =====================================================================

def list_attachments(tx, user, tenant_id: str, record_id: str) -> dict:
    # Reuse record detail access gate so unauthorized viewers never see attachment metadata.
    ctx = metadata_access.context(tx, user, tenant_id)
    detail = records_service.detail(tx, user, tenant_id, record_id)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rows = persistence.metadata_extensions.list_attachments(tx, tenant_id, record_id)
    used_bytes = persistence.metadata_extensions.tenant_attachments_bytes(tx, tenant_id)
    can_write = bool((detail.get('permissions') or {}).get('update')) or bool(ctx['owner']) or (
        'records.attachments' in uctx['capabilities']
    )
    return {
        'attachments': [{k: v for k, v in r.items() if k != 'storage_key'} for r in rows],
        'can_upload': can_write and not detail['record'].get('archived'),
        'tenant_attachments_bytes': used_bytes,
        'max_file_bytes': rules.MAX_ATTACHMENT_BYTES,
        'max_per_record': rules.MAX_ATTACHMENTS_PER_RECORD,
        'allowed_types': sorted(rules.ALLOWED_ATTACHMENT_TYPES),
    }


def upload_attachment(tx, user, tenant_id: str, record_id: str, filename: str, content_type: str,
                      field_key: str, data: bytes, sha256_hex: str, store) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    detail = records_service.detail(tx, user, tenant_id, record_id)
    perms = detail.get('permissions') or {}
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_attachment_write_allowed(
        bool(perms.get('update')), bool(ctx['owner']), bool(detail['record'].get('archived')),
        has_attach_cap='records.attachments' in uctx['capabilities'],
    )
    existing = persistence.metadata_extensions.list_attachments(tx, ctx['tenant_id'], record_id)
    meta = rules.validate_attachment_meta(filename, content_type, len(data), field_key, len(existing))
    storage_key = store.write(data)
    row = {
        'id': _uid('matt'),
        'tenant_id': ctx['tenant_id'],
        'record_id': record_id,
        'field_key': meta['field_key'],
        'filename': meta['filename'],
        'content_type': meta['content_type'],
        'size_bytes': meta['size_bytes'],
        'sha256': sha256_hex,
        'storage_key': storage_key,
        'uploaded_by': ctx['actor_id'],
        'uploaded_at': now(),
        'deleted_at': None,
        'deleted_by': None,
    }
    persistence.metadata_extensions.insert_attachment(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_attachment_uploaded', {
        'record_id': record_id, 'attachment_id': row['id'], 'size_bytes': row['size_bytes'], 'content_type': row['content_type'],
    })
    return {'attachment': {k: v for k, v in row.items() if k != 'storage_key'}}


def download_attachment(tx, user, tenant_id: str, record_id: str, attachment_id: str, store) -> tuple[dict, bytes]:
    records_service.detail(tx, user, tenant_id, record_id)
    row = rules.require_found(
        persistence.metadata_extensions.get_attachment(tx, tenant_id, record_id, attachment_id),
        'METADATA_ATTACHMENT_NOT_FOUND',
    )
    data = store.read(row['storage_key'], int(row['size_bytes']), row['sha256'])
    return row, data


def delete_attachment(tx, user, tenant_id: str, record_id: str, attachment_id: str, store) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    detail = records_service.detail(tx, user, tenant_id, record_id)
    perms = detail.get('permissions') or {}
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_attachment_write_allowed(
        bool(perms.get('update')), bool(ctx['owner']), bool(detail['record'].get('archived')),
        has_attach_cap='records.attachments' in uctx['capabilities'],
    )
    row = rules.require_found(
        persistence.metadata_extensions.get_attachment(tx, ctx['tenant_id'], record_id, attachment_id),
        'METADATA_ATTACHMENT_NOT_FOUND',
    )
    persistence.metadata_extensions.soft_delete_attachment(tx, ctx['tenant_id'], record_id, attachment_id, ctx['actor_id'], now())
    store.delete(row['storage_key'])
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_attachment_deleted', {'record_id': record_id, 'attachment_id': attachment_id})
    return {'deleted': True, 'attachment_id': attachment_id}


# =====================================================================
# R02: Bulk Schema Version Migration with Dry-Run, Commit & Rollback
# =====================================================================

def list_migrations(tx, user, tenant_id: str, definition_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    rules.require_owner(ctx)
    definition = rules.require_found(
        persistence.metadata_definitions.get(tx, ctx['tenant_id'], definition_id),
        'METADATA_DEFINITION_NOT_FOUND',
    )
    versions = persistence.metadata_definitions.versions(tx, ctx['tenant_id'], definition_id)
    items = persistence.metadata_extensions.list_migrations(tx, ctx['tenant_id'], definition_id)
    safe_items = [{k: v for k, v in item.items() if k != 'record_snapshots'} for item in items]
    return {
        'definition_id': definition['id'],
        'published_version': definition.get('published_version'),
        'versions': [v['version'] for v in versions],
        'migrations': safe_items,
    }


def _compute_migration_plan(tx, tenant_id: str, definition_id: str, spec: dict) -> dict:
    _def_from, _schema_from = _definition_with_version(tx, tenant_id, definition_id, spec['from_version'])
    _def_to, schema_to = _definition_with_version(tx, tenant_id, definition_id, spec['to_version'])
    rows = persistence.metadata_extensions.records_by_version(
        tx, tenant_id, definition_id, spec['from_version'], rules.MAX_MIGRATION_BATCH,
    )
    valid_items = []
    error_items = []
    for rec in rows:
        new_vals, err = rules.transform_record_values(rec['values'], schema_to, spec['field_mapping'], spec['defaults'])
        if err is not None:
            error_items.append({'record_id': rec['id'], 'number': rec['number'], 'title': rec['title'], 'error': err})
        else:
            title_val = new_vals.get(schema_to['title_field'])
            new_title = str(title_val)[:200] if title_val is not None and not isinstance(title_val, (list, dict)) else rec['title']
            valid_items.append({
                'record': rec,
                'new_values': new_vals,
                'new_title': new_title,
            })
    preview_hash = mvalues.digest({
        'definition_id': definition_id,
        'from_version': spec['from_version'],
        'to_version': spec['to_version'],
        'field_mapping': spec['field_mapping'],
        'defaults': spec['defaults'],
        'records': [(x['record']['id'], x['record']['revision'], x['new_values']) for x in valid_items],
        'errors': error_items,
    })
    return {
        'schema_to': schema_to,
        'eligible_count': len(rows),
        'valid_items': valid_items,
        'error_items': error_items,
        'preview_hash': preview_hash,
    }


def preview_migration(tx, user, tenant_id: str, definition_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    rules.require_owner(ctx)
    spec = rules.validate_migration_request(body, commit=False)
    plan = _compute_migration_plan(tx, ctx['tenant_id'], definition_id, spec)
    return {
        'definition_id': definition_id,
        'from_version': spec['from_version'],
        'to_version': spec['to_version'],
        'eligible_count': plan['eligible_count'],
        'valid_count': len(plan['valid_items']),
        'error_count': len(plan['error_items']),
        'preview_hash': plan['preview_hash'],
        'errors': plan['error_items'][:50],
        'sample_records': [
            {
                'record_id': x['record']['id'],
                'number': x['record']['number'],
                'old_title': x['record']['title'],
                'new_title': x['new_title'],
                'changed_keys': sorted(k for k in set(x['record']['values']) | set(x['new_values'])
                                       if x['record']['values'].get(k) != x['new_values'].get(k)),
            }
            for x in plan['valid_items'][:25]
        ],
    }


def commit_migration(tx, user, tenant_id: str, definition_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    spec = rules.validate_migration_request(body, commit=True)
    plan = _compute_migration_plan(tx, ctx['tenant_id'], definition_id, spec)
    rules.require_migration_ready(
        len(plan['valid_items']), len(plan['error_items']), spec['preview_hash'], plan['preview_hash'],
    )
    at = now()
    snapshots = []
    for item in plan['valid_items']:
        rec = item['record']
        next_rev = rec['revision'] + 1
        applied = persistence.metadata_extensions.update_record_schema_version(
            tx, ctx['tenant_id'], rec['id'], rec['revision'], {
                'definition_version': spec['to_version'],
                'values': item['new_values'],
                'title': item['new_title'],
                'revision': next_rev,
                'updated_at': at,
            },
        )
        rules.require_record_matches_snapshot({'revision': next_rev} if applied else None, {'after_revision': next_rev})
        persistence.metadata_records.add_event(tx, {
            'id': _uid('mevt'),
            'tenant_id': ctx['tenant_id'],
            'record_id': rec['id'],
            'revision': next_rev,
            'kind': 'migrate',
            'actor_id': ctx['actor_id'],
            'at': at,
            'text': f"v{spec['from_version']} -> v{spec['to_version']}: {spec['reason']}",
            'from_state': rec['state'],
            'to_state': rec['state'],
        })
        snapshots.append({
            'record_id': rec['id'],
            'before_version': rec['definition_version'],
            'before_values': rec['values'],
            'before_title': rec['title'],
            'after_revision': next_rev,
        })
    mig = {
        'id': _uid('mmig'),
        'tenant_id': ctx['tenant_id'],
        'definition_id': definition_id,
        'from_version': spec['from_version'],
        'to_version': spec['to_version'],
        'status': 'committed',
        'field_mapping': spec['field_mapping'],
        'defaults': spec['defaults'],
        'record_snapshots': snapshots,
        'migrated_count': len(snapshots),
        'reason': spec['reason'],
        'created_by': ctx['actor_id'],
        'created_at': at,
        'rolled_back_by': None,
        'rolled_back_at': None,
        'rollback_reason': None,
    }
    persistence.metadata_extensions.insert_migration(tx, mig)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_schema_migration_committed', {
        'migration_id': mig['id'], 'definition_id': definition_id, 'from_version': spec['from_version'],
        'to_version': spec['to_version'], 'migrated_count': len(snapshots),
    })
    return {'migration': {k: v for k, v in mig.items() if k != 'record_snapshots'}}


def rollback_migration(tx, user, tenant_id: str, definition_id: str, migration_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    mig = rules.require_found(
        persistence.metadata_extensions.get_migration(tx, ctx['tenant_id'], definition_id, migration_id),
        'METADATA_MIGRATION_NOT_FOUND',
    )
    reason = rules.require_migration_rollback_allowed(mig, body)
    at = now()
    for snap in mig.get('record_snapshots') or []:
        rec = persistence.metadata_records.get(tx, ctx['tenant_id'], snap['record_id'])
        rules.require_record_matches_snapshot(rec, snap)
        next_rev = rec['revision'] + 1
        applied = persistence.metadata_extensions.update_record_schema_version(
            tx, ctx['tenant_id'], rec['id'], rec['revision'], {
                'definition_version': snap['before_version'],
                'values': snap['before_values'],
                'title': snap['before_title'],
                'revision': next_rev,
                'updated_at': at,
            },
        )
        rules.require_record_matches_snapshot({'revision': next_rev} if applied else None, {'after_revision': next_rev})
        persistence.metadata_records.add_event(tx, {
            'id': _uid('mevt'),
            'tenant_id': ctx['tenant_id'],
            'record_id': rec['id'],
            'revision': next_rev,
            'kind': 'migrate_rollback',
            'actor_id': ctx['actor_id'],
            'at': at,
            'text': f"rollback v{mig['to_version']} -> v{mig['from_version']}: {reason}",
            'from_state': rec['state'],
            'to_state': rec['state'],
        })
    persistence.metadata_extensions.mark_migration_rolled_back(tx, ctx['tenant_id'], migration_id, {
        'status': 'rolled_back',
        'rolled_back_by': ctx['actor_id'],
        'rolled_back_at': at,
        'rollback_reason': reason,
    })
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_schema_migration_rolled_back', {
        'migration_id': migration_id, 'definition_id': definition_id,
    })
    return {'rolled_back': True, 'migration_id': migration_id, 'restored_count': len(mig.get('record_snapshots') or [])}


# =====================================================================
# R05: Computed Fields & Business Aggregates
# =====================================================================

def list_computed_fields(tx, user, tenant_id: str, definition_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    items = persistence.metadata_extensions.list_computed_fields(tx, ctx['tenant_id'], definition_id)
    numeric_fields = [
        {'key': f['key'], 'label': f['label'], 'type': f['type']}
        for f in schema.get('fields', []) if f.get('type') in ('integer', 'decimal')
    ]
    groupable_fields = [
        {'key': 'state', 'label': {'ar': 'حالة السجل', 'en': 'State'}, 'type': 'state'},
        *[
            {'key': f['key'], 'label': f['label'], 'type': f['type']}
            for f in schema.get('fields', []) if f.get('type') in ('enum', 'boolean', 'text', 'date')
        ],
    ]
    return {
        'computed_fields': [{**item, 'active': bool(item['active'])} for item in items],
        'numeric_fields': numeric_fields,
        'groupable_fields': groupable_fields,
        'safe_functions': sorted(formulas.SAFE_FUNCS),
        'can_manage': bool(ctx['owner']),
    }


def create_computed_field(tx, user, tenant_id: str, definition_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    existing = persistence.metadata_extensions.list_computed_fields(tx, ctx['tenant_id'], definition_id)
    rules.require_computed_limit(len(existing))
    spec = formulas.validate_computed_field_input(body, schema, {x['field_key'] for x in existing})
    at = now()
    row = {
        'id': _uid('mcomp'),
        'tenant_id': ctx['tenant_id'],
        'definition_id': definition_id,
        'field_key': spec['field_key'],
        'label_ar': spec['label_ar'],
        'label_en': spec['label_en'],
        'expression': spec['expression'],
        'precision': spec['precision'],
        'unit': spec['unit'],
        'active': 1,
        'created_by': ctx['actor_id'],
        'created_at': at,
        'updated_at': at,
    }
    persistence.metadata_extensions.insert_computed_field(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_computed_field_created', {
        'definition_id': definition_id, 'field_key': row['field_key'],
    })
    return {'computed_field': {**row, 'active': True, 'references': spec['references']}}


def update_computed_field(tx, user, tenant_id: str, definition_id: str, field_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    item = rules.require_found(
        persistence.metadata_extensions.get_computed_field(tx, ctx['tenant_id'], definition_id, field_id),
        'METADATA_COMPUTED_FIELD_NOT_FOUND',
    )
    changes = formulas.validate_computed_field_update(body, schema)
    changes['updated_at'] = now()
    persistence.metadata_extensions.update_computed_field(tx, ctx['tenant_id'], definition_id, field_id, changes)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_computed_field_updated', {
        'definition_id': definition_id, 'field_id': field_id,
    })
    updated = {**item, **changes}
    return {'computed_field': {**updated, 'active': bool(updated['active'])}}


def delete_computed_field(tx, user, tenant_id: str, definition_id: str, field_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    rules.require_found(
        persistence.metadata_extensions.get_computed_field(tx, ctx['tenant_id'], definition_id, field_id),
        'METADATA_COMPUTED_FIELD_NOT_FOUND',
    )
    persistence.metadata_extensions.delete_computed_field(tx, ctx['tenant_id'], definition_id, field_id)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_computed_field_deleted', {'definition_id': definition_id, 'field_id': field_id})
    return {'deleted': True, 'field_id': field_id}


def preview_computed_field(tx, user, tenant_id: str, definition_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    expression = body.get('expression', '') if isinstance(body, dict) else ''
    sample_values = body.get('sample_values', {}) if isinstance(body, dict) else {}
    precision = body.get('precision', 2) if isinstance(body, dict) else 2
    if type(precision) is not int or not (0 <= precision <= 6):
        precision = 2
    _, refs = formulas.parse_formula(expression)
    numeric_keys = {f['key'] for f in schema.get('fields', []) if f.get('type') in ('integer', 'decimal')}
    invalid_refs = sorted(refs - numeric_keys)
    value = formulas.evaluate_formula(expression, sample_values if isinstance(sample_values, dict) else {}, precision=precision) if not invalid_refs else None
    return {
        'expression': expression.strip(),
        'references': sorted(refs),
        'invalid_references': invalid_refs,
        'valid': not invalid_refs and bool(refs),
        'value': value,
    }


def record_computed_values(tx, user, tenant_id: str, record_id: str) -> dict:
    detail = records_service.detail(tx, user, tenant_id, record_id)
    rec = detail['record']
    computed_defs = persistence.metadata_extensions.list_computed_fields(tx, tenant_id, rec['definition_id'])
    readable = {f['key'] for f in (detail.get('schema') or {}).get('fields', []) if f.get('visible', True)}
    items = formulas.evaluate_record_computed(computed_defs, rec.get('values') or {}, readable)
    return {'record_id': record_id, 'computed': items}


def records_aggregates(tx, user, tenant_id: str, definition_id: str, metric_field: str,
                       group_by: str | None = None, state: str | None = None, q: str = '') -> dict:
    # Fetch authorized visible records in bounded 100-row pages (preserves field & role privacy).
    visible_rows: list[dict] = []
    schema: dict = {}
    total_authorized = 0
    for offset in range(0, 1000, 100):
        page = records_service.listing(tx, user, tenant_id, definition_id=definition_id, state=state, q=q, offset=offset, limit=100)
        batch = page.get('records') or []
        if offset == 0:
            schema = (page.get('form') or {}).get('schema') or {}
            total_authorized = page.get('total', len(batch))
        visible_rows.extend(batch)
        if len(batch) < 100 or len(visible_rows) >= total_authorized:
            break
    computed_defs = persistence.metadata_extensions.list_computed_fields(tx, tenant_id, definition_id)
    computed_map = {c['field_key']: c for c in computed_defs}
    computed_def = computed_map.get(metric_field)
    precision = computed_def['precision'] if computed_def else 2
    if computed_def is None:
        field_spec = rules.require_found(
            next((f for f in schema.get('fields', []) if f['key'] == metric_field and f.get('type') in ('integer', 'decimal')), None),
            'METADATA_FORMULA_FIELD_INVALID',
        )
        precision = 0 if field_spec['type'] == 'integer' else 2
    agg = formulas.compute_aggregates(visible_rows, metric_field, computed_def=computed_def, group_by=group_by or None, precision=precision)
    return {
        'definition_id': definition_id,
        'total_authorized_records': total_authorized,
        'evaluated_records': len(visible_rows),
        **agg,
    }


# =====================================================================
# R06: Parallel Timed Approval Workflows, Quorum Voting & SLA Escalation
# =====================================================================

def list_workflow_policies(tx, user, tenant_id: str, definition_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    policies = persistence.metadata_extensions.list_workflow_policies(tx, ctx['tenant_id'], definition_id)
    roles = [r for r in persistence.metadata_extensions.list_business_roles(tx, ctx['tenant_id']) if r['active']]
    depts = [d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id']) if d['active']]
    members = _active_members(tx, ctx['tenant_id'])
    roles_map = {r['id']: r for r in roles}
    depts_map = {d['id']: d for d in depts}
    members_map = {m['user_id']: m for m in members}
    enriched_policies = []
    for p in policies:
        branches = [
            {
                **b,
                'role_name_ar': (roles_map.get(b.get('role_id')) or {}).get('name_ar'),
                'department_name_ar': (depts_map.get(b.get('department_id')) or {}).get('name_ar'),
            }
            for b in (p.get('branches') or [])
        ]
        enriched_policies.append({
            **p,
            'active': bool(p['active']),
            'branches': branches,
            'escalate_to_user_name': (members_map.get(p.get('escalate_to_user_id')) or {}).get('name'),
            'escalate_to_role_name_ar': (roles_map.get(p.get('escalate_to_role_id')) or {}).get('name_ar'),
        })
    return {
        'policies': enriched_policies,
        'transitions': [{'key': t['key'], 'label': t['label'], 'from': t['from'], 'to': t['to']} for t in schema.get('transitions', [])],
        'roles': [{'id': r['id'], 'code': r['code'], 'name_ar': r['name_ar']} for r in roles],
        'departments': [{'id': d['id'], 'code': d['code'], 'name_ar': d['name_ar']} for d in depts],
        'members': [{'user_id': m['user_id'], 'name': m['name'], 'role': m['role']} for m in members],
        'can_manage': bool(ctx['owner']),
    }


def create_workflow_policy(tx, user, tenant_id: str, definition_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    _definition, schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    existing = persistence.metadata_extensions.list_workflow_policies(tx, ctx['tenant_id'], definition_id)
    spec = rules.validate_workflow_policy(body, schema, len(existing))
    member_ids = {m['user_id'] for m in _active_members(tx, ctx['tenant_id'])}
    rules.require_active_member(spec['escalate_to_user_id'], member_ids)
    depts_by_id = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
    if spec['escalate_to_role_id']:
        rules.require_found(
            persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], spec['escalate_to_role_id']),
            'TENANT_BUSINESS_ROLE_NOT_FOUND',
        )
    for b in spec['branches']:
        if b.get('role_id'):
            rules.require_found(
                persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], b['role_id']),
                'TENANT_BUSINESS_ROLE_NOT_FOUND',
            )
        rules.require_department_exists(b.get('department_id'), depts_by_id)
    at = now()
    row = {
        'id': _uid('mwfp'),
        'tenant_id': ctx['tenant_id'],
        'definition_id': definition_id,
        'transition_key': spec['transition_key'],
        'mode': spec['mode'],
        'min_approvals': spec['min_approvals'],
        'branches': spec['branches'],
        'sla_hours': spec['sla_hours'],
        'escalate_to_user_id': spec['escalate_to_user_id'],
        'escalate_to_role_id': spec['escalate_to_role_id'],
        'active': 1,
        'created_by': ctx['actor_id'],
        'created_at': at,
        'updated_at': at,
    }
    persistence.metadata_extensions.insert_workflow_policy(tx, row)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_policy_created', {
        'policy_id': row['id'], 'definition_id': definition_id, 'transition_key': row['transition_key'], 'mode': row['mode'],
    })
    return {'policy': {**row, 'active': True}}


def update_workflow_policy(tx, user, tenant_id: str, definition_id: str, policy_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    _definition, _schema = _definition_with_version(tx, ctx['tenant_id'], definition_id)
    existing = rules.require_found(
        persistence.metadata_extensions.get_workflow_policy(tx, ctx['tenant_id'], policy_id),
        'METADATA_WORKFLOW_NOT_FOUND',
    )
    changes = rules.validate_workflow_policy_update(body, existing)
    member_ids = {m['user_id'] for m in _active_members(tx, ctx['tenant_id'])}
    if 'escalate_to_user_id' in changes:
        rules.require_active_member(changes['escalate_to_user_id'], member_ids)
    if changes.get('escalate_to_role_id'):
        rules.require_found(
            persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], changes['escalate_to_role_id']),
            'TENANT_BUSINESS_ROLE_NOT_FOUND',
        )
    if 'branches' in changes:
        depts_by_id = {d['id']: d for d in persistence.metadata_extensions.list_departments(tx, ctx['tenant_id'])}
        for b in changes['branches']:
            if b.get('role_id'):
                rules.require_found(
                    persistence.metadata_extensions.get_business_role(tx, ctx['tenant_id'], b['role_id']),
                    'TENANT_BUSINESS_ROLE_NOT_FOUND',
                )
            rules.require_department_exists(b.get('department_id'), depts_by_id)
    changes['updated_at'] = now()
    persistence.metadata_extensions.update_workflow_policy(tx, ctx['tenant_id'], definition_id, policy_id, changes)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_policy_updated', {
        'policy_id': policy_id, 'definition_id': definition_id,
    })
    updated = {**existing, **changes}
    return {'policy': {**updated, 'active': bool(updated['active'])}}


def delete_workflow_policy(tx, user, tenant_id: str, definition_id: str, policy_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    rules.require_owner(ctx)
    rules.require_found(persistence.metadata_extensions.get_workflow_policy(tx, ctx['tenant_id'], policy_id), 'METADATA_WORKFLOW_NOT_FOUND')
    persistence.metadata_extensions.delete_workflow_policy(tx, ctx['tenant_id'], definition_id, policy_id)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_policy_deleted', {'policy_id': policy_id, 'definition_id': definition_id})
    return {'deleted': True, 'policy_id': policy_id}


def _enrich_run(tx, tenant_id: str, run: dict, actor_id: str, is_owner: bool,
                members_map: dict[str, dict], uctx: dict | None = None) -> dict:
    votes = persistence.metadata_extensions.list_workflow_votes(tx, tenant_id, run['id'])
    if uctx is None:
        uctx = _user_business_context(tx, tenant_id, actor_id)
    roles_map = uctx['roles_by_id']
    depts_map = uctx['depts_by_id']
    cur_now = now()
    overdue = run['status'] == 'open' and rules.is_overdue(run['due_at'], cur_now)
    branch_progress = []
    for b in run.get('branches') or []:
        bvotes = [v for v in votes if v['branch_key'] == b['key']]
        eligible = rules.branch_vote_eligible(
            b, is_owner, uctx['role_ids'], uctx['dept_ids'], uctx['role_dept_pairs'],
        )
        branch_progress.append({
            **b,
            'role_name_ar': (roles_map.get(b.get('role_id')) or {}).get('name_ar'),
            'department_name_ar': (depts_map.get(b.get('department_id')) or {}).get('name_ar'),
            'eligible_to_vote': eligible,
            'approvals': sum(1 for v in bvotes if v['decision'] == 'approve'),
            'rejections': sum(1 for v in bvotes if v['decision'] == 'reject'),
            'voters': [
                {
                    'voter_id': v['voter_id'],
                    'voter_name': (members_map.get(v['voter_id']) or {}).get('name', v['voter_id']),
                    'decision': v['decision'],
                    'reason': v['reason'],
                    'voted_at': v['voted_at'],
                }
                for v in bvotes
            ],
        })
    any_eligible = any(bp['eligible_to_vote'] for bp in branch_progress) if branch_progress else True
    can_vote = run['status'] in ('open', 'escalated') and actor_id != run['initiator_id'] and any_eligible
    can_cancel = run['status'] in ('open', 'escalated') and (is_owner or actor_id == run['initiator_id'])
    esc_target = run.get('escalated_to')
    esc_label = None
    if esc_target:
        esc_label = (members_map.get(esc_target) or {}).get('name') or (roles_map.get(esc_target) or {}).get('name_ar') or esc_target
    return {
        **run,
        'overdue': overdue,
        'initiator_name': (members_map.get(run['initiator_id']) or {}).get('name', run['initiator_id']),
        'escalated_to_label': esc_label,
        'branch_progress': branch_progress,
        'votes_count': len(votes),
        'can_vote': can_vote,
        'can_cancel': can_cancel,
    }


def list_record_workflows(tx, user, tenant_id: str, record_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    detail = records_service.detail(tx, user, tenant_id, record_id)
    rec = detail['record']
    policies = persistence.metadata_extensions.list_workflow_policies(tx, ctx['tenant_id'], rec['definition_id'])
    runs = persistence.metadata_extensions.list_workflow_runs(tx, ctx['tenant_id'], record_id=record_id)
    members_map = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    return {
        'record_id': record_id,
        'policies': [{**p, 'active': bool(p['active'])} for p in policies],
        'runs': [_enrich_run(tx, ctx['tenant_id'], r, ctx['actor_id'], bool(ctx['owner']), members_map, uctx) for r in runs],
    }


def start_workflow_run(tx, user, tenant_id: str, record_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    detail = records_service.detail(tx, user, tenant_id, record_id)
    rec = detail['record']
    spec = rules.validate_workflow_start(body)
    policy = rules.require_found(persistence.metadata_extensions.get_workflow_policy(tx, ctx['tenant_id'], spec['policy_id']), 'METADATA_WORKFLOW_NOT_FOUND')
    open_runs = persistence.metadata_extensions.list_workflow_runs(tx, ctx['tenant_id'], record_id=record_id, statuses=('open', 'escalated'))
    rules.require_no_open_workflow(bool(open_runs))
    at = now()
    run = {
        'id': _uid('mwfr'),
        'tenant_id': ctx['tenant_id'],
        'record_id': rec['id'],
        'policy_id': policy['id'],
        'transition_key': policy['transition_key'],
        'mode': policy['mode'],
        'status': 'open',
        'required_approvals': policy['min_approvals'],
        'branches': policy['branches'],
        'approvals_count': 0,
        'rejections_count': 0,
        'due_at': rules.compute_due_at(at, int(policy['sla_hours'])),
        'escalated_at': None,
        'escalated_to': None,
        'initiator_id': ctx['actor_id'],
        'reason': spec['reason'],
        'created_at': at,
        'closed_at': None,
    }
    persistence.metadata_extensions.insert_workflow_run(tx, run)
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_started', {
        'run_id': run['id'], 'record_id': rec['id'], 'policy_id': policy['id'], 'mode': policy['mode'],
    })
    members_map = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    return {'run': _enrich_run(tx, ctx['tenant_id'], run, ctx['actor_id'], bool(ctx['owner']), members_map, uctx)}


def vote_workflow_run(tx, user, tenant_id: str, run_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    run = rules.require_found(persistence.metadata_extensions.get_workflow_run(tx, ctx['tenant_id'], run_id), 'METADATA_WORKFLOW_NOT_FOUND')
    # Ensure voter is allowed to read the record
    records_service.detail(tx, user, tenant_id, run['record_id'])
    existing_votes = persistence.metadata_extensions.list_workflow_votes(tx, ctx['tenant_id'], run_id)
    vote_spec = rules.validate_workflow_vote(body, run, ctx['actor_id'], existing_votes)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    target_branch = next((b for b in (run.get('branches') or []) if b['key'] == vote_spec['branch_key']), {'key': vote_spec['branch_key']})
    rules.require_branch_vote_eligible(
        target_branch, bool(ctx['owner']), uctx['role_ids'], uctx['dept_ids'], uctx['role_dept_pairs'],
    )
    at = now()
    vote_row = {
        'id': _uid('mwfv'),
        'tenant_id': ctx['tenant_id'],
        'run_id': run_id,
        'branch_key': vote_spec['branch_key'],
        'voter_id': ctx['actor_id'],
        'decision': vote_spec['decision'],
        'reason': vote_spec['reason'],
        'voted_at': at,
    }
    persistence.metadata_extensions.insert_workflow_vote(tx, vote_row)
    all_votes = [*existing_votes, vote_row]
    next_status, approvals_count, rejections_count = rules.evaluate_workflow_outcome(run, all_votes)
    closed_at = at if next_status in ('approved', 'rejected') else None
    updates = {
        'status': next_status,
        'approvals_count': approvals_count,
        'rejections_count': rejections_count,
        'closed_at': closed_at,
    }
    persistence.metadata_extensions.update_workflow_run(tx, ctx['tenant_id'], run_id, updates)
    updated_run = {**run, **updates}

    transition_applied = False
    if next_status == 'approved':
        rec = persistence.metadata_records.get(tx, ctx['tenant_id'], run['record_id'])
        if rec and not rec.get('archived'):
            _defn, schema = _definition_with_version(tx, ctx['tenant_id'], rec['definition_id'], rec['definition_version'])
            trans = record_rules.transition(schema, run['transition_key'])
            if trans and rec['state'] in trans['from']:
                next_rev = rec['revision'] + 1
                new_values = dict(rec['values'])
                for k, v in (trans.get('set_values') or {}).items():
                    if v is None:
                        new_values.pop(k, None)
                    else:
                        new_values[k] = v
                if persistence.metadata_extensions.update_record_schema_version(
                    tx, ctx['tenant_id'], rec['id'], rec['revision'], {
                        'state': trans['to'],
                        'values': new_values,
                        'revision': next_rev,
                        'updated_at': at,
                    },
                ):
                    persistence.metadata_records.add_event(tx, {
                        'id': _uid('mevt'),
                        'tenant_id': ctx['tenant_id'],
                        'record_id': rec['id'],
                        'revision': next_rev,
                        'kind': 'approve',
                        'actor_id': ctx['actor_id'],
                        'at': at,
                        'text': f"parallel workflow {run_id} approved ({approvals_count}/{run['required_approvals']})",
                        'from_state': rec['state'],
                        'to_state': trans['to'],
                    })
                    transition_applied = True

    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_voted', {
        'run_id': run_id, 'branch_key': vote_spec['branch_key'], 'decision': vote_spec['decision'],
        'status': next_status, 'transition_applied': transition_applied,
    })
    members_map = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    return {
        'run': _enrich_run(tx, ctx['tenant_id'], updated_run, ctx['actor_id'], bool(ctx['owner']), members_map, uctx),
        'transition_applied': transition_applied,
    }


def cancel_workflow_run(tx, user, tenant_id: str, run_id: str, body: dict) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    run = rules.require_found(persistence.metadata_extensions.get_workflow_run(tx, ctx['tenant_id'], run_id), 'METADATA_WORKFLOW_NOT_FOUND')
    rules.require_workflow_cancellable(run, ctx['actor_id'], bool(ctx['owner']))
    reason = rules.require_text((body or {}).get('reason', ''), 1, 1000, 'METADATA_REASON_REQUIRED')
    at = now()
    persistence.metadata_extensions.update_workflow_run(tx, ctx['tenant_id'], run_id, {
        'status': 'cancelled',
        'closed_at': at,
    })
    _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_cancelled', {'run_id': run_id, 'reason': reason})
    return {'cancelled': True, 'run_id': run_id}


def process_workflow_escalations(tx, user, tenant_id: str, *, force_run_id: str | None = None) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id, write=True)
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    rules.require_escalation_allowed(bool(ctx['owner']), uctx['capabilities'])
    cur_now = now()
    open_runs = persistence.metadata_extensions.list_workflow_runs(tx, ctx['tenant_id'], statuses=('open',))
    escalated = []
    for run in open_runs:
        if force_run_id is not None and run['id'] != force_run_id:
            continue
        if force_run_id is None and not rules.is_overdue(run['due_at'], cur_now):
            continue
        policy = persistence.metadata_extensions.get_workflow_policy(tx, ctx['tenant_id'], run['policy_id'])
        target = (policy or {}).get('escalate_to_user_id') or (policy or {}).get('escalate_to_role_id') or ctx['owner_id']
        persistence.metadata_extensions.update_workflow_run(tx, ctx['tenant_id'], run['id'], {
            'status': 'escalated',
            'escalated_at': cur_now,
            'escalated_to': target,
        })
        _audit(tx, ctx['tenant_id'], ctx['actor_id'], 'metadata_workflow_escalated', {
            'run_id': run['id'], 'record_id': run['record_id'], 'escalated_to': target,
        })
        escalated.append({'run_id': run['id'], 'record_id': run['record_id'], 'escalated_to': target, 'escalated_at': cur_now})
    return {'escalated_count': len(escalated), 'escalated': escalated}


def workflow_inbox(tx, user, tenant_id: str) -> dict:
    ctx = metadata_access.context(tx, user, tenant_id)
    runs = persistence.metadata_extensions.list_workflow_runs(tx, ctx['tenant_id'], statuses=('open', 'escalated'))
    members_map = {m['user_id']: m for m in _active_members(tx, ctx['tenant_id'])}
    uctx = _user_business_context(tx, ctx['tenant_id'], ctx['actor_id'])
    items = []
    for run in runs:
        try:
            detail = records_service.detail(tx, user, tenant_id, run['record_id'])
        except Exception:
            continue
        enriched = _enrich_run(tx, ctx['tenant_id'], run, ctx['actor_id'], bool(ctx['owner']), members_map, uctx)
        enriched['record_title'] = detail['record'].get('title')
        enriched['record_number'] = detail['record'].get('display_number') or detail['record'].get('number')
        items.append(enriched)
    return {
        'runs': items,
        'overdue_count': sum(1 for item in items if item['overdue']),
        'can_escalate': bool(ctx['owner']) or ('workflows.escalate' in uctx['capabilities']),
        'my_capabilities': sorted(uctx['capabilities']),
    }


def run_workflow_escalation_batch(engine, *, tenant_limit: int = 25, execute: bool = False) -> dict:
    """Finite per-tenant SLA escalation scan; never runs a background loop or rolls back other tenants."""
    limit = rules.validate_batch_limit(tenant_limit)
    cur_now = now()
    with engine.begin() as tx:
        tenant_ids = persistence.metadata_extensions.overdue_open_workflow_tenants(tx, cur_now, limit)
    summary = {
        'mode': 'execute' if execute else 'dry_run',
        'checked_tenants': 0,
        'overdue_runs': 0,
        'escalated_runs': 0,
        'errors': 0,
    }
    for tid in tenant_ids:
        try:
            with engine.begin() as tx:
                owner = persistence.tenants.lock_owner(tx, tid)
                closure = persistence.tenant_closure.get(tx, tid)
                if not owner or owner['state'] != 'active' or (closure and closure['closed_at']):
                    continue
                open_runs = persistence.metadata_extensions.list_workflow_runs(tx, tid, statuses=('open',))
                overdue = [r for r in open_runs if rules.is_overdue(r['due_at'], cur_now)]
                summary['checked_tenants'] += 1
                summary['overdue_runs'] += len(overdue)
                if execute:
                    for run in overdue:
                        policy = persistence.metadata_extensions.get_workflow_policy(tx, tid, run['policy_id'])
                        target = (policy or {}).get('escalate_to_user_id') or (policy or {}).get('escalate_to_role_id') or owner['user_id']
                        persistence.metadata_extensions.update_workflow_run(tx, tid, run['id'], {
                            'status': 'escalated',
                            'escalated_at': cur_now,
                            'escalated_to': target,
                        })
                        _audit(tx, tid, owner['user_id'], 'metadata_workflow_escalated', {
                            'run_id': run['id'], 'record_id': run['record_id'], 'escalated_to': target,
                        })
                        summary['escalated_runs'] += 1
        except Exception:
            summary['errors'] += 1
    return summary
