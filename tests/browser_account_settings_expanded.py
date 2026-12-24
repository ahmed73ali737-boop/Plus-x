"""Native Chromium settings/inbox scenarios with real isolated HTTP storage.
import os

Only named network-failure scenarios intercept transport; account APIs remain real.
"""
from pathlib import Path
import json, os, tempfile, traceback
from contextlib import contextmanager
from playwright.sync_api import sync_playwright, expect
from test_admission_http_ack import running_server

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'qa/account-settings-expanded'

def main():
    OUT.mkdir(parents=True,exist_ok=True);cases=[];errors=[]
    @contextmanager
    def scenario(name):
        try:
            yield
            cases.append({'name':name,'status':'passed'})
            print('PASS',name,flush=True)
        except Exception as exc:
            cases.append({'name':name,'status':'failed','reason':str(exc),'traceback':traceback.format_exc()})
            print('FAIL',name,type(exc).__name__,flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix='eventna-expanded-browser-') as td:
            temp=Path(td)
            with running_server(temp) as (base,staff),sync_playwright() as pw:
                accounts=json.loads((temp/'accounts.json').read_text())
                admin=next(a for a in accounts if a['role']=='platform')
                recipient=next(a for a in accounts if a['role']=='organizer')
                browser=pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox','--disable-dev-shm-usage'])
                try:
                    guest=browser.new_context(viewport={'width':390,'height':844},locale='ar-YE',color_scheme='light')
                    page=guest.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                    def open_guest():
                        page.locator('.preferences-launcher').click()
                        page.get_by_role('button',name='حفظ الإعدادات',exact=True).wait_for()
                    def close_guest():page.get_by_role('button',name='إغلاق الإعدادات',exact=True).click()
                    page.goto(base+'/start')
                    with scenario('guest_theme_text_motion_and_local_persistence'):
                        open_guest()
                        page.get_by_label('المظهر',exact=True).select_option('dark')
                        page.get_by_label('حجم النص',exact=True).select_option('large')
                        page.get_by_label('تقليل الحركة والمؤثرات',exact=True).check()
                        page.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        expect(page.get_by_role('status').filter(has_text='حُفظت الإعدادات على هذا الجهاز.')).to_be_visible()
                        expect(page.locator('html')).to_have_attribute('data-appearance','dark')
                        expect(page.locator('html')).to_have_attribute('data-text-size','large')
                        expect(page.locator('html')).to_have_attribute('data-reduce-motion','true')
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                        page.screenshot(path=str(OUT/'guest-mobile-dark.png'))
                        close_guest();page.reload()
                        expect(page.locator('html')).to_have_attribute('data-appearance','dark')
                    with scenario('guest_high_contrast_persists_and_respects_light_and_dark_appearance'):
                        open_guest()
                        page.get_by_label('تباين عالٍ').check()
                        for theme, ink, paper in [('dark','rgb(255, 255, 255)','rgb(0, 0, 0)'),
                                                  ('light','rgb(0, 0, 0)','rgb(255, 255, 255)')]:
                            page.get_by_label('المظهر',exact=True).select_option(theme)
                            page.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                            card = page.locator('.preference-card').first
                            expect(card).to_have_css('background-color', paper)
                            expect(card.locator('label').first).to_have_css('color', ink)
                        close_guest();page.reload();open_guest()
                        expect(page.get_by_label('تباين عالٍ')).to_be_checked()
                        close_guest()
                    with scenario('system_theme_tracks_device_color_scheme'):
                        open_guest();page.get_by_label('المظهر',exact=True).select_option('system')
                        page.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        page.emulate_media(color_scheme='dark');expect(page.locator('html')).to_have_attribute('data-appearance','dark')
                        page.emulate_media(color_scheme='light');expect(page.locator('html')).to_have_attribute('data-appearance','light')
                        close_guest()
                    with scenario('corrupt_local_preferences_do_not_break_entry'):
                        page.evaluate("localStorage.setItem('eventna-guest-preferences-v2','{broken')")
                        page.reload();page.get_by_role('heading',name='تنزيل Android متوقف مؤقتًا',exact=True).wait_for()
                        expect(page.locator('html')).to_have_attribute('data-appearance','light')
                        open_guest();close_guest()
                    with scenario('guest_setting_save_remains_local_without_network'):
                        open_guest();guest.set_offline(True)
                        page.get_by_label('المظهر',exact=True).select_option('dark')
                        page.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        expect(page.get_by_role('status').filter(has_text='حُفظت الإعدادات على هذا الجهاز.')).to_be_visible()
                        guest.set_offline(False);close_guest()

                    def login_context(credential):
                        ctx=browser.new_context(viewport={'width':1440,'height':1000},locale='ar-YE')
                        response=ctx.request.post(base+'/api/auth/login',data={'email':credential['email'],'password':credential['password']})
                        assert response.status==200
                        csrf=response.json()['csrf']
                        ctx.set_extra_http_headers({'X-CSRF':csrf,'Origin':base})
                        p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
                        p.goto(base+'/admin');p.locator('#admin-nav').wait_for()
                        return ctx,p,csrf
                    ac,ap,ac_csrf=login_context(admin);rc,rp,rc_csrf=login_context(recipient)
                    with scenario('organization_creation_opens_first_party_owner_request'):
                        ap.locator('#admin-nav').get_by_role('button',name='المؤسسات والمشاركات').click()
                        ap.get_by_label('اسم المؤسسة',exact=True).fill('Synthetic Plus-x Org')
                        ap.get_by_label('رمز المؤسسة بالإنجليزية').fill('synthetic-plusx-org')
                        ap.get_by_label('فتح طلب حساب مالك بعد إنشاء المؤسسة').check()
                        ap.get_by_role('button',name='إنشاء المؤسسة',exact=True).click()
                        owner = ap.get_by_role('dialog', name='إضافة مستخدم إلى Synthetic Plus-x Org')
                        expect(owner.get_by_label('دوره داخل المؤسسة')).to_have_value('owner')
                        expect(owner.get_by_role('button',name='طلب حساب / ربط عضوية')).to_be_visible()
                        owner.get_by_role('button',name='×').click()
                    def panel(p):
                        p.locator('#admin-nav').get_by_role('button',name='الإعدادات والإشعارات',exact=True).click()
                        p.get_by_role('heading',name='صندوق الإشعارات',exact=True).wait_for()
                    panel(ap);panel(rp)
                    with scenario('signed_in_account_can_search_its_private_security_history'):
                        ap.get_by_role('button',name='عرض سجل أمان حسابي').click()
                        history=ap.get_by_role('dialog',name='سجل أمان حسابي')
                        expect(history.locator('li').first).to_contain_text('تسجيل الدخول')
                        history.get_by_role('searchbox').fill('لا-نتائج')
                        expect(history.get_by_text('لا توجد عمليات مطابقة.')).to_be_visible()
                        history.get_by_role('searchbox').fill('دخول')
                        expect(history.locator('time').first).to_be_visible()
                        history.get_by_role('button',name='×').click()
                    with scenario('private_history_network_retry_arabic_iso_date_and_expired_session'):
                        history_url='**/api/account/security-history'
                        ap.route(history_url,lambda route:route.abort('failed'),times=1)
                        ap.get_by_role('button',name='عرض سجل أمان حسابي').click()
                        history=ap.get_by_role('dialog',name='سجل أمان حسابي')
                        retry=history.get_by_role('button',name='إعادة المحاولة')
                        expect(retry).to_be_focused()
                        retry.press('Enter')
                        stamp=history.locator('time').first.get_attribute('datetime')[:10]
                        history.get_by_role('searchbox').fill(stamp.translate(str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩')))
                        expect(history.locator('time').first).to_be_visible()
                        history.get_by_role('button',name='×').press('Enter')
                        expect(history).to_have_count(0)
                        ap.route(history_url,lambda route:route.fulfill(status=401,json={'detail':'AUTH_REQUIRED'}),times=1)
                        ap.get_by_role('button',name='عرض سجل أمان حسابي').click()
                        expect(history.get_by_role('link',name='تسجيل الدخول')).to_be_focused()
                        expect(history.locator('time')).to_have_count(0)
                        ap.keyboard.press('Escape')
                    with scenario('account_settings_saved_server_side_and_survive_reload'):
                        ap.get_by_label('المظهر',exact=True).select_option('dark')
                        ap.get_by_label('حجم النص',exact=True).select_option('large')
                        ap.get_by_label('تباين عالٍ').check()
                        ap.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        expect(ap.get_by_role('status').filter(has_text='حُفظت إعدادات حسابك.')).to_be_visible()
                        assert ac.request.get(base+'/api/account/preferences').json()['theme']=='dark'
                        ap.reload();panel(ap)
                        expect(ap.get_by_label('المظهر',exact=True)).to_have_value('dark')
                        expect(ap.get_by_label('تباين عالٍ')).to_be_checked()
                    with scenario('network_failure_preserves_accessibility_and_does_not_open_guest_settings'):
                        ap.route('**/api/auth/me',lambda route:route.abort())
                        ap.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        ap.locator('.preferences-launcher').click()
                        failed=ap.get_by_role('dialog',name='إعدادات التطبيق')
                        expect(failed.get_by_role('alert')).to_be_visible()
                        expect(failed.get_by_role('button',name='حفظ الإعدادات')).to_have_count(0)
                        expect(ap.locator('html')).to_have_attribute('data-appearance','dark')
                        expect(ap.locator('html')).to_have_attribute('data-high-contrast','true')
                        failed.get_by_role('button',name='إغلاق وإعادة المحاولة').click()
                        ap.unroute('**/api/auth/me')
                        ap.locator('.preferences-launcher').click()
                        expect(ap.get_by_role('dialog').get_by_label('المظهر',exact=True)).to_have_value('dark')
                        ap.get_by_role('button',name='إغلاق الإعدادات',exact=True).click()
                        expect(ap.get_by_role('dialog')).to_have_count(0)
                    with scenario('non_platform_inbox_has_no_sender_form_and_defaults_are_isolated'):
                        expect(rp.get_by_label('تباين عالٍ')).not_to_be_checked()
                        assert rp.get_by_label('رقم الهاتف أو بريد حساب قديم',exact=True).count()==0
                        expect(rp.get_by_label('المظهر',exact=True)).to_have_value('system')
                        assert rc.request.post(base+'/api/admin/notifications',data={'email':admin['email'],'title':'x','body':'y'}).status==403
                    with scenario('platform_send_renders_recipient_content_as_text_only'):
                        ap.get_by_label('رقم الهاتف أو بريد حساب قديم',exact=True).fill(recipient['email'])
                        ap.get_by_label('العنوان',exact=True).fill('Synthetic <img src=x>')
                        ap.get_by_label('الرسالة',exact=True).fill('<script>window.__noticeXss=1</script>')
                        ap.get_by_role('button',name='إرسال إلى صندوق الحساب',exact=True).click()
                        expect(ap.get_by_role('status').filter(has_text='وصلت الرسالة إلى صندوق الحساب.')).to_be_visible()
                        rp.get_by_role('button',name='تحديث الرسائل',exact=True).click()
                        expect(rp.get_by_role('heading',name='Synthetic <img src=x>',exact=True)).to_be_visible()
                        assert rp.locator('.inbox-message script,.inbox-message img').count()==0
                        assert rp.evaluate('window.__noticeXss === undefined')
                        assert ac.request.get(base+'/api/account/notifications').json()['items']==[]
                    with scenario('unread_badge_updates_on_visibility_and_read_receipt_clears_it'):
                        rp.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        expect(rp.locator('.preferences-launcher')).to_contain_text('الإشعارات (1)')
                        rp.get_by_role('button',name='تحديد كمقروء',exact=True).click()
                        expect(rp.get_by_role('button',name='تحديد كمقروء',exact=True)).to_have_count(0)
                        rp.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        expect(rp.locator('.preferences-launcher')).to_have_text('المظهر والإشعارات')
                    with scenario('send_to_unknown_account_reports_failure_without_creating_message'):
                        ap.get_by_label('رقم الهاتف أو بريد حساب قديم',exact=True).fill('unknown@example.invalid')
                        ap.get_by_label('العنوان',exact=True).fill('Synthetic unknown')
                        ap.get_by_label('الرسالة',exact=True).fill('not delivered')
                        ap.get_by_role('button',name='إرسال إلى صندوق الحساب',exact=True).click()
                        expect(ap.get_by_role('status').filter(has_text='تعذر الإرسال. راجع رقم الحساب والاتصال.')).to_be_visible()
                        assert len(rc.request.get(base+'/api/account/notifications').json()['items'])==1
                    with scenario('disable_badge_keeps_durable_inbox_and_manual_refresh'):
                        rp.get_by_label('إظهار تنبيهات الرسائل الجديدة',exact=True).uncheck()
                        rp.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        expect(rp.get_by_role('status').filter(has_text='حُفظت إعدادات حسابك.')).to_be_visible()
                        response=ac.request.post(base+'/api/admin/notifications',data={'email':recipient['email'],'title':'Second synthetic notice','body':'kept in inbox'})
                        assert response.status==200
                        rp.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                        expect(rp.locator('.preferences-launcher')).to_have_text('المظهر والإشعارات')
                        rp.get_by_role('button',name='تحديث الرسائل',exact=True).click()
                        expect(rp.get_by_role('heading',name='Second synthetic notice',exact=True)).to_be_visible()
                        assert len(rc.request.get(base+'/api/account/notifications').json()['items'])==2
                    with scenario('account_save_network_failure_preserves_confirmed_preferences'):
                        before=rc.request.get(base+'/api/account/preferences').json()
                        rp.route('**/api/account/preferences',lambda route:route.abort() if route.request.method=='PUT' else route.continue_())
                        rp.get_by_label('المظهر',exact=True).select_option('dark')
                        rp.get_by_role('button',name='حفظ الإعدادات',exact=True).click()
                        expect(rp.locator('.toast')).to_be_visible()
                        assert rc.request.get(base+'/api/account/preferences').json()==before
                        saved=rp.evaluate("JSON.parse(localStorage.getItem('eventna-guest-preferences-v2'))")
                        assert saved is None
                        rp.unroute('**/api/account/preferences');panel(rp)
                    with scenario('failed_initial_read_cannot_overwrite_saved_preferences'):
                        before=rc.request.get(base+'/api/account/preferences').json()
                        rp.route('**/api/account/preferences',lambda route:route.abort())
                        panel(rp)
                        expect(rp.get_by_role('button',name='حفظ الإعدادات',exact=True)).to_have_count(0)
                        expect(rp.get_by_role('button',name='عرض سجل أمان حسابي')).to_be_visible()
                        rp.unroute('**/api/account/preferences')
                        rp.get_by_role('button',name='إعادة تحميل التفضيلات').click()
                        expect(rp.get_by_label('إظهار تنبيهات الرسائل الجديدة')).not_to_be_checked()
                        assert rc.request.get(base+'/api/account/preferences').json()==before
                    with scenario('inbox_network_failure_has_retry_and_recovers'):
                        rp.route('**/api/account/notifications',lambda route:route.abort())
                        rp.locator('#admin-nav').get_by_role('button',name='الإعدادات والإشعارات',exact=True).click()
                        expect(rp.get_by_role('alert').filter(has_text='تعذر تحميل الرسائل. تحقق من الاتصال.')).to_be_visible()
                        rp.unroute('**/api/account/notifications')
                        rp.get_by_role('button',name='إعادة المحاولة',exact=True).click()
                        expect(rp.get_by_role('heading',name='Second synthetic notice',exact=True)).to_be_visible()
                    with scenario('settings_and_inbox_fit_390px_account_view'):
                        rp.set_viewport_size({'width':390,'height':844})
                        rp.locator('.preferences-launcher').click()
                        rp.get_by_role('button',name='إغلاق الإعدادات',exact=True).wait_for()
                        assert rp.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                        rp.screenshot(path=str(OUT/'recipient-mobile-inbox.png'),full_page=True)
                        rp.get_by_role('button',name='إغلاق الإعدادات',exact=True).click()
                    with scenario('revoke_other_sessions_from_settings_keeps_current_and_other_accounts'):
                        another, _, _ = login_context(recipient)
                        try:
                            panel(rp)
                            rp.once('dialog', lambda dialog: dialog.accept())
                            rp.get_by_role('button', name='إنهاء جلساتي الأخرى', exact=True).click()
                            expect(rp.get_by_role('status').filter(has_text='عدد الجلسات التي أُغلقت: 1')).to_be_visible()
                            assert another.request.get(base+'/api/auth/me').status == 401
                            assert rc.request.get(base+'/api/auth/me').status == 200
                            assert ac.request.get(base+'/api/auth/me').status == 200
                        finally:
                            another.close()
                    with scenario('signed_out_guest_on_same_browser_uses_own_preferences'):
                        assert ac.request.post(base+'/api/auth/logout').status==200
                        ap.goto(base+'/start')
                        ap.locator('.preferences-launcher').click()
                        expect(ap.get_by_label('المظهر',exact=True)).to_have_value('system')
                        expect(ap.get_by_label('حجم النص',exact=True)).to_have_value('normal')
                        assert ap.evaluate("localStorage.getItem('eventna-guest-preferences-v2')") is None
                    with scenario('no_uncaught_browser_page_errors'):
                        assert not errors,errors
                finally:browser.close()
    except Exception as exc:
        cases.append({'name':'harness_completion','status':'failed','reason':str(exc),'traceback':traceback.format_exc()})
    report={'source':'native HTTP + Chromium + disposable SQLite','cases':cases,'page_errors':errors,'status':'passed' if cases and all(x['status']=='passed' for x in cases) else 'failed'}
    (OUT/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return int(report['status']!='passed')
if __name__=='__main__':raise SystemExit(main())
