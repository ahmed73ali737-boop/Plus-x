"""Pure domain rules for tenant departments, custom business roles,
private metadata attachments, bulk schema version migrations, and
parallel timed approval workflows.

Preserves native boundary B02: custom business roles are tenant-scoped only
and never modify platform accounts, passwords, or native authorization roles.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re

from app.domain.errors import Conflict, Forbidden, NotFound, fail
from app.domain import metadata_values as mvalues

CODE_RE = re.compile(r'^[a-z][a-z0-9_-]{0,47}$')
ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
SAFE_FILENAME_RE = re.compile(r'^[^/\\\x00-\x1f]{1,160}$')

MAX_DEPARTMENTS = 64
MAX_BUSINESS_ROLES = 64
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MiB
MAX_ATTACHMENTS_PER_RECORD = 20
MAX_MIGRATION_BATCH = 200
MAX_WORKFLOW_BRANCHES = 8
MAX_WORKFLOW_POLICIES = 32

ALLOWED_ATTACHMENT_TYPES = frozenset({
    'application/pdf',
    'image/png',
    'image/jpeg',
    'text/plain',
    'text/csv',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
})

BUSINESS_CAPABILITIES = (
    'records.read',
    'records.create',
    'records.update',
    'records.transition',
    'records.approve',
    'records.export',
    'records.import',
    'records.attachments',
    'analytics.view',
    'workflows.escalate',
    'finance.review_drafts',
    'department.manage',
)
BUSINESS_CAPABILITY_SET = frozenset(BUSINESS_CAPABILITIES)
WORKFLOW_MODES = frozenset({'quorum', 'unanimous', 'parallel_branches'})


def require_owner(ctx: dict) -> None:
    if not ctx.get('owner'):
        fail('METADATA_OWNER_REQUIRED', Forbidden)


def require_found(row, code: str) -> dict:
    if row is None:
        fail(code, NotFound)
    return row


def require_text(value, minimum: int, maximum: int, code: str) -> str:
    if not isinstance(value, str):
        fail(code)
    cleaned = value.strip()
    if not (minimum <= len(cleaned) <= maximum) or any(ord(c) < 32 and c not in '\n\r\t' for c in cleaned):
        fail(code)
    return cleaned


def require_code(value, code: str = 'METADATA_EXT_CODE_INVALID') -> str:
    if not isinstance(value, str) or not CODE_RE.fullmatch(value.strip()):
        fail(code)
    return value.strip()


def optional_id(value, code: str = 'METADATA_REFERENCE_INVALID') -> str | None:
    if value in (None, ''):
        return None
    if not isinstance(value, str) or not ID_RE.fullmatch(value.strip()):
        fail(code)
    return value.strip()


# ---- Departments (R04) ----

def validate_department_create(body: dict, existing_count: int) -> dict:
    if existing_count >= MAX_DEPARTMENTS:
        fail('TENANT_DEPARTMENT_LIMIT', Conflict)
    if not isinstance(body, dict):
        fail('TENANT_DEPARTMENT_INVALID')
    allowed = {'code', 'name_ar', 'name_en', 'parent_id', 'head_user_id'}
    if set(body) - allowed or not {'code', 'name_ar', 'name_en'} <= set(body):
        fail('TENANT_DEPARTMENT_INVALID')
    return {
        'code': require_code(body['code'], 'TENANT_DEPARTMENT_INVALID'),
        'name_ar': require_text(body['name_ar'], 1, 120, 'TENANT_DEPARTMENT_INVALID'),
        'name_en': require_text(body['name_en'], 1, 120, 'TENANT_DEPARTMENT_INVALID'),
        'parent_id': optional_id(body.get('parent_id'), 'TENANT_DEPARTMENT_INVALID'),
        'head_user_id': optional_id(body.get('head_user_id'), 'TENANT_DEPARTMENT_INVALID'),
    }


def validate_department_update(body: dict) -> dict:
    if not isinstance(body, dict) or not body:
        fail('TENANT_DEPARTMENT_INVALID')
    allowed = {'name_ar', 'name_en', 'parent_id', 'head_user_id', 'active'}
    if set(body) - allowed:
        fail('TENANT_DEPARTMENT_INVALID')
    changes = {}
    if 'name_ar' in body:
        changes['name_ar'] = require_text(body['name_ar'], 1, 120, 'TENANT_DEPARTMENT_INVALID')
    if 'name_en' in body:
        changes['name_en'] = require_text(body['name_en'], 1, 120, 'TENANT_DEPARTMENT_INVALID')
    if 'parent_id' in body:
        changes['parent_id'] = optional_id(body['parent_id'], 'TENANT_DEPARTMENT_INVALID')
    if 'head_user_id' in body:
        changes['head_user_id'] = optional_id(body['head_user_id'], 'TENANT_DEPARTMENT_INVALID')
    if 'active' in body:
        if type(body['active']) is not bool:
            fail('TENANT_DEPARTMENT_INVALID')
        changes['active'] = 1 if body['active'] else 0
    return changes


def ensure_department_acyclic(dept_id: str, parent_id: str | None, departments_by_id: dict[str, dict]) -> None:
    if parent_id is None:
        return
    if parent_id == dept_id or parent_id not in departments_by_id:
        fail('TENANT_DEPARTMENT_PARENT_INVALID')
    seen = {dept_id}
    cursor = parent_id
    while cursor is not None:
        if cursor in seen:
            fail('TENANT_DEPARTMENT_CYCLE')
        seen.add(cursor)
        parent = departments_by_id.get(cursor)
        cursor = parent.get('parent_id') if parent else None


def require_department_exists(dept_id: str | None, departments_by_id: dict[str, dict]) -> None:
    if dept_id is not None and dept_id not in departments_by_id:
        fail('TENANT_DEPARTMENT_NOT_FOUND', NotFound)


def require_active_member(user_id: str | None, active_member_ids: set[str], code: str = 'TENANT_MEMBER_NOT_FOUND') -> None:
    if user_id is not None and user_id not in active_member_ids:
        fail(code, NotFound)


def require_unique_code(exists: bool, code: str) -> None:
    if exists:
        fail(code, Conflict)


# ---- Custom Business Roles (R04) ----

def validate_capabilities(raw) -> list[str]:
    if type(raw) is not list or not (1 <= len(raw) <= len(BUSINESS_CAPABILITIES)):
        fail('TENANT_BUSINESS_ROLE_INVALID')
    if any(type(item) is not str or item not in BUSINESS_CAPABILITY_SET for item in raw):
        fail('TENANT_BUSINESS_ROLE_INVALID')
    if len(set(raw)) != len(raw):
        fail('TENANT_BUSINESS_ROLE_INVALID')
    return [c for c in BUSINESS_CAPABILITIES if c in raw]


def validate_business_role_create(body: dict, existing_count: int) -> dict:
    if existing_count >= MAX_BUSINESS_ROLES:
        fail('TENANT_BUSINESS_ROLE_LIMIT', Conflict)
    if not isinstance(body, dict):
        fail('TENANT_BUSINESS_ROLE_INVALID')
    allowed = {'code', 'name_ar', 'name_en', 'department_id', 'capabilities'}
    if set(body) - allowed or not {'code', 'name_ar', 'name_en', 'capabilities'} <= set(body):
        fail('TENANT_BUSINESS_ROLE_INVALID')
    return {
        'code': require_code(body['code'], 'TENANT_BUSINESS_ROLE_INVALID'),
        'name_ar': require_text(body['name_ar'], 1, 120, 'TENANT_BUSINESS_ROLE_INVALID'),
        'name_en': require_text(body['name_en'], 1, 120, 'TENANT_BUSINESS_ROLE_INVALID'),
        'department_id': optional_id(body.get('department_id'), 'TENANT_BUSINESS_ROLE_INVALID'),
        'capabilities': validate_capabilities(body['capabilities']),
    }


def validate_business_role_update(body: dict) -> dict:
    if not isinstance(body, dict) or not body:
        fail('TENANT_BUSINESS_ROLE_INVALID')
    allowed = {'name_ar', 'name_en', 'department_id', 'capabilities', 'active'}
    if set(body) - allowed:
        fail('TENANT_BUSINESS_ROLE_INVALID')
    changes = {}
    if 'name_ar' in body:
        changes['name_ar'] = require_text(body['name_ar'], 1, 120, 'TENANT_BUSINESS_ROLE_INVALID')
    if 'name_en' in body:
        changes['name_en'] = require_text(body['name_en'], 1, 120, 'TENANT_BUSINESS_ROLE_INVALID')
    if 'department_id' in body:
        changes['department_id'] = optional_id(body['department_id'], 'TENANT_BUSINESS_ROLE_INVALID')
    if 'capabilities' in body:
        changes['capabilities'] = validate_capabilities(body['capabilities'])
    if 'active' in body:
        if type(body['active']) is not bool:
            fail('TENANT_BUSINESS_ROLE_INVALID')
        changes['active'] = 1 if body['active'] else 0
    return changes


def validate_role_assignment(body: dict) -> dict:
    if not isinstance(body, dict):
        fail('TENANT_ROLE_ASSIGNMENT_INVALID')
    allowed = {'user_id', 'department_id'}
    if set(body) - allowed or 'user_id' not in body:
        fail('TENANT_ROLE_ASSIGNMENT_INVALID')
    uid = optional_id(body['user_id'], 'TENANT_ROLE_ASSIGNMENT_INVALID')
    if not uid:
        fail('TENANT_ROLE_ASSIGNMENT_INVALID')
    return {
        'user_id': uid,
        'department_id': optional_id(body.get('department_id'), 'TENANT_ROLE_ASSIGNMENT_INVALID'),
    }


def require_role_active(role: dict) -> None:
    if not role.get('active'):
        fail('TENANT_BUSINESS_ROLE_INACTIVE', Conflict)


def require_not_already_assigned(exists: bool) -> None:
    if exists:
        fail('TENANT_ROLE_ALREADY_ASSIGNED', Conflict)


# ---- Record Attachments (R03) ----

def validate_attachment_meta(filename: str, content_type: str, size_bytes: int,
                             field_key: str, current_count: int) -> dict:
    if current_count >= MAX_ATTACHMENTS_PER_RECORD:
        fail('METADATA_ATTACHMENT_LIMIT', Conflict)
    if not isinstance(filename, str):
        fail('METADATA_ATTACHMENT_INVALID')
    cleaned_name = filename.strip().replace('\r', '').replace('\n', '')
    if not cleaned_name or not SAFE_FILENAME_RE.fullmatch(cleaned_name) or cleaned_name in ('.', '..'):
        fail('METADATA_ATTACHMENT_INVALID')
    if not isinstance(content_type, str) or content_type.strip().lower() not in ALLOWED_ATTACHMENT_TYPES:
        fail('METADATA_ATTACHMENT_TYPE_INVALID')
    if type(size_bytes) is not int or not (0 < size_bytes <= MAX_ATTACHMENT_BYTES):
        fail('METADATA_ATTACHMENT_SIZE_INVALID')
    fk = str(field_key or 'attachment').strip()
    if not CODE_RE.fullmatch(fk):
        fail('METADATA_ATTACHMENT_INVALID')
    return {
        'filename': cleaned_name,
        'content_type': content_type.strip().lower(),
        'size_bytes': size_bytes,
        'field_key': fk,
    }


def require_attachment_write_allowed(can_update: bool, is_owner: bool, archived: bool,
                                     has_attach_cap: bool = False) -> None:
    if archived:
        fail('METADATA_STATE_READ_ONLY', Conflict)
    if not (can_update or is_owner or has_attach_cap):
        fail('METADATA_FORBIDDEN', Forbidden)


# ---- Bulk Schema Version Migration (R02) ----

def validate_migration_request(body: dict, *, commit: bool = False) -> dict:
    if not isinstance(body, dict):
        fail('METADATA_MIGRATION_INVALID')
    allowed = {'from_version', 'to_version', 'field_mapping', 'defaults', 'reason', 'preview_hash'}
    required = {'from_version', 'to_version'} | ({'reason', 'preview_hash'} if commit else set())
    if set(body) - allowed or not required <= set(body):
        fail('METADATA_MIGRATION_INVALID')
    fv, tv = body['from_version'], body['to_version']
    if type(fv) is not int or type(tv) is not int or fv < 1 or tv < 1 or fv == tv:
        fail('METADATA_MIGRATION_VERSION_INVALID')
    raw_map = body.get('field_mapping') or {}
    if not isinstance(raw_map, dict) or len(raw_map) > 64:
        fail('METADATA_MIGRATION_INVALID')
    mapping = {}
    for src, dst in raw_map.items():
        if not isinstance(src, str) or not isinstance(dst, str) or not CODE_RE.fullmatch(src) or not CODE_RE.fullmatch(dst):
            fail('METADATA_MIGRATION_INVALID')
        mapping[src] = dst
    raw_defaults = body.get('defaults') or {}
    if not isinstance(raw_defaults, dict) or len(raw_defaults) > 64:
        fail('METADATA_MIGRATION_INVALID')
    reason = require_text(body.get('reason', ''), 1 if commit else 0, 1000, 'METADATA_REASON_REQUIRED')
    preview_hash = body.get('preview_hash')
    if commit and (not isinstance(preview_hash, str) or len(preview_hash) != 64):
        fail('METADATA_MIGRATION_STALE', Conflict)
    return {
        'from_version': fv,
        'to_version': tv,
        'field_mapping': mapping,
        'defaults': dict(raw_defaults),
        'reason': reason,
        'preview_hash': preview_hash,
    }


def transform_record_values(old_values: dict, target_schema: dict, field_mapping: dict, defaults: dict) -> tuple[dict | None, str | None]:
    """Transform one record's values for target_schema; return (new_values, error_code)."""
    target_fields = {f['key']: f for f in target_schema.get('fields', [])}
    candidate = {}
    for old_key, val in (old_values or {}).items():
        target_key = field_mapping.get(old_key, old_key)
        if target_key in target_fields:
            candidate[target_key] = deepcopy(val)
    for k, default_val in defaults.items():
        if k in target_fields and (k not in candidate or not mvalues.present(candidate[k])):
            candidate[k] = deepcopy(default_val)
    for f in target_schema.get('fields', []):
        k = f['key']
        if k not in candidate and 'default' in f and f['default'] is not None:
            candidate[k] = deepcopy(f['default'])
    normalized = {}
    for k, val in candidate.items():
        try:
            clean = mvalues.validate_value(target_fields[k], val)
        except Exception:
            return None, f'INVALID_VALUE:{k}'
        if clean is not None:
            normalized[k] = clean
    for f in target_schema.get('fields', []):
        if f.get('required') and not f.get('visible_when') and not mvalues.present(normalized.get(f['key'])):
            return None, f'MISSING_REQUIRED:{f["key"]}'
    return normalized, None


