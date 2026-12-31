"""Two separate gate devices, synthetic guest, real local HTTP API and Chromium offline mode.

Run with PYTHONPATH=.:tests .venv/bin/python tests/browser_gate_reconciliation.py.
"""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from app.domain.access_control import AccessPolicy
from test_admission_http_ack import running_server


def pair(page, token):
    page.goto('/e/demo/scan')
    page.evaluate("""async token => {
        const m = await import('/assets/offline.mjs');
        await m.saveDeviceToken(token, 'event-demo');
    }""", token)
    page.reload()
    expect(page.locator('.scanner-panel')).to_contain_text('سجل الزوار محدث')


def scan_offline(page, number, direction, pending=1):
    page.context.set_offline(True)
    page.get_by_label('وضع المسح', exact=True).select_option(direction)
    lookup = page.locator('.scanner-tools input')
    lookup.fill(number)
    lookup.press('Enter')
    label = 'تسجيل دخول' if direction == 'entry' else 'تسجيل خروج'
    page.get_by_role('button', name=label, exact=True).click()
    expect(page.locator('.scanner-preflight')).to_contain_text(f'{pending} معلّق')
    expect(page.locator('.scanner-tools input')).to_be_enabled()


def resume(page, expected):
    with page.expect_response(lambda r: r.url.endswith('/guest-checkins') and r.request.method == 'POST') as post:
        page.context.set_offline(False)
    receipts = post.value.json()['receipts']
    assert [r['status'] for r in receipts] == expected, [r['status'] for r in receipts]
    expect(page.locator('.scanner-preflight')).to_contain_text('0 معلّق')


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        number = staff.post('/api/public/events/demo/guests/register', json={
            'phone': '777110278', 'country_code': '+967', 'consent': True,
            'name': 'زائر تجريبي', 'organization': 'شركة تجريبية'}).raise_for_status().json()['guest_number']
        accounts = json.loads((Path(folder) / 'accounts.json').read_text())
        admin = next(a for a in accounts if a['role'] == 'platform')
        auth = staff.post('/api/auth/login', json=admin).raise_for_status()
        staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': base})

        def totals(expected, inside):
            data = staff.get('/api/admin/events/event-demo/guest-checkins').raise_for_status().json()
            assert (data['total_checkins'], data['inside_count']) == (expected, inside)

        devices = [staff.post('/api/admin/sites/event-demo/devices', json={
            'device_type': 'operator', 'name': f'بوابة {i}'}).raise_for_status().json()
                   for i in (1, 2)]
        tokens = [d['device_token'] for d in devices]
        assert tokens[0] != tokens[1]
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox', '--disable-dev-shm-usage'])
        try:
            errors = []
            a, b = [browser.new_context(base_url=base, locale='ar-YE', service_workers='block',
                                        viewport={'width': 390, 'height': 844}).new_page() for _ in tokens]
            for page, token in zip((a, b), tokens):
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.set_default_timeout(9000)
                pair(page, token)

            # Both gates started outside. Only one transition is authorized.
            for page in (a, b):
                scan_offline(page, number, 'entry')
            totals(0, 0)
            resume(a, ['accepted'])
            expect(a.locator('.scan-result')).to_contain_text('الحالة المؤكدة من الخادم: داخل الفعالية')
            resume(b, ['already_inside'])
            totals(1, 1)
            review = b.locator('.gate-review')
            expect(review).to_contain_text('داخل الفعالية بالفعل')
            expect(review).not_to_contain_text(number)
            expect(review).not_to_contain_text('زائر تجريبي')
            expect(b.locator('.scan-result')).not_to_contain_text('خارج الفعالية')
            expect(b.locator('.scanner-tools')).not_to_contain_text('تمت المزامنة')
            expect(a.locator('.gate-review')).to_be_hidden()
            assert b.evaluate('document.documentElement.scrollWidth <= innerWidth')

            # Relinking must not expose the original gate's unresolved movements.
            b.evaluate("""async () => {
                const m = await import('/assets/offline.mjs');
                const [row] = await m.all('checkin_receipts');
                await m.put('checkin_receipts', {...row, id: 'other-event', event_id: 'other-event'});
            }""")
            pair(b, tokens[0])
            expect(review).to_be_hidden()
            pair(b, tokens[1])
            expect(review).to_contain_text('داخل الفعالية بالفعل')
            expect(review.get_by_role('button')).to_have_count(1)
            review.get_by_role('button', name='تأكيد المراجعة').click()
            expect(review).to_be_hidden()
            expect(b.locator('.scanner-tools')).to_contain_text('تمت المزامنة')
            b.reload()
            expect(b.locator('.scanner-panel')).to_contain_text('سجل الزوار محدث')
            expect(review).to_be_hidden()
            assert b.evaluate("""async () => {
                const m = await import('/assets/offline.mjs');
                return (await m.all('checkin_receipts')).some(r => r.status === 'already_inside' && !!r.reviewed_at);
            }""")
            totals(1, 1)

            # Reverse reconnect order and direction. Acknowledging never resubmits.
            for page in (a, b):
                scan_offline(page, number, 'exit')
            resume(b, ['accepted'])
            resume(a, ['already_outside'])
            expect(a.locator('.gate-review')).to_contain_text('خارج الفعالية بالفعل')
            expect(b.locator('.gate-review')).to_be_hidden()
            totals(2, 0)

            # A return visit must not reuse the earlier entry's pending scan ID.
            for count, direction in enumerate(('entry', 'exit', 'entry'), 1):
                scan_offline(b, number, direction, count)
            resume(b, ['accepted'] * 3)
            totals(5, 1)

            # Keep the same credential and narrow the server-side checkpoint grant.
            device = '/api/admin/sites/event-demo/devices/' + devices[0]['id']
            staff.patch(device, json={'metadata': {'checkpoints': ['vip']}}).raise_for_status()
            a.reload()
            expect(a.locator('.scanner-panel')).to_contain_text('لا توجد بوابة مخوّلة')
            expect(a.locator('.gate-review')).to_be_hidden()
            staff.patch(device, json={'metadata': {'checkpoints': ['main']}}).raise_for_status()
            a.reload()
            expect(a.locator('.gate-review')).to_contain_text('خارج الفعالية بالفعل')

            # A policy change while B is offline must produce a review, never a new exit.
            scan_offline(b, number, 'exit')
            site = '/api/admin/sites/event-demo'
            data = staff.get(site).raise_for_status().json()
            access = AccessPolicy.from_site_config(data['draft']).to_dict()
            access['manifest_max_age_minutes'] = 120
            data['draft']['access_control'] = access
            staff.put(site, json={'draft_rev': data['draft_rev'], 'config': data['draft']}).raise_for_status()
            resume(b, ['rejected'])
            expect(review).to_contain_text('تغيرت سياسة الوصول')
            expect(review).not_to_contain_text('ACCESS_POLICY_CHANGED')
            review.get_by_role('button', name='تأكيد المراجعة').click()
            expect(review).to_be_hidden()
            totals(5, 1)
            # Reproduce a lost acknowledgement. The exact queued scan reaches the API
            # while B never sees the response, and A admits the returning guest.
            scan_offline(b, number, 'exit')
            payload = b.evaluate("""async () => {
                const m = await import('/assets/offline.mjs');
                return (await m.all('checkin_outbox')).find(r => r.status === 'pending').payload;
            }""")
            accepted = staff.post('/api/device/events/event-demo/guest-checkins', json={'items': [payload]},
                                  headers={'X-PulseX-Device-Token': tokens[1]}).raise_for_status().json()
            assert accepted['receipts'][0]['status'] == 'accepted'
            totals(6, 0)
            a.reload()
            expect(a.locator('.scanner-panel')).to_contain_text('سجل الزوار محدث')
            scan_offline(a, number, 'entry')
            resume(a, ['accepted'])
            resume(b, ['duplicate'])
            expect(review).to_contain_text('ثم تغيّرت حالة الزائر')
            expect(review).to_contain_text('داخل الفعالية')
            totals(7, 1)
            assert not errors, errors
            print('PASS two-gate offline entry/exit, device/event/checkpoint isolation, persistent review, ordered re-entry, policy rejection, lost acknowledgement')
        finally:
            browser.close()


if __name__ == '__main__':
    run()
