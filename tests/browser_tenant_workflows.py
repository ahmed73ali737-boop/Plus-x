"""Real Chromium acceptance of internal inbox, policy and plan-selection screens."""
import json
import tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    report={'status':'failed','checks':[]}
    output=Path('qa/tenant-workflows-browser.json');output.parent.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='px-workflows-browser-') as folder:
            with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
                browser=pw.chromium.launch(args=['--no-sandbox'])
                accounts=json.loads((Path(folder)/'accounts.json').read_text())
                contexts=[]
                for cred in accounts[:3]:
                    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                    r=ctx.request.post('/api/auth/login',data={'email':cred['email'],'password':cred['password']});assert r.ok
                    contexts.append((ctx,{'X-CSRF':r.json()['csrf'],'Origin':base}))
                (admin,ah),(owner,oh),(member,mh)=contexts
                r=owner.request.post('/api/account/tenants',headers=oh,data={'name':'فريق الرحلات','request_key':uuid4().hex});assert r.ok
                tid=r.json()['id'];path='/api/account/tenants/'+tid;url='/account/tenants/'+tid
                invite=owner.request.post(path+'/invitations',headers=oh,data={}).json()
                assert member.request.post('/api/account/tenants/invitations/accept',headers=mh,data={'token':invite['token']}).ok
                r=member.request.post(path+'/support',headers=mh,data={'kind':'request','subject':'متابعة الرحلة','body':'رسالة خاصة','request_key':uuid4().hex});assert r.ok
                ticket=r.json()['id'];page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url+'/notifications');expect(page.get_by_role('heading',name='مركز الإشعارات')).to_be_visible()
                page.get_by_role('button',name='تمييز كمقروء',exact=True).click()
                expect(page.get_by_text('غير المقروءة في المساحة: 0',exact=True)).to_be_visible()
                page.get_by_role('link',name='طلب دعم جديد').click();expect(page.get_by_text('رسالة خاصة',exact=True)).to_be_visible()
                report['checks'].append('inbox_read_and_authorized_ticket_deep_link')
                page.goto(url+'/support-policy');expect(page.get_by_role('heading',name='سياسة الدعم · فريق الرحلات')).to_be_visible()
                page.get_by_label('المنطقة الزمنية',exact=True).fill('Asia/Riyadh');page.get_by_role('button',name='حفظ سياسة الدعم').click()
                expect(page.get_by_text('حُفظت السياسة دون تغيير التذاكر.',exact=True)).to_be_visible()
                assert owner.request.get(path+'/support/'+ticket).json()['ticket']['due_at'] is None
                page.get_by_role('button',name='معاينة الموعد',exact=True).click();expect(page.get_by_role('button',name='تطبيق الموعد المعروض')).to_be_visible()
                page.get_by_role('button',name='تطبيق الموعد المعروض').click();expect(page.get_by_text('طُبق الموعد.',exact=True)).to_be_visible()
                assert owner.request.get(path+'/support/'+ticket).json()['ticket']['due_at']
                report['checks'].append('calendar_save_preview_explicit_apply')
                definition={'name':'باقة الرحلات','limits':{'sites':2,'devices':2,'users':4},'features':{},'price':{'amount_minor':0,'currency':'SAR','interval':'month'}}
                assert admin.request.put('/api/admin/commercial/plans/journey',headers=ah,data={'revision':0,'definition':definition}).ok
                assert admin.request.post('/api/admin/commercial/plans/journey/publish',headers=ah,data={'revision':1}).ok
                page.goto('/account/plan-selection?plan=journey&version=1');page.get_by_role('link',name='فريق الرحلات',exact=True).click()
                expect(page.get_by_role('heading',name='تأكيد الباقة والتجديد المجدول')).to_be_visible()
                page.get_by_role('checkbox').check();page.get_by_role('button',name='تأكيد الاشتراك الجديد').click()
                expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_visible()
                assert owner.request.get(path+'/billing').json()['subscription']['status']=='active'
                page.get_by_role('checkbox').check();page.get_by_role('button',name='تأكيد جدولة تجديد واحد').click()
                expect(page.get_by_role('button',name='إلغاء التجديد المجدول')).to_be_visible()
                page.get_by_role('button',name='إلغاء التجديد المجدول').click()
                expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_visible()
                report['checks'].append('published_plan_selection_enroll_schedule_cancel')
                assert not errors,errors
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'mobile overflow'
                browser.close();report['status']='passed'
    finally:output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