def require_migration_ready(valid_count: int, error_count: int, expected_hash: str, actual_hash: str) -> None:
    if expected_hash != actual_hash:
        fail('METADATA_MIGRATION_STALE', Conflict)
    if valid_count == 0:
        fail('METADATA_MIGRATION_EMPTY', Conflict)
    if error_count > 0:
        fail('METADATA_MIGRATION_HAS_ERRORS', Conflict)


def require_migration_rollback_allowed(migration: dict, body: dict) -> str:
    if migration['status'] != 'committed':
        fail('METADATA_MIGRATION_ALREADY_ROLLED_BACK', Conflict)
    if not isinstance(body, dict) or set(body) - {'reason'}:
        fail('METADATA_MIGRATION_INVALID')
    return require_text(body.get('reason', ''), 1, 1000, 'METADATA_REASON_REQUIRED')


def require_record_matches_snapshot(record: dict | None, snap: dict) -> None:
    if record is None or record['revision'] != snap['after_revision']:
        fail('METADATA_MIGRATION_ROLLBACK_CONFLICT', Conflict)


# ---- Parallel Timed Approval Workflows (R06) ----

def validate_workflow_policy(body: dict, schema: dict, existing_count: int) -> dict:
    if existing_count >= MAX_WORKFLOW_POLICIES:
        fail('METADATA_WORKFLOW_LIMIT', Conflict)
    if not isinstance(body, dict):
        fail('METADATA_WORKFLOW_INVALID')
    allowed = {'transition_key', 'mode', 'min_approvals', 'branches', 'sla_hours', 'escalate_to_user_id', 'escalate_to_role_id'}
    if set(body) - allowed or not {'transition_key', 'mode'} <= set(body):
        fail('METADATA_WORKFLOW_INVALID')
    tkey = require_code(body['transition_key'], 'METADATA_WORKFLOW_INVALID')
    if not any(t['key'] == tkey for t in schema.get('transitions', [])):
        fail('METADATA_WORKFLOW_TRANSITION_INVALID')
    mode = body['mode']
    if mode not in WORKFLOW_MODES:
        fail('METADATA_WORKFLOW_INVALID')
    raw_branches = body.get('branches') or []
    if not isinstance(raw_branches, list) or len(raw_branches) > MAX_WORKFLOW_BRANCHES:
        fail('METADATA_WORKFLOW_INVALID')
    branches = []
    seen_keys = set()
    for idx, b in enumerate(raw_branches):
        if not isinstance(b, dict):
            fail('METADATA_WORKFLOW_INVALID')
        bkey = require_code(b.get('key', f'branch_{idx + 1}'), 'METADATA_WORKFLOW_INVALID')
        if bkey in seen_keys:
            fail('METADATA_DUPLICATE_KEY')
        seen_keys.add(bkey)
        blabel = require_text(b.get('label_ar', bkey), 1, 120, 'METADATA_WORKFLOW_INVALID')
        bmin = b.get('min_approvals', 1)
        if type(bmin) is not int or not (1 <= bmin <= 10):
            fail('METADATA_WORKFLOW_INVALID')
        role_id = optional_id(b.get('role_id'), 'METADATA_WORKFLOW_INVALID')
        dept_id = optional_id(b.get('department_id'), 'METADATA_WORKFLOW_INVALID')
        branches.append({'key': bkey, 'label_ar': blabel, 'min_approvals': bmin, 'role_id': role_id, 'department_id': dept_id})
    if mode == 'parallel_branches' and len(branches) < 2:
        fail('METADATA_WORKFLOW_BRANCHES_REQUIRED')
    if not branches:
        branches = [{'key': 'main', 'label_ar': 'الموافقة الرئيسية', 'min_approvals': 1, 'role_id': None, 'department_id': None}]
    min_approvals = body.get('min_approvals', len(branches) if mode in ('unanimous', 'parallel_branches') else 2)
    if type(min_approvals) is not int or not (1 <= min_approvals <= 20):
        fail('METADATA_WORKFLOW_INVALID')
    if mode == 'parallel_branches':
        min_approvals = sum(b['min_approvals'] for b in branches)
    sla_hours = body.get('sla_hours', 24)
    if type(sla_hours) is not int or not (1 <= sla_hours <= 720):
        fail('METADATA_WORKFLOW_INVALID')
    return {
        'transition_key': tkey,
        'mode': mode,
        'min_approvals': min_approvals,
        'branches': branches,
        'sla_hours': sla_hours,
        'escalate_to_user_id': optional_id(body.get('escalate_to_user_id'), 'METADATA_WORKFLOW_INVALID'),
        'escalate_to_role_id': optional_id(body.get('escalate_to_role_id'), 'METADATA_WORKFLOW_INVALID'),
    }


