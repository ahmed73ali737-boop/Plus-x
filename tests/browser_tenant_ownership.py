"""Real Chromium ownership proposal, cancellation, acceptance and lost-ACK retry."""
import os
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder:
        with running_server(Path(folder)) as (base,_), sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                credentials=json.loads((Path(folder)/'accounts.json').read_text())
                def signed(cred):
                    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                    response=ctx.request.post('/api/auth/login',data=cred)
                    assert response.ok
                    ctx.set_extra_http_headers({'X-CSRF':response.json()['csrf'],'Origin':base})
                    return ctx,response.json()['user']['id']
                owner,old_id=signed(credentials[0]); target,target_id=signed(credentials[1])
                created=owner.request.post('/api/account/tenants',data={'name':'Ownership browser','request_key':uuid4().hex})
                assert created.ok
                path='/api/account/tenants/'+created.json()['id'];url='/account/tenants/'+created.json()['id']
                invitation=owner.request.post(path+'/invitations',data={}).json()
                assert target.request.post('/api/account/tenants/invitations/accept',data={'token':invitation['token']}).ok
                page=owner.new_page();member=target.new_page();errors=[]
                for tab in (page,member):tab.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(url);member.goto(url)
                expect(member.get_by_role('button',name='قبول نقل الملكية',exact=True)).to_have_count(0)
                page.get_by_label('المالك الجديد المقترح',exact=True).select_option(target_id)
                def lose_ack(route):
                    assert route.fetch().ok
                    route.abort('failed')
                page.route('**/ownership-transfers',lose_ack,times=1)
                page.once('dialog',lambda dialog:dialog.accept())
                page.get_by_role('button',name='طلب نقل الملكية',exact=True).click()
                expect(page.locator('[data-ownership-status]')).not_to_be_empty()
                page.reload()
                expect(page.get_by_role('button',name='إلغاء طلب النقل',exact=True)).to_be_visible()
                original=owner.request.get(path).json()['ownership_transfer']['id']
                page.once('dialog',lambda dialog:dialog.accept())
                page.get_by_role('button',name='إلغاء طلب النقل',exact=True).click()
                expect(page.get_by_role('button',name='طلب نقل الملكية',exact=True)).to_be_visible()
                assert target.request.post(path+'/ownership-transfers/'+original+'/accept',data={}).status==409
                page.get_by_label('المالك الجديد المقترح',exact=True).select_option(target_id)
                page.once('dialog',lambda dialog:dialog.accept())
                page.get_by_role('button',name='طلب نقل الملكية',exact=True).click()
                expect(page.get_by_role('button',name='إلغاء طلب النقل',exact=True)).to_be_visible()
                member.reload()
                expect(member.get_by_role('button',name='قبول نقل الملكية',exact=True)).to_be_visible()
                member.once('dialog',lambda dialog:dialog.accept())
                member.get_by_role('button',name='قبول نقل الملكية',exact=True).click()
                expect(member.get_by_text('أنت مالك المساحة.',exact=True)).to_be_visible()
                expect(member.get_by_role('button',name='إنشاء رابط دعوة',exact=True)).to_be_visible()
                assert owner.request.post(path+'/invitations',data={}).status==403
                page.reload()
                expect(page.get_by_text('أنت عضو في المساحة.',exact=True)).to_be_visible()
                expect(page.get_by_role('button',name='إنشاء رابط دعوة',exact=True)).to_have_count(0)
                assert target.request.delete(path+'/members/'+target_id).status==409
                assert {m['user_id'] for m in target.request.get(path).json()['members']}=={old_id,target_id}
                assert member.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                assert not errors,errors
                print('PASS Chromium ownership lost-ACK retry, cancellation, explicit acceptance, old owner denial, retained membership and mobile')
            finally:browser.close()


if __name__=='__main__':main()
