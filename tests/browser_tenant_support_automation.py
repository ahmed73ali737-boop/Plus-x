"""Owner consent, advisory preview and finite escalation through real Chromium."""
import os
import json,tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='px-automation-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text())
            ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
            login=ctx.request.post('/api/auth/login',data=accounts[1]);assert login.ok
            auth={'X-CSRF':login.json()['csrf'],'Origin':base}
            result=ctx.request.post('/api/account/tenants',headers=auth,data={'name':'التصعيد الآلي','request_key':uuid4().hex});assert result.ok
            tid=result.json()['id'];path='/api/account/tenants/'+tid
            ticket=ctx.request.post(path+'/support',headers=auth,data={'kind':'request','subject':'طلب المتابعة','body':'خاص','request_key':uuid4().hex}).json()['id']
            assert ctx.request.patch(path+'/support/'+ticket,headers=auth,data={'revision':1,'due_at':'2020-01-01T00:00:00Z'}).ok
            page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('/account/tenants/'+tid+'/support-policy')
            expect(page.get_by_role('heading',name='التصعيد الآلي المحدود',exact=True)).to_be_visible()
            page.get_by_label('تفعيل التصعيد الآلي',exact=True).check()
            page.get_by_label('تأخير التصعيد بالدقائق',exact=True).fill('0')
            page.get_by_role('button',name='حفظ إعدادات التصعيد',exact=True).click()
            expect(page.get_by_text('جاهز للتنفيذ عند تشغيل الفحص.',exact=True)).to_be_visible()
            page.get_by_role('button',name='معاينة التصعيد الآلي',exact=True).click()
            expect(page.get_by_text('تذاكر مؤهلة في هذه الدفعة: 1 — دون تغيير.',exact=True)).to_be_visible()
            assert ctx.request.get(path+'/support/'+ticket).json()['ticket']['priority']=='normal'
            for index in range(20):
                ident=ctx.request.post(path+'/support',headers=auth,data={'kind':'request','subject':'دفعة '+str(index),'body':'خاص','request_key':uuid4().hex}).json()['id']
                assert ctx.request.patch(path+'/support/'+ident,headers=auth,data={'revision':1,'due_at':'2020-01-01T00:00:00Z'}).ok
            def lose_ack(route):
                assert route.fetch().ok
                route.abort('failed')
            page.route('**'+path+'/support-policy/automation/run',lose_ack)
            page.get_by_role('button',name='تنفيذ فحص واحد الآن',exact=True).click()
            expect(page.get_by_role('button',name='تنفيذ فحص واحد الآن',exact=True)).to_have_count(0)
            page.unroute('**'+path+'/support-policy/automation/run',lose_ack)
            page.reload()
            expect(page.get_by_label('تفعيل التصعيد الآلي',exact=True)).to_be_checked()
            page.get_by_role('button',name='تنفيذ فحص واحد الآن',exact=True).click()
            expect(page.get_by_text('صُعدت 20 تذكرة في هذا الفحص.',exact=True)).to_be_visible()
            # Replayed acknowledgement did not process the remaining ticket.
            pending=ctx.request.post(path+'/support-policy/automation/preview',headers=auth,data={})
            assert len(pending.json()['tickets'])==1
            page.get_by_role('button',name='تنفيذ فحص واحد الآن',exact=True).click()
            expect(page.get_by_text('صُعدت 1 تذكرة في هذا الفحص.',exact=True)).to_be_visible()
            assert all('الأولوية: عاجلة' in text for text in page.locator('article').all_text_contents())
            expect(page.get_by_text('null',exact=True)).to_have_count(0)
            # A second tab's settings update cannot be silently executed by this stale tab.
            current=ctx.request.get(path+'/support-policy/automation').json()['automation']
            assert ctx.request.put(path+'/support-policy/automation',headers=auth,data={**current,'delay_minutes':5,'request_key':uuid4().hex}).ok
            page.get_by_role('button',name='تنفيذ فحص واحد الآن',exact=True).click()
            expect(page.get_by_text('تغيرت الإعدادات؛ حدّثها وراجع القيم قبل الحفظ.',exact=True)).to_be_visible()
            page.get_by_role('button',name='تحديث إعدادات التصعيد',exact=True).click()
            expect(page.get_by_label('تأخير التصعيد بالدقائق',exact=True)).to_have_value('5')
            page.get_by_label('تفعيل التصعيد الآلي',exact=True).uncheck()
            page.get_by_role('button',name='حفظ إعدادات التصعيد',exact=True).click()
            expect(page.get_by_text('التصعيد الآلي معطل.',exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium: automation consent, preview, bounded run, retry, reload, disable, mobile')

if __name__=='__main__':main()
