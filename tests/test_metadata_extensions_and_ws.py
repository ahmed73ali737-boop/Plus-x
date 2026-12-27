"""End-to-end API, domain, security, and WebSocket tests for:
- R02 Bulk schema version migration & rollback
- R03 Private metadata record attachments (including TIFF rejection)
- R04 Tenant departments & custom business roles (preserving boundary B02)
- R05 Safe declarative computed fields & business aggregates
- R06 Parallel timed approval workflows, quorum voting, inbox & SLA escalation
- Real-time authenticated tenant chat WebSocket
"""
from __future__ import annotations

import io
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import insert
from starlette.websockets import WebSocketDisconnect

from app.application.ports import persistence
from app.core.security import hash_password
from app.infrastructure.persistence.tables import users
from app.server import create_app


def _seed_user(app, email: str, name: str, password: str = 'StrongPass!123'):
    uid = 'usr_' + uuid4().hex[:12]
    with app.state.engine.begin() as tx:
        tx.execute(insert(users).values(
            id=uid, email=email, name=name, role='viewer', scope_id=None,
            password_hash=hash_password(password), active=1, must_change_password=0,
            recovery_digest=None, recovery_expires_at=None,
        ))
    return {'id': uid, 'email': email, 'name': name, 'password': password}


def _login(app, email: str, password: str) -> tuple[TestClient, dict]:
    c = TestClient(app)
    r = c.post('/api/auth/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.text
    csrf = r.json()['csrf']
    return c, {'X-CSRF': csrf}


def _setup_tenant_and_members(app):
    owner_u = _seed_user(app, 'owner@ext.test', 'مالك المساحة')
    m1_u = _seed_user(app, 'member1@ext.test', 'مراجع مالي')
    m2_u = _seed_user(app, 'member2@ext.test', 'مراجع فني')
    outsider_u = _seed_user(app, 'outsider@ext.test', 'خارج المساحة')

    oc, oh = _login(app, owner_u['email'], owner_u['password'])
    mc1, mh1 = _login(app, m1_u['email'], m1_u['password'])
    mc2, mh2 = _login(app, m2_u['email'], m2_u['password'])
    outc, outh = _login(app, outsider_u['email'], outsider_u['password'])

    tr = oc.post('/api/account/tenants', json={'name': 'شركة التكامل', 'request_key': 'req_' + uuid4().hex}, headers=oh)
    assert tr.status_code == 200, tr.text
    tid = tr.json()['id']

    for client, headers in ((mc1, mh1), (mc2, mh2)):
        inv = oc.post(f'/api/account/tenants/{tid}/invitations', json={}, headers=oh)
        assert inv.status_code == 200, inv.text
        acc = client.post('/api/account/tenants/invitations/accept', json={'token': inv.json()['token']}, headers=headers)
        assert acc.status_code == 200, acc.text

    return {
        'tid': tid,
        'owner': (owner_u, oc, oh),
        'm1': (m1_u, mc1, mh1),
        'm2': (m2_u, mc2, mh2),
        'outsider': (outsider_u, outc, outh),
    }


def _sample_schema(code: str = 'purchase-orders', *, extra_field: bool = False):
    fields = [
        {'key': 'title', 'label': {'ar': 'العنوان', 'en': 'Title'}, 'help': {'ar': '', 'en': ''},
         'type': 'text', 'required': True, 'max_length': 160, 'section': 'main',
         'read_roles': ['owner', 'member'], 'write_roles': ['owner', 'member'], 'visible_when': None, 'required_when': None},
        {'key': 'qty', 'label': {'ar': 'الكمية', 'en': 'Qty'}, 'help': {'ar': '', 'en': ''},
         'type': 'integer', 'required': True, 'min': 1, 'max': 100000, 'section': 'main',
         'read_roles': ['owner', 'member'], 'write_roles': ['owner', 'member'], 'visible_when': None, 'required_when': None},
        {'key': 'unit_price', 'label': {'ar': 'سعر الوحدة', 'en': 'Unit Price'}, 'help': {'ar': '', 'en': ''},
         'type': 'decimal', 'required': True, 'section': 'main',
         'read_roles': ['owner', 'member'], 'write_roles': ['owner', 'member'], 'visible_when': None, 'required_when': None},
        {'key': 'category', 'label': {'ar': 'التصنيف', 'en': 'Category'}, 'help': {'ar': '', 'en': ''},
         'type': 'enum', 'required': False, 'section': 'main',
         'options': [{'value': 'ops', 'label': {'ar': 'تشغيل', 'en': 'Ops'}}, {'value': 'it', 'label': {'ar': 'تقنية', 'en': 'IT'}}],
         'read_roles': ['owner', 'member'], 'write_roles': ['owner', 'member'], 'visible_when': None, 'required_when': None},
    ]
    if extra_field:
        fields.append({
            'key': 'cost_center', 'label': {'ar': 'مركز التكلفة', 'en': 'Cost Center'}, 'help': {'ar': '', 'en': ''},
            'type': 'text', 'required': True, 'max_length': 64, 'section': 'main',
            'read_roles': ['owner', 'member'], 'write_roles': ['owner', 'member'], 'visible_when': None, 'required_when': None,
        })
    return {
        'schema_version': 1, 'code': code, 'family': 'order',
        'label': {'ar': 'أوامر الشراء', 'en': 'Purchase Orders'},
        'description': {'ar': 'سجلات أوامر الشراء المحلية', 'en': 'Local purchase orders'},
        'title_field': 'title',
        'fields': fields,
        'sections': [{'key': 'main', 'label': {'ar': 'البيانات الأساسية', 'en': 'General'}}],
        'list_columns': ['title', 'qty', 'unit_price'],
        'numbering': {'prefix': 'PO', 'pad': 5},
        'states': [
            {'key': 'draft', 'label': {'ar': 'مسودة', 'en': 'Draft'}, 'initial': True, 'terminal': False, 'editable': True},
            {'key': 'approved', 'label': {'ar': 'معتمد', 'en': 'Approved'}, 'initial': False, 'terminal': True, 'editable': False},
        ],
        'transitions': [
            {'key': 'approve_order', 'label': {'ar': 'اعتماد الأمر', 'en': 'Approve Order'},
             'from': ['draft'], 'to': 'approved', 'roles': ['owner', 'member'],
             'require_reason': False, 'required_fields': [], 'guards': None,
             'requires_approval': False, 'approver_roles': ['owner'], 'approval_hours': 24, 'set_values': {}},
        ],
        'access': {a: ['owner', 'member'] for a in ('read', 'create', 'update', 'transition', 'archive', 'assign', 'comment', 'export')},
    }


def _publish_definition(env, schema, *, def_id: str | None = None, rev: int | None = None):
    tid = env['tid']
    _, oc, oh = env['owner']
    m1_u, mc1, mh1 = env['m1']
    base = f'/api/account/tenants/{tid}/metadata'
    if def_id is None:
        r = oc.post(base + '/definitions', json={'schema': schema, 'request_key': 'def_' + uuid4().hex}, headers=oh)
        assert r.status_code == 200, r.text
        defn = r.json()['definition']
    else:
        r = oc.put(f'{base}/definitions/{def_id}', json={'schema': schema, 'revision': rev, 'request_key': 'upd_' + uuid4().hex}, headers=oh)
        assert r.status_code == 200, r.text
        defn = r.json()['definition']
    sub = oc.post(f'{base}/definitions/{defn["id"]}/submit', json={
        'reviewer_id': m1_u['id'], 'revision': defn['revision'], 'request_key': 'sub_' + uuid4().hex,
    }, headers=oh)
    assert sub.status_code == 200, sub.text
    sub_rev = sub.json()['definition']['revision']
    dec = mc1.post(f'{base}/definitions/{defn["id"]}/decision', json={
        'decision': 'approve', 'reason': 'معتمد', 'revision': sub_rev, 'request_key': 'dec_' + uuid4().hex,
    }, headers=mh1)
    assert dec.status_code == 200, dec.text
    return dec.json()['definition']


def test_departments_and_custom_business_roles_preserve_b02_and_isolation(tmp_path):
    app = create_app('sqlite:///' + (tmp_path / 'dept.sqlite').as_posix(), origin='http://testserver', seed_demo=False)
    env = _setup_tenant_and_members(app)
    tid = env['tid']
    owner_u, oc, oh = env['owner']
    m1_u, mc1, mh1 = env['m1']
    _, outc, outh = env['outsider']
    base = f'/api/account/tenants/{tid}'

    # Member cannot create department
    assert mc1.post(base + '/departments', json={'code': 'fin', 'name_ar': 'المالية', 'name_en': 'Finance'}, headers=mh1).status_code == 403
    # Outsider cannot read departments
    assert outc.get(base + '/departments').status_code in (403, 404)

    # Owner creates parent and child department
    d1 = oc.post(base + '/departments', json={'code': 'fin', 'name_ar': 'الإدارة المالية', 'name_en': 'Finance', 'head_user_id': m1_u['id']}, headers=oh)
    assert d1.status_code == 200, d1.text
    d1_id = d1.json()['department']['id']

    d2 = oc.post(base + '/departments', json={'code': 'audit', 'name_ar': 'التدقيق الداخلي', 'name_en': 'Internal Audit', 'parent_id': d1_id}, headers=oh)
    assert d2.status_code == 200, d2.text
    d2_id = d2.json()['department']['id']

    # Prevent hierarchy cycle (setting d1 parent to its child d2)
    cyc = oc.patch(f'{base}/departments/{d1_id}', json={'parent_id': d2_id}, headers=oh)
    assert cyc.status_code == 422 and cyc.json()['detail'] == 'TENANT_DEPARTMENT_CYCLE'

    # Create custom business role & assign to member1
    br = oc.post(base + '/business-roles', json={
        'code': 'fin_reviewer', 'name_ar': 'مراجع مالي', 'name_en': 'Finance Reviewer',
        'department_id': d1_id, 'capabilities': ['records.read', 'records.approve', 'analytics.view'],
    }, headers=oh)
    assert br.status_code == 200, br.text
    role_id = br.json()['role']['id']

    asg = oc.post(f'{base}/business-roles/{role_id}/assignments', json={'user_id': m1_u['id']}, headers=oh)
    assert asg.status_code == 200, asg.text
    asg_id = asg.json()['assignment']['id']

    # Duplicate active assignment rejected
    dup = oc.post(f'{base}/business-roles/{role_id}/assignments', json={'user_id': m1_u['id']}, headers=oh)
    assert dup.status_code == 409

    # Member sees effective business roles & capabilities; native user role remains untouched (B02)
    me_roles = mc1.get(base + '/business-roles/me')
    assert me_roles.status_code == 200
    assert 'records.approve' in me_roles.json()['effective_capabilities']
    assert me_roles.json()['roles'][0]['department_name_ar'] == 'الإدارة المالية'
    with app.state.engine.begin() as tx:
        assert persistence.identity.user(tx, m1_u['id'])['role'] == 'viewer'

    # Revoke & cleanup
    assert oc.delete(f'{base}/business-roles/assignments/{asg_id}', headers=oh).status_code == 200
    assert mc1.get(base + '/business-roles/me').json()['roles'] == []
    assert oc.delete(f'{base}/business-roles/{role_id}', headers=oh).status_code == 200
    assert oc.delete(f'{base}/departments/{d2_id}', headers=oh).status_code == 200


def test_attachments_computed_aggregates_migrations_and_parallel_workflows(tmp_path):
    app = create_app('sqlite:///' + (tmp_path / 'ext.sqlite').as_posix(), origin='http://testserver', seed_demo=False)
    env = _setup_tenant_and_members(app)
    tid = env['tid']
    _, oc, oh = env['owner']
    _, mc1, mh1 = env['m1']
    _, mc2, mh2 = env['m2']
    base = f'/api/account/tenants/{tid}/metadata'

    # 1. Publish definition v1 & create 2 records
    d_v1 = _publish_definition(env, _sample_schema())
    r1 = oc.post(base + '/records', json={
        'definition_id': d_v1['id'],
        'values': {'title': 'خوادم', 'qty': 2, 'unit_price': '150.5', 'category': 'it'},
        'request_key': 'rec_' + uuid4().hex,
    }, headers=oh)
    assert r1.status_code == 200, r1.text
    rec1_id = r1.json()['record']['id']

    r2 = oc.post(base + '/records', json={
        'definition_id': d_v1['id'],
        'values': {'title': 'مكاتب', 'qty': 4, 'unit_price': '100', 'category': 'ops'},
        'request_key': 'rec_' + uuid4().hex,
    }, headers=oh)
    assert r2.status_code == 200, r2.text

    # 2. R03: Private record attachments (valid PDF + PNG + reject TIFF disguised as PNG + download + delete)
    pdf_bytes = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n'
    up_pdf = oc.post(
        f'{base}/records/{rec1_id}/attachments?filename=quote.pdf&content_type=application/pdf&field_key=attachment',
        content=pdf_bytes, headers={**oh, 'Content-Type': 'application/octet-stream'},
    )
    assert up_pdf.status_code == 200, up_pdf.text
    att_id = up_pdf.json()['attachment']['id']

    # Reject TIFF bytes (CVE-2026-137940 defense-in-depth)
    tiff_buf = io.BytesIO()
    img = Image.new('I', (2, 2))
    img.putpixel((0, 0), -2147483648)
    img.save(tiff_buf, format='TIFF')
    bad_up = oc.post(
        f'{base}/records/{rec1_id}/attachments?filename=bad.png&content_type=image/png',
        content=tiff_buf.getvalue(), headers={**oh, 'Content-Type': 'application/octet-stream'},
    )
    assert bad_up.status_code == 422 and bad_up.json()['detail'] == 'METADATA_ATTACHMENT_PAYLOAD_INVALID'

    # Download private attachment with strict download hardening headers
    dl = mc1.get(f'{base}/records/{rec1_id}/attachments/{att_id}/download')
    assert dl.status_code == 200 and dl.content == pdf_bytes
    assert dl.headers.get('x-content-type-options') == 'nosniff'
    assert 'attachment;' in dl.headers.get('content-disposition', '')
    assert 'no-store' in dl.headers.get('cache-control', '')
    assert oc.delete(f'{base}/records/{rec1_id}/attachments/{att_id}', headers=oh).status_code == 200
    assert mc1.get(f'{base}/records/{rec1_id}/attachments/{att_id}/download').status_code == 404

    # 3. R05: Safe computed fields & business aggregates
    bad_expr = oc.post(f'{base}/definitions/{d_v1["id"]}/computed-fields', json={
        'field_key': 'evil', 'label_ar': 'خطر', 'label_en': 'Evil', 'expression': '__import__("os")',
    }, headers=oh)
    assert bad_expr.status_code == 422

    cf = oc.post(f'{base}/definitions/{d_v1["id"]}/computed-fields', json={
        'field_key': 'total_with_vat', 'label_ar': 'الإجمالي شامل الضريبة', 'label_en': 'Total with VAT',
        'expression': 'round(qty * unit_price * 1.15, 2)', 'precision': 2, 'unit': 'SAR',
    }, headers=oh)
    assert cf.status_code == 200, cf.text

    comp_vals = mc1.get(f'{base}/records/{rec1_id}/computed')
    assert comp_vals.status_code == 200
    # 2 * 150.5 * 1.15 = 346.15
    assert comp_vals.json()['computed'][0]['value'] == '346.15'

    agg = mc1.get(f'{base}/records-aggregates?definition_id={d_v1["id"]}&metric_field=total_with_vat&group_by=category')
    assert agg.status_code == 200, agg.text
    # rec1=346.15, rec2=4*100*1.15=460 -> sum=806.15, avg=403.08
    assert agg.json()['overall']['sum'] == '806.15'
    assert agg.json()['overall']['record_count'] == 2
    assert len(agg.json()['groups']) == 2

    # 4. R06: Parallel branches workflow + independence + auto-transition + SLA escalation
    pol = oc.post(f'{base}/definitions/{d_v1["id"]}/workflow-policies', json={
        'transition_key': 'approve_order', 'mode': 'parallel_branches', 'sla_hours': 12,
        'branches': [
            {'key': 'finance', 'label_ar': 'المراجعة المالية', 'min_approvals': 1},
            {'key': 'technical', 'label_ar': 'المراجعة الفنية', 'min_approvals': 1},
        ],
    }, headers=oh)
    assert pol.status_code == 200, pol.text
    pol_id = pol.json()['policy']['id']

    run_res = oc.post(f'{base}/records/{rec1_id}/workflows', json={'policy_id': pol_id, 'reason': 'اعتماد عاجل'}, headers=oh)
    assert run_res.status_code == 200, run_res.text
    run_id = run_res.json()['run']['id']

    # Initiator cannot vote on own workflow run
    self_vote = oc.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'finance', 'decision': 'approve'}, headers=oh)
    assert self_vote.status_code == 403 and self_vote.json()['detail'] == 'METADATA_REVIEWER_MUST_BE_INDEPENDENT'

    # Escalate run manually (owner) and verify inbox
    esc = oc.post(f'{base}/workflows/process-escalations?run_id={run_id}', headers=oh)
    assert esc.status_code == 200 and esc.json()['escalated_count'] == 1
    inbox = mc1.get(base + '/workflows/inbox')
    assert inbox.status_code == 200 and len(inbox.json()['runs']) == 1

    # Branch 1 vote by member1 -> still escalated/open
    v1 = mc1.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'finance', 'decision': 'approve', 'reason': 'موافق ماليًا'}, headers=mh1)
    assert v1.status_code == 200 and v1.json()['run']['status'] == 'escalated' and not v1.json()['transition_applied']

    # Duplicate vote on same branch rejected
    dup_v = mc1.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'finance', 'decision': 'approve'}, headers=mh1)
    assert dup_v.status_code == 409

    # Branch 2 vote by member2 -> approved & record transitions from draft -> approved!
    v2 = mc2.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'technical', 'decision': 'approve', 'reason': 'موافق فنيًا'}, headers=mh2)
    assert v2.status_code == 200 and v2.json()['run']['status'] == 'approved' and v2.json()['transition_applied'] is True
    assert oc.get(f'{base}/records/{rec1_id}').json()['record']['state'] == 'approved'

    # 5. R02: Publish v2 with new required field `cost_center`, preview migration, commit, and rollback!
    d_v2 = _publish_definition(env, _sample_schema(extra_field=True), def_id=d_v1['id'], rev=d_v1['revision'])
    assert d_v2['published_version'] == 2

    # Dry-run without default reports errors
    bad_prev = oc.post(f'{base}/definitions/{d_v1["id"]}/migrations/preview', json={
        'from_version': 1, 'to_version': 2, 'field_mapping': {}, 'defaults': {},
    }, headers=oh)
    assert bad_prev.status_code == 200 and bad_prev.json()['error_count'] == 2

    # Dry-run with default passes 2/2
    good_prev = oc.post(f'{base}/definitions/{d_v1["id"]}/migrations/preview', json={
        'from_version': 1, 'to_version': 2, 'field_mapping': {}, 'defaults': {'cost_center': 'CC-100'},
    }, headers=oh)
    assert good_prev.status_code == 200 and good_prev.json()['valid_count'] == 2 and good_prev.json()['error_count'] == 0
    phash = good_prev.json()['preview_hash']

    # Commit migration
    comm = oc.post(f'{base}/definitions/{d_v1["id"]}/migrations', json={
        'from_version': 1, 'to_version': 2, 'field_mapping': {}, 'defaults': {'cost_center': 'CC-100'},
        'preview_hash': phash, 'reason': 'ترقية لإصدار مراكز التكلفة',
    }, headers=oh)
    assert comm.status_code == 200 and comm.json()['migration']['migrated_count'] == 2
    mig_id = comm.json()['migration']['id']
    rec1_after = oc.get(f'{base}/records/{rec1_id}').json()['record']
    assert rec1_after['definition_version'] == 2 and rec1_after['values']['cost_center'] == 'CC-100'

    # Rollback migration restores v1 and original values!
    rb = oc.post(f'{base}/definitions/{d_v1["id"]}/migrations/{mig_id}/rollback', json={'reason': 'مراجعة إضافية'}, headers=oh)
    assert rb.status_code == 200 and rb.json()['restored_count'] == 2
    rec1_restored = oc.get(f'{base}/records/{rec1_id}').json()['record']
    assert rec1_restored['definition_version'] == 1 and 'cost_center' not in rec1_restored['values']


