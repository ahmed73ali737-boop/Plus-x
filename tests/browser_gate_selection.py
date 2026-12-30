"""Real server and Chromium, with simulated camera frames and delayed HTTP responses.

Run with PYTHONPATH=.:tests .venv/bin/python tests/browser_gate_selection.py.
Only disposable, synthetic invitations and a paired test device are used.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server
from app.domain.access_control import AccessPolicy


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        admin = next(a for a in accounts if a['role'] == 'platform')
        organizer = next(a for a in accounts if a['role'] == 'organizer')
        auth = staff.post('/api/auth/login', json=admin)
        auth.raise_for_status()
        staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': base})
        site = '/api/admin/sites/event-demo'
        data = staff.get(site).raise_for_status().json()
        access = AccessPolicy.from_site_config(data['draft']).to_dict()
        next(t for t in access['guest_types'] if t['key'] == 'visitor')['label'] = 'زائر المعرض'
        data['draft']['access_control'] = access
        staff.put(site, json={'draft_rev': data['draft_rev'], 'config': data['draft']}).raise_for_status()
        event = '/api/admin/events/event-demo'
        day = datetime.now(ZoneInfo('Asia/Aden')).date().isoformat()
        staff.put(event + '/admission-policy', json={
            'enabled': True, 'visibility': 'private', 'registration_mode': 'auto', 'entry_mode': 'daily',
            'max_companions': 2, 'days': [{'date': day, 'capacity': 10}]}).raise_for_status()

        def create_guest(index):
            invitation = staff.post(event + '/invitations', json={
                'name': 'زائر التجربة ' + str(index), 'phone': '+96777799300' + str(index), 'max_companions': 2})
            invitation.raise_for_status()
            issued = staff.post('/api/public/invitations/' + invitation.json()['token'] + '/rsvp', json={
                'response': 'accepted', 'consent': True, 'companions': 2, 'days': [day]})
            issued.raise_for_status()
            return issued.json()['guest_number']

        first, second = create_guest(1), create_guest(2)
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            ctx = browser.new_context(base_url=base, locale='ar-YE', service_workers='block',
                                      viewport={'width': 390, 'height': 844})
            assert ctx.request.post('/api/auth/login', data=organizer).ok
            page = ctx.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(12000)

            def button(title):
                return page.get_by_role('button', name=title, exact=True)

            page.goto('/admin')
            button('الأجهزة والطرفيات').click()
            page.get_by_label('اسم الجهاز', exact=True).fill('Gate selection QA')
            page.get_by_label('نوع الطرفية', exact=True).select_option('operator')
            button('إنشاء وربط الطرفية').click()
            button('ربط هذا المتصفح بهذه الطرفية').click()
            button('تم ربط بوابة المسح').wait_for()
            page.add_init_script("""
              navigator.mediaDevices.getUserMedia = async () => new MediaStream();
              window.testFrames = 0;
              window.testCode = '';
              window.BarcodeDetector = class {
                async detect() {
                  window.testFrames++;
                  return window.testCode ? [{rawValue: window.testCode}] : [];
                }
              };
            """)
            page.goto('/e/demo/scan')
            lookup = page.get_by_label('امسح QR أو ابحث بالاسم / الجهة / رقم الزائر', exact=True)
            result = page.locator('.scan-result')
            quantity = page.get_by_label('عدد الأشخاص الداخلين الآن', exact=True)
            entry = button('تسجيل دخول')
            page.evaluate('number=>window.testCode=number', first)
            expect(result).to_contain_text(first)
            expect(result.locator('.tag')).to_have_text('زائر المعرض')
            mode = page.get_by_label('وضع المسح', exact=True)
            mode.select_option('validate')
            expect(result).to_contain_text('البيانات صالحة')
            expect(result).to_contain_text('زائر المعرض')
            expect(entry).to_have_count(0)
            mode.select_option('entry')
            expect(result.locator('.tag')).to_have_text('زائر المعرض')
            quantity.fill('2')
            frame = page.evaluate('window.testFrames')
            page.wait_for_function('start => window.testFrames >= start + 4', arg=frame)
            expect(quantity).to_have_value('2')

            # Manual edits must immediately disarm the previous visitor, even before Enter.
            lookup.fill(second)
            expect(entry).to_have_count(0)
            expect(result).not_to_contain_text(first)
            with page.expect_request('**/guests/*/validate?*'):
                deferred = []
                page.route('**/guests/*/validate?*', lambda route: deferred.append(route), times=1)
                lookup.press('Enter')
            expect(result).to_contain_text('جارٍ التحقق')
            lookup.fill(first)
            lookup.press('Enter')
            expect(result).to_contain_text(first)
            with page.expect_response(lambda response: second in response.url and '/validate?' in response.url):
                deferred[0].continue_()
            expect(result).to_contain_text(first)
            expect(result).not_to_contain_text(second)
            assert staff.get(event + '/guest-checkins').json()['admitted_people'] == 0

            # Hold the server response while a second QR is delivered by the native channel.
            quantity.fill('2')
            pending = []
            page.route('**/guests/*/validate?*', lambda route: pending.append(route), times=1)
            with page.expect_request('**/guests/*/validate?*'):
                entry.click()
            expect(lookup).to_be_disabled()
            page.evaluate("""number=>window.dispatchEvent(new CustomEvent('pulsex:native-scan',{detail:number}))""",
                          second)
            expect(lookup).to_have_value(first)
            pending[0].continue_()
            expect(result).to_contain_text('المتبقي: 1')
            assert staff.get(event + '/guest-checkins').json()['admitted_people'] == 2
            button('مسح بيانات الزائر').click()
            expect(lookup).to_have_value('')
            expect(lookup).to_be_focused()
            expect(entry).to_have_count(0)
            expect(result).not_to_contain_text(first)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            assert not errors, errors
            print('PASS stationary QR, edited lookup, delayed validation, protected quantity, new visitor, mobile RTL')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
