"""Configure published grace and exercise an unpaid replacement in real Chromium."""
import os
import json,tempfile
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='px-access-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
            for account in accounts[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                login=ctx.request.post('/api/auth/login',data=account);assert login.ok
                sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
            (admin,auth),(owner,owner_auth)=sessions
            page=admin.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('/admin');page.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
            expect(page.get_by_label('فترة السماح بالأيام',exact=True)).to_be_visible()
            page.get_by_label('رمز الباقة',exact=True).fill('continuity')
            page.get_by_label('اسم الباقة',exact=True).fill('باقة الاستمرارية')
            page.get_by_label('عملة السعر',exact=True).select_option('SAR')
            page.get_by_label('فترة السعر',exact=True).select_option('month')
            page.get_by_label('السعر بأصغر وحدة نقدية',exact=True).fill('0')
            page.get_by_label('فترة السماح بالأيام',exact=True).fill('7')
            page.get_by_label('الوصول أثناء انتظار تسوية البديل',exact=True).select_option('previous_contract')
            page.get_by_role('checkbox',name='التقارير',exact=True).check()
            page.get_by_role('button',name='حفظ مسودة الباقة',exact=True).click()
            page.get_by_role('button',name='نشر المسودة المحفوظة',exact=True).click()
            expect(page.get_by_text('الإصدار 1 · باقة الاستمرارية',exact=True)).to_be_visible()
            public=browser.new_page(viewport={'width':390,'height':844});public.goto(base+'/plans')
            expect(public.get_by_text('فترة السماح: 7 يومًا بعد نهاية العقد المفعّل.',exact=True)).to_be_visible()
            tenant=owner.request.post('/api/account/tenants',headers=owner_auth,data={'name':'اختبار السماح','request_key':uuid4().hex}).json()['id']
            api='/api/account/tenants/'+tenant;url='/account/tenants/'+tenant
            end=datetime.now(timezone.utc).replace(day=min(datetime.now(timezone.utc).day,28),hour=0,minute=0,second=0,microsecond=0)
            start=end.replace(year=end.year-1,month=12) if end.month==1 else end.replace(month=end.month-1)
            response=owner.request.post(api+'/billing/enroll',headers=owner_auth,data={'plan_code':'continuity','version':1,'revision':0,'request_key':uuid4().hex,'period_start':start.isoformat(),'period_end':end.isoformat()})
            assert response.ok,response.text()
            work=owner.new_page();work.on('pageerror',lambda e:errors.append(str(e)));work.goto(url+'/billing')
            expect(work.get_by_text('ضمن فترة السماح · continuity · إصدار 1',exact=True)).to_be_visible()
            assert owner.request.get(api+'/billing').json()['subscription']['access_policy']['grace_days']==7
            page.get_by_label('فترة السماح بالأيام',exact=True).fill('30')
            page.get_by_role('button',name='حفظ مسودة الباقة',exact=True).click()
            page.get_by_role('button',name='نشر المسودة المحفوظة',exact=True).click()
            expect(page.get_by_text('الإصدار 2 · باقة الاستمرارية',exact=True)).to_be_visible()
            assert owner.request.get(api+'/billing').json()['subscription']['access_policy']['grace_days']==7
            definition={'name':'باقة مدفوعة','limits':{'users':2,'sites':2,'devices':2},'features':{'invitations':True},'price':{'amount_minor':1000,'currency':'SAR','interval':'month'},'access_policy':{'grace_days':30,'pending_access':'deny'}}
            assert admin.request.put('/api/admin/commercial/plans/paid',headers=auth,data={'revision':0,'definition':definition}).ok
            assert admin.request.post('/api/admin/commercial/plans/paid/publish',headers=auth,data={'revision':1}).ok
            work.reload();work.get_by_label('الباقة المنشورة',exact=True).select_option('paid')
            work.get_by_label('نوع الطلب',exact=True).select_option('renew')
            work.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True).click()
            expect(work.get_by_text('بانتظار المصالحة مع وصول سابق · paid · إصدار 1',exact=True)).to_be_visible()
            expect(work.get_by_text('الوصول من العقد السابق: continuity · إصدار 1',exact=True)).to_be_visible()
            current=owner.request.get(api+'/billing').json()
            assert current['access']['features']['reports'] is True and current['access']['features']['invitations'] is False
            work.get_by_text('تجربة الدفع والاسترداد',exact=True).click()
            work.get_by_label('سيناريو التجربة').select_option('refund')
            work.get_by_label('مبلغ الاسترداد بأصغر وحدة نقدية').fill('250')
            def lose_trial(route):
                response=route.fetch()
                assert response.ok,response.text()
                route.fulfill(status=503,content_type='application/json',body='{}')
            work.route('**/billing/payment-trials',lose_trial)
            run=work.get_by_role('button',name='تشغيل تجربة معزولة')
            run.click()
            expect(work.get_by_text('النتيجة غير مؤكدة. أعد المحاولة دون تغيير البيانات.')).to_be_visible()
            work.unroute('**/billing/payment-trials',lose_trial)
            run.click()
            expect(work.get_by_text('استُعيدت التجربة السابقة دون تكرار.')).to_be_visible()
            expect(work.get_by_text('الصافي 7.50 SAR')).to_be_visible()
            trial,=owner.request.get(api+'/billing/payment-trials').json()['items']
            rows=[dict(reference=f'row-{i}',event_id=e['event_id'],checkout_id=trial['checkout_id'],
                       invoice_id=trial['inputs']['invoice_id'],currency='SAR',
                       amount_minor=e['amount_minor']*(-1 if e['kind']=='refund' else 1))
                  for i,e in enumerate(trial['events']) if e['decision']=='applied']
            work.get_by_text('مقارنة كشف مستقل للتجربة',exact=True).click()
            work.get_by_label('كشف تجريبي بصيغة JSON').fill(json.dumps(rows))
            work.get_by_label('رسوم المزود بأصغر وحدة').fill('20')
            work.get_by_label('صافي التسوية الوارد بأصغر وحدة').fill('730')
            work.get_by_text('مطابقة الكشف التجريبي',exact=True).click()
            expect(work.get_by_text('تطابق كامل · مطابق 2 · مفقود 0')).to_be_visible()
            expect(work.get_by_text('المتوقع 730 · فرق الوارد 0')).to_be_visible()
            work.get_by_text('استيراد كشف تجريبي ومطابقته').click()
            work.get_by_label('مرجع الحساب في الكشف').fill('DEMO')
            statement=b':20:T1\n:25:DEMO\n:28C:1\n:60F:C261201SAR0,00\n:61:261202C7,30NTRFTEST//REF1\n:62F:C261202SAR7,30'
            work.get_by_label('ملف كشف اصطناعي').set_input_files(dict(name='demo.txt',mimeType='text/plain',buffer=statement))
            work.get_by_label('أرقام التجارب والمراجع والرسوم').fill('1,REF1,20')
            work.get_by_role('button',name='معاينة المطابقة البنكية',exact=True).click()
            expect(work.get_by_text('تطابقت كل التجارب المختارة دون أثر مالي')).to_be_visible()
            work.get_by_label('صيغة الكشف التجريبي').select_option('csv')
            csv=b'date,account,currency,reference,amount,balance,status\n2026-12-02,DEMO,SAR,REF1,7.30,7.30,BOOK'
            work.get_by_label('ملف كشف اصطناعي').set_input_files(dict(name='demo.csv',mimeType='text/csv',buffer=csv))
            work.get_by_text('إعداد قراءة CSV').click()
            work.get_by_label('عناوين أعمدة الكشف').select_option('ar')
            work.get_by_label('فاصل أعمدة الكشف').select_option(';')
            work.get_by_label('ترتيب تاريخ الكشف').select_option('dmy')
            work.get_by_label('الفاصل العشري للكشف').select_option('٫')
            arabic='التاريخ;الحساب;العملة;المرجع;المبلغ;الرصيد;الحالة\n٠٢/١٢/٢٠٢٦;DEMO;SAR;REF1;٧٫٣٠;٧٫٣٠;BOOK'.encode()
            work.get_by_label('ملف كشف اصطناعي').set_input_files(dict(name='arabic.csv',mimeType='text/csv',buffer=arabic))
            work.get_by_label('أرقام التجارب والمراجع والرسوم').fill('')
            work.get_by_text('اقتراح المراجع من CSV').click()
            work.get_by_label('التجارب وتواريخ القيد والرسوم').fill('1,2026-12-02,20')
            work.get_by_text('اقتراح مراجع من الكشف').click()
            expect(work.get_by_text('مراجع مقترحة REF1')).to_be_visible()
            work.get_by_text('نقل المرجع إلى المعاينة').click()
            expect(work.get_by_label('أرقام التجارب والمراجع والرسوم')).to_have_value('1,REF1,20')
            work.get_by_role('button',name='معاينة المطابقة البنكية',exact=True).click()
            work.once('dialog',lambda dialog:dialog.accept())
            work.get_by_text('حفظ المطابقة التجريبية').click()
            expect(work.get_by_text('القيد 1 · مطابقة نشطة')).to_be_visible()
            work.reload()
            work.get_by_text('تجربة الدفع والاسترداد',exact=True).click()
            work.get_by_text('استيراد كشف تجريبي ومطابقته').click()
            work.get_by_text('عرض سجل المطابقة وتحديثه').click()
            work.get_by_label('سبب عكس المطابقة 1').select_option('fee_correction')
            work.once('dialog',lambda dialog:dialog.accept())
            work.get_by_text('عكس المطابقة رقم 1').click()
            expect(work.get_by_text('القيد 2 · عكس المطابقة 1 · تصحيح الرسوم')).to_be_visible()
            expect(work.get_by_text('القيد 1 · مطابقة معكوسة')).to_be_visible()
            assert owner.request.get(api+'/billing').json()==current
            assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
            work.reload()
            work.get_by_text('تجربة الدفع والاسترداد',exact=True).click()
            expect(work.get_by_text('الصافي 7.50 SAR')).to_be_visible()
            work.get_by_label('سيناريو التجربة').select_option('split_refund')
            work.get_by_label('مبلغ الاسترداد بأصغر وحدة نقدية').fill('250')
            run.click()
            split=work.locator('article').filter(has_text='تجربة رقم 2 · استرداد تجريبي كامل')
            expect(split).to_be_visible()
            split.get_by_text('تفاصيل أحداث التجربة',exact=True).click()
            expect(split.get_by_text('يعكس التحصيل')).to_have_count(2)
            expect(split.get_by_text('الصافي بعد الحدث 7.50 SAR')).to_have_count(2)
            work.get_by_label('سيناريو التجربة').select_option('currency_mismatch')
            run.click()
            review=work.locator('article').filter(has_text='تجربة رقم 3 · بانتظار المطابقة')
            expect(review.get_by_text('تحتاج التجربة إلى مراجعة.')).to_be_visible()
            review.get_by_text('تفاصيل أحداث التجربة',exact=True).click()
            expect(review.get_by_text('بأصغر وحدة من USD')).to_be_visible()
            work.get_by_label('تصفية قرارات التجربة').select_option('review')
            expect(review).to_be_visible()
            expect(split).to_have_count(0)
            work.get_by_label('تصفية قرارات التجربة').select_option('all')
            expect(split).to_be_visible()
            assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert owner.request.get(api+'/billing').json()==current
            superseded=current['subscription']['invoice_id']
            work.get_by_label('الباقة المنشورة',exact=True).select_option('paid')
            work.get_by_label('نوع الطلب',exact=True).select_option('change')
            work.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True).click()
            expect(work.get_by_text('اعرض معاينة حديثة قبل تأكيد تغيير الباقة.',exact=True)).to_be_visible()
            work.get_by_role('button',name='معاينة تغيير الباقة',exact=True).click()
            expect(work.get_by_role('heading',name='معاينة تغيير الباقة',exact=True)).to_be_visible()
            expect(work.get_by_text('السعر الكامل: 10.00 SAR · الرصيد المحتسب: صفر · لا احتساب نسبي.',exact=True)).to_be_visible()
            def lost_reply(route):
                response=route.fetch();assert response.ok,response.text()
                route.fulfill(status=503,content_type='application/json',body='{"detail":"SIMULATED_LOST_REPLY"}')
            work.route('**/billing/change',lost_reply)
            work.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True).click()
            expect(work.get_by_role('status').filter(has_text='SIMULATED_LOST_REPLY')).to_have_text('SIMULATED_LOST_REPLY')
            count_after_commit=len(owner.request.get(api+'/billing').json()['invoices'])
            work.unroute('**/billing/change',lost_reply)
            work.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True).click()
            void_card=work.locator('article.card').filter(has=work.get_by_text(superseded,exact=True))
            expect(void_card.get_by_text('ملغاة',exact=True)).to_be_visible()
            assert len(owner.request.get(api+'/billing').json()['invoices'])==count_after_commit
            expect(void_card.get_by_text('بانتظار التسوية',exact=True)).to_have_count(0)
            history=work.get_by_role('region',name='سجل قرارات الاشتراك')
            expect(history.get_by_text('تم تحميل السجل.',exact=True)).to_be_visible()
            expect(history.get_by_text('حالتها في الإيصال: open · حالتها الآن: void',exact=True)).to_be_visible()
            history.get_by_role('button',name='تحديث سجل الاشتراك').click()
            expect(history.get_by_text('تم تحميل السجل.',exact=True)).to_be_visible()
            simulation_receipt={'receipt_key':'proration-preview:fixture','snapshot':{'request':{'action':'proration_preview'},'response':{
                'target_plan_code':'history-target','target_plan_version':7,'source_invoice_id':'<img src=x onerror=alert(1)>','source_subscription_revision':4,
                'created_at':'2026-12-10T12:00:00+00:00','simulation':{'policy':{'basis':'seconds','rounding':'half_up'},'currency':'KWD',
                'effective_at':'2026-12-15T00:00:00+00:00','period_start':'2026-12-01T00:00:00+00:00','period_end':'2027-01-01T00:00:00+00:00',
                'proposed_charge_minor':1250,'proposed_credit_minor':0,'difference_minor':1250}}},'current_invoice':None}
            def history_simulation(route):
                actual=route.fetch().json();actual['items'].append(simulation_receipt)
                route.fulfill(status=200,content_type='application/json',body=json.dumps(actual))
            work.route('**/billing/history?*',history_simulation)
            history.get_by_role('button',name='تحديث سجل الاشتراك').click()
            for text in ['معاينة محفوظة فقط: لا رصيد أو فاتورة أو تغيير اشتراك ناتج عنها.',
                         'الباقة المستهدفة: history-target · إصدار 7','أساس الحساب: الثواني · التقريب: النصف للأعلى',
                         'القيم التالية بأصغر وحدة للعملة: KWD','المبلغ الإضافي المقترح: 1250','الرصيد المقترح: 0','الفرق المحسوب: 1250',
                         'وقت النفاذ المحتسب: 2026-12-15T00:00:00+00:00','تاريخ حفظ المعاينة: 2026-12-10T12:00:00+00:00',
                         'الفاتورة المصدر: <img src=x onerror=alert(1)> · إصدار الاشتراك المصدر: 4']:
                expect(history.get_by_text(text,exact=True)).to_be_visible()
            expect(history.locator('img')).to_have_count(0)
            work.unroute('**/billing/history?*',history_simulation)
            work.goto(url+'/overview')
            expect(work.get_by_text('الوصول من العقد السابق: continuity · إصدار 1',exact=True)).to_be_visible()
            assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium: published access policy, immutable contract, grace, pending source, quotas and mobile')

if __name__=='__main__':main()