def test_tenant_chat_websocket_auth_and_live_broadcast(tmp_path):
    app = create_app('sqlite:///' + (tmp_path / 'ws.sqlite').as_posix(), origin='http://testserver', seed_demo=False)
    env = _setup_tenant_and_members(app)
    tid = env['tid']
    owner_u, oc, oh = env['owner']
    m1_u, mc1, mh1 = env['m1']
    _, outc, _ = env['outsider']

    room_res = oc.post(f'/api/account/tenants/{tid}/chat/rooms', json={
        'name': 'غرفة العمليات المباشرة',
        'participant_ids': [owner_u['id'], m1_u['id']],
        'request_key': 'rm_' + uuid4().hex,
    }, headers=oh)
    assert room_res.status_code == 200, room_res.text
    rid = room_res.json()['id']

    # Outsider cannot connect to room WebSocket
    try:
        with outc.websocket_connect(f'/api/account/tenants/{tid}/chat/rooms/{rid}/ws') as ws:
            ws.receive_json()
            assert False, 'Outsider should not connect to room WebSocket'
    except WebSocketDisconnect:
        pass

    # Authenticated participant connects, pings, and receives live message broadcast
    with mc1.websocket_connect(f'/api/account/tenants/{tid}/chat/rooms/{rid}/ws') as ws:
        hello = ws.receive_json()
        assert hello['type'] == 'connected' and hello['room_id'] == rid
        ws.send_text('ping')
        assert ws.receive_json()['type'] == 'pong'

        sent = oc.post(f'/api/account/tenants/{tid}/chat/rooms/{rid}/messages', json={
            'body': 'رسالة فورية عبر WebSocket', 'request_key': 'msg_' + uuid4().hex,
        }, headers=oh)
        assert sent.status_code == 200, sent.text

        live = ws.receive_json()
        assert live['type'] == 'message' and live['room_id'] == rid


