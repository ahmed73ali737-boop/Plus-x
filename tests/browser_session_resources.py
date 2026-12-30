"""Organizer, visitor, scoped publication, import and real calendar bytes on disposable SQLite."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as directory, running_server(Path(directory)) as (origin, staff), sync_playwright() as pw:
        output = Path(os.getenv('PX_QA_OUTPUT') or directory)
        output.mkdir(parents=True, exist_ok=True)
        account = next(r for r in json.loads((Path(directory)/'accounts.json').read_text()) if r['role'] == 'platform')
        login = staff.post('/api/auth/login', json=account).raise_for_status().json()
        staff.headers.update({'Origin': origin, 'X-CSRF': login['csrf']})
        site = '/api/admin/sites/event-demo'
        base = origin + '/e/demo'

        def read():
            return staff.get(site).raise_for_status().json()

        def publish():
            staff.post(site+'/publish', json={'draft_rev': read()['draft_rev']}).raise_for_status()

        draft = read()['draft']
        draft['records'] = []
        draft['welcome'] = False
        staff.put(site, json={'draft_rev': read()['draft_rev'], 'config': draft}).raise_for_status()
        publish()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            errors = []

            def new_page():
                page = browser.new_page(locale='ar-YE', timezone_id='Asia/Aden', service_workers='block')
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.set_default_timeout(11000)
                return page

            def capture(page, name, element):
                for width in [1360, 768, 390, 320]:
                    page.set_viewport_size({'width': width, 'height': 920})
                    page.evaluate('document.fonts.ready')
                    element.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), (name, width)
                    if width in (1360, 390):
                        page.screenshot(path=str(output / f'{name}-{width}.png'))

            admin = new_page()
            assert admin.context.request.post(origin+'/api/auth/login', data=account).ok
            admin.goto(origin+'/admin')
            admin.get_by_label('مساحة العمل', exact=True).select_option('event-demo')
            nav = admin.locator('#admin-nav')

            def tab(label):
                nav.get_by_role('button', name=label, exact=True).click()

            tab('Excel / CSV')
            upload = admin.get_by_label('ملف Excel أو CSV', exact=True)
            preview = admin.get_by_role('button', name='فحص ومعاينة الاستيراد', exact=True)
            commit = admin.get_by_role('button', name='اعتماد الاستيراد وحفظ المسودة', exact=True)
            with admin.expect_download() as download:
                admin.get_by_role('link', name='قالب الجلسات Excel').click()
            template = output / 'Eventna_Sessions.xlsx'
            download.value.save_as(template)
            assert template.read_bytes() == (Path(__file__).resolve().parents[1]/'templates'/template.name).read_bytes()
            upload.set_input_files(template)
            preview.click()
            expect(commit).to_be_visible()
            admin.get_by_label('نوع CSV فقط — Excel يقرأ أسماء الأوراق').select_option('session')
            expect(commit).to_have_count(0)
            preview.click()
            commit.click()
            expect(admin.get_by_text('تم الحفظ في المسودة.', exact=True)).to_be_visible()
            assert len(read()['draft']['records']) == 3
            assert staff.get('/api/public/site/demo').json()['config']['records'] == []
            paste = admin.get_by_label('أو الصق CSV مع صف العناوين')
            paste.fill('code,title,start,end,room\nextra,Other,2030-03-10T09:05:00+03:00,2030-03-10T09:45:00+03:00,قاعة النور')
            preview.click()
            expect(admin.locator('.import-issues')).to_contain_text('القاعة محجوزة')
            expect(admin.locator('.import-issues')).to_contain_text('lab-01 / extra')
            expect(commit).to_have_count(0)
            capture(admin, 'resource-import', admin.locator('.import-issues'))
            print('PASS template, preview invalidation, conflicting CSV and unpublished draft', flush=True)
            admin.set_viewport_size({'width': 1360, 'height': 920})
            tab('الفعالية والخدمات')
            planner = admin.locator('.resource-planner')
            rows = planner.locator('article')
            expect(rows).to_have_count(3)
            capture(admin, 'rooms', planner)
            admin.set_viewport_size({'width': 1360, 'height': 920})
            planner.get_by_label('عرض القاعة').select_option(label='قاعة النور')
            expect(rows).to_have_count(2)
            planner.get_by_label('عرض المتحدث').select_option(label='وليد ناصر')
            expect(rows).to_have_count(0)
            planner.get_by_label('عرض القاعة').select_option('')
            expect(rows).to_have_count(1)
            rows.get_by_role('button', name='تعديل الموعد').click()
            dialog = admin.get_by_role('dialog')
            room = dialog.get_by_label('القاعة', exact=True)
            names = dialog.get_by_label('المتحدثون', exact=True)
            review = dialog.locator('.session-review')
            save = dialog.get_by_role('button', name='فحص وحفظ المادة')
            before = read()['draft_rev']
            room.fill('قـاعة النُّور')
            expect(review).to_contain_text('هذا الموعد محجوز')
            expect(review).to_contain_text('مختبر الابتكار')
            save.click()
            assert read()['draft_rev'] == before
            room.fill('قاعة الأفق')
            dialog.get_by_label('إضافة متحدث سابق').select_option(label='مازن سليم')
            expect(review).to_contain_text('المتحدث مازن سليم')
            capture(admin, 'resource-conflict', review)
            assert dialog.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
            names.fill('وليد ناصر\nوليد ناصر')
            expect(review).to_contain_text('تكرّر')
            names.fill('وليد ناصر')
            expect(review).to_contain_text('يمكنك الحفظ')
            save.click()
            expect(dialog).to_have_count(0)
            publish()
            print('PASS organizer planner, conflicts for room and second speaker, allowed parallel tracks', flush=True)
            page = new_page()
            page.goto(base+'#section/agenda')
            agenda = page.locator('.event-agenda')
            talks = agenda.locator('.agenda-session')
            expect(talks).to_have_count(3)
            agenda.get_by_label('القاعة', exact=True).select_option(label='قاعة النور')
            expect(talks).to_have_count(2)
            agenda.get_by_label('المتحدث', exact=True).select_option(label='مازن سليم')
            expect(talks).to_have_count(1)
            expect(talks.first).to_contain_text('مختبر الابتكار')
            talks.first.locator('.agenda-toggle').click()
            capture(page, 'visitor-room', agenda.locator('.agenda-tools'))
            talks.first.get_by_role('link', name='مختبر الابتكار').click()
            expect(page.locator('.detail-article .public-session-info')).to_contain_text('مازن سليم')
            page.locator('.detail-article .agenda-link').click()
            expect(talks).to_have_count(1)
            agenda.get_by_role('button', name='مسح الفلاتر').click()
            expect(talks).to_have_count(3)
            agenda.get_by_role('searchbox').fill('ريم')
            expect(talks).to_have_count(2)
            with page.expect_download() as result:
                agenda.get_by_role('button', name='تنزيل جدولي للتقويم').click()
            binary = result.value.path().read_bytes()
            (output/'room.ics').write_bytes(binary)
            text = binary.replace(b'\r\n ', b'').decode()
            assert 'LOCATION:قاعة النور' in text and 'ريم سالم، مازن سليم' in text
            assert 'وليد ناصر' not in text and text.count('BEGIN:VEVENT') == 1
            raw = page.evaluate("localStorage.getItem('eventna:agenda:v2:event-demo')")
            assert 'مازن' not in raw and 'قاعة' not in raw
            page.evaluate("() => {window.print=()=>{window.printRequested=true;};}")
            agenda.get_by_role('button', name='طباعة جدولي').click()
            page.emulate_media(media='print')
            expect(page.locator('.agenda-paper')).to_contain_text('مازن سليم')
            page.pdf(path=str(output/'room-schedule.pdf'),format='A4')
            page.emulate_media(media='screen')
            page.evaluate("window.dispatchEvent(new Event('afterprint'))")
            changed = read()['draft']
            next(item for item in changed['records'] if item['code']=='lab-01')['room'] = 'قاعة الإبداع'
            staff.put(site, json={'config': changed, 'draft_rev': read()['draft_rev']}).raise_for_status()
            publish()
            page.reload()
            updates = page.locator('.agenda-updates')
            expect(updates).to_contain_text('تغيّرت القاعة')
            expect(updates).to_contain_text('قاعة الإبداع')
            expect(updates).not_to_contain_text('سابقًا')
            updates.get_by_role('button', name='اطّلعت على التغييرات').click()
            page.reload()
            expect(updates).to_be_hidden()
            assert not errors, errors
            print('PASS visitor filters, details, calendar, print and room-only update without persisting names')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