def validate_workflow_start(body: dict) -> dict:
    if not isinstance(body, dict):
        fail('METADATA_WORKFLOW_INVALID')
    allowed = {'policy_id', 'reason'}
    if set(body) - allowed or 'policy_id' not in body:
        fail('METADATA_WORKFLOW_INVALID')
    pid = optional_id(body['policy_id'], 'METADATA_WORKFLOW_INVALID')
    if not pid:
        fail('METADATA_WORKFLOW_INVALID')
    return {'policy_id': pid, 'reason': require_text(body.get('reason', ''), 0, 1000, 'METADATA_NOTE_INVALID')}


def validate_workflow_vote(body: dict, run: dict, voter_id: str, existing_votes: list[dict]) -> dict:
    if run['status'] not in ('open', 'escalated'):
        fail('METADATA_WORKFLOW_CLOSED', Conflict)
    if voter_id == run['initiator_id']:
        fail('METADATA_REVIEWER_MUST_BE_INDEPENDENT', Forbidden)
    if not isinstance(body, dict):
        fail('METADATA_WORKFLOW_INVALID')
    allowed = {'branch_key', 'decision', 'reason'}
    if set(body) - allowed or 'decision' not in body:
        fail('METADATA_WORKFLOW_INVALID')
    decision = body['decision']
    if decision not in ('approve', 'reject'):
        fail('METADATA_DECISION_INVALID')
    branches = run.get('branches') or [{'key': 'main', 'min_approvals': 1}]
    branch_key = body.get('branch_key') or branches[0]['key']
    if not any(b['key'] == branch_key for b in branches):
        fail('METADATA_WORKFLOW_BRANCH_INVALID')
    if any(v['voter_id'] == voter_id and v['branch_key'] == branch_key for v in existing_votes):
        fail('METADATA_WORKFLOW_ALREADY_VOTED', Conflict)
    reason = require_text(body.get('reason', ''), 1 if decision == 'reject' else 0, 1000, 'METADATA_REASON_REQUIRED')
    return {'branch_key': branch_key, 'decision': decision, 'reason': reason}