def test_role_dept_workflow_enforcement_capabilities_retention_and_python_sdk(tmp_path):
    import socket
    import threading
    import time
    import uvicorn
    from sdk.python.pulsex_sdk.client import PulseXClient

    app = create_app('sqlite:///' + (tmp_path / 'enforced.sqlite').as_posix(), origin='http://testserver', seed_demo=False)
    env = _setup_tenant_and_members(app)
    tid = env['tid']
    owner_u, oc, oh = env['owner']
    m1_u, mc1, mh1 = env['m1']
    m2_u, mc2, mh2 = env['m2']
    base = f'/api/account/tenants/{tid}/metadata'

    # Create departments & custom business roles
    fin_dept = oc.post(f'/api/account/tenants/{tid}/departments', json={
        'code': 'fin', 'name_ar': 'المالية', 'name_en': 'Finance',
    }, headers=oh).json()['department']
    tech_dept = oc.post(f'/api/account/tenants/{tid}/departments', json={
        'code': 'tech', 'name_ar': 'التقنية', 'name_en': 'Tech',
    }, headers=oh).json()['department']

    fin_role = oc.post(f'/api/account/tenants/{tid}/business-roles', json={
        'code': 'fin_approver', 'name_ar': 'معتمد مالي', 'name_en': 'Finance Approver',
        'department_id': fin_dept['id'],
        'capabilities': ['records.approve', 'workflows.escalate'],
    }, headers=oh).json()['role']
    attach_role = oc.post(f'/api/account/tenants/{tid}/business-roles', json={
        'code': 'tech_archivist', 'name_ar': 'أمين مرفقات تقنية', 'name_en': 'Tech Archivist',
        'department_id': tech_dept['id'],
        'capabilities': ['records.attachments'],
    }, headers=oh).json()['role']

    # Assign fin_role to m1 (in fin_dept) and attach_role to m2 (in tech_dept)
    assert oc.post(f'/api/account/tenants/{tid}/business-roles/{fin_role["id"]}/assignments', json={
        'user_id': m1_u['id'], 'department_id': fin_dept['id'],
    }, headers=oh).status_code == 200
    assert oc.post(f'/api/account/tenants/{tid}/business-roles/{attach_role["id"]}/assignments', json={
        'user_id': m2_u['id'], 'department_id': tech_dept['id'],
    }, headers=oh).status_code == 200

    # Publish schema where regular members can read, NOT update (so only owner or records.attachments cap can attach)
    schema = _sample_schema()
    schema['access']['update'] = ['owner']
    defn = _publish_definition(env, schema)
    rec = oc.post(base + '/records', json={
        'definition_id': defn['id'], 'values': {'title': 'طلب صرف', 'unit_price': '500.00', 'qty': 2, 'category': 'ops'},
        'request_key': 'rk_' + uuid4().hex,
    }, headers=oh).json()['record']

    # m1 lacks records.attachments -> forbidden (403); m2 holds records.attachments -> allowed (200)!
    m1_att = mc1.post(f'{base}/records/{rec["id"]}/attachments?filename=nope.txt&content_type=text/plain', content=b'no', headers=mh1)
    assert m1_att.status_code == 403
    m2_att_list = mc2.get(f'{base}/records/{rec["id"]}/attachments')
    assert m2_att_list.status_code == 200 and m2_att_list.json()['can_upload'] is True
    m2_att = mc2.post(f'{base}/records/{rec["id"]}/attachments?filename=spec.txt&content_type=text/plain', content=b'technical spec', headers=mh2)
    assert m2_att.status_code == 200, m2_att.text

    # Create parallel workflow policy requiring fin_role + fin_dept on branch 1, and tech_dept on branch 2
    pol_res = oc.post(f'{base}/definitions/{defn["id"]}/workflow-policies', json={
        'transition_key': 'approve_order',
        'mode': 'parallel_branches',
        'sla_hours': 24,
        'escalate_to_role_id': fin_role['id'],
        'branches': [
            {'key': 'finance', 'label_ar': 'الموافقة المالية', 'min_approvals': 1, 'role_id': fin_role['id'], 'department_id': fin_dept['id']},
            {'key': 'technical', 'label_ar': 'الموافقة التقنية', 'min_approvals': 1, 'department_id': tech_dept['id']},
        ],
    }, headers=oh)
    assert pol_res.status_code == 200, pol_res.text
    pol_id = pol_res.json()['policy']['id']

    # Start workflow run
    run = oc.post(f'{base}/records/{rec["id"]}/workflows', json={'policy_id': pol_id, 'reason': 'اختبار الأدوار'}, headers=oh).json()['run']
    run_id = run['id']

    # Verify branch role/dept enforcement: m2 cannot vote on finance branch -> 403 METADATA_WORKFLOW_ROLE_REQUIRED
    bad_vote = mc2.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'finance', 'decision': 'approve'}, headers=mh2)
    assert bad_vote.status_code == 403 and bad_vote.json()['detail'] == 'METADATA_WORKFLOW_ROLE_REQUIRED'

    # m1 cannot vote on technical branch -> 403 METADATA_WORKFLOW_ROLE_REQUIRED
    bad_vote2 = mc1.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'technical', 'decision': 'approve'}, headers=mh1)
    assert bad_vote2.status_code == 403 and bad_vote2.json()['detail'] == 'METADATA_WORKFLOW_ROLE_REQUIRED'

    # m1 holds workflows.escalate capability -> can_escalate is True & can trigger escalation; m2 cannot!
    m1_inbox = mc1.get(base + '/workflows/inbox').json()
    m2_inbox = mc2.get(base + '/workflows/inbox').json()
    assert m1_inbox['can_escalate'] is True and m2_inbox['can_escalate'] is False
    assert mc2.post(f'{base}/workflows/process-escalations?run_id={run_id}', headers=mh2).status_code == 403
    esc_m1 = mc1.post(f'{base}/workflows/process-escalations?run_id={run_id}', headers=mh1)
    assert esc_m1.status_code == 200 and esc_m1.json()['escalated_count'] == 1

    # Eligible voters approve their respective branches -> run approves & transitions record!
    assert mc1.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'finance', 'decision': 'approve'}, headers=mh1).status_code == 200
    v2 = mc2.post(f'{base}/workflows/{run_id}/vote', json={'branch_key': 'technical', 'decision': 'approve'}, headers=mh2)
    assert v2.status_code == 200 and v2.json()['run']['status'] == 'approved' and v2.json()['transition_applied'] is True

    # Retention preview includes all 9 new 091 tables and attachment bytes!
    ret = oc.get(f'/api/account/tenants/{tid}/closure/retention-preview')
    assert ret.status_code == 200, ret.text
    inv = ret.json()['inventory']
    counts = {c['category']: c['records'] for c in inv['categories']}
    assert counts['tenant_departments'] == 2
    assert counts['tenant_business_roles'] == 2
    assert counts['tenant_business_role_assignments'] == 2
    assert counts['metadata_record_attachments'] == 1
    assert counts['metadata_workflow_policies'] == 1
    assert counts['metadata_workflow_runs'] == 1
    assert counts['metadata_workflow_votes'] == 2
    assert 'metadata_schema_migrations' in counts and 'metadata_computed_fields' in counts
    assert inv['registered_metadata_attachment_bytes'] == len(b'technical spec')

    # Live Python SDK round-trip against real local server
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    origin = f'http://127.0.0.1:{port}'
    app2 = create_app('sqlite:///' + (tmp_path / 'enforced.sqlite').as_posix(), origin=origin, seed_demo=False)
    server = uvicorn.Server(uvicorn.Config(app2, host='127.0.0.1', port=port, log_level='error'))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        sdk = PulseXClient(origin)
        for _ in range(50):
            try:
                if sdk.health().get('status') == 'ok':
                    break
            except Exception:
                time.sleep(0.05)
        sdk.login(owner_u['email'], owner_u['password'])
        assert len(sdk.tenant_departments(tid)['departments']) == 2
        assert sdk.my_business_roles(tid)['owner'] is True
        assert len(sdk.list_workflow_policies(tid, defn['id'])['policies']) == 1
        att_up = sdk.upload_record_attachment(tid, rec['id'], 'sdk.txt', 'text/plain', b'hello sdk')
        att_id = att_up['attachment']['id']
        assert sdk.download_record_attachment(tid, rec['id'], att_id) == b'hello sdk'
        assert sdk.delete_record_attachment(tid, rec['id'], att_id)['deleted'] is True
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_audit_projection_dept_manage_patch_overview_and_sla_worker(tmp_path):
    import json
    import os
    import subprocess
    import sys
    from sqlalchemy import update
    from app.infrastructure.persistence.metadata_extension_tables import workflow_runs
    from tools.local_schedule import launch

    db_file = tmp_path / 'worker_audit.sqlite'
    db_url = 'sqlite:///' + db_file.as_posix()
    app = create_app(db_url, origin='http://testserver', seed_demo=False)
    env = _setup_tenant_and_members(app)
    tid = env['tid']
    owner_u, oc, oh = env['owner']
    m1_u, mc1, mh1 = env['m1']
    m2_u, mc2, mh2 = env['m2']
    base = f'/api/account/tenants/{tid}/metadata'

    # 1. Assign `department.manage` role to m1 -> m1 can create/update/delete departments, NOT business roles!
    coord_role = oc.post(f'/api/account/tenants/{tid}/business-roles', json={
        'code': 'org_coord', 'name_ar': 'منسق تنظيمي', 'name_en': 'Org Coordinator',
        'capabilities': ['department.manage'],
    }, headers=oh).json()['role']
    assert oc.post(f'/api/account/tenants/{tid}/business-roles/{coord_role["id"]}/assignments', json={
        'user_id': m1_u['id'],
    }, headers=oh).status_code == 200

    assert mc1.get(f'/api/account/tenants/{tid}/departments').json()['can_manage'] is True
    assert mc2.get(f'/api/account/tenants/{tid}/departments').json()['can_manage'] is False
    d_created = mc1.post(f'/api/account/tenants/{tid}/departments', json={
        'code': 'ops_unit', 'name_ar': 'وحدة العمليات', 'name_en': 'Ops Unit',
    }, headers=mh1)
    assert d_created.status_code == 200, d_created.text
    dept_id = d_created.json()['department']['id']
    assert mc1.patch(f'/api/account/tenants/{tid}/departments/{dept_id}', json={
        'name_ar': 'إدارة العمليات المحدثة',
    }, headers=mh1).status_code == 200
    # m1 still cannot create or assign custom business roles (owner-only prevents privilege escalation)
    assert mc1.post(f'/api/account/tenants/{tid}/business-roles', json={
        'code': 'hacker', 'name_ar': 'اختراق', 'name_en': 'Hack', 'capabilities': ['workflows.escalate'],
    }, headers=mh1).status_code == 403

    # 2. Publish definition, create & PATCH computed field, create & PATCH workflow policy
    defn = _publish_definition(env, _sample_schema())
    cf = oc.post(f'{base}/definitions/{defn["id"]}/computed-fields', json={
        'field_key': 'gross_total', 'label_ar': 'الإجمالي', 'label_en': 'Total',
        'expression': 'qty * unit_price', 'precision': 2, 'unit': 'YER',
    }, headers=oh)
    assert cf.status_code == 200, cf.text
    cf_id = cf.json()['computed_field']['id']
    cf_up = oc.patch(f'{base}/definitions/{defn["id"]}/computed-fields/{cf_id}', json={
        'label_ar': 'الإجمالي مع الضريبة', 'expression': 'round(qty * unit_price * 1.05, 2)', 'precision': 2, 'unit': 'SAR',
    }, headers=oh)
    assert cf_up.status_code == 200 and cf_up.json()['computed_field']['unit'] == 'SAR'

    pol = oc.post(f'{base}/definitions/{defn["id"]}/workflow-policies', json={
        'transition_key': 'approve_order', 'mode': 'quorum', 'min_approvals': 1, 'sla_hours': 24,
    }, headers=oh)
    assert pol.status_code == 200, pol.text
    pol_id = pol.json()['policy']['id']
    pol_up = oc.patch(f'{base}/definitions/{defn["id"]}/workflow-policies/{pol_id}', json={
        'sla_hours': 4, 'escalate_to_user_id': m2_u['id'],
    }, headers=oh)
    assert pol_up.status_code == 200 and pol_up.json()['policy']['sla_hours'] == 4

    # 3. Create record & start workflow run, force due_at in the past, verify Tenant Overview workspace counts
    rec = oc.post(base + '/records', json={
        'definition_id': defn['id'],
        'values': {'title': 'أمر تشغيل', 'qty': 4, 'unit_price': '100.00', 'category': 'ops'},
        'request_key': 'rk_' + uuid4().hex,
    }, headers=oh).json()['record']
    comp_vals = oc.get(f'{base}/records/{rec["id"]}/computed').json()['computed']
    assert comp_vals[0]['value'] == '420' and comp_vals[0]['unit'] == 'SAR'

    wfr = oc.post(f'{base}/records/{rec["id"]}/workflows', json={
        'policy_id': pol_id, 'reason': 'SECRET_FREE_TEXT_REASON',
    }, headers=oh).json()['run']
    with app.state.engine.begin() as tx:
        tx.execute(update(workflow_runs).where(workflow_runs.c.id == wfr['id']).values(due_at='2020-01-01T00:00:00+00:00'))

    ov = oc.get(f'/api/account/tenants/{tid}/overview')
    assert ov.status_code == 200, ov.text
    ws = ov.json()['workspace']
    assert ws == {
        'departments': 1,
        'business_roles': 1,
        'role_assignments': 1,
        'published_definitions': 1,
        'metadata_records': 1,
        'open_workflows': 1,
        'overdue_workflows': 1,
    }

    # 4. Run finite CLI worker in dry-run, then via local_schedule.py `workflows` queue!
    worker_env = {**os.environ, 'DATABASE_URL': db_url, 'PX_APPROVED_SCHEDULE': 'workflows'}
    dry = subprocess.run(
        [sys.executable, 'tools/metadata_workflow_escalation_worker.py', '--tenant-limit', '10'],
        env=worker_env, check=True, capture_output=True, text=True,
    )
    dry_json = json.loads(dry.stdout)
    assert dry_json['mode'] == 'dry_run' and dry_json['overdue_runs'] == 1 and dry_json['escalated_runs'] == 0

    assert launch(worker_env, 'workflows') == 0
    inbox_after = oc.get(base + '/workflows/inbox').json()['runs']
    assert inbox_after[0]['status'] == 'escalated' and inbox_after[0]['escalated_to'] == m2_u['id']

    # 5. Public tenant audit view surfaces all new activity types and strips any free-text reason!
    audit_res = oc.get(f'/api/account/tenants/{tid}/audit?limit=50')
    assert audit_res.status_code == 200, audit_res.text
    assert 'SECRET_FREE_TEXT_REASON' not in audit_res.text
    actions = {e['action'] for e in audit_res.json()['events']}
    assert {
        'tenant_business_role_created',
        'tenant_business_role_assigned',
        'tenant_department_created',
        'tenant_department_updated',
        'metadata_computed_field_created',
        'metadata_computed_field_updated',
        'metadata_workflow_policy_created',
        'metadata_workflow_policy_updated',
        'metadata_workflow_started',
        'metadata_workflow_escalated',
    } <= actions
    filtered = oc.get(f'/api/account/tenants/{tid}/audit', params={'action': 'metadata_workflow_escalated'})
    assert filtered.status_code == 200 and len(filtered.json()['events']) == 1
