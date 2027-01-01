"""Operator readiness, local fallback and stale guest protection on roster refresh."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_gate_reconciliation import pair
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        number = staff.post('/api/public/events/demo/guests/register', json={
            'phone': '777110279', 'country_code': '+967', 'consent': True, 'name': 'ضيف تجريبي'
        }).raise_for_status().json()['guest_number']
        admin = next(a for a in json.loads((Path(folder)/'accounts.json').read_text()) if a['role']=='platform')
        auth = staff.post('/api/auth/login', json=admin).raise_for_status()
        staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': base})
        device = staff.post('/api/admin/sites/event-demo/devices', json={
            'device_type': 'operator', 'name': 'بوابة اختبار'}).raise_for_status().json()
        browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page = browser.new_page(base_url=base, locale='ar-YE', viewport={'width': 390, 'height': 900},
                                service_workers='block')
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        pair(page, device['device_token'])
        guide = page.locator('.gate-guide')
        guide.locator('summary').click()
        expect(guide).to_contain_text('بتوقيت الجهاز')
        expect(guide).to_contain_text('القائمة الورقية')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        lookup = page.locator('.scanner-tools input')
        focus = page.get_by_role('button', name='وضع التركيز', exact=True)
        focus.click()
        expect(page.locator('.gate-station')).to_contain_text('دخول')
        expect(page.locator('.scanner-preflight .preflight-chip')).to_have_count(12)
        expect(page.locator('.scanner-tools select').first).to_be_hidden()
        expect(page.get_by_role('button',name='مزامنة الآن')).to_be_visible()
        expect(lookup).to_be_visible()
        expect(page.get_by_role('button',name='تحديث سجل الزوار')).to_be_visible()
        expect(page.locator('.scanner-preflight')).to_contain_text('الطابور')
        lookup.fill(number)
        lookup.press('Enter')
        confirm = page.get_by_role('button', name='تسجيل دخول', exact=True)
        expect(confirm).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert staff.get('/api/admin/events/event-demo/guest-checkins').json()['total_checkins']==0
        if os.getenv('PX_QA_OUTPUT'):
            page.set_viewport_size({'width':1160,'height':1050})
            page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/'gate9.png',full_page=True)
            page.set_viewport_size({'width':390,'height':900})
        page.get_by_role('button',name='الزائر التالي',exact=True).click()
        expect(lookup).to_have_value('')
        expect(confirm).to_have_count(0)
        page.get_by_role('button',name='تغيير الوضع أو النقطة').click()
        expect(page.locator('.scanner-tools select').first).to_be_visible()
        lookup.fill(number)
        lookup.press('Enter')
        expect(confirm).to_be_visible()
        refresh = page.get_by_role('button', name='تحديث سجل الزوار')
        route = '**/guest-manifest'
        page.route(route, lambda r: r.abort())
        refresh.click()
        expect(page.locator('#toasts')).to_contain_text('تُستخدم النسخة المحلية')
        expect(confirm).to_have_count(0)
        lookup.press('Enter')
        expect(confirm).to_be_visible()
        page.unroute(route)
        page.route(route, lambda r: r.fulfill(status=403))
        refresh.click()
        expect(guide).to_contain_text('غير مخوّل')
        expect(confirm).to_have_count(0)
        expect(lookup).to_have_value('')
        expect(page.locator('#toasts')).not_to_contain_text('تم تحديث السجل')
        assert not errors, errors
        browser.close()
        print('PASS mobile operator guide, network fallback, stale selection cleared and 403 denial')


if __name__ == '__main__':
    run()
