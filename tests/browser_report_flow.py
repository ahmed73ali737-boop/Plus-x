"""Exercise mobile report paging with synthetic directory data and the real local app."""
import csv
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page = browser.new_page(locale='ar-YE', viewport={'width': 390, 'height': 850}, service_workers='block')
        page.set_default_timeout(7000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        admin = next(a for a in json.loads((Path(tmp)/'accounts.json').read_text()) if a['role']=='platform')
        assert page.request.post(base+'/api/auth/login', data=admin).ok
        users = [dict(id=str(i), name='عضو '+str(i), role='member', active=i%2==0,
                      email='private@example.test') for i in range(1, 54)]
        page.route('**/api/admin/sites/event-demo/users', lambda route: route.fulfill(json={'users': users}))
        page.goto(base+'/admin?site=event-demo&tab=users')
        expect(page.locator('.report-list > *')).to_have_count(53)

        def click(name):
            page.get_by_role('button', name=name, exact=True).click()

        click('تقرير مخصّص')
        report = page.locator('.report-builder')
        expect(report.locator('[role=status]')).to_contain_text('المزامنة')
        preview = report.locator('tbody tr')
        expect(preview).to_have_count(50)
        click('التالي')
        expect(preview).to_have_count(3)
        expect(preview.last).to_contain_text('عضو 53')
        page.get_by_label('اتجاه الترتيب').select_option('desc')
        expect(preview.first).to_contain_text('عضو 53')
        page.get_by_label('عمود الترتيب').select_option(label='الحالة')
        page.get_by_label('تصفية النتائج').fill('نشط')
        expect(preview).to_have_count(26)
        report.locator('.report-columns input').last.uncheck()
        expect(report.get_by_role('button', name='تنزيل CSV')).to_be_disabled()
        click('مسح البحث والترتيب')
        expect(preview).to_have_count(50)
        click('تحديد الكل')
        click('إلغاء تحديد الكل')
        expect(report.get_by_role('button', name='تنزيل CSV')).to_be_disabled()
        click('تحديد الكل')
        with page.expect_download() as download:
            click('تنزيل CSV')
        text = download.value.path().read_text(encoding='utf-8-sig')
        assert len(list(csv.reader(text.splitlines()))) == 54
        assert 'private@example.test' not in text
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert not errors, errors
        browser.close()
        print('PASS 53-row report, paging, selected-column sort, filters, privacy, CSV and mobile layout')


if __name__ == '__main__':
    run()
