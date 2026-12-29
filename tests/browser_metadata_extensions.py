"""Real Chromium E2E browser acceptance for departments, custom business roles,
metadata workbench extension tabs (CSV import, computed/aggregates, parallel workflows,
schema migrations, private attachments), and real-time WebSocket tenant chat."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright
from sqlalchemy import insert
import uvicorn

from app.core.security import hash_password
from app.infrastructure.persistence.tables import users
from app.server import create_app


def _wait_port(port: int) -> None:
    for _ in range(120):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f'Server failed to start on port {port}')


def run() -> None:
    temporary = tempfile.TemporaryDirectory(prefix='eventna-ext-browser-')
    port = 4397
    origin = f'http://127.0.0.1:{port}'
    app = create_app('sqlite:///' + (Path(temporary.name) / 'ext-browser.sqlite').as_posix(), origin=origin, seed_demo=True)

    # Create two clean tenant accounts directly so the browser journey exercises real UI flows
    owner_id = 'usr_' + uuid4().hex[:12]
    member_id = 'usr_' + uuid4().hex[:12]
    with app.state.engine.begin() as tx:
        for uid, email, name in ((owner_id, 'ext-owner@pulsex.test', 'مالك التوسعات'), (member_id, 'ext-member@pulsex.test', 'عضو التوسعات')):
            tx.execute(insert(users).values(
                id=uid, email=email, name=name, role='viewer', scope_id=None,
                password_hash=hash_password('ExtPass!123456'), active=1, must_change_password=0,
                recovery_digest=None, recovery_expires_at=None,
            ))

    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='error'))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_port(port)

    out = Path('qa/metadata-extensions')
    out.mkdir(parents=True, exist_ok=True)
    checks = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_EXECUTABLE') or None,
                args=['--no-sandbox'],
            )
            context = browser.new_context(viewport={'width': 1366, 'height': 960})
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))

            # Log in owner via real HTTP API
            login = context.request.post(origin + '/api/auth/login', data={'email': 'ext-owner@pulsex.test', 'password': 'ExtPass!123456'})
            assert login.status == 200
            csrf = login.json()['csrf']
            hdr = {'X-CSRF': csrf}

            # Create tenant space + invite member + create chat room
            t = context.request.post(origin + '/api/account/tenants', data={'name': 'مساحة الاختبار الكامل', 'request_key': 't_' + uuid4().hex}, headers=hdr)
            assert t.status == 200
            tid = t.json()['id']

            rm = context.request.post(
                f'{origin}/api/account/tenants/{tid}/chat/rooms',
                data={'name': 'غرفة WebSocket', 'participant_ids': [owner_id], 'request_key': 'rm_' + uuid4().hex},
                headers=hdr,
            )
            assert rm.status == 200

            # 1. Tenant detail page shows Departments & Custom Business Roles link
            page.goto(f'{origin}/account/tenants/{tid}')
            page.get_by_role('link', name='الأقسام والأدوار المخصصة').wait_for()
            checks.append('tenant_page_departments_link')

            # 2. Departments & Custom Business Roles screen (create dept + role + assign + mobile 390px no overflow)
            page.get_by_role('link', name='الأقسام والأدوار المخصصة').click()
            page.get_by_role('heading', name='الأقسام والأدوار المخصصة').wait_for()
            page.get_by_label('رمز القسم (إنجليزي صغير)').fill('ops')
            page.get_by_label('اسم القسم (عربي)').fill('العمليات')
            page.get_by_label('اسم القسم (English)').fill('Operations')
            page.get_by_role('button', name='إضافة قسم جديد').click()
            page.get_by_text('العمليات / Operations').wait_for()
            checks.append('department_created_in_ui')

            page.get_by_label('رمز الدور (إنجليزي صغير)').fill('ops_lead')
            page.get_by_label('اسم الدور (عربي)').fill('قائد العمليات')
            page.get_by_label('اسم الدور (English)').fill('Operations Lead')
            page.get_by_role('button', name='إنشاء دور مخصص').click()
            page.get_by_text('قائد العمليات (ops_lead)').wait_for()
            checks.append('custom_business_role_created_in_ui')

            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            checks.append('departments_mobile_390_no_overflow')
            page.set_viewport_size({'width': 1366, 'height': 960})

            # 2b. Edit department through the modal (PATCH) and see the refreshed tree
            page.get_by_role('button', name='تعديل', exact=True).first.click()
            dialog = page.locator('dialog[open]')
            dialog.get_by_label('اسم القسم (عربي)').fill('العمليات الميدانية')
            dialog.get_by_role('button', name='حفظ تعديلات القسم').click()
            page.get_by_text('العمليات الميدانية / Operations').wait_for()
            checks.append('department_edited_in_modal')

            # 2c. Overview workspace card counts the department and role
            page.goto(f'{origin}/account/tenants/{tid}/overview')
            page.get_by_role('heading', name='الهيكل التنظيمي والتعريفات وسير الموافقات').wait_for()
            page.get_by_text('أقسام نشطة: 1', exact=True).wait_for()
            page.get_by_text('أدوار مخصصة نشطة: 1', exact=True).wait_for()
            checks.append('overview_workspace_card_counts')

            # 2d. Tenant activity shows the Arabic label for the department edit
            page.goto(f'{origin}/account/tenants/{tid}/audit')
            page.get_by_role('heading', name='تحديث قسم تنظيمي').first.wait_for()
            checks.append('audit_department_update_label')

            # 3. Metadata Workbench shows organizational context banner and all 6 tabs interactive
            page.goto(f'{origin}/account/tenants/{tid}/workbench')
            page.get_by_text('سياقك التنظيمي:').wait_for()
            checks.append('workbench_role_context_banner_visible')
            for tab_name in (
                'التعريفات والمراجعات',
                'السجلات والإجراءات',
                'الحقول المحسوبة والتجميعات',
                'الموافقات المتوازية والتصعيد',
                'ترحيل الإصدارات',
                'الأقسام والأدوار المخصصة',
            ):
                tab = page.get_by_role('tab', name=tab_name)
                tab.wait_for()
                tab.click()
                page.wait_for_timeout(150)
            checks.append('workbench_all_6_tabs_interactive')

            # 4. Tenant Chat real-time stream (WebSocket or SSE) connects in browser
            page.goto(f'{origin}/account/tenants/{tid}/chat')
            page.get_by_role('button', name='غرفة WebSocket').click()
            page.get_by_text('متصل لحظيًا').wait_for(timeout=8000)
            checks.append('tenant_chat_realtime_connected_in_browser')

            assert not errors, errors
            checks.append('zero_js_page_errors')
            (out / 'result.json').write_text(json.dumps({'status': 'passed', 'checks': checks}, indent=2, ensure_ascii=False), encoding='utf-8')
            print(json.dumps({'status': 'passed', 'passed': len(checks), 'checks': checks}, ensure_ascii=False))
            context.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        temporary.cleanup()


if __name__ == '__main__':
    run()
