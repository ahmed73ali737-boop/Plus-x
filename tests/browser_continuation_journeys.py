"""Prepared real HTTP/Chromium journeys; run after all continuation source work."""
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server
from harness_support import sqlite_connection

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get('PX_QA_OUTPUT', str(ROOT / 'qa/continuation-20261214'))).resolve()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []
    with tempfile.TemporaryDirectory(prefix='plusx-continuation-browser-') as folder:
        temp = Path(folder)
        with running_server(temp) as (base, _), sync_playwright() as pw:
            credentials = json.loads((temp / 'accounts.json').read_text())
            launch = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
            if os.environ.get('PX_CHROMIUM_EXECUTABLE'):
                launch['executable_path'] = os.environ['PX_CHROMIUM_EXECUTABLE']
            browser = pw.chromium.launch(**launch)
            try:
                def signed(credential):
                    context = browser.new_context(base_url=base, viewport={'width': 390, 'height': 844},
                        locale='ar-YE', timezone_id='Asia/Aden')
                    response = context.request.post('/api/auth/login', data=credential)
                    assert response.ok, response.text()
                    context.set_extra_http_headers({'X-CSRF': response.json()['csrf'], 'Origin': base})
                    page = context.new_page()
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    return context, page, response.json()['user']['id']

                owner, owner_page, owner_id = signed(next(c for c in credentials if c['role'] == 'platform'))
                member, member_page, member_id = signed(next(c for c in credentials if c['role'] == 'organizer'))
                result = owner.request.post('/api/account/tenants', data={'name': 'Continuation synthetic', 'request_key': uuid4().hex})
                assert result.ok, result.text()
                tenant_id = result.json()['id']
                api_base = '/api/account/tenants/' + tenant_id
                page_base = '/account/tenants/' + tenant_id
                invitation = owner.request.post(api_base + '/invitations', data={})
                assert invitation.ok, invitation.text()
                joined = member.request.post('/api/account/tenants/invitations/accept', data={'token': invitation.json()['token']})
                assert joined.ok, joined.text()

                owner_page.goto('/account/tenants')
                owner_page.get_by_label('مساحتي الحالية', exact=True).select_option(tenant_id)
                owner_page.get_by_role('button', name='حفظ المساحة الحالية', exact=True).click()
                expect(owner_page.get_by_role('link', name='فتح Continuation synthetic', exact=True)).to_be_visible()
                assert owner.request.get('/api/account/tenant-context').json()['tenant']['id'] == tenant_id
                assert member.request.get('/api/account/tenant-context').json()['tenant'] is None
                checks.append('personal_tenant_choice_persists_without_changing_another_account')

                member_page.goto(page_base)
                member_page.get_by_role('link', name='استعادة الملكية والاعتراض', exact=True).click()
                expect(member_page.get_by_label('معرّف العضو المرشح', exact=True)).to_have_value(member_id)
                member_page.get_by_label('سبب طلب الاستعادة', exact=True).select_option('owner_unavailable')
                member_page.get_by_label('مرجع طلب الأهلية', exact=True).fill('SYNTHETIC-CLAIM-001')
                member_page.get_by_label('فهمت الفرق بين استعادة الحساب والملكية، وأن هذه مطالبة للمراجعة ولا تنقل الملكية فورًا.', exact=True).check()
                member_page.get_by_role('button', name='إرسال طلب الاستعادة', exact=True).click()
                expect(member_page.get_by_role('heading', name='حالة الطلب', exact=True)).to_be_visible()
                cases = member.request.get(api_base + '/owner-recovery').json()['cases']
                assert len(cases) == 1
                case_id = cases[0]['id']
                acceptance = member_page.locator('form').filter(has=member_page.get_by_role('heading', name='قبول مسؤولية المرشح', exact=True))
                expect(acceptance.locator('input[type=checkbox]')).not_to_be_checked()
                acceptance.locator('input[type=checkbox]').check()
                acceptance.get_by_role('button', name='قبول مسؤولية المرشح', exact=True).click()
                expect(member_page.get_by_role('button', name='قبول مسؤولية المرشح', exact=True)).to_have_count(0)
                assert member.request.get(api_base + '/owner-recovery/' + case_id).json()['case']['accepted_at']
                assert owner.request.get(api_base).json()['tenant']['role'] == 'owner'
                checks.append('member_recovery_request_and_explicit_acceptance_do_not_transfer_ownership')

                owner_page.goto(page_base + '/owner-recovery?case=' + case_id)
                expect(owner_page.get_by_role('heading', name='حماية المالك', exact=True)).to_be_visible()
                expect(owner_page.get_by_label('معرّف العضو المرشح', exact=True)).to_have_count(0)
                objection = owner_page.locator('form').filter(has=owner_page.get_by_role('heading', name='تسجيل اعتراض المالك', exact=True))
                objection.get_by_label('سبب الاعتراض', exact=True).select_option('request_not_authorized')
                objection.locator('input[type=checkbox]').check()
                objection.get_by_role('button', name='تسجيل اعتراض المالك', exact=True).click()
                expect(owner_page.get_by_role('button', name='تسجيل اعتراض المالك', exact=True)).to_have_count(0)
                state = owner.request.get(api_base + '/owner-recovery/' + case_id).json()['case']
                assert state['state'] == 'objected' and state['objected_at']
                repeated = member.request.post(api_base + '/owner-recovery', data={
                    'request_key': uuid4().hex, 'successor_id': member_id, 'reason_code': 'owner_unavailable',
                    'claim_reference': 'SYNTHETIC-CLAIM-002', 'notice_acknowledged': True,
                    'policy_version': 'tenant-owner-recovery-v1'})
                assert repeated.status == 409 and repeated.json()['detail'] == 'OWNER_RECOVERY_OBJECTION_HOLD'
                assert owner.request.get(api_base).json()['tenant']['role'] == 'owner'
                assert owner_page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                owner_page.screenshot(path=str(OUT / 'owner-recovery-mobile.png'), full_page=True)
                checks.append('owner_objection_blocks_recovery_and_new_claim_without_reversing_or_deleting_history')

                owner_page.goto('/admin')
                nav = owner_page.locator('#admin-nav')
                nav.get_by_role('button', name='السياسة وإثبات الموافقة', exact=True).click()
                owner_page.get_by_label('سياسة الاستلام', exact=True).select_option('required')
                for label in ('متصفح الويب', 'رابط QR', 'الكشك'):
                    control = owner_page.get_by_label(label, exact=True)
                    expect(control).to_be_checked()
                    expect(control).to_be_disabled()
                owner_page.get_by_label('سياسة الاستلام', exact=True).select_option('notice')
                checks.append('required_collection_consent_cannot_exempt_client_reported_channels')

                event_path = '/api/admin/sites/event-demo'
                event = owner.request.get(event_path).json()
                event['draft'].update(privacy='Synthetic registration privacy', terms_ar='شروط اصطناعية لتجربة الإقرار')
                saved = owner.request.put(event_path, data={'draft_rev': event['draft_rev'], 'config': event['draft']})
                assert saved.ok, saved.text()
                published = owner.request.post(event_path + '/publish', data={'draft_rev': saved.json()['draft_rev']})
                assert published.ok, published.text()
                visitor = browser.new_context(base_url=base, viewport={'width': 390, 'height': 844}, locale='ar-YE')
                guest = visitor.new_page()
                guest.on('pageerror', lambda error: errors.append(str(error)))
                guest.goto('/e/demo/guest')
                guest.get_by_label('رقم الهاتف', exact=True).fill('777221987')
                guest.get_by_label('أوافق على استخدام رقم الهاتف لإنشاء هوية زائر فريدة ومنع التسجيل المكرر.', exact=True).check()
                explicit = guest.get_by_label('اطلعت على الخصوصية وشروط الاستخدام المعروضة وأوافق عليها،', exact=False)
                expect(explicit).not_to_be_checked()
                guest.get_by_role('button', name='إنشاء / فتح بطاقة الزائر', exact=True).click()
                expect(guest.locator('#toasts')).to_contain_text('اقرأ النص المعروض')
                explicit.check()
                guest.get_by_role('button', name='إنشاء / فتح بطاقة الزائر', exact=True).click()
                expect(guest).to_have_url(__import__('re').compile(r'/e/demo/guest/G-'))
                with sqlite_connection(temp / 'http.sqlite') as connection:
                    rows = connection.execute("SELECT details FROM px_audit WHERE site_id=? AND action=?",
                        ('event-demo', 'guest_registration_consent')).fetchall()
                receipts = [json.loads(row[0]) if isinstance(row[0], str) else row[0] for row in rows]
                assert len(receipts) == 1
                receipt = receipts[0]['notice_acknowledgement']
                assert receipt['assurance'] == 'self_declared' and receipt['identity_verified'] is False
                assert len(receipt['notice_hash']) == 64
                guest.screenshot(path=str(OUT / 'guest-explicit-notice-mobile.png'), full_page=True)
                checks.append('guest_notice_requires_separate_unchecked_acknowledgement_and_writes_bound_receipt')
                assert not errors, errors
                report = {'status': 'passed', 'browser': browser.version, 'backend': 'SQLite', 'checks': checks,
                    'network': 'local application and synthetic accounts only', 'provider_acceptance': False,
                    'owner_transfer_after_window': 'covered separately by service cases; this browser path proves objection'}
                (OUT / 'continuation-browser.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
                print(json.dumps(report, ensure_ascii=False))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
