"""Run with PYTHONPATH=.:tests .venv/bin/python tests/browser_public_session.py."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (origin, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        ctx = browser.new_context(locale='ar-YE', service_workers='block')
        page = ctx.new_page()
        accounts = json.loads((Path(tmp) / 'accounts.json').read_text())
        page.goto(origin + '/')
        account = page.locator('.entry-links [data-session-link=account]')
        expect(account).to_have_attribute('data-session-state', 'guest')
        for role in ('platform', 'organizer', 'agency'):
            admin = ctx.new_page()
            auth = ctx.request.post(origin + '/api/auth/login', data=next(a for a in accounts if a['role'] == role))
            assert auth.ok
            page.bring_to_front()
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(account).to_have_text('حسابي')
            for path in ('/assets/public-site/', '/plans', '/help', '/start', '/e/demo', '/'):
                page.goto(origin + path)
                link = page.locator('[data-session-link=account]:visible').first
                expect(link).to_have_attribute('href', '/account')
                for width in (1440, 1024, 768, 390, 320):
                    page.set_viewport_size({'width': width, 'height': 860})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), (role, path, width)
                if path == '/':
                    expect(account).to_be_visible()
            admin.goto(origin + '/admin')
            search = admin.get_by_role('searchbox', name='ابحث في أدوات الإدارة')
            search.fill('مزود الرسائل')
            results = admin.locator('#admin-nav .nav-item:visible')
            expect(results).to_have_count(1 if role == 'platform' else 0)
            search.fill('غير موجود')
            expect(results).to_have_count(0)
            search.press('Escape')
            expect(search).to_have_value('')
            admin.set_viewport_size({'width': 390, 'height': 844})
            admin.locator('.studio-menu-toggle').click()
            search.fill('الاعدادات')
            results.get_by_text('الإعدادات والإشعارات', exact=True).click()
            expect(admin.locator('.admin-main h1')).to_have_text('الإعدادات والإشعارات')
            expect(admin.locator('.studio-search input')).to_have_value('')
            expect(search).to_be_hidden()
            admin.get_by_role('button', name='تسجيل الخروج', exact=True).first.click()
            expect(admin.locator('.login-form')).to_be_visible()
            admin.close()
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(account).to_have_text('تسجيل الدخول')
            print('PASS', role, flush=True)
        page.route('**/api/auth/me', lambda route: route.fulfill(status=503))
        page.reload()
        expect(account).to_have_attribute('data-session-state', 'unknown')
        expect(account).to_have_text('الحساب')
        page.goto(origin + '/?kiosk=1')
        expect(account).not_to_have_attribute('data-session-state', 'signed-in')
        browser.close()


if __name__ == '__main__':
    run()
