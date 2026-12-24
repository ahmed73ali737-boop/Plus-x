"""Real Chromium journey for local definition publication and private records."""
import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    errors = []
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, _), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        browser = pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox', '--disable-dev-shm-usage'])

        def signed(role):
            context = browser.new_context(base_url=base, viewport={'width': 390, 'height': 844}, locale='ar-YE')
            login = context.request.post('/api/auth/login', data=next(a for a in accounts if a['role'] == role))
            assert login.ok, login.text()
            context.set_extra_http_headers({'X-CSRF': login.json()['csrf'], 'Origin': base})
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(5500)
            return page, login.json()['user']['id']

        def button(page, label):
            return page.get_by_role('button', name=label, exact=True)

        def mobile(page):
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'horizontal overflow'

        try:
            owner, _ = signed('platform')
            reviewer, reviewer_id = signed('organizer')
            api = '/api/account/tenants'
            tenant = owner.request.post(api, data={'name': 'Workbench QA', 'request_key': uuid4().hex})
            assert tenant.ok, tenant.text()
            tenant_id = tenant.json()['id']
            invite = owner.request.post(api + '/' + tenant_id + '/invitations', data={})
            assert invite.ok, invite.text()
            join = reviewer.request.post(api + '/invitations/accept', data={'token': invite.json()['token']})
            assert join.ok, join.text()
            url = '/account/tenants/' + tenant_id + '/workbench'
            owner.goto(url)
            expect(owner.locator('.metadata-workbench')).to_have_attribute('dir', 'rtl')
            preview = owner.locator('.metadata-template').first.get_by_role('button')
            preview.click()
            dialog = owner.get_by_role('dialog')
            expect(dialog.get_by_label('رمز التعريف الثابت', exact=True)).to_be_disabled()
            owner.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            expect(button(owner, 'فتح التعريف')).to_have_count(0)
            button(owner, 'تعريف جديد من البداية').click()
            owner.get_by_label('رمز التعريف الثابت', exact=True).fill('qa-record')
            owner.get_by_label('اسم التعريف — العربية', exact=True).fill('ملاحظات التجربة')
            owner.get_by_label('اسم التعريف — English', exact=True).fill('Trial notes')
            mobile(owner)
            button(owner, 'إنشاء التعريف كمسودة').click()
            owner.get_by_label('عضو مستقل لمراجعة التعريف', exact=True).select_option(reviewer_id)
            button(owner, 'إرسال المسودة للمراجعة').click()
            expect(button(owner, 'سحب المسودة من المراجعة')).to_be_visible()
            expect(button(owner, 'تسجيل القرار المستقل')).to_have_count(0)
            reviewer.goto(url)
            button(reviewer, 'فتح التعريف').click()
            reviewer.get_by_label('قرار مراجعة التعريف', exact=True).select_option('approve')
            reviewer.get_by_label('سبب قرار التعريف', exact=True).fill('تمت مراجعة النموذج التجريبي')
            reviewer.once('dialog', lambda dialog: dialog.accept())
            button(reviewer, 'تسجيل القرار المستقل').click()
            expect(reviewer.get_by_text('الإصدار المنشور: 1', exact=True)).to_be_visible()
            owner.reload()
            owner.get_by_role('tab', name='السجلات والإجراءات').click()
            owner.get_by_label('تعريف السجلات', exact=True).select_option(label='ملاحظات التجربة')
            button(owner, 'تطبيق مرشحات السجلات').click()
            button(owner, 'استيراد سجلات').click()
            batch = owner.get_by_label('صفوف السجلات JSON')
            batch.fill('[{"title":"دفعة أولى"},{"title":"دفعة ثانية"}]')
            button(owner, 'معاينة الاستيراد').click()
            expect(owner.locator('main')).to_contain_text('عدد السجلات الصالحة 2')
            mobile(owner)
            button(owner, 'تأكيد استيراد الدفعة').click()
            expect(owner.locator('main')).to_contain_text('دفعة ثانية')
            button(owner, 'إنشاء سجل جديد').click()
            title = 'ملاحظة خاصة بالمالك'
            owner.get_by_label('العنوان', exact=True).fill(title)
            button(owner, 'حفظ السجل الجديد').click()
            expect(owner.locator('main')).to_contain_text(title)
            mobile(owner)
            for page in (owner, reviewer):
                page.reload()
                page.get_by_role('tab', name='السجلات والإجراءات').click()
                expect(button(page, 'تطبيق مرشحات السجلات')).to_be_visible()
            expect(owner.locator('main')).to_contain_text(title)
            expect(reviewer.locator('main')).not_to_contain_text(title)
            export = 'تنزيل السجلات المسموحة CSV'
            expect(button(reviewer, export)).to_have_count(0)
            with owner.expect_download() as pending:
                button(owner, export).click()
            assert title in pending.value.path().read_text(encoding='utf-8-sig')
            assert not errors, errors
            print('PASS workbench mobile RTL, template preview, independent publication, private record persisted, reviewer isolation, CSV')
        finally:
            browser.close()


if __name__ == '__main__':
    main()
