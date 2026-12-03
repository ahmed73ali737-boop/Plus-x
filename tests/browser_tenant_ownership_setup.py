"""Chromium wizard contract with a real SQLite validation service and mocked transport.

The integrated admin authentication/routing journey is a separate acceptance gate.
"""
import json
import os
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import create_engine
from app.application.tenant_ownership_setup import TenantOwnershipSetup
from app.domain.errors import DomainError
from app.api.errors import http_status
from app.infrastructure.persistence.tenant_ownership_setup_repository import SqlTenantOwnershipSetup
from test_tenant_ownership_plan import populate


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        engine = create_engine('sqlite:///' + str(Path(folder) / 'setup.sqlite'))
        populate(engine)
        repository = SqlTenantOwnershipSetup()
        service = TenantOwnershipSetup(repository)
        actor = {'role': 'platform'}
        browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 844})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            def route(request):
                path = request.request.url.split('http://ownership.test', 1)[1]
                if path.startswith('/api/'):
                    try:
                        with repository.snapshot(engine) as tx:
                            data = service.inspect(tx, actor) if request.request.method == 'GET' else service.validate(
                                tx, actor, request.request.post_data_json, export=path.endswith('/export'))
                        request.fulfill(json=data)
                    except DomainError as error:
                        request.fulfill(status=http_status(error), json={'detail': error.code})
                elif path.endswith('.mjs'):
                    request.fulfill(content_type='text/javascript', body=(root / 'web' / path.rsplit('/', 1)[1]).read_text())
                else:
                    request.fulfill(content_type='text/html', body='''<html lang="ar" dir="rtl"><meta charset="utf-8">
                    <body><div id="app"></div><div id="toasts"></div><script type="module">
                    import {tenantOwnershipSetup} from '/tenant-ownership-setup.mjs';
                    await tenantOwnershipSetup(document.getElementById('app'));</script></body></html>''')
            page.route('**/*', route)
            page.goto('http://ownership.test/')
            picker = page.get_by_label('المساحة المالكة للمجموعة 1', exact=True)
            expect(picker).to_have_value('')
            expect(page.get_by_role('button', name='تنزيل خطة الملكية', exact=True)).to_have_count(0)
            page.get_by_role('button', name='التحقق من الخطة', exact=True).click()
            expect(page.get_by_text('الخطة تحتاج تصحيحًا.', exact=True)).to_be_visible()
            picker.select_option('t')
            page.get_by_role('button', name='التحقق من الخطة', exact=True).click()
            expect(page.get_by_text('الخطة صالحة للتنزيل، ولم تُطبّق بعد.', exact=True)).to_be_visible()
            with page.expect_download() as download:
                page.get_by_role('button', name='تنزيل خطة الملكية', exact=True).click()
            plan = json.loads(Path(download.value.path()).read_text())
            assert len(plan['assignments']) == 3
            assert {row['tenant_id'] for row in plan['assignments']} == {'t'}
            picker.select_option('t2')
            expect(page.get_by_role('button', name='تنزيل خطة الملكية', exact=True)).to_have_count(0)
            page.get_by_role('button', name='التحقق من الخطة', exact=True).click()
            with engine.begin() as tx:
                tx.exec_driver_sql("UPDATE px_tenant_ownerships SET revision=revision+1 WHERE tenant_id='t2'")
            page.get_by_role('button', name='تنزيل خطة الملكية', exact=True).click()
            expect(page.get_by_text('تغير الجرد أو المالك أو الخطة. أعد التحقق قبل التنزيل.', exact=True)).to_be_visible()
            assert not errors, errors
            print('PASS Chromium: explicit choice, missing assignment, validate, download, edit invalidation, stale export')
        finally:
            browser.close()
            engine.dispose()


if __name__ == '__main__':
    main()
