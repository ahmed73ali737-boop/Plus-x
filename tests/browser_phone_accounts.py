"""Real HTTP Chromium coverage of phone signup/login; never requests OTP."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import tempfile
import traceback

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'qa/phone-accounts'
PHONE = '+967777991236'
PASSWORD = 'Browser-Phone-Password-2026!'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = {'status': 'failed', 'backend': 'SQLite', 'checks': [],
              'limitations': ['No production deployment', 'No native PostgreSQL from this script', 'No physical Android device']}
    def mark(name):
        report['checks'].append(name)
    try:
        with tempfile.TemporaryDirectory(prefix='px-phone-browser-') as folder:
            temp = Path(folder)
            with running_server(temp) as (base, staff), sync_playwright() as pw:
                origin=urlsplit(base)._replace(path='',query='',fragment='').geturl()
                launch = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
                if os.environ.get('PX_CHROMIUM_EXECUTABLE'):
                    launch['executable_path'] = os.environ['PX_CHROMIUM_EXECUTABLE']
                browser = pw.chromium.launch(**launch)
                try:
                    report['browser_version'] = browser.version
                    context = browser.new_context(viewport={'width': 390, 'height': 844}, locale='ar-YE')
                    page = context.new_page()
                    errors, requested = [], []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.on('request', lambda request: requested.append(request.url))
                    page.goto(base + '/account/signup')
                    page.get_by_label('الاسم', exact=True).fill('Synthetic Phone Owner')
                    page.get_by_label('رقم الهاتف', exact=True).fill(PHONE)
                    page.get_by_label('كلمة المرور الجديدة — 12 إلى 256 حرفًا', exact=True).fill(PASSWORD)
                    page.get_by_label('تأكيد كلمة المرور الجديدة', exact=True).fill('Mismatch-Password-2026!')
                    page.get_by_role('button', name='إرسال طلب حسابي', exact=True).click()
                    page.get_by_role('status').filter(has_text='غير مطابق').wait_for()
                    page.get_by_label('تأكيد كلمة المرور الجديدة', exact=True).fill(PASSWORD)
                    page.get_by_role('button', name='إرسال طلب حسابي', exact=True).click()
                    page.wait_for_url(base+'/account/request#*')
                    page.get_by_role('status').filter(has_text='بانتظار الموافقة').wait_for()
                    assert context.request.post(base+'/api/auth/login',data={'phone':PHONE,'password':PASSWORD}).status==401
                    accounts=json.loads((temp/'accounts.json').read_text())
                    admin=next(a for a in accounts if a['role']=='platform')
                    auth=staff.post('/api/auth/login',json=admin);auth.raise_for_status()
                    staff.headers.update({'X-CSRF':auth.json()['csrf'],'Origin':origin})
                    reviewer=browser.new_context(viewport={'width':1440,'height':1000})
                    assert reviewer.request.post(base+'/api/auth/login',data=admin).ok
                    review_page=reviewer.new_page();review_page.goto(base+'/admin')
                    review_page.locator('#admin-nav').get_by_role('button',name='طلبات الحسابات',exact=True).click()
                    card=review_page.locator('.record-list article').filter(has_text='Synthetic Phone Owner')
                    card.get_by_role('button',name='موافقة',exact=True).click()
                    review_page.get_by_role('dialog').get_by_role('button',name='تأكيد القرار',exact=True).click()
                    page.get_by_role('button',name='تحديث الحالة',exact=True).click()
                    page.get_by_role('link',name='تسجيل الدخول',exact=True).click()
                    page.get_by_label('رقم الهاتف',exact=True).fill(PHONE)
                    page.get_by_label('كلمة المرور',exact=True).fill(PASSWORD)
                    page.get_by_role('button',name='تسجيل الدخول',exact=True).click()
                    page.wait_for_url(base+'/account')
                    page.get_by_role('heading',name='Synthetic Phone Owner',exact=True).wait_for()
                    reviewer.close()
                    assert context.request.get(base + '/api/admin/sites').status == 403
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    page.screenshot(path=str(OUT / 'mobile-account.png'), full_page=True)
                    mark('phone_request_has_no_login_until_independent_admin_ui_approval_without_otp')
                    other = browser.new_context()
                    try:
                        assert other.request.post(base+'/api/auth/login',data={'phone':PHONE,'password':PASSWORD}).ok
                        end_others = page.get_by_role('button',name='إنهاء جلساتي الأخرى',exact=True)
                        page.once('dialog', lambda dialog: dialog.dismiss())
                        end_others.click()
                        assert other.request.get(base+'/api/auth/me').ok
                        page.once('dialog', lambda dialog: dialog.accept())
                        end_others.click()
                        page.get_by_role('status').filter(has_text='عدد الجلسات التي أُغلقت: 1').wait_for()
                        assert other.request.get(base+'/api/auth/me').status == 401
                        assert context.request.get(base+'/api/auth/me').ok
                        assert staff.get('/api/auth/me').status_code == 200
                        mark('participant_revokes_other_sessions_and_stays_signed_in')
                        assert other.request.post(base+'/api/auth/login',data={'phone':PHONE,'password':PASSWORD}).ok
                        revoke = page.get_by_role('button', name='إنهاء جميع جلساتي على كل الأجهزة', exact=True)
                        page.once('dialog', lambda dialog: dialog.dismiss())
                        revoke.click()
                        assert other.request.get(base+'/api/auth/me').ok
                        page.once('dialog', lambda dialog: dialog.accept())
                        revoke.click()
                        page.wait_for_url(base+'/admin')
                        assert context.request.get(base+'/api/auth/me').status == 401
                        assert other.request.get(base+'/api/auth/me').status == 401
                        assert staff.get('/api/auth/me').status_code == 200
                        mark('participant_revokes_all_own_sessions_after_confirmation')
                    finally:
                        other.close()
                    page.get_by_label('رقم الهاتف', exact=True).fill(PHONE)
                    page.get_by_label('كلمة المرور', exact=True).fill(PASSWORD)
                    page.get_by_role('button', name='تسجيل الدخول', exact=True).click()
                    page.wait_for_url(base+'/account')
                    page.get_by_role('button', name='تسجيل الخروج', exact=True).click()
                    page.get_by_label('رقم الهاتف', exact=True).fill('٧٧٧٩٩١٢٣٦')
                    page.get_by_label('كلمة المرور', exact=True).fill('0000')
                    page.get_by_role('button', name='تسجيل الدخول', exact=True).click()
                    page.get_by_role('status').filter(has_text='بيانات الدخول غير صحيحة').wait_for()
                    page.get_by_label('كلمة المرور', exact=True).fill(PASSWORD)
                    page.get_by_role('button', name='تسجيل الدخول', exact=True).click()
                    page.wait_for_url(base + '/account')
                    mark('arabic_phone_login_rejects_wrong_password_and_accepts_correct_password')
                    page.get_by_role('button', name='نسيت كلمة المرور', exact=True).click()
                    page.get_by_role('dialog').get_by_role('heading', name='نسيت كلمة المرور', exact=True).wait_for()
                    assert page.get_by_role('dialog').locator('input').count() == 0
                    page.keyboard.press('Escape')
                    mark('forgot_password_explains_assisted_recovery_without_code_or_identity_prompt')
                    accounts = json.loads((temp / 'accounts.json').read_text())
                    admin = next(account for account in accounts if account['email'] == 'admin@pulsex.test')
                    auth = staff.post('/api/auth/login', json=admin)
                    auth.raise_for_status()
                    staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': origin})
                    target = staff.get('/api/admin/users', params={'phone': PHONE}).json()['users'][0]['id']
                    issuer=browser.new_context()
                    try:
                        assert issuer.request.post(base+'/api/auth/login',data=admin).ok
                        screen=issuer.new_page()
                        screen.goto(base+'/admin')
                        screen.locator('#admin-nav').get_by_role('button',name='الإعدادات والإشعارات',exact=True).click()
                        screen.get_by_label('رقم هاتف صاحب الحساب',exact=True).fill(PHONE)
                        screen.get_by_role('button',name='البحث عن الحساب',exact=True).click()
                        issue=screen.get_by_role('button',name='إصدار رابط استعادة',exact=True)
                        issue.wait_for()
                        phone_field=screen.get_by_label('رقم هاتف صاحب الحساب',exact=True)
                        phone_field.fill('+967777123111')
                        expect(issue).to_have_count(0)
                        phone_field.fill(PHONE)
                        screen.get_by_role('button',name='البحث عن الحساب',exact=True).click()
                        issue.wait_for()
                        mark('editing_phone_invalidates_previous_account_actions')
                        lost_tokens=[]
                        def drop_issuance_ack(route):
                            response=route.fetch()
                            assert response.ok
                            lost_tokens.append(response.json()['recovery_token'])
                            route.abort('failed')
                        screen.route('**/password/reset',drop_issuance_ack,times=1)
                        screen.once('dialog',lambda dialog: dialog.accept())
                        screen.get_by_role('button',name='إصدار رابط استعادة',exact=True).click()
                        uncertain=screen.get_by_role('dialog',name='لم يصل رابط الاستعادة')
                        uncertain.wait_for()
                        assert len(lost_tokens)==1 and uncertain.locator('input').count()==0
                        assert context.request.get(base+'/api/auth/me').status==401
                        screen.once('dialog',lambda dialog: dialog.accept())
                        uncertain.get_by_role('button',name='إصدار رابط بديل').click()
                        recovery_url=screen.get_by_label('رابط الاستعادة الخاص',exact=True).input_value()
                        assert recovery_url.split('#')[1]!=lost_tokens[0]
                        expired=browser.new_context()
                        try:
                            rejected=expired.new_page()
                            rejected.goto(base+'/account/recover#'+lost_tokens[0])
                            rejected.get_by_label('كلمة المرور الجديدة — 12 إلى 256 حرفًا',exact=True).fill(PASSWORD)
                            rejected.get_by_label('تأكيد كلمة المرور الجديدة',exact=True).fill(PASSWORD)
                            with rejected.expect_response(lambda r:r.url.endswith('/api/auth/recovery/complete')) as completion:
                                rejected.get_by_role('button',name='حفظ كلمة المرور الجديدة').click()
                            assert completion.value.status==403 and completion.value.json()['detail']=='RECOVERY_UNAVAILABLE'
                            expect(rejected.get_by_role('alert')).to_contain_text('رابط الاستعادة غير صالح')
                            expect(rejected.locator('input[type=password]')).to_have_count(0)
                            rejected.get_by_role('button',name='كيفية طلب رابط جديد').click()
                            expect(rejected.get_by_role('dialog')).to_contain_text('مسؤول المنصة')
                            mark('obsolete_link_clears_form_and_explains_new_staff_handoff')
                        finally:
                            expired.close()
                        mark('staff_lost_issuance_ack_replaces_link_after_confirmation_and_old_link_is_rejected')
                    finally:
                        issuer.close()
                    page.goto(recovery_url)
                    page.get_by_role('heading',name='استعادة حسابي',exact=True).wait_for()
                    assert page.url==base+'/account/recover'
                    page.get_by_label('كلمة المرور الجديدة — 12 إلى 256 حرفًا', exact=True).fill('Recovered-Phone-Password-2026!')
                    page.get_by_label('تأكيد كلمة المرور الجديدة', exact=True).fill('Recovered-Phone-Password-2026!')
                    page.get_by_role('button', name='حفظ كلمة المرور الجديدة', exact=True).click()
                    page.get_by_role('link',name='تسجيل الدخول',exact=True).click()
                    page.get_by_role('heading', name='تسجيل الدخول', exact=True).wait_for()
                    page.get_by_label('رقم الهاتف', exact=True).fill(PHONE)
                    page.get_by_label('كلمة المرور', exact=True).fill('Recovered-Phone-Password-2026!')
                    page.get_by_role('button', name='تسجيل الدخول', exact=True).click()
                    page.wait_for_url(base + '/account')
                    mark('staff_handoff_and_single_use_owner_recovery_without_otp')
                    page.locator('.preferences-launcher').click()
                    dialog = page.get_by_role('dialog')
                    expect(dialog.get_by_role('heading', name='تنبيه أمني: إعادة تعيين كلمة المرور', exact=True)).to_have_count(2)
                    assert recovery_url.split('#')[1] not in dialog.inner_text()
                    dialog.get_by_role('button', name='إغلاق الإعدادات', exact=True).click()
                    mark('recovered_account_sees_private_password_reset_alert')
                    issued = staff.post('/api/admin/users/'+target+'/password/reset',json={'identity_checked':True})
                    issued.raise_for_status()
                    page.goto(base+'/account/recover#'+issued.json()['recovery_token'])
                    pending_password='Recovered-After-Dropped-Ack-2026!'
                    page.get_by_label('كلمة المرور الجديدة — 12 إلى 256 حرفًا',exact=True).fill(pending_password)
                    page.get_by_label('تأكيد كلمة المرور الجديدة',exact=True).fill(pending_password)
                    committed=[]
                    def drop_ack(route):
                        committed.append(route.fetch().status)
                        route.abort('failed')
                    page.route('**/api/auth/recovery/complete',drop_ack,times=1)
                    page.get_by_role('button',name='حفظ كلمة المرور الجديدة').click()
                    page.get_by_role('status').filter(has_text='تعذر تأكيد حفظ كلمة المرور').wait_for()
                    assert committed==[200]
                    page.get_by_role('link',name='تسجيل الدخول',exact=True).click()
                    page.get_by_label('رقم الهاتف',exact=True).fill(PHONE)
                    page.get_by_label('كلمة المرور',exact=True).fill(pending_password)
                    page.get_by_role('button',name='تسجيل الدخول',exact=True).click()
                    page.wait_for_url(base+'/account')
                    page.get_by_role('heading',name='Synthetic Phone Owner',exact=True).wait_for()
                    mark('lost_ack_after_recovery_commit_leads_to_login_with_new_password')
                    suspended = staff.patch('/api/admin/users/' + target, json={'active': False})
                    suspended.raise_for_status()
                    assert context.request.get(base + '/api/auth/me').status == 401
                    mark('platform_suspension_revokes_public_account_session')
                    page.goto(base + '/admin')
                    page.get_by_role('heading', name='تسجيل الدخول', exact=True).wait_for()
                    page.set_viewport_size({'width': 1440, 'height': 1000})
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                    page.screenshot(path=str(OUT / 'desktop-phone-login.png'), full_page=True)
                    assert not any('/api/auth/otp/' in url for url in requested)
                    assert not errors, errors
                    mark('no_otp_requests_no_javascript_errors_mobile_and_desktop_layout')
                    report['status'] = 'passed'
                finally:
                    browser.close()
    except Exception as error:
        report.update(error_type=type(error).__name__, traceback=traceback.format_exc())
    finally:
        (OUT / 'browser.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
