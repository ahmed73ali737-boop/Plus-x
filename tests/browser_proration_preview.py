"""Real admin policy publication and owner simulation with no billing mutation."""
import os
import json,tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
 with tempfile.TemporaryDirectory(prefix='px-proration-browser-') as folder:
  with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox']);accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
   for account in accounts[:2]:
    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844});login=ctx.request.post('/api/auth/login',data=account);assert login.ok
    sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
   (admin,auth),(owner,oa)=sessions
   p=admin.new_page();p.goto('/admin');p.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
   p.get_by_label('رمز الباقة',exact=True).fill('simulation');p.get_by_label('اسم الباقة',exact=True).fill('خطة المحاكاة')
   p.get_by_label('عملة السعر',exact=True).select_option('SAR');p.get_by_label('فترة السعر',exact=True).select_option('month');p.get_by_label('السعر بأصغر وحدة نقدية',exact=True).fill('1000')
   expect(p.get_by_label('إتاحة محاكاة الاحتساب النسبي فقط')).not_to_be_checked();p.get_by_label('إتاحة محاكاة الاحتساب النسبي فقط').check()
   p.get_by_label('أساس المحاكاة').select_option('days');p.get_by_label('تقريب كل قيمة جزئية').select_option('half_up')
   p.get_by_role('button',name='حفظ مسودة الباقة',exact=True).click();p.get_by_role('button',name='نشر المسودة المحفوظة',exact=True).click()
   expect(p.get_by_text('الإصدار 1 · خطة المحاكاة',exact=True)).to_be_visible()
   definition={'name':'مجانية','limits':{'users':2,'sites':2,'devices':2},'features':{},'price':{'amount_minor':0,'currency':'SAR','interval':'month'}}
   assert admin.request.put('/api/admin/commercial/plans/free',headers=auth,data={'revision':0,'definition':definition}).ok
   assert admin.request.post('/api/admin/commercial/plans/free/publish',headers=auth,data={'revision':1}).ok
   tenant=owner.request.post('/api/account/tenants',headers=oa,data={'name':'محاكاة','request_key':uuid4().hex}).json()['id'];api='/api/account/tenants/'+tenant+'/billing'
   assert owner.request.post(api+'/enroll',headers=oa,data={'plan_code':'free','version':1,'revision':0,'request_key':uuid4().hex,'period_start':'2026-11-01T00:00:00Z','period_end':'2026-12-01T00:00:00Z'}).ok
   before=owner.request.get(api).json();work=owner.new_page();work.goto('/account/tenants/'+tenant+'/billing');panel=work.get_by_role('region',name='محاكاة الاحتساب النسبي')
   panel.get_by_label('وقت المحاكاة — UTC').fill('2026-11-16T12:00');panel.get_by_role('button',name='حفظ محاكاة حسابية').click()
   expect(panel.get_by_role('status')).to_have_text('سياسة الأيام تتطلب بداية ونهاية الفترة ووقت المحاكاة عند منتصف الليل UTC.')
   panel.get_by_label('وقت المحاكاة — UTC').fill('2026-11-16T00:00');panel.get_by_role('button',name='حفظ محاكاة حسابية').click()
   expect(panel.get_by_role('status')).to_have_text('حُفظت المحاكاة فقط.');expect(panel.get_by_text('قيمة البديل: 500 · الفرق: 500',exact=True)).to_be_visible()
   panel.get_by_role('button',name='حفظ محاكاة حسابية').click();expect(panel.get_by_role('status')).to_have_text('حُفظت المحاكاة فقط.')
   assert owner.request.get(api).json()==before
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   work.reload();expect(work.get_by_role('region',name='محاكاة الاحتساب النسبي').get_by_label('باقة المحاكاة')).to_have_value('simulation')
   history=work.get_by_role('region',name='سجل قرارات الاشتراك')
   expect(history.get_by_text('الباقة المستهدفة: simulation · إصدار 1',exact=True)).to_be_visible()
   expect(history.get_by_text('المبلغ الإضافي المقترح: 500',exact=True)).to_be_visible()
   expect(history.get_by_text('معاينة محفوظة فقط: لا رصيد أو فاتورة أو تغيير اشتراك ناتج عنها.',exact=True)).to_be_visible()
   expect(history.get_by_text('مدخلات الحساب مطابقة',exact=False)).to_be_visible()
   ledger=work.get_by_role('region',name='قيود فروقات الأسعار التجريبية')
   values=history.get_by_label('مبالغ التسوية التجريبية')
   save=history.get_by_role('button',name='تسجيل فرق المعاينة تجريبيًا')
   review=history.get_by_role('button',name='معاينة التسويات التجريبية')
   values.fill('1e2')
   review.click()
   expect(history.get_by_text('أدخل حتى 24 مبلغًا صحيحًا موجبًا.',exact=True)).to_be_visible()
   values.fill('١٠٠،۵۰')
   expect(save).to_be_disabled()
   review.click()
   expect(history.get_by_text('المعاينة قبل الحفظ · مبلغ تجريبي إضافي 3.50 SAR',exact=True)).to_be_visible()
   values.fill('١٠٠،٢٥')
   expect(save).to_be_disabled()
   review.click()
   expect(history.get_by_text('المعاينة قبل الحفظ · مبلغ تجريبي إضافي 3.75 SAR',exact=True)).to_be_visible()
   assert owner.request.get(api+'/proration-trials').json()['items']==[]
   history.get_by_role('button',name='تسجيل فرق المعاينة تجريبيًا').click()
   expect(ledger.get_by_text('حركة القيد · مبلغ تجريبي إضافي 5.00 SAR',exact=True)).to_be_visible()
   work.reload()
   ledger.get_by_label('سبب عكس القيد 1').select_option('test_complete')
   ledger.get_by_role('button',name='معاينة العكس التجريبي 1').click()
   expect(ledger.get_by_text('المعاينة قبل الحفظ · صافي 0.00 SAR',exact=True)).to_be_visible()
   ledger.get_by_role('button',name='عكس القيد التجريبي 1').click()
   expect(ledger.get_by_text('عُكس بالقيد 2',exact=True)).to_be_visible()
   work.reload()
   expect(ledger.get_by_text('عكس للقيد 1 · انتهاء التجربة · صافي 0.00 SAR',exact=True)).to_be_visible()
   expect(ledger.get_by_role('button',name='عكس القيد التجريبي 1')).to_have_count(0)
   ledger.get_by_text('مراجعة كشف التجربة 1 ومطابقته',exact=True).click()
   ledger.get_by_label('رمز حساب التسوية',exact=True).fill('A102')
   ledger.get_by_role('button',name='تجهيز كشف التجربة',exact=True).click()
   with work.expect_download() as downloaded:
    ledger.get_by_role('button',name='تنزيل كشف التجربة CSV',exact=True).click()
   content=Path(downloaded.value.path()).read_bytes()
   assert b',A102,' in content and len(content.splitlines())==13
   upload=ledger.get_by_label('كشف التجربة للمطابقة',exact=True)
   upload.set_input_files(dict(name='copy.csv',mimeType='text/csv',buffer=content))
   ledger.get_by_role('button',name='مطابقة أسطر الكشف',exact=True).click()
   expect(ledger.get_by_text('تطابقت جميع الأسطر.',exact=True)).to_be_visible()
   upload.set_input_files(dict(name='changed.csv',mimeType='text/csv',buffer=content.replace(b',A102,',b',A103,',1)))
   ledger.get_by_role('button',name='مطابقة أسطر الكشف',exact=True).click()
   expect(ledger.get_by_text('تطابق 11 من 12',exact=False)).to_be_visible()
   assert owner.request.get(api).json()==before
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   draft=next(row['draft'] for row in admin.request.get('/api/admin/commercial/plans').json()['plans'] if row['code']=='simulation')
   newer={**draft,'price':{**definition['price'],'amount_minor':1500},
          'proration_preview':{'enabled':True,'basis':'days','rounding':'half_up'}}
   assert admin.request.put('/api/admin/commercial/plans/simulation',headers=auth,data={'revision':1,'definition':newer}).ok
   assert admin.request.post('/api/admin/commercial/plans/simulation/publish',headers=auth,data={'revision':2}).ok
   panel.get_by_label('وقت المحاكاة — UTC').fill('2026-11-17T00:00')
   panel.get_by_role('button',name='حفظ محاكاة حسابية').click()
   expect(panel.get_by_role('status')).to_contain_text('نُشر إصدار جديد')
   history.get_by_role('button',name='تحديث سجل الاشتراك').click()
   expect(history.get_by_text('الفرق المحفوظ: 500 · الفرق وفق الإصدار المنشور: 750',exact=True)).to_be_visible()
   expect(history.get_by_text('الباقة المستهدفة: simulation · إصدار 1',exact=True)).to_be_visible()
   assert owner.request.get(api).json()==before
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   work.reload()
   for label,amount in [('استخدام بداية الفترة',1500),('استخدام نهاية الفترة',0)]:
    panel.get_by_role('button',name=label).click()
    panel.get_by_role('button',name='حفظ محاكاة حسابية').click()
    expect(panel.get_by_text(f'قيمة البديل: {amount} · الفرق: {amount}',exact=True)).to_be_visible()
   assert owner.request.get(api).json()==before
   work.goto('/account/tenants/'+tenant+'/service-settings')
   work.get_by_role('button',name='جلب فواتير الاشتراك').click()
   source=work.get_by_label('مصدر مبلغ المحاكاة')
   source.select_option(before['invoices'][0]['id'])
   expect(work.get_by_label('عملة المحاكاة')).to_have_value('SAR')
   expect(work.get_by_label('المبلغ بأصغر وحدة نقدية')).to_be_disabled()
   work.get_by_label('رمز الولاية الضريبية').fill('SA')
   work.get_by_label('تاريخ السريان المقترح').fill('2026-11-01')
   work.get_by_label('معاملة الضريبة').select_option('exempt')
   work.get_by_label('مرجع الإعفاء').fill('CASE-01')
   work.get_by_label('تقريب الضريبة').select_option('down')
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('1:1,1:1')
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('تعذر قبول المسودة.',exact=False)).to_be_visible()
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('')
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('الفاتورة '+before['invoices'][0]['id'])).to_be_visible()
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   assert owner.request.get(api).json()==before
   work.reload()
   expect(work.get_by_text('سجل الإشعارات الدائنة التجريبية للمسودة 1',exact=True)).to_have_count(0)
   work.get_by_role('button',name='تصحيح المسودة رقم 1').click()
   expect(work.get_by_label('عملة المحاكاة')).to_be_disabled()
   expect(work.get_by_label('مصدر مبلغ المحاكاة')).to_be_disabled()
   work.get_by_label('سبب التصحيح').select_option('input_error')
   work.get_by_label('مرجع الإعفاء').fill('CASE-02')
   work.get_by_role('button',name='حساب وحفظ التصحيح').click()
   expect(work.get_by_text('تصحيح للمسودة رقم 1 · تصحيح إدخال')).to_be_visible()
   work.reload()
   expect(work.get_by_text('الفرق التقديري · ')).to_be_visible()
   expect(work.get_by_text('مرجع الإعفاء CASE-01')).to_be_visible()
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   assert owner.request.get(api).json()==before
   work.get_by_label('رمز الولاية الضريبية').fill('SA')
   work.get_by_label('تاريخ السريان المقترح').fill('2026-11-01')
   work.get_by_label('عملة المحاكاة').select_option('SAR')
   work.get_by_label('المبلغ بأصغر وحدة نقدية').fill('1050')
   work.get_by_label('معاملة الضريبة').select_option('inclusive')
   work.get_by_label('النسبة بنقاط الأساس').fill('500')
   work.get_by_label('تقريب الضريبة').select_option('half_up')
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('1:250,1:800')
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   work.get_by_text('معاينة الدفعات الدائنة · المتبقي',exact=False).click()
   expect(work.get_by_text('دفعة 2 · بند 1',exact=False)).to_be_visible()
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   work.get_by_label('المبلغ بأصغر وحدة نقدية').fill('120')
   work.get_by_label('معاملة الضريبة').select_option('exclusive')
   work.get_by_label('مبالغ البنود الاختيارية',exact=False).fill('١٠،١٠،١٠٠')
   work.get_by_label('نقاط أساس لكل بند',exact=False).fill('٥٠٠،٥٠٠،#EX')
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('١:٦،٣:٤٠')
   work.get_by_role('button',name='معاينة دون حفظ').click()
   expect(work.get_by_text('معاينة غير محفوظة',exact=False)).to_be_visible()
   work.get_by_text('المجاميع حسب المعاملة الضريبية').click()
   expect(work.get_by_text('عدد البنود 2',exact=False)).to_be_visible()
   work.get_by_text('الأرصدة المتبقية لكل بند',exact=True).first.click()
   expect(work.get_by_text('رصيد البند 3',exact=False)).to_be_visible()
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('١:٦،٣:٤١')
   expect(work.get_by_text('معاينة غير محفوظة',exact=False)).to_have_count(0)
   work.get_by_role('button',name='معاينة دون حفظ').click()
   expect(work.get_by_text('معاينة غير محفوظة',exact=False)).to_be_visible()
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('مسودة رقم 4 · SA',exact=True)).to_be_visible()
   assert owner.request.get(api).json()==before
   work.reload()
   work.get_by_label('رمز الولاية الضريبية').fill('SA')
   work.get_by_label('تاريخ السريان المقترح').fill('2026-11-01')
   work.get_by_label('عملة المحاكاة').select_option('SAR')
   work.get_by_label('المبلغ بأصغر وحدة نقدية').fill('1050')
   work.get_by_label('معاملة الضريبة').select_option('inclusive')
   work.get_by_label('النسبة بنقاط الأساس').fill('500')
   work.get_by_label('تقريب الضريبة').select_option('half_up')
   work.get_by_label('دفعات دائنة اختيارية لكل بند').fill('')
   work.get_by_label('مبالغ البنود الاختيارية',exact=False).fill('')
   work.get_by_label('نقاط أساس لكل بند',exact=False).fill('')
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('مسودة رقم 5 · SA',exact=True)).to_be_visible()
   work.reload()
   work.get_by_text('سجل الإشعارات الدائنة التجريبية للمسودة 5',exact=True).click()
   work.get_by_label('الإجمالي الدائن بأصغر وحدة').fill('1')
   work.get_by_role('button',name='حفظ إشعار دائن تجريبي').click()
   expect(work.get_by_text('SIM-CN-00000005-001',exact=False)).to_be_visible()
   work.once('dialog',lambda dialog:dialog.accept())
   work.get_by_role('button',name='عكس آخر إشعار دائن نشط').click()
   expect(work.get_by_text('SIM-VOID-00000005-002',exact=False)).to_be_visible()
   work.get_by_text('مراجعة ملف المسودة 5',exact=True).click()
   cut=work.get_by_label('حتى الحركة في المسودة 5',exact=True)
   cut.fill('١')
   with work.expect_download() as saved:
    work.get_by_role('button',name='تنزيل نسخة المسودة 5').click()
   file=saved.value.path()
   assert json.loads(file.read_text(encoding='utf-8'))['through_sequence']==1
   work.get_by_label('ملف المقارنة للمسودة 5',exact=True).set_input_files(file)
   compare=work.get_by_role('button',name='مقارنة ملف المسودة 5')
   compare.click()
   expect(work.get_by_text('الملف مطابق تمامًا للنسخة المحددة.',exact=True)).to_be_visible()
   cut.fill('')
   compare.click()
   expect(work.get_by_text('الملف مختلف. راجع المسودة ورقم الحركة.',exact=True)).to_be_visible()
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   assert owner.request.get(api).json()==before
   policies=work.get_by_role('region',name='سياسات المساحة')
   area=policies.get_by_label('مجال السياسة')
   def save_policy(expected):
    policies.get_by_role('button',name='حفظ السياسة',exact=True).click()
    expect(policies.get_by_text('الإصدار الحالي '+expected,exact=True)).to_be_visible()
    assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   policies.get_by_label('معالجة الرصيد').select_option('offset')
   policies.get_by_label('عملة سياسة الرصيد').select_option('SAR')
   policies.get_by_label('سقف المقاصة بأصغر وحدة').fill('120')
   save_policy('1 · مقاصة بسقف محدد · SAR · السقف 120')
   policies.get_by_label('معالجة الرصيد').select_option('carry')
   save_policy('2 · ترحيل الرصيد · SAR')
   work.reload()
   policies.get_by_role('button',name='تحميل الإصدار 1',exact=True).click()
   expect(policies.get_by_label('سقف المقاصة بأصغر وحدة')).to_have_value('120')
   save_policy('3 · مقاصة بسقف محدد · SAR · السقف 120')
   policies.get_by_role('button',name='تعطيل السياسة',exact=True).click()
   expect(policies.get_by_text('الإصدار الحالي 4 · غير مفعّلة',exact=True)).to_be_visible()
   area.select_option('download')
   policies.get_by_label('سقف التنزيل اليومي بالبايت').fill('2048')
   save_policy('1 · السقف اليومي 2048 بايت')
   area.select_option('storage')
   for name in ['ملفات المحادثة','الوسائط المسجلة','صادرات التدقيق وحجوزاتها','لقطات التحليلات']:
    policies.get_by_label(name+' بالبايت').fill('1048576')
   save_policy('1 · ملفات المحادثة 1048576 بايت · الوسائط المسجلة 1048576 بايت · صادرات التدقيق وحجوزاتها 1048576 بايت · لقطات التحليلات 1048576 بايت')
   area.select_option('retention_classes')
   for name in ['المحادثات','الوسائط','الدعم','التصدير من تاريخ الطلب']:
    policies.get_by_label(name+' بالأيام').fill('3')
   save_policy('1 · المحادثات 3 يوم · الوسائط 3 يوم · الدعم 3 يوم · التصدير من تاريخ الطلب 3 يوم')
   area.select_option('payment')
   policies.get_by_label('حد الرد بنقاط الأساس').fill('5000')
   save_policy('1 · حد المراجعة 5000 نقطة أساس')
   area.select_option('tax')
   policies.get_by_label('بادئة المسودة').fill('PX')
   policies.get_by_label('تقريب سياسة المسودات').select_option('down')
   save_policy('1 · PX · حذف الكسر')
   policies.get_by_label('نطاق مسودات الضريبة').select_option('restricted')
   policies.get_by_label('ولاية سياسة المسودات').fill('SA')
   policies.get_by_label('عملة سياسة المسودات').select_option('SAR')
   policies.get_by_label('بداية نطاق المسودات').fill('2026-10-01')
   policies.get_by_label('نهاية نطاق المسودات').fill('2026-11-30')
   policies.get_by_label('المعدلات بنقاط الأساس').fill('٥٠٠، #EX')
   save_policy('2 · PX · حذف الكسر · SA · SAR · 2026-10-01 — 2026-11-30 · 500,#EX')
   work.get_by_role('button',name='جلب ضوابط المسودة الحالية').click()
   expect(work.get_by_label('رمز الولاية الضريبية')).to_have_value('SA')
   expect(work.get_by_label('عملة المحاكاة')).to_have_value('SAR')
   work.get_by_label('تاريخ السريان المقترح').fill('2026-11-30')
   work.get_by_label('المبلغ بأصغر وحدة نقدية').fill('1050')
   work.get_by_label('معاملة الضريبة').select_option('inclusive')
   work.get_by_label('النسبة بنقاط الأساس').fill('501')
   work.get_by_role('button',name='معاينة دون حفظ').click()
   expect(work.get_by_text('يوجد معدل أو إعفاء غير مسموح به',exact=False)).to_be_visible()
   work.get_by_label('النسبة بنقاط الأساس').fill('500')
   work.get_by_role('button',name='معاينة دون حفظ').click()
   expect(work.get_by_text('معاينة غير محفوظة',exact=False)).to_be_visible()
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('تم حفظ المسودة رقم',exact=False)).to_be_visible()
   print('PASS scoped tax policy and pinned draft')
   area.select_option('retention')
   policies.get_by_label('الحد الأدنى للاحتفاظ بالأيام').fill('90')
   save_policy('1 · الحد الأدنى بالأيام 90')
   assert owner.request.get(api).json()==before
   print('PASS proration policy publication, owner preview, saved replay, unchanged billing, mobile')
   # A separate paid subscription provides a negative delta without changing the first fixture.
   lower={**definition,'proration_preview':{'enabled':True,'basis':'days','rounding':'half_up'}}
   catalog='/api/admin/commercial/plans/lower'
   assert admin.request.put(catalog,headers=auth,data=dict(revision=0,definition=lower)).ok
   assert admin.request.post(catalog+'/publish',headers=auth,data=dict(revision=1)).ok
   tid=owner.request.post('/api/account/tenants',headers=oa,data=dict(name='Credit',request_key=uuid4().hex)).json()['id']
   root='/api/account/tenants/'+tid
   billing=root+'/billing'
   first='2026-11-01T00:00:00Z'
   enrolled=owner.request.post(billing+'/enroll',headers=oa,data=dict(plan_code='simulation',version=2,revision=0,
       request_key='start',period_start=first,period_end='2026-12-01T00:00:00Z'))
   assert enrolled.ok,enrolled.text()
   invoice=enrolled.json()['invoice']
   assert admin.request.post('/api/admin/tenants/'+tid+'/billing/invoices/'+invoice['id']+'/reconcile',
       headers=auth,data=dict(request_key='paid',reference='local-allocation',amount_minor=1500,currency='SAR')).ok
   original=owner.request.get(billing).json()
   assert owner.request.put(root+'/service-settings/policies/proration',headers=oa,data=dict(request_key='policy',
       revision=0,values=dict(credit_mode='offset',offset_cap_minor=300,currency='SAR'))).ok
   assert owner.request.post(billing+'/preview/proration',headers=oa,data=dict(request_key='quote',
       revision=original['subscription']['revision'],plan_code='lower',version=1,effective_at=first)).ok
   assert owner.request.post(billing+'/proration-trials',headers=oa,data=dict(request_key='credit',
       preview_key='quote',action='simulate',settlements=[200])).ok
   work.goto(billing.removeprefix('/api'))
   ledger.get_by_text('مراجعة كشف التجربة 1 ومطابقته',exact=True).click()
   fmt=ledger.get_by_label('نطاق كشف التجربة 1',exact=True)
   fmt.select_option('allocation')
   ledger.get_by_label('رمز حساب الرصيد المرحّل',exact=True).fill('CARRY01')
   ledger.get_by_role('button',name='تجهيز كشف التجربة',exact=True).click()
   expect(ledger.get_by_text('صافي الذمم بعد التوزيع صفر',exact=False)).to_be_visible()
   with work.expect_download() as saved_sheet:
    ledger.get_by_role('button',name='تنزيل كشف التجربة CSV',exact=True).click()
   sheet=Path(saved_sheet.value.path()).read_bytes()
   assert b',allocation,SAR,CARRY01,0,1000' in sheet and b',offset,0,300' in sheet
   upload.set_input_files(dict(name='credit.csv',mimeType='text/csv',buffer=sheet))
   ledger.get_by_role('button',name='مطابقة أسطر الكشف',exact=True).click()
   expect(ledger.get_by_text('تطابقت جميع الأسطر.',exact=True)).to_be_visible()
   fmt.select_option('basic')
   expect(ledger.get_by_role('button',name='تنزيل كشف التجربة CSV',exact=True)).to_have_count(0)
   assert owner.request.get(billing).json()==original
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   print('PASS credit allocation projection and comparison')
   browser.close()

if __name__=='__main__':main()
