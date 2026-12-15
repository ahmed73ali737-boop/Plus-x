"""Mobile Chromium against an isolated HTTP server and synthetic SQLite rows."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, insert

from app.infrastructure.persistence.self_certificate_tables import assets
from tests.test_admission_http_ack import running_server


def main():
    with TemporaryDirectory(prefix='px-cert-storage-') as folder:
        root = Path(folder)
        with running_server(root) as (base, _), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE'))
            context = browser.new_context(base_url=base, viewport={'width': 390, 'height': 844})
            assert context.request.post('/api/auth/login', data=json.loads((root/'accounts.json').read_text())[0]).ok
            uid = context.request.get('/api/auth/me').json()['user']['id']
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('/certificates')
            panel = page.locator('.selfcert-storage')
            panel.locator('summary').click()
            expect(panel).to_contain_text('لا توجد ملفات')
            engine = create_engine('sqlite:///' + str(root/'http.sqlite'))
            with engine.begin() as tx:
                tx.execute(insert(assets).values(
                    id='sample', owner_account_id=uid, kind='stamp', size_bytes=1024,
                    storage_key='test-stamp', sha256='b'*64, mime='image/png', source_kind='test',
                    original_size_bytes=2000, source_metadata={}, created_at='2026-12-01T00:00:00Z'))
            engine.dispose()
            panel.get_by_role('button', name='تحديث الجرد').click()
            expect(panel.locator('li')).to_contain_text('الأختام')
            expect(panel.locator('strong')).to_contain_text(page.evaluate("new Intl.NumberFormat('ar').format(1024)"))
            assert panel.evaluate('el => el.scrollWidth <= el.clientWidth')
            assert not errors, errors
            browser.close()
            print('Certificate inventory mobile empty, refresh and retained bytes passed')


if __name__ == '__main__':
    main()
