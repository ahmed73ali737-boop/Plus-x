"""Local transfer between isolated Chromium contexts, with live public publication checks."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (origin, staff), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        auth = staff.post('/api/auth/login', json=next(a for a in accounts if a['role'] == 'platform'))
        staff.headers.update({'X-CSRF': auth.raise_for_status().json()['csrf'], 'Origin': origin})
        site = '/api/admin/sites/event-demo'
        draft = staff.get(site).raise_for_status().json()['draft']
        draft['welcome'] = False
        draft['records'] = [item for item in draft['records'] if item['kind'] != 'session']

        def session(code, title, start=None, end=None):
            row = dict(kind='session', code=code, title=title, enabled=True)
            if start:
                row.update(start='2030-01-02T'+start+':00+03:00', end='2030-01-02T'+end+':00+03:00')
            draft['records'].append(row)
            return row

        session('talk', 'جلسة الافتتاح', '09:00', '10:00')
        session('lab', 'مختبر التصميم', '09:30', '10:30')
        session('later', 'لقاء لاحق')
        hidden = session('changed', 'جلسة محذوفة')

        def publish():
            rev = staff.get(site).raise_for_status().json()['draft_rev']
            staff.put(site, json={'draft_rev': rev, 'config': draft}).raise_for_status()
            rev = staff.get(site).raise_for_status().json()['draft_rev']
            staff.post(site+'/publish', json={'draft_rev': rev}).raise_for_status()

        publish()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        errors = []
        route = origin + '/e/demo#section/agenda'

        def open_page(context):
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(10000)
            page.goto(route)
            page.locator('.agenda-session').first.wait_for()
            return page

        def toggle(page, title):
            page.locator('.agenda-session').filter(has_text=title).locator('.agenda-toggle').click()

        def open_transfer(page):
            page.get_by_role('button', name='نقل جدولي', exact=True).click()
            return page.get_by_role('dialog', name='نقل جدولي', exact=True)

        try:
            sender = open_page(browser.new_context(locale='ar-YE'))
            for name in ['جلسة الافتتاح', 'مختبر التصميم', 'لقاء لاحق', 'جلسة محذوفة']:
                toggle(sender, name)
            panel = open_transfer(sender)
            with sender.expect_download() as downloading:
                panel.get_by_role('button', name='تنزيل ملف الاختيارات').click()
            raw = downloading.value.path().read_bytes()
            data = json.loads(raw)
            assert sorted(data['codes']) == ['changed', 'lab', 'later', 'talk']
            assert set(data) == {'format', 'origin', 'event', 'revision', 'codes'}
            sender.context.close()
            hidden['enabled'] = False
            publish()

            context = browser.new_context(locale='ar-YE', viewport={'width': 320, 'height': 740})
            page = open_page(context)
            panel = open_transfer(page)
            expect(panel.get_by_text('تنزيل ملف الاختيارات')).to_be_hidden()
            file = panel.locator('input[type=file]')
            merge = panel.get_by_role('button', name='إضافة الجلسات المحددة')
            saved = page.locator('.agenda-session.saved')

            def upload(contents):
                file.set_input_files({'name': 'agenda.json', 'mimeType': 'application/json', 'buffer': contents})

            upload(b'\xff')
            expect(panel.get_by_role('alert')).to_contain_text('تعذّرت')
            upload(b' ' * (160 * 1024 + 1))
            expect(panel.get_by_role('alert')).to_contain_text('حجم الملف')
            upload(json.dumps({**data, 'event': 'other'}).encode())
            expect(panel.get_by_role('alert')).to_contain_text('فعالية أخرى')
            upload(json.dumps({**data, 'revision': 999999}).encode())
            expect(panel.get_by_role('alert')).to_contain_text('إصدار أحدث')
            expect(merge).to_be_hidden()
            expect(saved).to_have_count(0)
            upload(raw)
            expect(panel.get_by_role('checkbox')).to_have_count(3)
            expect(panel).not_to_contain_text('جلسة محذوفة')
            expect(panel.get_by_role('status')).to_contain_text('غير متاحة 1')
            expect(panel.get_by_role('status')).to_contain_text('إصدار سابق')
            expect(panel.get_by_role('status')).to_contain_text('تداخل')
            assert panel.evaluate('node => node.scrollWidth <= node.clientWidth + 1')
            page.keyboard.press('Escape')
            expect(saved).to_have_count(0)

            toggle(page, 'جلسة الافتتاح')
            panel = open_transfer(page)
            upload(raw)
            expect(panel.get_by_role('checkbox')).to_have_count(2)
            expect(panel.get_by_role('status')).to_contain_text('محفوظة مسبقًا 1')
            other = open_page(context)
            toggle(other, 'مختبر التصميم')
            merge.click()
            expect(panel.get_by_role('alert')).to_contain_text('تبويب آخر')
            expect(merge).to_be_hidden()
            toggle(other, 'مختبر التصميم')
            other.close()
            upload(raw)
            expect(panel.get_by_role('checkbox')).to_have_count(2)
            panel.get_by_role('checkbox', name='مختبر التصميم').uncheck()
            panel.get_by_role('checkbox', name='لقاء لاحق').uncheck()
            expect(merge).to_be_disabled()
            panel.get_by_role('checkbox', name='لقاء لاحق').check()
            merge.click()
            expect(saved).to_have_count(2)
            expect(saved.filter(has_text='جلسة الافتتاح')).to_have_count(1)
            expect(saved.filter(has_text='لقاء لاحق')).to_have_count(1)
            page.reload()
            expect(saved).to_have_count(2)
            panel = open_transfer(page)
            upload(raw)
            expect(panel.get_by_role('checkbox')).to_have_count(1)
            merge.click()
            expect(saved).to_have_count(3)
            panel = open_transfer(page)
            upload(raw)
            expect(panel.get_by_role('status')).to_contain_text('لا توجد جلسات جديدة')
            expect(merge).to_be_hidden()
            page.keyboard.press('Escape')
            page.goto(origin + '/e/demo?kiosk=1#section/agenda')
            expect(page.locator('.agenda-session')).to_have_count(3)
            expect(page.get_by_role('button', name='نقل جدولي')).to_have_count(0)
            assert not errors, errors
            print('PASS isolated transfer, bad files, privacy, explicit subset, race rejection, replay, persistence, kiosk')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
