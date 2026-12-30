"""Disposable HTTP publication to admin and public Chromium, including two tabs and print."""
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
        account = next(a for a in accounts if a['role'] == 'platform')
        auth = staff.post('/api/auth/login', json=account).raise_for_status().json()
        staff.headers.update({'X-CSRF': auth['csrf'], 'Origin': origin})
        site = '/api/admin/sites/event-demo'
        path = origin + '/e/demo'
        output = Path(os.environ.get('PX_QA_OUTPUT') or folder)
        output.mkdir(parents=True, exist_ok=True)
        date = '2030-03-10T'

        def read():
            return staff.get(site).raise_for_status().json()

        def update(draft):
            staff.put(site, json={'draft_rev': read()['draft_rev'], 'config': draft}).raise_for_status()
            staff.post(site + '/publish', json={'draft_rev': read()['draft_rev']}).raise_for_status()

        def talk(code, title, start='', end='', enabled=True):
            return dict(kind='session', code=code, title=title, enabled=enabled,
                        start=date + start + '+03:00' if start else '',
                        end=date + end + '+03:00' if end else '')

        draft = read()['draft']
        draft['welcome'] = False
        draft['records'] = [
            talk('art', 'ورشة التصميم', '09:00:25', '10:00:00'),
            talk('talk', 'تجربة الزائر', '10:00:00', '11:00:00'),
            talk('pending', 'جولة الأجنحة'),
            talk('later', 'ندوة الإدارة', '14:00:00', '15:00:00'),
            talk('staff', 'لقاء داخلي', '10:30:00', '12:00:00', False),
        ]
        update(draft)
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            ctx = browser.new_context(locale='ar-YE', timezone_id='Asia/Aden', service_workers='block')
            assert ctx.request.post(origin + '/api/auth/login', data=account).ok
            errors = []

            def new_page():
                page = ctx.new_page()
                page.set_default_timeout(9500)
                page.on('pageerror', lambda e: errors.append(str(e)))
                return page

            def capture(page, name, element):
                for width in [1360, 390, 320]:
                    page.set_viewport_size({'width': width, 'height': 900})
                    page.evaluate('document.fonts.ready')
                    element.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), (name, width)
                    if width != 320:
                        page.screenshot(path=str(output / f'{name}-{width}.png'))

            old = new_page()
            old.goto(path)
            old.evaluate("""() => {
                localStorage.setItem('eventna:agenda:v1:event-demo',JSON.stringify(['art','talk','pending']));
                localStorage.setItem('eventna:agenda:v1:elsewhere','["untouched"]');
            }""")
            old.goto(path + '#section/agenda')
            expect(old.locator('.agenda-session.saved')).to_have_count(3)
            assert old.evaluate("localStorage.getItem('eventna:agenda:v1:event-demo')") is None
            assert old.evaluate("JSON.parse(localStorage.getItem('eventna:agenda:v2:event-demo')).revision") > 0
            admin = new_page()
            admin.goto(origin + '/admin')
            admin.get_by_label('مساحة العمل', exact=True).select_option('event-demo')
            admin.locator('#admin-nav').get_by_role('button', name='الفعالية والخدمات', exact=True).click()
            admin.locator('.record-line').filter(has_text='ورشة التصميم').get_by_role('button', name='تعديل', exact=True).click()
            dialog = admin.get_by_role('dialog')
            start = dialog.get_by_label('تاريخ ووقت البداية', exact=True)
            end = dialog.get_by_label('تاريخ ووقت النهاية', exact=True)
            review = dialog.locator('.session-review')
            submit = dialog.get_by_role('button', name='فحص وحفظ المادة')
            expect(review).to_contain_text('لا يوجد تداخل')
            start.fill('')
            expect(review).to_contain_text('أدخل وقت البداية')
            start.fill(date+'09:00')
            end.fill(date+'08:45')
            expect(review).to_contain_text('بعد البداية')
            rev = read()['draft_rev']
            submit.click()
            assert read()['draft_rev'] == rev
            expect(dialog).to_be_visible()
            end.fill(date+'10:45')
            expect(review).to_contain_text('تجربة الزائر')
            expect(review).not_to_contain_text('لقاء داخلي')
            capture(admin, 'timing', review)
            assert dialog.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
            submit.click()
            expect(dialog).to_have_count(0)
            revised = read()['draft']
            edited = next(x for x in revised['records'] if x['code'] == 'art')
            assert edited['start'] == date+'09:00:25+03:00'
            assert '07:45' in edited['end']
            published = staff.get('/api/public/site/demo').raise_for_status().json()['config']['records']
            assert next(x for x in published if x['code'] == 'art')['end'] == date+'10:00:00+03:00'
            print('PASS organizer timing, boundaries, hidden sessions, invalid intervals, preserved seconds', flush=True)
            revised['records'] = [edited, talk('pending', 'جولة الأجنحة', '10:15:00', '10:30:00'),
                                  talk('later', 'ندوة الإدارة', '14:00:00', '15:00:00')]
            update(revised)
            page = new_page()
            page.goto(path + '#section/agenda')
            updates = page.locator('.agenda-updates')
            expect(updates.locator('article')).to_have_count(2)
            expect(updates).to_contain_text('سابقًا · دون موعد محدد')
            expect(updates).to_contain_text('لم تعد متاحة')
            expect(page.locator('.agenda-alert')).to_have_count(2)
            expect(page.locator('.event-agenda')).not_to_contain_text('تجربة الزائر')
            expect(old.locator('.agenda-updates')).to_contain_text('نسخة أحدث')
            expect(old.locator('.agenda-toggle')).to_have_count(0)
            capture(page, 'changes', updates)
            page.reload()
            updates.get_by_role('button', name='اطّلعت على التغييرات').click()
            expect(updates).to_be_hidden()
            page.reload()
            expect(page.locator('.agenda-session.saved')).to_have_count(2)
            expect(updates).to_be_hidden()
            raw = page.evaluate("localStorage.getItem('eventna:agenda:v2:event-demo')")
            assert 'talk' not in raw and 'ورشة' not in raw and '/e/' not in raw
            print('PASS migration, reschedule and removal, older tab protection and acknowledgement', flush=True)
            page.set_viewport_size({'width': 390, 'height': 900})
            page.locator('.event-agenda').get_by_role('searchbox').fill('الإدارة')
            expect(page.locator('.agenda-session')).to_have_count(1)
            # Defer the native dialog so Chromium can render the live, isolated print sheet.
            page.evaluate("() => {window.print=()=>{window.printRequested=true;};}")
            page.get_by_role('button', name='طباعة جدولي').click()
            assert page.evaluate('window.printRequested')
            page.emulate_media(media='print')
            paper = page.locator('.agenda-paper')
            expect(paper).to_be_visible()
            expect(page.locator('#app')).to_be_hidden()
            expect(paper.locator('article')).to_have_count(2)
            expect(paper).to_contain_text('ورشة التصميم')
            expect(paper).to_contain_text('جولة الأجنحة')
            expect(paper).not_to_contain_text('ندوة الإدارة')
            assert page.pdf(path=str(output / 'personal-schedule.pdf'), format='A4').startswith(b'%PDF')
            page.emulate_media(media='screen')
            page.evaluate("window.dispatchEvent(new Event('afterprint'))")
            expect(paper).to_have_count(0)
            clear = page.get_by_role('button', name='مسح جدولي', exact=True)
            clear.click()
            page.get_by_role('button', name='رجوع', exact=True).click()
            assert page.evaluate("localStorage.getItem('eventna:agenda:v2:event-demo')") == raw
            clear.click()
            page.get_by_role('button', name='تأكيد المسح').click()
            expect(page.locator('.agenda-session.saved')).to_have_count(0)
            assert page.evaluate("localStorage.getItem('eventna:agenda:v2:event-demo')") is None
            assert page.evaluate("localStorage.getItem('eventna:agenda:v1:elsewhere')") == '["untouched"]'
            page.goto(path+'?operator=1#section/agenda')
            expect(page.locator('.agenda-session')).to_have_count(3)
            expect(page.locator('.agenda-actions,.agenda-views,.agenda-outputs')).to_have_count(0)
            # Even a bookmarked agenda with no remaining sessions must let visitors forget them.
            page.goto(path+'#section/agenda')
            page.locator('.agenda-toggle').first.click()
            revised['records'] = []
            update(revised)
            page.reload()
            expect(page.locator('.agenda-session')).to_have_count(0)
            expect(updates).to_contain_text('لم تعد متاحة')
            expect(page.get_by_role('button', name='طباعة جدولي')).to_be_hidden()
            updates.get_by_role('button', name='اطّلعت على التغييرات').click()
            assert page.evaluate("localStorage.getItem('eventna:agenda:v2:event-demo')") is None
            assert not errors, errors
            print('PASS scoped print and PDF, cancel and clear, isolation between events, operator read-only')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
