"""Run the optional idle policy against a disposable HTTP server and Chromium."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'SESSION_IDLE_SECONDS': '8'}):
        temp = Path(folder)
        with running_server(temp) as (base, _), sync_playwright() as pw:
            account = json.loads((temp/'accounts.json').read_text())[0]
            browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE'),
                                         args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                context = browser.new_context()
                response = context.request.post(base+'/api/auth/login', data={
                    'email': account['email'], 'password': account['password']})
                assert response.ok and response.json()['idle_timeout_seconds'] == 8
                page = context.new_page()
                page.goto(base+'/account')
                page.get_by_role('heading', name='أمان حسابي', exact=True).wait_for()
                initial = context.request.get(base+'/api/auth/sessions').json()
                with page.expect_response(lambda r: r.url == base+'/api/auth/activity') as activity:
                    page.keyboard.press('Tab')
                assert activity.value.ok
                renewed = context.request.get(base+'/api/auth/sessions').json()
                assert initial['current_expires_at'] < renewed['current_expires_at']
                assert renewed['absolute_expires_at'] == initial['absolute_expires_at']
                # Background visibility/badge refresh and identity polling during idle.
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                page.wait_for_function("""async () => {
                    const reply = await fetch('/api/auth/me', {cache: 'no-store'});
                    return reply.status === 401;
                }""", polling=500, timeout=15000)
                print('PASS trusted account interaction renews, background polling expires, absolute cap unchanged')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
