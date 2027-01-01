"""Studio deep links, scoped shortcuts and history against a disposable Eventna server."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (origin, _), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, service_workers='block')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_default_timeout(7000)

        def capture(name):
            page.evaluate('document.fonts.ready')
            for width in [1440, 1191, 1024, 768, 390, 320]:
                page.set_viewport_size({'width': width, 'height': 1000})
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), (name, width)
                if os.getenv('PX_QA_OUTPUT') and width in (1440, 390):
                    path = Path(os.environ['PX_QA_OUTPUT']) / f'{name}-{width}.jpg'
                    page.screenshot(path=str(path), quality=90, animations='disabled')
            page.set_viewport_size({'width': 1440, 'height': 1000})

        def login(role):
            data = next(a for a in accounts if a['role'] == role)
            assert page.request.post(origin + '/api/auth/login', data=data).ok

        page.route('**/api/auth/me', lambda route: route.fulfill(status=503))
        page.goto(origin + '/admin')
        expect(page.get_by_role('alert')).to_contain_text('الاتصال')
        expect(page.locator('.login-form')).to_have_count(0)
        page.unroute('**/api/auth/me')
        login('platform')
        page.get_by_role('button', name='إعادة المحاولة').click()
        selector = page.get_by_label('مساحة العمل', exact=True)
        selector.select_option('event-demo')
        shortcuts = page.locator('.studio-shortcuts')
        expect(shortcuts).to_contain_text('متابعة الفعالية')
        capture('event')
        shortcuts.get_by_role('link', name='النتائج والتقارير').click()
        expect(page.locator('.metrics-dashboard')).to_be_visible()
        page.get_by_role('button', name='آخر 7 أيام', exact=True).click()
        csv = page.locator('a[href*="/metrics.csv"]')
        expect(csv).to_be_visible()
        from datetime import datetime
        params = parse_qs(urlsplit(csv.get_attribute('href')).query)
        bounds = [datetime.fromisoformat(params[key][0].replace('Z', '+00:00')) for key in ('received_from', 'received_until')]
        assert 167 <= (bounds[1] - bounds[0]).total_seconds() / 3600 <= 169
        capture('metrics')
        url = page.url
        assert parse_qs(urlsplit(url).query) == {'site': ['event-demo'], 'tab': ['metrics']}
        page.reload()
        expect(page.locator('.metrics-dashboard')).to_be_visible()
        expect(selector).to_have_value('event-demo')
        page.locator('#admin-nav').get_by_text('الإعدادات والإشعارات', exact=True).click()
        expect(shortcuts).to_contain_text('إعدادات مساحة العمل')
        capture('settings')
        panel = page.locator('.session-panel')
        expect(panel).to_have_count(1)
        expect(panel.locator('strong')).to_have_text('1')
        other = browser.new_context()
        assert other.request.post(origin + '/api/auth/login', data=next(a for a in accounts if a['role'] == 'platform')).ok
        panel.get_by_role('button', name='عرض وتحديث الجلسات').click()
        expect(panel.locator('strong')).to_have_text('2')
        page.once('dialog', lambda dialog: dialog.accept())
        panel.get_by_role('button', name='إنهاء جلساتي الأخرى').click()
        expect(panel.locator('strong')).to_have_text('1')
        assert other.request.get(origin + '/api/auth/me').status == 401
        assert page.request.get(origin + '/api/auth/me').ok
        other.close()
        if os.getenv('PX_QA_OUTPUT'):
            panel.screenshot(path=str(Path(os.environ['PX_QA_OUTPUT']) / 'sessions.jpg'))
        page.go_back()
        expect(page.locator('.metrics-dashboard')).to_be_visible()
        expect(page).to_have_url(url)
        page.go_forward()
        expect(shortcuts).to_contain_text('إعدادات مساحة العمل')
        requests = []
        page.on('request', lambda r: requests.append(r.url) if r.url.endswith('/event-demo/devices') else None)
        shortcuts.get_by_role('link', name='الأجهزة والطرفيات').click()
        expect(page.get_by_role('heading', name='إضافة طرفية')).to_be_visible()
        assert len(requests) == 1
        expect(page.locator('.admin-main h1')).to_have_text('الأجهزة والطرفيات')
        page.goto(origin + '/admin?site=unknown&tab=settings')
        expect(page.locator('h1')).to_have_text('مساحة العمل غير متاحة')
        expect(page.locator('.admin-layout')).to_have_count(0)
        page.context.clear_cookies()
        login('agency')
        page.goto(url)
        expect(page.locator('h1')).to_have_text('مساحة العمل غير متاحة')
        page.goto(origin + '/admin?tab=messaging')
        expect(page.locator('#admin-nav [aria-current=page]')).to_have_count(1)
        expect(page.locator('#admin-nav')).not_to_contain_text('مزود الرسائل')
        assert 'tab=messaging' not in page.url
        page.context.clear_cookies()
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator('.login-form')).to_be_visible()
        assert errors == [], errors
        browser.close()
        print('PASS studio deep links, roles, history, retry, shortcuts and responsive layout')


if __name__ == '__main__':
    run()
