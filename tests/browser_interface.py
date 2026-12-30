"""Run with PYTHONPATH=.:tests .venv/bin/python tests/browser_interface.py.

Uses only a disposable demo database. Set PX_QA_OUTPUT to capture reference views.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import shutil
import tempfile

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with tempfile.TemporaryDirectory() as folder, running_server(Path(folder)) as (origin, _), sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        context = browser.new_context(locale='ar-YE', service_workers='block')
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        output = os.getenv('PX_QA_OUTPUT')

        if output:
            Path(output).mkdir(parents=True, exist_ok=True)

        def layout(name):
            page.evaluate('document.fonts.ready')
            for width in (1360, 1191, 1024, 768, 390, 320):
                page.set_viewport_size({'width': width, 'height': 880})
                page.evaluate('scrollTo({top:0,behavior:"instant"})')
                page.evaluate('document.fonts.ready')
                assert page.evaluate('''() => [...document.querySelectorAll('.site-topbar')]
                    .every(bar => [...bar.querySelectorAll('a, button, .tag')].every(control =>
                        control.getBoundingClientRect().bottom <= bar.getBoundingClientRect().bottom + 1))'''), (name, width)
                if output and width in (1360, 390):
                    page.screenshot(path=str(Path(output) / f'{name}-{width}.png'))
                overflow = page.evaluate('document.documentElement.scrollWidth - innerWidth')
                assert overflow <= 1, (name, width, overflow)
            print('PASS', name, flush=True)

        def visit(path, target):
            page.goto(origin + path, wait_until='domcontentloaded')
            page.locator(target).first.wait_for()
            page.evaluate('scrollTo({top:0,behavior:"instant"})')

        try:
            visit('/', '.event-card')
            layout('home')
            page.get_by_role('button', name='قائمة التنقل').click()
            expect(page.locator('#platform-links')).to_be_visible()
            page.keyboard.press('Escape')
            expect(page.locator('#platform-links')).to_be_hidden()
            search = page.get_by_role('searchbox', name='ابحث عن فعالية')
            search.fill('التجربة')
            expect(page.locator('.event-card')).to_have_count(1)
            # The demo opens at 09:00 in Aden. Both sides of that boundary are valid.
            event_status = context.request.get(origin + '/api/public/site/platform').json()['events'][0]['status']
            assert event_status in {'current', 'upcoming', 'completed'}
            dates = page.get_by_label('موعد الفعالية', exact=True)
            dates.select_option(event_status)
            expect(page.locator('.event-card')).to_have_count(1)
            dates.select_option('current' if event_status == 'upcoming' else 'upcoming')
            expect(page.locator('.directory-empty')).to_be_visible()
            page.get_by_role('link', name='دليل الفعاليات', exact=True).click()
            expect(page.locator('.detail-section')).to_be_visible()
            expect(search).to_have_value('التجربة')
            expect(page.locator('.directory-empty')).to_be_visible()
            page.get_by_role('button', name='مسح البحث والتصفية').click()
            expect(page.locator('.event-card')).to_have_count(1)
            expect(search).to_have_value('')
            layout('directory')
            visit('/e/demo', '.hero')
            page.get_by_role('button', name='الدخول دون بيانات', exact=True).click()
            layout('event')
            visit('/e/demo/guest', '.guest-register-card')
            layout('guest')
            visit('/e/demo/scan', '.scanner-shell')
            layout('scan')
            visit('/start', '.access-choices')
            layout('entry')
            visit('/help', '.faq-search')
            page.get_by_role('searchbox').fill('لا يوجد')
            page.get_by_role('button', name='بحث', exact=True).click()
            expect(page.locator('.faq-search [role=status]')).to_contain_text('مطابقة')
            page.get_by_role('button', name='مسح البحث').click()
            expect(page.get_by_role('searchbox')).to_have_value('')
            layout('faq')
            visit('/plans', '.published-plans-main .empty-content')
            layout('plans')
            visit('/account/signup', '.signup-form')
            layout('signup')
            page.locator('.signup-form button[type=submit]').click()
            expect(page.locator('.signup-form .field-error')).to_have_count(4)
            page.get_by_label('الاسم', exact=True).fill('زائر')
            expect(page.locator('.signup-form .field-error')).to_have_count(3)
            visit('/admin', '.login-form')
            layout('login')
            password = page.get_by_label('كلمة المرور', exact=True)
            page.get_by_role('button', name='إظهار كلمة المرور', exact=True).click()
            expect(password).to_have_attribute('type', 'text')
            page.get_by_role('button', name='إخفاء كلمة المرور', exact=True).click()
            expect(password).to_have_attribute('type', 'password')
            admin = next(a for a in json.loads((Path(folder) / 'accounts.json').read_text()) if a['role'] == 'platform')
            auth = context.request.post(origin + '/api/auth/login', data=admin)
            assert auth.ok
            visit('/admin', '.studio-tools')
            expect(page.locator('#admin-nav [aria-current=page]')).to_have_count(1)
            layout('studio')
            menu = page.get_by_role('button', name='كل الأدوات', exact=True)
            menu.click()
            expect(page.locator('.studio-menu-toggle')).to_have_attribute('aria-expanded', 'true')
            page.keyboard.press('Escape')
            expect(menu).to_be_focused()
            page.get_by_label('مساحة العمل', exact=True).select_option('event-demo')
            expect(page.locator('#admin-nav').get_by_role('button', name='الزوار و QR')).to_be_visible()
            page.locator('#admin-nav').get_by_role('button', name='النتائج والتقارير', exact=True).click()
            expect(page.locator('.metrics-dashboard')).to_be_visible()
            page.locator('.metrics-dashboard h2').nth(1).wait_for()
            layout('metrics')
            def print_report(name, visible, excluded):
                page.emulate_media(media='print')
                try:
                    expect(page.locator(visible)).to_be_visible()
                    for selector in excluded:
                        expect(page.locator(selector).first).to_be_hidden()
                    if name == 'metrics':
                        expect(page.locator('.metrics-print-title')).to_contain_text('معرض التجربة')
                    else:
                        expect(page.locator('.invoice-context')).to_contain_text('معرّف المساحة')
                    pdf = page.pdf(format='A4', print_background=True)
                    assert pdf.startswith(b'%PDF') and len(pdf) > 5000
                    if output:
                        (Path(output) / (name + '.pdf')).write_bytes(pdf)
                finally:
                    page.emulate_media(media='screen')

            print_report('metrics', '.metrics-summary', ['.metrics-private', '.metrics-dashboard form', '.sidebar'])
            with page.expect_download() as download:
                page.locator('a[href*="/metrics.csv"]').click()
            assert download.value.path().stat().st_size > 0

            headers = {'X-CSRF': auth.json()['csrf'], 'Origin': origin}

            def request(method, path, payload):
                result = context.request.fetch(origin + path, method=method, headers=headers, data=payload)
                assert result.ok, (path, result.status)
                return result.json()

            day = datetime.now(ZoneInfo('Asia/Aden')).date().isoformat()
            event = '/api/admin/events/event-demo'
            request('PUT', event + '/admission-policy', {
                'enabled': True, 'visibility': 'public', 'timezone': 'Asia/Aden', 'registration_mode': 'manual',
                'entry_mode': 'daily', 'max_companions': 2, 'days': [{'date': day, 'capacity': 20}]})
            request('POST', event + '/invitations', {
                'name': 'ضيف التجربة', 'phone': '+967777660001', 'max_companions': 1, 'days': [day]})
            page.locator('#admin-nav').get_by_role('button', name='الدعوات وتأكيد الحضور', exact=True).click()
            expect(page.locator('.inv-table tbody tr')).to_have_count(1)
            layout('invitations')
            guests = page.get_by_label('البحث في المدعوين', exact=True)
            guests.fill('٧٧٧ ٦٦٠ ٠٠١')
            expect(page.locator('.inv-table tbody tr')).to_have_count(1)
            page.get_by_role('button', name='تحديث الردود', exact=True).click()
            expect(guests).to_have_value('٧٧٧ ٦٦٠ ٠٠١')
            guests.fill('لا يوجد')
            expect(page.locator('.inv-results .inv-empty')).to_be_visible()
            page.locator('.inv-result-tools button').click()
            expect(guests).to_have_value('')
            page.get_by_role('tab', name='المدعوون').press('End')
            page.keyboard.press('Enter')
            expect(page.get_by_role('tab', name='استيراد المدعوين')).to_be_focused()
            layout('import')
            page.locator('#admin-nav').get_by_role('button', name='الشهادات', exact=True).click()
            page.locator('.certificate-stage img').wait_for()
            layout('certificates')
            page.get_by_label('حجم QR', exact=True).fill('45')
            page.get_by_role('button', name='حفظ نسخة القالب', exact=True).click()
            expect(page.get_by_label('حجم QR', exact=True)).to_have_attribute('aria-invalid', 'true')
            page.get_by_label('حجم QR', exact=True).fill('150')
            page.get_by_role('button', name='حفظ نسخة القالب', exact=True).click()
            page.locator('.certificate-issue').wait_for()
            page.locator('.certificate-stage img').wait_for()
            page.get_by_role('button', name='إصدار فردي', exact=True).click()
            expect(page.locator('.certificate-issue')).to_be_focused()
            for label, value in [('اسم المشارك', 'سارة محمد'), ('الدورة أو المنجز', 'ورشة التصميم'),
                                 ('الجهة المصدرة', 'ملتقى الابتكار'), ('معرّف المشارك الثابت', 'demo-1'),
                                 ('رمز المنجز الثابت', 'course-1')]:
                page.get_by_label(label, exact=True).fill(value)
            page.get_by_role('button', name='اعتماد وإصدار شهادة ثابتة', exact=True).click()
            expect(page.locator('.certificate-result code')).to_be_visible()
            register = page.locator('.certificate-register')
            expect(register.locator('article')).to_be_visible()
            receipt = page.get_by_role('link', name='رابط استلام المشارك', exact=True)
            expect(receipt).to_be_visible()
            first_link = receipt.get_attribute('href')
            page.get_by_role('button', name='اعتماد وإصدار شهادة ثابتة', exact=True).click()
            expect(page.locator('.certificate-issue [role=status]')).to_contain_text('سبق تنفيذ الطلب')
            expect(receipt).to_have_attribute('href', first_link)
            expect(register.locator('article')).to_have_count(1)
            draft = page.get_by_label('اسم نسخة القالب', exact=True)
            draft.fill('مسودة ثانية')
            refresh = page.get_by_role('button', name='تحديث السجل', exact=True)
            with page.expect_response(lambda response: response.url.endswith('/certificates')
                                      and response.request.method == 'GET'):
                refresh.click()
            expect(refresh).to_be_enabled()
            expect(draft).to_have_value('مسودة ثانية')
            expect(receipt).to_have_attribute('href', first_link)
            register.get_by_role('searchbox').fill('شخص آخر')
            expect(register.locator('article')).to_be_hidden()
            register.get_by_role('searchbox').fill('تصميم')
            expect(register.locator('article')).to_be_visible()
            register.get_by_label('حالة الشهادة', exact=True).select_option('revoked')
            expect(register.locator('article')).to_be_hidden()
            page.route('**/api/admin/events/event-demo/certificates',
                       lambda route: route.fulfill(status=403, json={'detail': 'FORBIDDEN'}), times=1)
            refresh.click()
            expect(page.locator('.certificate-workspace [role=alert]')).to_be_visible()
            expect(receipt).to_have_count(0)
            expect(register).to_have_count(0)
            visit('/account/tenants', '.workspace-list')
            page.get_by_label('اسم المساحة', exact=True).fill('مساحة الفعاليات')
            page.get_by_role('button', name='إنشاء مساحة', exact=True).click()
            expect(page.locator('.workspace-group')).to_have_count(3)
            expect(page.locator('.workspace-group a[href$="/billing"]')).to_be_visible()
            layout('workspace')
            tenant = page.locator('.workspace-group a[href$="/billing"]').get_attribute('href')[:-8]
            page.get_by_role('link', name='التعريفات والسجلات والإجراءات', exact=True).click()
            page.locator('.metadata-template').first.wait_for()
            layout('workbench')
            templates = page.get_by_label('البحث في القوالب', exact=True)
            templates.fill('لا توجد نتيجة')
            expect(page.locator('.metadata-template')).to_have_count(0)
            page.get_by_role('button', name='مسح بحث القوالب').click()
            expect(templates).to_have_value('')
            page.get_by_role('tab', name='التعريفات والمراجعات').press('ArrowLeft')
            page.keyboard.press('Enter')
            expect(page.get_by_role('tab', name='السجلات والإجراءات')).to_be_focused()
            plan = '/api/admin/commercial/plans/standard'
            request('PUT', plan, {'revision': 0, 'definition': {
                'name': 'باقة الفعاليات', 'limits': {'users': 5, 'sites': 30, 'devices': 3},
                'features': {}, 'price': {'amount_minor': 1250, 'currency': 'USD', 'interval': 'month'}}})
            request('POST', plan + '/publish', {'revision': 1})
            visit(tenant, '.workspace-tools')
            page.get_by_role('link', name='الاشتراك والفواتير', exact=True).click()
            expect(page.locator('.billing-empty')).to_be_visible()
            start = page.get_by_label('تاريخ بداية الاشتراك — UTC', exact=True)
            expect(start).to_be_visible()
            expect(page.get_by_role('button', name='معاينة تغيير الباقة', exact=True)).to_be_hidden()
            page.get_by_role('button', name='تأكيد طلب الاشتراك', exact=True).click()
            expect(page.locator('.invoice-row')).to_have_count(1)
            expect(start).to_be_disabled()
            expect(start).to_be_hidden()
            expect(page.locator('.invoice-row strong')).to_have_text('12.50 USD')
            page.get_by_role('region', name='سجل قرارات الاشتراك').wait_for()
            layout('billing')
            page.get_by_label('رقم الفاتورة', exact=True).fill('no-such-invoice')
            expect(page.locator('.invoice-row')).to_have_count(0)
            expect(page.get_by_role('button', name='طباعة النتائج')).to_be_disabled()
            page.locator('.invoice-filters button').click()
            page.get_by_label('حالة الفاتورة', exact=True).select_option('open')
            expect(page.locator('.invoice-row')).to_have_count(1)
            print_report('invoices', '.invoice-row', ['.billing-summary', '#subscription-request', '.invoice-filters'])
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    run()
