"""Real admin policy publication and owner simulation with no billing mutation."""
import json,tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
 with tempfile.TemporaryDirectory(prefix='px-proration-browser-') as folder:
  with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
   browser=pw.chromium.launch(args=['--no-sandbox']);accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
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
   history.get_by_role('button',name='تسجيل فرق المعاينة تجريبيًا').click()
   expect(ledger.get_by_text('حركة القيد · مبلغ تجريبي إضافي 5.00 SAR',exact=True)).to_be_visible()
   work.reload()
   ledger.get_by_label('سبب عكس القيد 1').select_option('test_complete')
   ledger.get_by_role('button',name='عكس القيد التجريبي 1').click()
   expect(ledger.get_by_text('عُكس بالقيد 2',exact=True)).to_be_visible()
   work.reload()
   expect(ledger.get_by_text('عكس للقيد 1 · انتهاء التجربة · صافي 0.00 SAR',exact=True)).to_be_visible()
   expect(ledger.get_by_role('button',name='عكس القيد التجريبي 1')).to_have_count(0)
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
   work.get_by_role('button',name='حساب وحفظ مسودة').click()
   expect(work.get_by_text('الفاتورة '+before['invoices'][0]['id'])).to_be_visible()
   assert work.evaluate('document.documentElement.scrollWidth <= innerWidth')
   assert owner.request.get(api).json()==before
   work.reload()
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
   browser.close();print('PASS proration policy publication, owner preview, saved replay, unchanged billing, mobile')

if __name__=='__main__':main()
