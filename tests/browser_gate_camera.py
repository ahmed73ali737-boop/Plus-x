"""Use Chromium's file camera and the app's own QR, with no simulated decoder."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_gate_reconciliation import pair
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        response = staff.post('/api/public/events/demo/guests/register', json={
            'phone': '777111222', 'country_code': '+967', 'consent': True,
            'name': 'زائر تجريبي', 'organization': 'للاختبار'}).raise_for_status()
        number = response.json()['guest_number']
        qr = staff.get('/api/public/events/demo/guests/' + number + '/qr').raise_for_status()
        assert qr.headers['referrer-policy'] == 'no-referrer' and 'no-store' in qr.headers['cache-control']
        video = Path(folder) / 'synthetic.y4m'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', 'pipe:0', '-vf',
                        'scale=408:408:flags=neighbor,pad=640:480:(ow-iw)/2:(oh-ih)/2:white',
                        '-pix_fmt', 'yuv420p', '-f', 'yuv4mpegpipe', str(video)],
                       input=qr.content, check=True, timeout=20)
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        admin = next(a for a in accounts if a['role'] == 'platform')
        auth = staff.post('/api/auth/login', json=admin).raise_for_status()
        staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': base})
        device = staff.post('/api/admin/sites/event-demo/devices', json={
            'device_type': 'operator', 'name': 'بوابة الاختبار'}).raise_for_status().json()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
            args=['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
                  '--use-file-for-fake-video-capture=' + str(video), '--disable-dev-shm-usage'])
        errors = []
        try:
            page = browser.new_page(base_url=base, viewport={'width': 390, 'height': 844}, locale='ar-YE')
            page.on('pageerror', lambda error: errors.append(str(error)))
            unsupported = os.getenv('PX_CAMERA_MODE') == 'unsupported'
            if unsupported:
                # Some platforms advertise BarcodeDetector without the QR format.
                page.add_init_script("""window.BarcodeDetector = class {
                  constructor(){throw new DOMException('QR unavailable','NotSupportedError');}
                }""")
            else:
                page.add_init_script("delete window.BarcodeDetector")
            page.set_default_timeout(12000)
            pair(page, device['device_token'])
            if not unsupported:
                expect(page.locator('.scanner-preflight')).to_contain_text('قارئ محلي')
            result = page.locator('.scan-result')
            expect(result).to_contain_text('زائر تجريبي', timeout=15000)
            assert page.evaluate("""async () => {
                await navigator.serviceWorker.ready;
                const paths = ['/assets/qr-scanner.mjs','/assets/qr-reader.js','/assets/third-party/jsQR.js'];
                return (await Promise.all(paths.map(path => caches.match(path)))).every(Boolean);
            }""")
            stop = page.get_by_role('button', name='إيقاف الكاميرا', exact=True)
            stop.click()
            for raw in ['زائر تجريبي', base + '/e/other/guest/' + number,
                        'https://foreign.test/e/demo/guest/' + number]:
                page.evaluate("""raw => window.dispatchEvent(new CustomEvent('pulsex:native-scan',
                               {detail:raw}))""", raw)
                expect(result).to_contain_text('غير صالح لهذه الفعالية')
                expect(result.get_by_role('button')).to_have_count(0)
            page.context.set_offline(True)
            page.get_by_role('button', name='تشغيل الكاميرا', exact=True).click()
            expect(result).to_contain_text('زائر تجريبي', timeout=12000)
            expect(result.get_by_role('button', name='تسجيل دخول', exact=True)).to_be_enabled()
            assert staff.get('/api/admin/events/event-demo/guest-checkins').json()['total_checkins'] == 0
            page.evaluate("""() => {
                window.heldTrack = document.querySelector('.scanner-video').srcObject.getTracks()[0];
                window.dispatchEvent(new Event('px-device-authorization-revoked'));
            }""")
            expect(page.locator('.scanner-tools input')).to_have_value('')
            assert page.evaluate("heldTrack.readyState === 'ended'")
            expect(result).not_to_contain_text('زائر تجريبي')
            assert not errors, errors
            print('PASS local worker decoded app QR online and offline, rejected text and wrong scope, no automatic entry, clean revocation')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
