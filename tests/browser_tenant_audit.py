"""Real Chromium owner navigation, bounded export, filters and member denial."""
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp=Path(folder)
        with running_server(temp) as (base,_), sync_playwright() as pw:
            accounts=json.loads((temp/'accounts.json').read_text())
            browser=pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE'),
                args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                owner=browser.new_context(accept_downloads=True)
                member=browser.new_context()
                auth=owner.request.post(base+'/api/auth/login',data=accounts[0]).json()
                owner.set_extra_http_headers({'X-CSRF':auth['csrf']})
                other=member.request.post(base+'/api/auth/login',data=accounts[1]).json()
                member.set_extra_http_headers({'X-CSRF':other['csrf']})
                created=owner.request.post(base+'/api/account/tenants',data={'name':'Audit browser','request_key':uuid4().hex}).json()
                endpoint=base+'/api/account/tenants/'+created['id']
                invite=owner.request.post(endpoint+'/invitations',data={}).json()
                assert member.request.post(base+'/api/account/tenants/invitations/accept',data={'token':invite['token']}).ok
                for _ in range(30):
                    assert owner.request.post(endpoint+'/invitations',data={}).ok
                page=owner.new_page()
                url=base+'/account/tenants/'+created['id']
                page.goto(url)
                page.get_by_role('link',name='سجل نشاط المساحة',exact=True).click()
                expect(page.get_by_role('heading',name='سجل نشاط المساحة',exact=True)).to_be_visible()
                page.keyboard.press('F1')
                expect(page.locator('dialog#uhef-dialog[open]')).to_have_attribute('data-screen','account.audit')
                page.keyboard.press('Escape')
                expect(page.get_by_role('status')).to_contain_text('30')
                full=page.get_by_role('button',name='تنزيل جميع النتائج المطابقة JSON',exact=True)
                page.route('**/audit/export?*',lambda route:route.abort('failed'),times=1)
                full.click()
                expect(page.get_by_role('status')).not_to_contain_text('جارٍ إعداد')
                expect(full).to_be_enabled()
                with page.expect_download() as complete:
                    full.click()
                exported=json.loads(Path(complete.value.path()).read_text())
                assert exported['scope']=='complete_filtered_snapshot' and exported['count']==33
                assert len({event['id'] for event in exported['events']})==33
                assert invite['token'] not in json.dumps(exported)
                attempted=[]
                def fail_next(route):
                    attempted.append(route.request.url)
                    route.abort('failed')
                page.route('**/audit?*',fail_next,times=1)
                page.get_by_role('button',name='الصفحة التالية',exact=True).click()
                retry=page.get_by_role('button',name='إعادة محاولة تحميل الصفحة',exact=True)
                expect(retry).to_be_visible()
                expect(page.get_by_role('button',name='تنزيل الصفحة المعروضة JSON',exact=True)).to_be_disabled()
                expect(page.get_by_role('button',name='الصفحة السابقة',exact=True)).to_be_disabled()
                assert len(attempted)==1 and 'before_at=' in attempted[0] and 'before_id=' in attempted[0]
                with page.expect_request(lambda request:'/audit?' in request.url) as retried:
                    retry.click()
                assert retried.value.url==attempted[0]
                expect(page.get_by_role('status')).to_contain_text('3')
                expect(retry).to_be_hidden()
                expect(page.get_by_role('button',name='تنزيل الصفحة المعروضة JSON',exact=True)).to_be_enabled()
                page.get_by_role('button',name='الصفحة السابقة',exact=True).click()
                expect(page.get_by_role('status')).to_contain_text('30')
                page.get_by_label('نوع النشاط',exact=True).select_option('tenant_created')
                page.get_by_role('button',name='تطبيق المرشحات',exact=True).click()
                expect(page.get_by_role('status')).to_contain_text('1')
                with page.expect_download() as transfer:
                    page.get_by_role('button',name='تنزيل الصفحة المعروضة JSON',exact=True).click()
                payload=json.loads(Path(transfer.value.path()).read_text())
                assert payload['scope']=='current_displayed_page'
                assert len(payload['events'])==1 and payload['events'][0]['action']=='tenant_created'
                assert invite['token'] not in json.dumps(payload)
                page.get_by_label('نوع النشاط',exact=True).select_option('tenant_invitation_created')
                # Unapplied edits must not change the export's applied filters.
                with page.expect_download() as filtered:
                    full.click()
                exported=json.loads(Path(filtered.value.path()).read_text())
                assert exported['count']==1 and exported['filters']=={'action':'tenant_created'}
                denied=member.new_page();denied.goto(url)
                expect(denied.get_by_role('link',name='سجل نشاط المساحة',exact=True)).to_have_count(0)
                denied.goto(url+'/audit')
                expect(denied.get_by_role('alert')).to_be_visible()
                expect(denied.get_by_role('button',name='تنزيل الصفحة المعروضة JSON',exact=True)).to_have_count(0)
                print('PASS Chromium tenant audit owner navigation, keyset pages with failed-next-page exact-cursor retry, action filter, current-page and complete snapshot export with failed-download retry, applied filters and member denial')
            finally:
                browser.close()


if __name__=='__main__':
    main()
