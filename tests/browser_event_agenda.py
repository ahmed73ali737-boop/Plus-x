"""Public event agenda in Chromium with disposable local HTTP and SQLite fixtures."""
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
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (origin, staff), sync_playwright() as pw:
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        auth = staff.post('/api/auth/login', json=next(a for a in accounts if a['role'] == 'platform'))
        staff.headers.update({'X-CSRF': auth.raise_for_status().json()['csrf'], 'Origin': origin})
        site = '/api/admin/sites/event-demo'
        current = staff.get(site).raise_for_status().json()
        draft = current['draft']
        draft['welcome'] = False
        base = datetime.now(ZoneInfo('Asia/Aden')).replace(hour=9, minute=0, second=0, microsecond=0)

        def session(code, title, begin, end, **kwargs):
            item = dict(kind='session', code=code, title=title, enabled=True, **kwargs)
            if begin is not None:
                item['start'] = (base + timedelta(minutes=begin)).isoformat()
            if end is not None:
                item['end'] = (base + timedelta(minutes=end)).isoformat()
            return item

        draft['records'] = [r for r in draft['records'] if r['kind'] != 'session'] + [
            session('visit', 'جولة في المعرض', 1440, 1530),
            session('design', 'تصميم تجارب الزوار', 60, 120, body='ورشة تفاعلية في قاعة الابتكار'),
            session('talk', 'اللقاء الافتتاحي', 0, 60, body='القاعة الرئيسية'),
            session('ai', 'الذكاء الاصطناعي', 30, 45),
            session('pending', 'لقاء الشركاء', None, None),
            dict(session('hidden', 'جلسة مخفية', 10, 50), enabled=False),
        ]

        def publish():
            rev = staff.get(site).raise_for_status().json()['draft_rev']
            staff.put(site, json={'draft_rev': rev, 'config': draft}).raise_for_status()
            rev = staff.get(site).raise_for_status().json()['draft_rev']
            staff.post(site+'/publish', json={'draft_rev': rev}).raise_for_status()

        publish()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            context = browser.new_context(locale='ar-YE', timezone_id='Asia/Aden')
            page = context.new_page()
            page.set_default_timeout(9000)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            path = origin + '/e/demo'
            page.goto(path)
            page.locator('.site-section-nav [data-nav-key="agenda"]').click()
            agenda = page.locator('.event-agenda')
            rows = agenda.locator('.agenda-session')
            expect(rows).to_have_count(5)
            expect(rows.first).to_contain_text('اللقاء الافتتاحي')
            expect(rows.last).to_contain_text('الموعد غير متاح')
            expect(rows.last.locator('.agenda-calendar')).to_have_count(0)
            expect(agenda).not_to_contain_text('جلسة مخفية')

            def choose(title):
                rows.filter(has_text=title).locator('.agenda-toggle').click()

            choose('اللقاء الافتتاحي')
            choose('تصميم تجارب')
            expect(agenda.locator('.agenda-alert')).to_have_count(0)
            choose('الذكاء الاصطناعي')
            expect(agenda.locator('.agenda-alert')).to_have_count(2)
            print('PASS published schedule ordering, exact boundaries, overlaps and pending dates', flush=True)
            output = os.getenv('PX_QA_OUTPUT')
            if output:
                Path(output).mkdir(parents=True, exist_ok=True)
            for width in (1360, 1024, 768, 390, 320):
                page.set_viewport_size({'width': width, 'height': 900})
                page.evaluate('document.fonts.ready')
                page.evaluate('scrollTo({top:0,behavior:"instant"})')
                if output and width in (1360, 390):
                    page.screenshot(path=str(Path(output) / f'agenda-{width}.png'), full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), width
            agenda.get_by_role('button', name='مراجعة التعارضات').click()
            expect(rows).to_have_count(3)
            expect(agenda.locator('.agenda-toggle:focus')).to_have_count(1)
            agenda.locator('.agenda-choice').first.click()
            search = agenda.get_by_role('searchbox')
            search.fill('ابتكار')
            expect(rows).to_have_count(1)
            expect(rows.first).to_contain_text('تصميم')
            rows.first.get_by_role('link', name='تصميم تجارب الزوار').click()
            expect(page.locator('.detail-article')).to_contain_text('ورشة تفاعلية')
            page.locator('.detail-article .agenda-link').click()
            expect(search).to_have_value('ابتكار')
            expect(rows).to_have_count(1)
            agenda.get_by_label('يوم الجلسة').select_option(index=2)
            expect(agenda.locator('.agenda-empty')).to_be_visible()
            search.fill('')
            expect(rows).to_have_count(1)
            expect(rows.first).to_contain_text('جولة')
            agenda.get_by_role('button', name='مسح الفلاتر').click()
            expect(rows).to_have_count(5)
            choose('لقاء الشركاء')
            page.reload()
            agenda.locator('.agenda-choice').last.click()
            expect(rows).to_have_count(4)
            agenda.get_by_label('تذكير في ملف التقويم').select_option('15')
            with page.expect_download() as result:
                agenda.get_by_role('button', name='تنزيل جدولي للتقويم').click()
            file = result.value.path().read_bytes()
            assert result.value.suggested_filename.endswith('.ics')
            text = file.replace(b'\r\n ', b'').decode()
            assert text.count('TRIGGER:-PT15M') == 3
            assert text.count('BEGIN:VEVENT') == 3 and 'T060000Z' in text
            assert 'اللقاء الافتتاحي' in text and 'جولة' not in text and 'الشركاء' not in text
            assert 'URL:'+path+'\r\n' in text and '/invite/' not in text
            assert all(len(line) <= 75 for line in file.split(b'\r\n'))
            if output:
                (Path(output) / 'agenda.ics').write_bytes(file)
            print('PASS mobile search, day filter, durable local choices and UTF-8 calendar download', flush=True)
            other = context.new_page()
            other.goto(path+'#section/agenda')
            other.locator('.agenda-session').filter(has_text='الذكاء الاصطناعي').locator('.agenda-toggle').click()
            expect(rows).to_have_count(3)
            expect(agenda.locator('.agenda-alert')).to_have_count(0)
            other.locator('.agenda-session').filter(has_text='الذكاء الاصطناعي').locator('.agenda-toggle').click()
            expect(rows).to_have_count(4)
            other.close()
            page.evaluate('navigator.serviceWorker.ready.then(() => true)')
            context.set_offline(True)
            try:
                page.reload()
                expect(page.locator('.offline-notice')).to_be_visible()
                expect(rows).to_have_count(5)
                expect(agenda.locator('.agenda-session.saved')).to_have_count(4)
            finally:
                context.set_offline(False)
            page.goto(path+'?kiosk=1#section/agenda')
            expect(rows).to_have_count(5)
            expect(agenda.locator('.agenda-session.saved,.agenda-actions,.agenda-views')).to_have_count(0)
            expect(agenda.get_by_role('button', name='تنزيل جدولي للتقويم')).to_have_count(0)
            draft['records'] = [r for r in draft['records'] if r['code'] != 'talk']
            publish()
            page.goto(path+'#section/agenda')
            expect(rows).to_have_count(4)
            expect(agenda.locator('.agenda-session.saved')).to_have_count(3)
            expect(agenda.locator('.agenda-alert')).to_have_count(0)
            expect(agenda).not_to_contain_text('اللقاء الافتتاحي')
            # Browser quota exhaustion must not block a temporary list or erase earlier choices.
            page.evaluate('''() => {
              const set = Storage.prototype.setItem;
              Storage.prototype.setItem = function(key, value) {
                if (key.startsWith('eventna:agenda:')) throw new DOMException('Full', 'QuotaExceededError');
                return set.call(this, key, value);
              };
            }''')
            choose('جولة في المعرض')
            expect(agenda.locator('.agenda-details')).to_contain_text('مؤقتة')
            expect(agenda.locator('.agenda-session.saved')).to_have_count(4)
            page.reload()
            expect(agenda.locator('.agenda-session.saved')).to_have_count(3)
            draft['records'] = [r for r in draft['records'] if r['kind'] != 'session']
            publish()
            page.goto(path)
            expect(page.locator('.site-section-nav')).to_be_visible()
            expect(page.locator('[data-nav-key="agenda"],.agenda-link')).to_have_count(0)
            assert not errors, errors
            print('PASS offline reload, kiosk isolation and removed sessions after republication')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
