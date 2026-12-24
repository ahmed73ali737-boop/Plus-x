"""Catalog editing, stale editor protection and scoped navigation on real HTTP/Chromium."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with TemporaryDirectory(prefix='px-catalog-') as directory:
        temp = Path(directory)
        with running_server(temp) as (origin, _), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_PATH'), args=['--no-sandbox'])
            accounts = json.loads((temp/'accounts.json').read_text())
            def open_role(role):
                account = next(a for a in accounts if a['role'] == role)
                context = browser.new_context(locale='ar')
                response = context.request.post(origin+'/api/auth/login',data={'email':account['email'],'password':account['password']})
                assert response.status == 200
                page = context.new_page()
                page.goto(origin+'/admin')
                page.locator('#admin-nav').wait_for()
                return page, context

            page, context = open_role('platform')
            def open_catalog(page):
                page.locator('#admin-nav').get_by_role('button', name='دليل الباقات').click()
                expect(page.get_by_role('heading', name='دليل الباقات')).to_be_visible()
            open_catalog(page)
            page.locator('.admin-heading #uhef-help.uhef-inline').wait_for()
            page.keyboard.press('F1')
            expect(page.locator('dialog#uhef-dialog[open]')).to_have_attribute('data-screen','admin.plan_catalog')
            page.keyboard.press('Escape')
            page.get_by_label('رمز الباقة').fill('pilot')
            page.get_by_label('اسم الباقة').fill('باقة تجريبية')
            page.get_by_label('عملة السعر').select_option('KWD')
            page.get_by_label('فترة السعر').select_option('month')
            page.get_by_label('السعر بأصغر وحدة نقدية').fill('12345')
            page.get_by_label('حد الأجهزة').fill('3')
            page.get_by_role('checkbox', name='الشهادات').check()
            page.get_by_role('button', name='حفظ مسودة الباقة').click()
            publish=page.get_by_role('button', name='نشر المسودة المحفوظة')
            publish.click()
            expect(page.get_by_text('الإصدار 1 · باقة تجريبية')).to_be_visible()
            stale=context.new_page()
            stale.goto(origin+'/admin')
            open_catalog(stale)
            stale.get_by_label('الباقة',exact=True).select_option('pilot')
            expect(stale.get_by_label('اسم الباقة')).to_have_value('باقة تجريبية')
            page.get_by_label('اسم الباقة').fill('مسودة محدثة')
            page.get_by_role('button', name='حفظ مسودة الباقة').click()
            expect(publish).to_be_enabled()
            stale.get_by_label('اسم الباقة').fill('مسودة قديمة')
            stale.get_by_role('button', name='حفظ مسودة الباقة').click()
            expect(stale.get_by_text('تغيرت المسودة في جلسة أخرى.',exact=False)).to_be_visible()
            page.reload()
            open_catalog(page)
            page.get_by_label('الباقة',exact=True).select_option('pilot')
            expect(page.get_by_label('اسم الباقة')).to_have_value('مسودة محدثة')
            expect(page.get_by_label('حد الأجهزة')).to_have_value('3')
            expect(page.get_by_role('checkbox',name='الشهادات')).to_be_checked()
            page.get_by_text('الإصدار 1 · باقة تجريبية').click()
            expect(page.get_by_text('12345 KWD',exact=False)).to_be_visible()
            other, org=open_role('organizer')
            expect(other.get_by_role('button',name='دليل الباقات')).to_have_count(0)
            assert org.request.get(origin+'/api/admin/commercial/plans').status == 403
            browser.close()
            print('PASS Chromium: create draft, publish, stale tab conflict, reload, immutable price, organizer UI/API denial')


if __name__ == '__main__':
    main()
