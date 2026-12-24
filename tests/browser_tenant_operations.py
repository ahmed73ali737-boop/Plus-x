"""Live UI contract, private chat, large export and closure acceptance."""
import os
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server
from app.infrastructure.persistence.tables import make_engine
from app.application import tenant_audit_exports as exports
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp=Path(folder)
        with running_server(temp) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                credentials=json.loads((temp/'accounts.json').read_text())
                def session(index):
                    ctx=browser.new_context(base_url=base)
                    response=ctx.request.post('/api/auth/login',data=credentials[index]);assert response.ok,response.text()
                    ctx.set_extra_http_headers({'X-CSRF':response.json()['csrf'],'Origin':base})
                    return ctx,response.json()['user']
                platform,_=session(0);owner,user=session(1)
                definition={'name':'Browser plan','limits':{'users':5,'sites':30,'devices':3},'features':{},'price':{'amount_minor':1250,'currency':'USD','interval':'month'}}
                assert platform.request.put('/api/admin/commercial/plans/browser',data={'revision':0,'definition':definition}).ok
                assert platform.request.post('/api/admin/commercial/plans/browser/publish',data={'revision':1}).ok
                response=owner.request.post('/api/account/tenants',data={'name':'Operational browser tenant','request_key':uuid4().hex});assert response.ok
                tid=response.json()['id'];url='/account/tenants/'+tid;api='/api/account/tenants/'+tid
                errors=[];page=owner.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url);page.get_by_role('link',name='الاشتراك والفواتير',exact=True).click()
                expect(page.get_by_role('heading',name='طلب الاشتراك',exact=True)).to_be_visible()
                page.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True).click()
                expect(page.locator('body')).to_contain_text('بانتظار المصالحة · browser')
                admin=platform.new_page();admin.on('pageerror',lambda e:errors.append(str(e)))
                admin.goto('/admin');admin.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
                admin.get_by_label('معرّف المستأجر للمصالحة',exact=True).fill(tid)
                admin.get_by_role('button',name='عرض فواتير المستأجر',exact=True).click()
                admin.get_by_label('مرجع الدفع الخارجي',exact=True).fill('browser-payment-'+uuid4().hex)
                admin.on('dialog',lambda dialog:dialog.accept())
                admin.get_by_role('button',name='تسجيل المصالحة اليدوية',exact=True).click()
                expect(admin.locator('body')).to_contain_text('تم تسجيل المصالحة اليدوية.')
                page.reload();expect(page.locator('body')).to_contain_text('نشط · browser')
                assert owner.request.get(api+'/billing').json()['subscription']['status']=='active'
                page.goto(url+'/chat');page.get_by_label('اسم المحادثة',exact=True).fill('Browser private room')
                page.get_by_role('button',name='إنشاء المحادثة',exact=True).click()
                page.get_by_role('button',name='Browser private room',exact=True).click()
                page.get_by_label('نص الرسالة',exact=True).fill('رسالة قبول خاصة')
                page.get_by_role('button',name='إرسال الرسالة',exact=True).click()
                expect(page.locator('article').filter(has_text='رسالة قبول خاصة')).to_have_count(1)
                page.reload();page.get_by_role('button',name='Browser private room',exact=True).click()
                expect(page.locator('article').filter(has_text='رسالة قبول خاصة')).to_have_count(1)
                room=owner.request.get(api+'/chat/rooms').json()['rooms'][0]['id']
                assert platform.request.get(api+'/chat/rooms/'+room).status==404
                page.goto(url+'/exports');page.get_by_role('button',name='طلب تصدير جديد',exact=True).click()
                expect(page.locator('strong',has_text='في الانتظار')).to_be_visible()
                engine=make_engine('sqlite:///'+str(temp/'http.sqlite'))
                artifacts=PrivateAuditArtifacts(temp/'tenant-audit-private')
                try:
                    job=exports.claim(engine);assert job
                    assert exports.build(engine,artifacts,job,heartbeat=False)
                finally:artifacts.close();engine.dispose()
                page.get_by_role('button',name='تحديث المهام',exact=True).click()
                expect(page.get_by_role('link',name='تنزيل الملف الخاص',exact=True)).to_be_visible()
                with page.expect_download() as pending:
                    page.get_by_role('link',name='تنزيل الملف الخاص',exact=True).click()
                downloaded=json.loads(Path(pending.value.path()).read_text())
                assert downloaded['tenant_id']==tid and downloaded['count']>0
                with page.expect_download() as verified:
                    page.get_by_role('button',name='تنزيل مع تأكيد استلام المتصفح',exact=True).click()
                assert Path(verified.value.path()).read_bytes()==Path(pending.value.path()).read_bytes()
                expect(page.get_by_text('تأكد وصول الملف كاملًا إلى المتصفح.',exact=True)).to_be_visible()
                receipt=next(item for item in owner.request.get(api+'/usage').json()['downloads_today']
                             if item['source']=='audit_export')
                assert receipt['confirmed']==1 and receipt['completed']==2
                assert platform.request.get(api+'/audit/exports/'+job['id']+'/download').status==404
                page.goto(url);page.get_by_label('مدة الاحتفاظ بعد الإغلاق بالأيام',exact=True).fill('30')
                page.on('dialog',lambda dialog:dialog.accept())
                page.get_by_role('button',name='إغلاق المساحة مع حفظ البيانات',exact=True).click()
                expect(page.locator('body')).to_contain_text('المساحة مغلقة')
                assert owner.request.post(api+'/invitations',data={}).status==403
                page.set_viewport_size({'width':390,'height':844})
                page.get_by_role('button',name='معاينة بيانات الاحتفاظ والمتطلبات المتبقية').click()
                preview=page.get_by_role('dialog',name='معاينة الاحتفاظ')
                expect(preview).to_contain_text('الأيام المتبقية بالتقريب لأعلى 30')
                preview.get_by_label('معاملة السجلات').select_option('preserve_financial')
                preview.get_by_label('إخفاء الفئات الفارغة').check()
                preview.get_by_label('بحث في فئات الاحتفاظ').fill('مراجع التسوية')
                expect(preview.locator('tbody tr')).to_have_count(1)
                preview.get_by_label('بحث في فئات الاحتفاظ').fill('لا يطابق')
                expect(preview).to_contain_text('لا توجد فئات مطابقة.')
                refresh=preview.get_by_role('button',name='تحديث معاينة الاحتفاظ')
                refresh.click()
                expect(preview).to_contain_text('لم تتغير الأعداد وحالة الاحتفاظ')
                page.route('**/closure/retention-preview',lambda route:route.fulfill(status=403,json={}))
                refresh.click()
                expect(preview).to_contain_text('تعذر الوصول')
                expect(preview.locator('tbody')).to_have_count(0)
                page.unroute('**/closure/retention-preview')
                refresh.click()
                expect(preview).to_contain_text('مراجع التسوية')
                page.keyboard.press('Escape')
                expect(preview).to_have_count(0)
                original=owner.request.get(api+'/closure').json()['closure']
                total=page.get_by_label('إجمالي أيام الاحتفاظ من تاريخ الإغلاق',exact=True)
                total.fill('20')
                page.get_by_role('button',name='معاينة مدة الاحتفاظ',exact=True).click()
                expect(page.get_by_text('الحد الأدنى المطلوب 31 يومًا',exact=True)).to_be_visible()
                total.fill('45')
                page.get_by_role('button',name='معاينة مدة الاحتفاظ',exact=True).click()
                expect(page.get_by_text('موعد الاحتفاظ الجديد',exact=False)).to_be_visible()
                page.get_by_role('button',name='تمديد الاحتفاظ دون إعادة الفتح',exact=True).click()
                expect(page.get_by_text('موعد الاحتفاظ الجديد',exact=False)).to_have_count(0)
                after=owner.request.get(api+'/closure').json()['closure']
                assert after['closed_at']==original['closed_at'] and after['retention_days']==45
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.get_by_role('button',name='إعادة فتح المساحة',exact=True).click()
                expect(page.get_by_role('button',name='إغلاق المساحة مع حفظ البيانات',exact=True)).to_be_visible()
                assert owner.request.get(api).json()['tenant']['state']=='suspended'
                assert not errors,errors
                print('PASS Chromium contract enrollment, private chat reconnect, private async export/download and reversible closure')
            finally:browser.close()


if __name__=='__main__':main()
