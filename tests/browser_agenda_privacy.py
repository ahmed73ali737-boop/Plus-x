"""New protected transfer, assistive tree, print and calendar paths on real local HTTP."""
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        evidence = Path(os.environ.get('PX_QA_OUTPUT', folder))
        evidence.mkdir(parents=True, exist_ok=True)
        account = next(a for a in json.loads((Path(folder) / 'accounts.json').read_text()) if a['role'] == 'platform')
        auth = staff.post('/api/auth/login', json=account).raise_for_status().json()
        staff.headers.update({'X-CSRF': auth['csrf'], 'Origin': base})
        site = '/api/admin/sites/event-demo'
        draft = staff.get(site).raise_for_status().json()['draft']
        draft.update(welcome=False, records=[dict(kind='session', code='field-code',
            title='حماية بيانات الزوار', room='قاعة النور', speakers=['مشارك تجريبي'],
            start='2030-03-10T09:00:00+03:00', end='2030-03-10T10:00:00+03:00')])

        def publish():
            revision = staff.get(site).raise_for_status().json()['draft_rev']
            staff.put(site, json=dict(draft_rev=revision, config=draft)).raise_for_status()
            staff.post(site + '/publish', json={'draft_rev': revision + 1}).raise_for_status()

        publish()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        errors = []
        password = 'عبارة تجريبية للحماية'
        try:
            def visitor(width):
                page = browser.new_page(locale='ar-YE', timezone_id='Asia/Aden',
                                        viewport={'width': width, 'height': 900})
                page.add_init_script('window.showDirectoryPicker=()=>navigator.storage.getDirectory()')
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.set_default_timeout(9000)
                page.goto(base + '/e/demo#section/agenda')
                page.locator('.agenda-toggle').wait_for()
                return page

            def press(button):
                button.focus()
                button.press('Enter')

            def transfer(page):
                press(page.get_by_role('button', name='نقل جدولي', exact=True))
                return page.get_by_role('dialog', name='نقل جدولي')

            def lock(dialog, phrase):
                dialog.get_by_label('حماية النقل والمزامنة').select_option('protected')
                dialog.get_by_label('عبارة الحماية', exact=True).fill(phrase)

            def calendar(page):
                page.get_by_label('تذكير في ملف التقويم').select_option('15')
                with page.expect_download() as download:
                    press(page.get_by_role('button', name='تنزيل جدولي للتقويم'))
                text = download.value.path().read_bytes().decode().replace('\r\n ', '')
                assert 'TRIGGER:-PT15M' in text
                return (re.search(r'^UID:(.+)', text, re.M)[1],
                        int(re.search(r'^SEQUENCE:(\d+)', text, re.M)[1]))

            source = visitor(1360)
            press(source.locator('.agenda-toggle'))
            before = calendar(source)
            panel = transfer(source)
            lock(panel, 'قصير')
            save = panel.get_by_role('button', name='تنزيل ملف الاختيارات')
            press(save)
            expect(panel.get_by_role('alert')).to_contain_text('12')
            lock(panel, password)
            for width in (1360, 390, 320):
                source.set_viewport_size({'width': width, 'height': 900})
                source.evaluate('document.fonts.ready')
                assert panel.evaluate('d => d.scrollWidth <= d.clientWidth + 1')
                assert source.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if width != 320:
                    panel.screenshot(path=str(evidence / f'choices-{width}.png'), animations='disabled')
            ax = source.context.new_cdp_session(source).send('Accessibility.getFullAXTree')['nodes']
            names = {(n.get('role', {}).get('value'), n.get('name', {}).get('value')) for n in ax}
            assert ('dialog','نقل جدولي') in names and ('textbox','عبارة الحماية') in names
            assert ('combobox','حماية النقل والمزامنة') in names
            with source.expect_download() as transfer_file:
                press(save)
            content = transfer_file.value.path().read_bytes()
            assert json.loads(content)['format'] == 'eventna.protected/1'
            assert all(x.encode() not in content for x in [password, 'event-demo', 'field-code', base])
            source.keyboard.press('Escape')
            expect(source.get_by_role('button', name='نقل جدولي')).to_be_focused()
            assert source.evaluate('pw=>!JSON.stringify(localStorage).includes(pw)', password)

            draft['records'][0].update(start='2030-03-10T10:00:00+03:00',end='2030-03-10T11:00:00+03:00')
            publish()
            target = visitor(390)
            panel = transfer(target)
            file = panel.locator('input[type=file]')

            def upload():
                file.set_input_files({'name':'protected.json','mimeType':'application/json','buffer':content})

            upload()
            expect(panel.get_by_role('status')).to_contain_text('ملف مشفّر')
            secret = panel.get_by_label('عبارة الحماية', exact=True)
            expect(secret).to_be_focused()
            secret.fill('عبارة حماية غير صحيحة')
            secret.press('Enter')
            expect(panel.get_by_role('alert')).to_contain_text('تعذّر فتح الملف')
            assert target.locator('.agenda-session.saved').count() == 0
            expect(secret).to_have_attribute('aria-invalid','true')
            secret.fill(password)
            press(panel.get_by_role('button', name='فتح الملف المشفّر'))
            merge = panel.get_by_role('button', name='إضافة الجلسات المحددة')
            expect(merge).to_be_visible()
            expect(panel.locator('.agenda-filename')).to_contain_text('protected.json')
            assert not secret.get_attribute('aria-invalid')
            expect(panel.get_by_role('status')).to_contain_text('إصدار سابق')
            press(merge)
            expect(target.locator('.agenda-session.saved')).to_have_count(1)
            after = calendar(target)
            assert before[0] == after[0] and after[1] > before[1]
            panel = transfer(target)
            lock(panel, password)
            panel.locator('summary').click()
            press(panel.get_by_role('button', name='اختيار مجلد ومزامنة الجدول'))
            expect(target.locator('.agenda-sync-panel')).to_contain_text('ملفات مشفّرة')
            sealed = target.evaluate("""async () => {
              const root=await navigator.storage.getDirectory();
              for await(const [name,sub] of root.entries())if(name.startsWith('Eventna-private-')){
                for await(const f of sub.values())return (await f.getFile()).text();
              }
            }""")
            assert json.loads(sealed)['format'] == 'eventna.protected/1' and 'field-code' not in sealed
            press(target.get_by_role('button', name='إيقاف المزامنة'))
            target.evaluate('window.print=()=>{}')
            press(target.get_by_role('button', name='طباعة جدولي'))
            target.emulate_media(media='print')
            paper = target.locator('.agenda-paper')
            expect(paper).to_be_visible()
            expect(paper).to_contain_text('حماية بيانات الزوار')
            assert password not in paper.inner_text() and 'field-code' not in paper.inner_text()
            target.pdf(path=str(evidence / 'selected-agenda.pdf'), format='A4', tagged=True)
            assert not errors, errors
            print('PASS encrypted transfer between contexts, wrong password, published revision, AX tree, keyboard, 320px, OPFS and print')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