def evaluate_workflow_outcome(run: dict, all_votes: list[dict]) -> tuple[str, int, int]:
    """Return (next_status, approvals_count, rejections_count)."""
    approvals = sum(1 for v in all_votes if v['decision'] == 'approve')
    rejections = sum(1 for v in all_votes if v['decision'] == 'reject')
    mode = run['mode']
    branches = run.get('branches') or [{'key': 'main', 'min_approvals': run['required_approvals']}]
    if mode == 'unanimous':
        if rejections > 0:
            return 'rejected', approvals, rejections
        if approvals >= run['required_approvals']:
            return 'approved', approvals, rejections
        return run['status'], approvals, rejections
    if mode == 'parallel_branches':
        for b in branches:
            b_votes = [v for v in all_votes if v['branch_key'] == b['key']]
            if any(v['decision'] == 'reject' for v in b_votes):
                return 'rejected', approvals, rejections
        all_satisfied = all(
            sum(1 for v in all_votes if v['branch_key'] == b['key'] and v['decision'] == 'approve') >= b.get('min_approvals', 1)
            for b in branches
        )
        if all_satisfied:
            return 'approved', approvals, rejections
        return run['status'], approvals, rejections
    # quorum mode
    if approvals >= run['required_approvals']:
        return 'approved', approvals, rejections
    if rejections >= run['required_approvals']:
        return 'rejected', approvals, rejections
    return run['status'], approvals, rejections


