"""Real token-scoped RSVP edits and lost acknowledgements on disposable SQLite."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        admin = next(row for row in accounts if row['role'] == 'platform')
        login = staff.post('/api/auth/login', json=admin).raise_for_status().json()
        staff.headers.update({'X-CSRF': login['csrf'], 'Origin': base})
        path = '/api/admin/events/event-demo'
        day = datetime.now(ZoneInfo('Asia/Aden')).date()
        days = [(day + timedelta(days=n)).isoformat() for n in range(2)]
        staff.put(path + '/admission-policy', json={
            'enabled': True, 'visibility': 'private', 'timezone': 'Asia/Aden',
            'registration_mode': 'manual', 'entry_mode': 'daily', 'max_companions': 2,
            'days': [{'date': d, 'capacity': 10} for d in days],
        }).raise_for_status()
        invitation = staff.post(path + '/invitations', json={
            'name': 'ضيف التجربة', 'phone': '+967777660089', 'max_companions': 2, 'days': days,
        }).raise_for_status().json()
        item = path + '/invitations/' + invitation['invitation']['id']

        def latest():
            return next(row for row in staff.get(path + '/invitations').raise_for_status().json()['invitations']
                        if row['id'] == invitation['invitation']['id'])

        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            page = browser.new_page(viewport={'width': 320, 'height': 844}, locale='ar-YE', service_workers='block')
            page.set_default_timeout(8500)
            errors, posts = [], []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda req: posts.append(req.post_data_json['response'])
                    if req.method == 'POST' and req.url.endswith('/rsvp') else None)

            def click(name):
                page.get_by_role('button', name=name, exact=True).click()

            def agree():
                page.get_by_label('أوافق على استخدام بياناتي لتنظيم الدعوة والحضور.', exact=True).check()
                approval = page.get_by_label('اطلعت على الخصوصية وشروط الاستخدام المعروضة')
                if approval.count():
                    approval.check()

            page.goto(base + '/invite/' + invitation['token'])
            companions = page.get_by_label('عدد المرافقين', exact=True)
            companions.fill('1')
            summary = page.locator('.inv-response-summary')
            expect(summary).to_contain_text('عدد الحضور معك 2')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            agree()
            click('تأكيد الحضور')
            expect(page.locator('.inv-public-notice')).to_contain_text('مراجعة المنظم')
            staff.post(item + '/review', json={'decision': 'approve', 'revision': latest()['revision']}).raise_for_status()
            click('تحديث حالة الطلب')
            qr = page.locator('.inv-qr')
            expect(qr).to_be_visible()
            agree()
            click('حفظ تعديل الحضور')
            expect(page.locator('.inv-feedback')).to_contain_text('لم يتغيّر')
            companions.fill('2')
            click('حفظ تعديل الحضور')
            expect(page.get_by_role('dialog')).to_contain_text('ستتوقف بطاقة الدخول')
            click('رجوع')
            expect(qr).to_be_visible()
            assert posts == ['accepted']
            click('حفظ تعديل الحضور')
            click('إرسال التعديل للمراجعة')
            expect(page.locator('.inv-public-notice')).to_contain_text('مراجعة المنظم')
            expect(qr).to_have_count(0)
            assert latest()['companions'] == 2

            def lost_ack(route):
                response = route.fetch()
                assert response.ok
                route.abort()

            page.route('**/rsvp', lost_ack, times=1)
            click('أعتذر عن الحضور')
            click('تأكيد الاعتذار')
            expect(page.get_by_role('alert')).to_contain_text('لن يُعاد إرسال طلبك تلقائيًا')
            click('التحقق من حالة الدعوة')
            expect(page.locator('.inv-public-notice')).to_contain_text('تم تسجيل اعتذارك')
            expect(page.get_by_role('button', name='أعتذر عن الحضور', exact=True)).to_have_count(0)
            assert latest()['status'] == 'declined'
            assert posts == ['accepted', 'accepted', 'declined']
            expect(companions).to_have_value('0')
            agree()
            click('تأكيد الحضور')
            expect(page.locator('.inv-public-notice')).to_contain_text('مراجعة المنظم')
            assert latest()['status'] == 'pending_approval'
            assert posts == ['accepted', 'accepted', 'declined', 'accepted']
            assert not errors, errors
            print('PASS RSVP summary, unchanged approval, protected edit, blocked QR, lost decline ACK, rejoin')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
