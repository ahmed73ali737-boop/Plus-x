"""Arabic mobile cancellation schedule/withdraw/immediate, real browser and API."""
import os
import json,tempfile
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='plusx-cancel-next-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text());sessions=[]
            for account in accounts[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                login=ctx.request.post('/api/auth/login',data=account);assert login.ok
                sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
            (admin,auth),(owner,headers)=sessions
            definition={'name':'اختبار الإلغاء','limits':{'users':2,'sites':2,'devices':2},'features':{},'price':{'amount_minor':0,'currency':'SAR','interval':'month'}}
            assert admin.request.put('/api/admin/commercial/plans/cancel-test',headers=auth,data={'revision':0,'definition':definition}).ok
            assert admin.request.post('/api/admin/commercial/plans/cancel-test/publish',headers=auth,data={'revision':1}).ok
            tenant=owner.request.post('/api/account/tenants',headers=headers,data={'name':'اختبار الإلغاء','request_key':uuid4().hex}).json()['id']
            api='/api/account/tenants/'+tenant+'/billing'
            start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
            end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
            assert owner.request.post(api+'/enroll',headers=headers,data={'plan_code':'cancel-test','version':1,'revision':0,'request_key':'enroll','period_start':start.isoformat(),'period_end':end.isoformat()}).ok
            page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto('/account/tenants/'+tenant+'/billing')
            expect(page.get_by_label('توقيت الإلغاء',exact=True)).to_have_value('immediate')
            page.get_by_label('توقيت الإلغاء',exact=True).select_option('period_end')
            page.get_by_role('button',name='إلغاء الاشتراك',exact=True).click()
            expect(page.get_by_role('button',name='سحب الإلغاء المجدول',exact=True)).to_be_visible()
            assert owner.request.get(api).json()['access']['available']
            page.reload()
            expect(page.get_by_text('أُلغيت أوامر التجديد السابقة. سحب الإلغاء لا يعيدها؛ يلزم تفويض جديد صريح من شاشة التجديد.',exact=True)).to_be_visible()
            page.get_by_role('button',name='سحب الإلغاء المجدول',exact=True).click()
            expect(page.get_by_role('button',name='سحب الإلغاء المجدول',exact=True)).to_have_count(0)
            assert not owner.request.get(api).json()['subscription'].get('cancellation')
            expect(page.get_by_label('توقيت الإلغاء',exact=True)).to_have_value('immediate')
            page.get_by_role('button',name='إلغاء الاشتراك',exact=True).click()
            expect(page.get_by_text('ملغى · cancel-test · إصدار 1',exact=True)).to_be_visible()
            assert not owner.request.get(api).json()['access']['available']
            expect(page.get_by_role('heading',name='سحب الإلغاء المجدول',exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium mobile RTL: explicit timing defaults immediate; period-end persists; withdrawal; fresh renewal notice; financial history; immediate cancellation')

if __name__=='__main__':main()
