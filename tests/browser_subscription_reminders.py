"""Arabic mobile opt-in settings acceptance. Written, not yet executed."""
import os
import json, tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='px-reminders-browser-') as folder:
        with running_server(Path(folder)) as (base,_), sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
            account=json.loads((Path(folder)/'accounts.json').read_text())[1]
            login=ctx.request.post('/api/auth/login',data=account)
            assert login.ok
            auth={'X-CSRF':login.json()['csrf'],'Origin':base}
            tenant=ctx.request.post('/api/account/tenants',headers=auth,data={'name':'تذكيرات','request_key':uuid4().hex}).json()['id']
            page=ctx.new_page();page.goto('/account/tenants/'+tenant+'/service-settings')
            panel=page.get_by_role('region',name='تذكيرات الاشتراك الزمنية')
            expect(panel.get_by_label('تفعيل التذكيرات الزمنية',exact=True)).to_have_value('false')
            expect(panel.get_by_label('إنشاء طلب قناة بعد الإشعار الداخلي',exact=True)).to_have_value('false')
            panel.get_by_label('تفعيل التذكيرات الزمنية',exact=True).select_option('true')
            panel.get_by_label('أيام قبل التجديد — مفصولة بفواصل',exact=True).fill('1,1')
            panel.get_by_role('button',name='حفظ إعدادات التذكير',exact=True).click()
            expect(panel.get_by_role('status')).to_have_text('أدخل حتى 8 أعداد صحيحة مختلفة بين 0 و365، مفصولة بفواصل.')
            panel.get_by_label('أيام قبل التجديد — مفصولة بفواصل',exact=True).fill('7،1')
            panel.get_by_role('button',name='حفظ إعدادات التذكير',exact=True).click()
            expect(panel.get_by_role('status')).to_have_text('حُفظت إعدادات التذكير. يلزم تشغيل العامل؛ لا إرسال خارجي من هذه الشاشة.')
            page.reload()
            expect(panel.get_by_label('تفعيل التذكيرات الزمنية',exact=True)).to_have_value('true')
            expect(panel.get_by_label('أيام قبل التجديد — مفصولة بفواصل',exact=True)).to_have_value('1,7')
            expect(panel.get_by_text('لا توجد أحداث تذكير محفوظة.',exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            panel.get_by_label('تفعيل التذكيرات الزمنية',exact=True).select_option('false')
            panel.get_by_role('button',name='حفظ إعدادات التذكير',exact=True).click()
            expect(panel.get_by_role('status')).to_contain_text('حُفظت إعدادات التذكير.')
            page.reload()
            expect(panel.get_by_label('تفعيل التذكيرات الزمنية',exact=True)).to_have_value('false')
            browser.close()
            print('PASS Arabic mobile reminder opt-in, validation, persisted reload, opt-out')

if __name__=='__main__': main()
