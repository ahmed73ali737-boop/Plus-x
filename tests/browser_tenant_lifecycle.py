"""Suspend/resume through real UI with lost acknowledgement and retained read access."""
import os
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                creds=json.loads((Path(folder)/'accounts.json').read_text())
                def signed(cred):
                    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                    response=ctx.request.post('/api/auth/login',data=cred);assert response.ok
                    ctx.set_extra_http_headers({'X-CSRF':response.json()['csrf'],'Origin':base})
                    return ctx
                owner,member=signed(creds[1]),signed(creds[2])
                result=owner.request.post('/api/account/tenants',data={'name':'Lifecycle browser','request_key':uuid4().hex});assert result.ok
                ident=result.json()['id'];path='/api/account/tenants/'+ident;url='/account/tenants/'+ident
                invite=owner.request.post(path+'/invitations',data={}).json()
                assert member.request.post('/api/account/tenants/invitations/accept',data={'token':invite['token']}).ok
                ticket=member.request.post(path+'/support',data={'kind':'request','subject':'Retained request','body':'Preserved conversation','request_key':uuid4().hex});assert ticket.ok
                spare=owner.request.post(path+'/invitations',data={}).json()
                page=owner.new_page();reader=member.new_page();errors=[]
                for tab in (page,reader):tab.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url);reader.goto(url+'/support')
                reader.get_by_role('button',name='Retained request',exact=True).click()
                expect(reader.get_by_label('نص الرد',exact=True)).to_be_visible()
                def lose_ack(route):
                    assert route.fetch().ok
                    route.abort('failed')
                page.route('**/lifecycle',lose_ack,times=1)
                page.once('dialog',lambda d:d.accept())
                page.get_by_role('button',name='تعليق المساحة',exact=True).click()
                expect(page.locator('[data-lifecycle-status]')).not_to_be_empty()
                page.once('dialog',lambda d:d.accept())
                page.get_by_role('button',name='تعليق المساحة',exact=True).click()
                expect(page.get_by_role('button',name='إعادة تفعيل المساحة',exact=True)).to_be_visible()
                assert page.get_by_role('button',name='إنشاء رابط دعوة',exact=True).count()==0
                assert page.get_by_label('المالك الجديد المقترح',exact=True).count()==0
                assert len(owner.request.get(path+'/audit?action=tenant_suspended').json()['events'])==1
                reader.get_by_label('نص الرد',exact=True).fill('Must not write during suspension')
                reader.get_by_role('button',name='إرسال الرد',exact=True).click()
                expect(reader.get_by_text('المساحة معلقة مؤقتًا. يمكن قراءة البيانات؛ يلزم إعادة تفعيلها للكتابة.',exact=True)).to_be_visible()
                reader.get_by_role('button',name='تحديث المحادثة',exact=True).click()
                expect(reader.get_by_label('نص الرد',exact=True)).to_have_count(0)
                expect(reader.get_by_text('Preserved conversation',exact=True)).to_be_visible()
                assert reader.get_by_role('button',name='حفظ الإسناد والحالة',exact=True).count()==0
                page.once('dialog',lambda d:d.accept())
                page.get_by_role('button',name='إبطال الدعوة',exact=True).click()
                expect(page.get_by_role('button',name='إبطال الدعوة',exact=True)).to_have_count(0)
                page.once('dialog',lambda d:d.accept())
                page.get_by_role('button',name='إعادة تفعيل المساحة',exact=True).click()
                expect(page.get_by_role('button',name='تعليق المساحة',exact=True)).to_be_visible()
                reader.get_by_role('button',name='تحديث المحادثة',exact=True).click()
                expect(reader.get_by_label('نص الرد',exact=True)).to_be_visible()
                reader.get_by_label('نص الرد',exact=True).fill('Resumed safely')
                reader.get_by_role('button',name='إرسال الرد',exact=True).click()
                expect(reader.get_by_text('Resumed safely',exact=True)).to_be_visible()
                reader.goto(url)
                assert reader.get_by_role('button',name='تعليق المساحة',exact=True).count()==0
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                assert not errors,errors
                print('PASS Chromium suspend/resume lost ACK, write denial, retained reads, security cleanup, member authority and mobile')
            finally:browser.close()


if __name__=='__main__':main()
