"""Authenticated configuration journeys; preparation never activates a provider/cutover."""
import os
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server
from sqlalchemy import create_engine, text


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        with running_server(temp) as (base, _), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                credentials = json.loads((temp/'accounts.json').read_text())
                def session(index):
                    context = browser.new_context(base_url=base)
                    response = context.request.post('/api/auth/login', data=credentials[index])
                    assert response.ok, response.text()
                    context.set_extra_http_headers({'X-CSRF':response.json()['csrf'], 'Origin':base})
                    return context
                platform, owner = session(0), session(1)
                created = owner.request.post('/api/account/tenants', data={'name':'Screen setup tenant','request_key':uuid4().hex})
                assert created.ok, created.text()
                tid = created.json()['id']; path = '/api/account/tenants/'+tid
                errors=[]; page=owner.new_page(); page.on('pageerror', lambda e:errors.append(str(e)))
                page.goto('/account/tenants/'+tid)
                page.get_by_role('link', name='إعدادات الخدمات والاحتفاظ', exact=True).click()
                expect(page.get_by_role('heading', name='إعدادات خدمات المساحة', exact=True)).to_be_visible()
                mode=page.get_by_label('طريقة الدفع المطلوبة', exact=True)
                provider=page.get_by_label('معرف مزود الدفع (اختياري)', exact=True)
                reference=page.get_by_label('مرجع الاعتماد الاختياري (secret://reference)', exact=True)
                save=page.get_by_role('button', name='حفظ إعدادات الخدمات', exact=True)
                status=page.locator('main > [role="status"]')
                expect(provider).to_be_hidden()
                mode.select_option('external_draft')
                expect(provider).to_be_enabled()
                expect(reference).to_be_disabled()
                page.get_by_label('العملة المطلوبة', exact=True).select_option('KWD')
                page.get_by_label('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام', exact=True).fill('45')
                save.click()
                expect(status).to_contain_text('الدفع الخارجي غير مفعل')
                page.reload()
                expect(mode).to_have_value('external_draft')
                expect(provider).to_have_value('')
                expect(reference).to_be_disabled()
                persisted=owner.request.get(path+'/service-settings').json()['settings']
                assert persisted['provider_id'] is None and persisted['credential_ref'] is None
                provider.fill('first')
                reference.fill('secret://first')
                provider.fill('merchant')
                expect(reference).to_have_value('')
                reference.fill('secret://merchant-test')
                mode.select_option('manual')
                expect(reference).to_be_hidden()
                mode.select_option('external_draft')
                expect(reference).to_have_value('secret://merchant-test')
                attempts=[]
                def lost_ack(route):
                    if route.request.method!='PUT' or attempts:
                        route.continue_(); return
                    attempts.append(True)
                    saved=route.fetch(); assert saved.ok, saved.text()
                    newer={**route.request.post_data_json,'revision':saved.json()['settings']['revision'],'request_key':uuid4().hex,
                           'desired_currency':'USD','default_retention_days':90}
                    assert owner.request.put(path+'/service-settings',data=newer).ok
                    route.abort()
                page.route('**/service-settings',lost_ack)
                page.get_by_role('button', name='حفظ إعدادات الخدمات', exact=True).click()
                expect(page.locator('main > [role="status"]')).not_to_be_empty()
                page.get_by_role('button', name='حفظ إعدادات الخدمات', exact=True).click()
                expect(page.get_by_label('العملة المطلوبة', exact=True)).to_have_value('USD')
                expect(page.get_by_label('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام', exact=True)).to_have_value('90')
                expect(page.locator('main > [role="status"]')).to_contain_text('عُرضت القيم الحالية')
                page.unroute('**/service-settings',lost_ack)
                page.get_by_label('العملة المطلوبة', exact=True).select_option('KWD')
                page.get_by_label('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام', exact=True).fill('45')
                page.get_by_role('button', name='حفظ إعدادات الخدمات', exact=True).click()
                expect(page.locator('main > [role="status"]')).to_contain_text('حُفظت الإعدادات')
                page.reload()
                expect(page.get_by_label('العملة المطلوبة', exact=True)).to_have_value('KWD')
                expect(page.get_by_label('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام', exact=True)).to_have_value('45')
                expect(provider).to_have_value('merchant')
                expect(reference).to_have_value('secret://merchant-test')
                page.get_by_label('رمز الولاية الضريبية').fill('KW')
                page.get_by_label('تاريخ السريان المقترح').fill('2028-02-29')
                page.get_by_label('عملة المحاكاة').select_option('KWD')
                page.get_by_label('المبلغ بأصغر وحدة نقدية').fill('1050')
                page.get_by_label('معاملة الضريبة').select_option('inclusive')
                page.get_by_label('تقريب الضريبة').select_option('half_up')
                page.get_by_label('النسبة بنقاط الأساس').fill('500')
                page.get_by_role('button',name='حساب وحفظ مسودة').click()
                expect(page.get_by_text('الضريبة 0.050 KWD')).to_be_visible()
                page.reload()
                expect(page.get_by_text('الإجمالي 1.050 KWD')).to_be_visible()
                credits=path+'/service-settings/tax-drafts/1/credits'
                assert owner.request.post(credits,data=dict(request_key='sample-1',action='issue',sequence=0,
                                                          reason='return',line=1,gross_minor=525)).ok
                page.set_viewport_size({'width':390,'height':844})
                page.get_by_text('مراجعة ملف المسودة 1',exact=True).click()
                start=page.get_by_label('الرصيد بعد الحركة في المسودة 1',exact=True)
                end=page.get_by_label('حتى الحركة في المسودة 1',exact=True)
                start.fill('٢')
                end.fill('١')
                export=page.get_by_role('button',name='تنزيل نسخة المسودة 1',exact=True)
                export.click()
                expect(page.get_by_text('حركة البداية تتجاوز حركة النهاية.',exact=True)).to_be_visible()
                start.fill('٠')
                with page.expect_download() as saved:
                    export.click()
                doc=json.loads(saved.value.path().read_bytes())
                assert doc['window']['totals']['closing']['gross_minor']=='525'
                expect(page.get_by_text('حركة المسودة بعد 0 حتى 1',exact=True)).to_be_visible()
                page.get_by_text('حركة البند 1',exact=True).click()
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                assert owner.request.post(credits,data=dict(request_key='sample-2',action='reverse',reason='correction',
                                                          sequence=1,source_sequence=1)).ok
                page.get_by_label('ملف المقارنة للمسودة 1',exact=True).set_input_files(saved.value.path())
                compare=page.get_by_role('button',name='مقارنة ملف المسودة 1',exact=True)
                compare.click()
                expect(page.get_by_text('الملف مطابق تمامًا للنسخة المحددة.',exact=True)).to_be_visible()
                end.fill('')
                compare.click()
                expect(page.get_by_text('الملف مختلف. راجع المسودة ورقم الحركة.',exact=True)).to_be_visible()
                page.set_viewport_size({'width':1280,'height':800})
                page.get_by_role('link', name='إعداد القنوات ومتابعة الإشعارات', exact=True).click()
                expect(page.get_by_role('heading', name='تشغيل القنوات', exact=True)).to_be_visible()
                expect(page.get_by_label('مزود البريد الإلكتروني', exact=True)).to_have_value('')
                settings=owner.request.get(path+'/service-settings').json()
                assert settings['readiness']['external_payment']=='not_verified_or_active'
                assert owner.request.get(path+'/billing').json()['invoices']==[]
                assert platform.request.get(path+'/service-settings').status in (403,404)
                invitation=owner.request.post(path+'/invitations',data={}).json()
                assert platform.request.post('/api/account/tenants/invitations/accept',data={'token':invitation['token']}).ok
                assert platform.request.get(path+'/service-settings').status==403
                page.goto('/account/tenants/'+tid)
                expect(page.get_by_label('مدة الاحتفاظ بعد الإغلاق بالأيام',exact=True)).to_have_value('45')
                admin=platform.new_page();admin.on('pageerror',lambda e:errors.append(str(e)))
                admin.goto('/admin')
                admin.locator('#admin-nav').get_by_role('button',name='إعداد ملكية الموارد',exact=True).click()
                expect(admin.get_by_role('heading',name='إعداد ملكية الموارد الحالية',exact=True)).to_be_visible()
                selectors=admin.get_by_label('إعداد ملكية الموارد',exact=True).locator('select')
                assert selectors.count()>0
                for picker in selectors.all():
                    expect(picker).to_have_value('')
                    picker.select_option(tid)
                admin.get_by_role('button',name='التحقق من الخطة',exact=True).click()
                expect(admin.locator('body')).to_contain_text('الخطة صالحة للتنزيل، ولم تُطبّق بعد.')
                with admin.expect_download() as pending:
                    admin.get_by_role('button',name='تنزيل خطة الملكية',exact=True).click()
                plan=json.loads(Path(pending.value.path()).read_text())
                assert plan['schema']=='plusx.tenant-ownership-plan/1'
                assert plan['assignments'] and {row['tenant_id'] for row in plan['assignments']}=={tid}
                assert owner.request.get('/api/admin/tenant-ownership-setup').status==403
                engine=create_engine('sqlite:///'+str(temp/'http.sqlite'))
                with engine.connect() as tx:
                    assert tx.execute(text('SELECT count(*) FROM px_resource_cutover')).scalar()==0
                    assert tx.execute(text('SELECT count(*) FROM px_resource_ownerships')).scalar()==0
                engine.dispose()
                page.goto('/account/tenants/'+tid+'/service-settings')
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth'), 'settings overflow'
                assert not errors, errors
                print('PASS Chromium authenticated service settings, durable defaults, channels, ownership wizard/download and permission denial; no activation')
            finally:
                browser.close()


if __name__=='__main__': main()