def compute_due_at(now_iso: str, sla_hours: int) -> str:
    dt = datetime.fromisoformat(now_iso.replace('Z', '+00:00'))
    return (dt + timedelta(hours=sla_hours)).astimezone(timezone.utc).isoformat()


def is_overdue(due_iso: str, now_iso: str) -> bool:
    due = datetime.fromisoformat(due_iso.replace('Z', '+00:00'))
    cur = datetime.fromisoformat(now_iso.replace('Z', '+00:00'))
    return cur >= due


def require_workflow_cancellable(run: dict, actor_id: str, is_owner: bool) -> None:
    if run['status'] not in ('open', 'escalated'):
        fail('METADATA_WORKFLOW_CLOSED', Conflict)
    if not (is_owner or run['initiator_id'] == actor_id):
        fail('METADATA_FORBIDDEN', Forbidden)


def require_no_open_workflow(has_open: bool) -> None:
    if has_open:
        fail('METADATA_APPROVAL_PENDING', Conflict)


def require_computed_limit(count: int) -> None:
    if count >= 24:
        fail('METADATA_SCHEMA_LIMIT', Conflict)


def branch_vote_eligible(branch: dict, is_owner: bool, user_role_ids: set[str],
                         user_dept_ids: set[str],
                         role_dept_pairs: set[tuple[str, str | None]]) -> bool:
    if is_owner:
        return True
    req_role = branch.get('role_id')
    req_dept = branch.get('department_id')
    if req_role and req_dept:
        return (req_role, req_dept) in role_dept_pairs or (
            req_role in user_role_ids and req_dept in user_dept_ids
        )
    if req_role:
        return req_role in user_role_ids
    if req_dept:
        return req_dept in user_dept_ids
    return True


