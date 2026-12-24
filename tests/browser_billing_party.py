"""Arabic mobile subscriber and delegated billing acceptance; execution deferred."""
import os
import json,tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='plusx-party-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
            for account in accounts[1:3]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                response=ctx.request.post('/api/auth/login',data=account);assert response.ok
                sessions.append((ctx,{'X-CSRF':response.json()['csrf'],'Origin':base}))
            (owner,headers),(viewer,vheaders)=sessions
            tid=owner.request.post('/api/account/tenants',headers=headers,data={'name':'الطرف المشترك','request_key':uuid4().hex}).json()['id']
            endpoint='/api/account/tenants/'+tid
            invitation=owner.request.post(endpoint+'/invitations',headers=headers).json()['token']
            assert viewer.request.post('/api/account/tenants/invitations/accept',headers=vheaders,data={'token':invitation}).ok
            page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('/account/tenants/'+tid+'/billing-party')
            page.get_by_label('الاسم القانوني',exact=True).fill('شركة الاختبار')
            page.get_by_label('بريد الفوترة',exact=True).fill('billing@example.test')
            page.get_by_role('button',name='حفظ بيانات الطرف',exact=True).click()
            expect(page.get_by_label('الاسم القانوني',exact=True)).to_have_value('شركة الاختبار')
            page.get_by_role('button',name='منح قراءة الفوترة',exact=True).click()
            expect(page.get_by_text('تفويض ساري',exact=True)).to_be_visible()
            read=viewer.new_page();read.on('pageerror',lambda e:errors.append(str(e)));read.goto('/account/tenants/'+tid+'/billing')
            expect(read.get_by_text('قراءة فوترة مفوضة فقط؛ تعديل الاشتراك والتسوية والتجديد متاحة لأصحاب الصلاحية.',exact=True)).to_be_visible()
            expect(read.get_by_role('button',name='تأكيد طلب الاشتراك',exact=True)).to_have_count(0)
            expect(read.get_by_role('link',name='تأكيد باقة أو جدولة تجديد واحد',exact=True)).to_have_count(0)
            read.get_by_role('link',name='الطرف المشترك وتفويض الفوترة',exact=True).click()
            expect(read.get_by_text('الاسم القانوني: شركة الاختبار',exact=True)).to_be_visible()
            expect(read.get_by_role('button',name='حفظ بيانات الطرف',exact=True)).to_have_count(0)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert read.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.get_by_role('button',name='سحب تفويض',exact=False).click()
            expect(page.get_by_text('تفويض غير ساري',exact=True)).to_be_visible()
            assert viewer.request.get(endpoint+'/billing').status==403
            assert not errors,errors
            browser.close()
    print('PASS subscriber profile, current member read grant, no mutations, revoke, mobile RTL')

if __name__=='__main__':main()
