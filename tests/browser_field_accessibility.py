"""Zoom, keyboard recovery and multi-page visitor output. All names and slots are synthetic."""
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
import pypdfium2
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as temp, running_server(Path(temp)) as (base, staff), sync_playwright() as pw:
        output = Path(os.getenv('PX_QA_OUTPUT', temp))
        output.mkdir(parents=True, exist_ok=True)
        account = next(a for a in json.loads((Path(temp) / 'accounts.json').read_text()) if a['role'] == 'platform')
        auth = staff.post('/api/auth/login', json=account).raise_for_status().json()
        staff.headers.update({'X-CSRF': auth['csrf'], 'Origin': base})
        site = '/api/admin/sites/event-demo'
        response = staff.get(site).raise_for_status().json()
        sessions = [dict(code=f'internal-{i}', kind='session', title=f'جلسة تجريبية TRACK{i:02}',
                         room='القاعة الرئيسية', start=f'2030-03-{i:02}T09:00:00+03:00',
                         end=f'2030-03-{i:02}T10:00:00+03:00') for i in range(1, 22)]
        draft = dict(response['draft'], records=sessions, welcome=False)
        revision = response['draft_rev']
        staff.put(site, json=dict(draft_rev=revision, config=draft)).raise_for_status()
        staff.post(site + '/publish', json={'draft_rev': revision + 1}).raise_for_status()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        try:
            page = browser.new_page(locale='ar-YE', viewport={'width': 960, 'height': 900})
            page.set_default_timeout(6000)
            page.goto(base + '/e/demo#section/agenda')
            page.locator('.agenda-toggle').first.wait_for()
            page.evaluate("""codes=>{
              localStorage.setItem('eventna:agenda:v1:event-demo',JSON.stringify(codes));
              window.dispatchEvent(new StorageEvent('storage',{key:'eventna:agenda:v1:event-demo'}));
            }""", [s['code'] for s in sessions])
            page.reload()
            expect(page.locator('.agenda-session.saved')).to_have_count(len(sessions))
            page.evaluate("document.documentElement.style.zoom='2'")
            transfer = page.get_by_role('button', name='نقل جدولي', exact=True)
            transfer.press('Enter')
            dialog = page.get_by_role('dialog', name='نقل جدولي')
            dialog.get_by_label('حماية النقل والمزامنة').select_option('protected')
            dialog.get_by_role('button', name='تنزيل ملف الاختيارات').press('Enter')
            expect(dialog.get_by_label('عبارة الحماية')).to_be_focused()
            expect(dialog.get_by_role('alert')).to_contain_text('12')
            assert dialog.evaluate('d => d.scrollWidth <= d.clientWidth + 1'), 'HORIZONTAL_OVERFLOW'
            bounds = dialog.evaluate('''d => {
              const r=d.getBoundingClientRect();
              return [r.x,r.y,r.right,r.bottom,innerWidth,innerHeight]
            }''')
            assert min(bounds[:2]) >= 0 and bounds[2] <= bounds[4] and bounds[3] <= bounds[5], bounds
            dialog.screenshot(path=str(output/'zoom-dialog.png'), animations='disabled')
            page.keyboard.press('Escape')
            expect(transfer).to_be_focused()
            page.evaluate("document.documentElement.style.zoom='1'; window.print=()=>{}")
            page.get_by_role('button', name='طباعة جدولي').press('Enter')
            page.emulate_media(media='print')
            expect(page.locator('.agenda-paper article')).to_have_count(len(sessions))
            destination = output / 'agenda-multipage.pdf'
            page.pdf(path=str(destination), format='A4', tagged=True, print_background=True)
            with pypdfium2.PdfDocument(destination) as pdf:
                assert len(pdf) >= 2
                text = []
                for leaf in pdf:
                    content = leaf.get_textpage()
                    text.append(content.get_text_range())
                    content.close()
                    leaf.close()
                assert all(value.strip() for value in text)
                document = '\n'.join(text)
                # PDFium can emit the numeric part first in a bidirectional text run.
                normalized = re.sub(r'(\d{2})TRACK', r'TRACK\1', document)
                assert all(normalized.count(f'TRACK{i:02}') == 1 for i in range(1, 22))
                assert all(value.count('TRACK') == value.count('٢٠٣٠') > 0 for value in text)
                assert 'internal-' not in document and 'event-demo' not in document
                print(f'PASS 200% CSS zoom, keyboard recovery, {len(pdf)} A4 pages, 21 sessions each printed once')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
