"""Real owner dashboard and platform directory, including revoked refresh."""
import os
import json,tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='px-overview-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text())
            sessions=[]
            for credential in accounts[:3]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                r=ctx.request.post('/api/auth/login',data=credential);assert r.ok
                sessions.append((ctx,{'X-CSRF':r.json()['csrf'],'Origin':base},r.json()['user']['id']))
            (admin,ah,_),(owner,oh,_),(member,mh,mid)=sessions
            r=owner.request.post('/api/account/tenants',headers=oh,data={'name':'مساحة المؤشرات','request_key':uuid4().hex});assert r.ok
            tid=r.json()['id'];api='/api/account/tenants/'+tid;url='/account/tenants/'+tid
            invite=owner.request.post(api+'/invitations',headers=oh,data={}).json()
            assert member.request.post('/api/account/tenants/invitations/accept',headers=mh,data={'token':invite['token']}).ok
            assert owner.request.post(api+'/support',headers=oh,data={'kind':'request','subject':'طلب خاص','body':'محتوى سري','request_key':uuid4().hex}).ok
            definition={'name':'Overview billing','limits':{'users':5,'sites':5,'devices':5},'features':{},'price':{'amount_minor':100,'currency':'SAR','interval':'month'}}
            assert admin.request.put('/api/admin/commercial/plans/overview',headers=ah,data={'revision':0,'definition':definition}).ok
            assert admin.request.post('/api/admin/commercial/plans/overview/publish',headers=ah,data={'revision':1}).ok
            assert owner.request.post(api+'/billing/enroll',headers=oh,data={'revision':0,'request_key':uuid4().hex,'plan_code':'overview','version':1,'period_start':'2026-12-01T00:00:00Z','period_end':'2027-01-01T00:00:00Z'}).ok
            errors=[];page=owner.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);page.get_by_role('link',name='لوحة المساحة',exact=True).click()
            expect(page.get_by_role('heading',name='لوحة المساحة · مساحة المؤشرات',exact=True)).to_be_visible()
            expect(page.get_by_text('أعضاء نشطون: 2',exact=True)).to_be_visible()
            expect(page.get_by_text('مفتوحة: 1',exact=True)).to_be_visible()
            expect(page.get_by_text('محتوى سري',exact=True)).to_have_count(0)
            page.keyboard.press('F1')
            expect(page.locator('dialog#uhef-dialog[open]')).to_have_attribute('data-screen','account.overview')
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            control=admin.new_page();control.on('pageerror',lambda e:errors.append(str(e)))
            control.goto('/admin');control.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
            control.get_by_label('بحث المساحات',exact=True).fill('المؤشرات')
            control.get_by_role('button',name='بحث المساحات',exact=True).click()
            control.get_by_role('button',name='فواتير مساحة المؤشرات',exact=True).click()
            expect(control.get_by_label('معرّف المستأجر للمصالحة',exact=True)).to_have_value(tid)
            expect(control.get_by_role('button',name='تسجيل المصالحة اليدوية',exact=True)).to_be_visible()
            control.get_by_label('معرّف المستأجر للمصالحة',exact=True).fill('another-tenant')
            expect(control.get_by_role('button',name='تسجيل المصالحة اليدوية',exact=True)).to_have_count(0)
            control.get_by_role('button',name='فواتير مساحة المؤشرات',exact=True).click()
            expect(control.get_by_role('button',name='تسجيل المصالحة اليدوية',exact=True)).to_be_visible()
            assert control.evaluate('document.documentElement.scrollWidth <= innerWidth')
            offer=owner.request.post(api+'/ownership-transfers',headers=oh,data={'target_user_id':mid,'request_key':uuid4().hex})
            assert offer.ok,offer.text()
            assert member.request.post(api+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept',headers=mh,data={}).ok
            page.get_by_role('button',name='تحديث المؤشرات',exact=True).click()
            expect(page.get_by_text('أعضاء نشطون: 2',exact=True)).to_have_count(0)
            expect(page.get_by_role('button',name='إعادة المحاولة',exact=True)).to_be_visible()
            assert not errors,errors
            browser.close()
    print('PASS Chromium: scoped overview, mobile, directory search, billing selection, ownership revocation')

if __name__=='__main__':main()
