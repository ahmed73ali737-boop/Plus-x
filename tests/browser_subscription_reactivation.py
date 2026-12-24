"""Prepared real-browser acceptance of explicit reactivation; run at final integration."""
import os
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='plusx-reactivation-browser-') as folder:
        with running_server(Path(folder)) as (base, _), sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text())
            sessions=[]
            for account in accounts[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                login=ctx.request.post('/api/auth/login',data=account)
                assert login.ok
                sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
            (admin,auth),(owner,headers)=sessions
            definition={'name':'إعادة الاشتراك','limits':{'sites':4,'users':8,'devices':4},
                        'features':{'certificates':True,'invitations':True,'reports':True},
                        'price':{'amount_minor':0,'currency':'KWD','interval':'month'}}
            assert admin.request.put('/api/admin/commercial/plans/reactivation',headers=auth,data={'revision':0,'definition':definition}).ok
            assert admin.request.post('/api/admin/commercial/plans/reactivation/publish',headers=auth,data={'revision':1}).ok
            tenant=owner.request.post('/api/account/tenants',headers=headers,data={'name':'إعادة اشتراك','request_key':uuid4().hex}).json()['id']
            api='/api/account/tenants/'+tenant+'/billing'
            end=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
            start=end.replace(year=end.year-1,month=12) if end.month==1 else end.replace(month=end.month-1)
            assert owner.request.post(api+'/enroll',headers=headers,data={'plan_code':'reactivation','version':1,'revision':0,'request_key':'initial','period_start':start.isoformat(),'period_end':end.isoformat()}).ok
            page=owner.new_page();errors=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto('/account/tenants/'+tenant+'/billing')
            expect(page.get_by_role('heading',name='إعادة الاشتراك لفترة جديدة',level=2,exact=True)).to_be_visible()
            page.get_by_label('الباقة لفترة إعادة الاشتراك',exact=True).select_option('reactivation')
            page.get_by_role('button',name='معاينة إعادة الاشتراك',exact=True).click()
            expect(page.get_by_text('المبلغ الكامل: 0.000 KWD',exact=True)).to_be_visible()
            assert len(owner.request.get(api).json()['invoices'])==1
            attempts=[]
            def lose_first_response(route):
                attempts.append(route.request.post_data_json)
                if len(attempts)==1:
                    response=route.fetch()
                    assert response.ok,response.text()
                    # The server committed; only delivery to the browser fails.
                    route.abort('failed')
                else:
                    route.continue_()
            page.route('**'+api+'/reactivation/apply',lose_first_response)
            confirm=page.get_by_role('button',name='تأكيد إعادة الاشتراك',exact=True)
            confirm.click()
            expect(confirm).to_be_enabled()
            committed=owner.request.get(api).json()
            assert len(attempts)==1 and len(committed['invoices'])==2
            assert committed['access']['available']
            confirm.click()
            expect(page.get_by_role('heading',name='إعادة الاشتراك لفترة جديدة',level=2,exact=True)).to_have_count(0)
            assert len(attempts)==2 and attempts[0]==attempts[1]
            page.reload()
            state=owner.request.get(api).json()
            assert state['access']['available'] and len(state['invoices'])==2
            assert state['subscription']==committed['subscription']
            assert state['invoices']==committed['invoices']
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium reactivation: expired contract, full-price preview, lost-response retry, reload, invoice history, mobile RTL')


if __name__=='__main__':main()
