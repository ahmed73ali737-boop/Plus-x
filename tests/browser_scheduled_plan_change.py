"""Real-browser acceptance: Arabic mobile preview, replace and withdraw."""
import json,os,tempfile
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='plusx-plan-change-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE'), args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
            for account in accounts[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                login=ctx.request.post('/api/auth/login',data=account);assert login.ok
                sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
            (admin,auth),(owner,headers)=sessions
            for code,amount in [('change-base',0),('change-next',1200),('change-third',2400)]:
                definition={'name':code,'limits':{'users':2,'sites':2,'devices':2},'features':{'reports':amount>0},'price':{'amount_minor':amount,'currency':'SAR','interval':'month'}}
                assert admin.request.put('/api/admin/commercial/plans/'+code,headers=auth,data={'revision':0,'definition':definition}).ok
                assert admin.request.post('/api/admin/commercial/plans/'+code+'/publish',headers=auth,data={'revision':1}).ok
            tenant=owner.request.post('/api/account/tenants',headers=headers,data={'name':'تغيير الباقة','request_key':uuid4().hex}).json()['id']
            api='/api/account/tenants/'+tenant
            start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
            end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
            assert owner.request.post(api+'/billing/enroll',headers=headers,data={'plan_code':'change-base','version':1,'revision':0,'request_key':'enroll','period_start':start.isoformat(),'period_end':end.isoformat()}).ok
            before=owner.request.get(api+'/billing').json()
            page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            # A fast device clock must never make a future request appear actionable.
            page.clock.set_fixed_time(end.replace(year=end.year+1))
            page.goto('/account/tenants/'+tenant+'/renewal')
            for code in ['change-next','change-third']:
                selection=page.get_by_label('الباقة المطلوبة للدورة التالية',exact=True)
                expect(selection).to_be_visible()
                option=selection.locator('option').filter(has_text=code)
                selection.select_option(option.get_attribute('value'))
                page.get_by_role('button',name='معاينة تغيير الباقة المجدول',exact=True).click()
                expect(page.get_by_role('heading',name='معاينة تغيير الباقة',exact=True)).to_be_visible()
                page.get_by_label('أوافق على معاينة تغيير الباقة واستبدال الطلب السابق إن وجد.',exact=True).check()
                page.get_by_role('button',name='تأكيد تغيير الباقة عند نهاية الدورة',exact=True).click()
                expect(page.get_by_role('button',name='إلغاء التجديد المجدول',exact=True)).to_have_count(1)
                expect(page.get_by_role('heading',name=code+' · إصدار 1',exact=True)).to_be_visible()
                expect(page.locator('.renewal-progress')).to_contain_text('موعد التنفيذ القادم')
                expect(page.get_by_role('button',name='تطبيق التجديد المستحق',exact=True)).to_have_count(0)
                with page.expect_response(lambda r:r.url.endswith('/renewals') and r.request.method=='GET'):
                    page.get_by_role('button',name='تحديث حالة التجديد',exact=True).click()
                page.reload()
                expect(page.get_by_role('heading',name=code+' · إصدار 1',exact=True)).to_be_visible()
                assert owner.request.get(api+'/billing').json()==before
            rows=owner.request.get(api+'/renewals').json()['renewals']
            assert len(rows)==2 and sum(r['status']=='scheduled' for r in rows)==1
            old=next(r for r in rows if r['request']['plan_code']=='change-next')
            new=next(r for r in rows if r['request']['plan_code']=='change-third')
            assert old['replaced_by']==new['id'] and new['replaces']==old['id']
            # Two open views see the same real server-side cancellation.
            # A clean view may refresh, while a pending edit must survive.
            clean=owner.new_page()
            clean.goto('/account/tenants/'+tenant+'/renewal')
            expect(clean.locator('.renewal-progress')).to_be_visible()
            editor=owner.new_page()
            editor.goto('/account/tenants/'+tenant+'/renewal')
            consent=editor.get_by_label('أوافق على تنفيذ تغيير الباقة بعامل محدود عند الموعد؛ دون تحصيل تلقائي.',exact=True)
            consent.check()
            # Drop a single read, then return to the real server without changing the request.
            editor.route('**/renewals', lambda route:route.abort('failed'), times=1)
            editor.evaluate("window.dispatchEvent(new Event('online'))")
            expect(editor.locator('.renewal-watch')).to_contain_text('تعذّر تحديث حالة التجديد')
            expect(consent).to_be_checked()
            editor.evaluate("window.dispatchEvent(new Event('online'))")
            expect(editor.locator('.renewal-watch')).to_contain_text('آخر تحقق من الخادم')
            expect(consent).to_be_checked()
            page.bring_to_front()
            page.get_by_role('button',name='إلغاء التجديد المجدول',exact=True).click()
            expect(page.get_by_role('button',name='إلغاء التجديد المجدول',exact=True)).to_have_count(0)
            assert all(r['status']=='cancelled' for r in owner.request.get(api+'/renewals').json()['renewals'])
            clean.bring_to_front()
            clean.evaluate("window.dispatchEvent(new Event('online'))")
            expect(clean.locator('.renewal-progress')).to_have_count(0)
            editor.bring_to_front()
            editor.evaluate("window.dispatchEvent(new Event('online'))")
            expect(editor.locator('.renewal-watch')).to_contain_text('احتفظنا بمدخلاتك')
            expect(consent).to_be_checked()
            expect(editor.get_by_role('button',name='إلغاء التجديد المجدول',exact=True)).to_be_disabled()
            reload_button=editor.get_by_role('button',name='تحديث حالة التجديد',exact=True)
            editor.once('dialog',lambda d:d.dismiss())
            reload_button.click()
            expect(consent).to_be_checked()
            editor.once('dialog',lambda d:d.accept())
            reload_button.click()
            expect(editor.locator('.renewal-progress')).to_have_count(0)
            assert owner.request.get(api+'/billing').json()==before
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium mobile RTL: preview, explicit replace, persisted history, withdrawal, multi-tab refresh, interrupted read and recovery, draft retention, no early invoice or entitlement')

if __name__=='__main__':main()
