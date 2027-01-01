"""Verify comparisons using only a temporary server and synthetic offers."""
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
        page = browser.new_page(viewport={'width': 1440, 'height': 960})
        admin = next(a for a in json.loads((Path(tmp) / 'accounts.json').read_text()) if a['role'] == 'platform')
        auth = page.request.post(origin + '/api/auth/login', data=admin).json()
        headers = {'X-CSRF': auth['csrf'], 'Origin': origin}
        for index, name in enumerate(['البداية', 'الفريق', 'الأعمال', 'المؤسسات'], 1):
            url = origin + '/api/admin/commercial/plans/demo-' + str(index)
            definition = {
                'name': name, 'limits': {'sites': index, 'devices': index * 3, 'users': index * 5},
                'features': {'certificates': True, 'reports': index > 1, 'invitations': index > 2},
                'price': {'currency': 'SAR', 'amount_minor': index * 10000,
                          'interval': 'year' if index == 4 else 'month'},
            }
            assert page.request.put(url, headers=headers, data={'revision': 0, 'definition': definition}).ok
            assert page.request.post(url + '/publish', headers=headers, data={'revision': 1}).ok
        page.goto(origin + '/plans')
        cards = page.locator('.published-plan:visible')
        expect(cards).to_have_count(4)
        page.get_by_role('searchbox').fill('الفريق')
        expect(cards).to_have_count(1)
        page.get_by_label('دورة الفوترة').select_option('year')
        expect(cards).to_have_count(0)
        page.get_by_role('button', name='مسح التصفية').click()
        page.get_by_label('الميزة المطلوبة').select_option('reports')
        expect(cards).to_have_count(3)
        page.get_by_role('button', name='مسح التصفية').click()
        checks = page.locator('.compare-choice input')
        for i in range(3):
            checks.nth(i).check()
        expect(checks.nth(3)).to_be_disabled()
        table = page.get_by_role('table')
        expect(table).to_contain_text('200.00 SAR')
        expect(table).to_contain_text('غير مشمول')
        for width in (1440, 390, 320):
            page.set_viewport_size({'width': width, 'height': 960})
            page.evaluate("scrollTo({top:0,behavior:'instant'})")
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            if os.getenv('PX_QA_OUTPUT'):
                page.screenshot(path=str(Path(os.environ['PX_QA_OUTPUT']) / f'compare-{width}.jpg'), quality=90)
        checks.nth(2).uncheck()
        expect(checks.nth(3)).to_be_enabled()
        page.get_by_role('button', name='إلغاء المقارنة').click()
        expect(table).to_have_count(0)
        page.goto(origin + '/assets/public-site/')
        expect(page.locator('#start')).to_have_attribute('href', '/admin')
        expect(page.locator('#catalog a').first).to_have_attribute('href', origin+'/account/plan-selection?plan=demo-1&version=1')
        browser.close()
        print('PASS comparison, filtering, limits, layout and signed-in plan selection')


if __name__ == '__main__':
    run()