def require_branch_vote_eligible(branch: dict, is_owner: bool, user_role_ids: set[str],
                                 user_dept_ids: set[str],
                                 role_dept_pairs: set[tuple[str, str | None]]) -> None:
    if not branch_vote_eligible(branch, is_owner, user_role_ids, user_dept_ids, role_dept_pairs):
        fail('METADATA_WORKFLOW_ROLE_REQUIRED', Forbidden)


def require_escalation_allowed(is_owner: bool, effective_caps: set[str]) -> None:
    if not (is_owner or 'workflows.escalate' in effective_caps):
        fail('METADATA_FORBIDDEN', Forbidden)


def require_department_manage_allowed(is_owner: bool, effective_caps: set[str]) -> None:
    if not (is_owner or 'department.manage' in effective_caps):
        fail('METADATA_FORBIDDEN', Forbidden)


def validate_workflow_policy_update(body: dict, existing: dict) -> dict:
    if not isinstance(body, dict) or not body:
        fail('METADATA_WORKFLOW_INVALID')
    allowed = {'mode', 'min_approvals', 'branches', 'sla_hours', 'escalate_to_user_id', 'escalate_to_role_id', 'active'}
    if set(body) - allowed:
        fail('METADATA_WORKFLOW_INVALID')
    mode = body.get('mode', existing['mode'])
    if mode not in WORKFLOW_MODES:
        fail('METADATA_WORKFLOW_INVALID')
    changes: dict = {}
    if 'mode' in body:
        changes['mode'] = mode
    branches = existing.get('branches') or []
    if 'branches' in body:
        raw_branches = body['branches']
        if not isinstance(raw_branches, list) or len(raw_branches) > MAX_WORKFLOW_BRANCHES:
            fail('METADATA_WORKFLOW_INVALID')
        parsed_branches = []
        seen_keys = set()
        for idx, b in enumerate(raw_branches):
            if not isinstance(b, dict):
                fail('METADATA_WORKFLOW_INVALID')
            bkey = require_code(b.get('key', f'branch_{idx + 1}'), 'METADATA_WORKFLOW_INVALID')
            if bkey in seen_keys:
                fail('METADATA_DUPLICATE_KEY')
            seen_keys.add(bkey)
            blabel = require_text(b.get('label_ar', bkey), 1, 120, 'METADATA_WORKFLOW_INVALID')
            bmin = b.get('min_approvals', 1)
            if type(bmin) is not int or not (1 <= bmin <= 10):
                fail('METADATA_WORKFLOW_INVALID')
            role_id = optional_id(b.get('role_id'), 'METADATA_WORKFLOW_INVALID')
            dept_id = optional_id(b.get('department_id'), 'METADATA_WORKFLOW_INVALID')
            parsed_branches.append({'key': bkey, 'label_ar': blabel, 'min_approvals': bmin, 'role_id': role_id, 'department_id': dept_id})
        branches = parsed_branches or [{'key': 'main', 'label_ar': 'الموافقة الرئيسية', 'min_approvals': 1, 'role_id': None, 'department_id': None}]
        changes['branches'] = branches
    if mode == 'parallel_branches' and len(branches) < 2:
        fail('METADATA_WORKFLOW_BRANCHES_REQUIRED')
    if 'min_approvals' in body or mode == 'parallel_branches':
        min_approvals = sum(b['min_approvals'] for b in branches) if mode == 'parallel_branches' else body.get('min_approvals', existing['min_approvals'])
        if type(min_approvals) is not int or not (1 <= min_approvals <= 20):
            fail('METADATA_WORKFLOW_INVALID')
        changes['min_approvals'] = min_approvals
    if 'sla_hours' in body:
        sla_hours = body['sla_hours']
        if type(sla_hours) is not int or not (1 <= sla_hours <= 720):
            fail('METADATA_WORKFLOW_INVALID')
        changes['sla_hours'] = sla_hours
    if 'escalate_to_user_id' in body:
        changes['escalate_to_user_id'] = optional_id(body['escalate_to_user_id'], 'METADATA_WORKFLOW_INVALID')
    if 'escalate_to_role_id' in body:
        changes['escalate_to_role_id'] = optional_id(body['escalate_to_role_id'], 'METADATA_WORKFLOW_INVALID')
    if 'active' in body:
        if type(body['active']) is not bool:
            fail('METADATA_WORKFLOW_INVALID')
        changes['active'] = 1 if body['active'] else 0
    return changes


def validate_batch_limit(tenant_limit: int) -> int:
    if type(tenant_limit) is not int or not (1 <= tenant_limit <= 100):
        fail('METADATA_WORKFLOW_INVALID')
    return tenant_limit
