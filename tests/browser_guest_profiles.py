"""Two event directories and CSV exports keep the same person's profiles separate."""
import os
import json
from pathlib import Path
import tempfile
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp=Path(folder)
        with running_server(temp) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                context=browser.new_context(base_url=base)
                credentials=json.loads((temp/'accounts.json').read_text())[0]
                login=context.request.post('/api/auth/login',data=credentials);assert login.ok
                context.set_extra_http_headers({'X-CSRF':login.json()['csrf'],'Origin':base})
                events=[];passes=[];phone='+967777501010'
                for suffix,name in [('a','Profile Alpha'),('b','Profile Beta')]:
                    slug='profile-'+suffix
                    result=context.request.post('/api/admin/sites',data={'kind':'event','parent_id':'platform','slug':slug,'title':name})
                    assert result.ok,result.text()
                    ident=result.json()['id'];events.append(ident)
                    assert context.request.post('/api/admin/sites/'+ident+'/publish',data={'draft_rev':1}).ok
                    registered=context.request.post('/api/public/events/'+slug+'/guests/register',data={
                        'phone':phone,'name':name,'job_title':'Job '+suffix,'organization':'Org '+suffix,'consent':True})
                    assert registered.ok,registered.text()
                    assert 'name' not in registered.json()
                    passes.append(registered.json()['guest_number'])
                assert passes[0]!=passes[1]
                errors=[]
                def directory(ident):
                    page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
                    page.add_init_script('sessionStorage.setItem("px-admin-site",'+json.dumps(ident)+');')
                    page.goto('/admin')
                    page.get_by_role('button',name='الزوار و QR',exact=True).click()
                    expect(page.get_by_role('heading',name='دليل الزوار',exact=True)).to_be_visible()
                    return page
                a=directory(events[0]);b=directory(events[1])
                expect(a.locator('.guest-directory')).to_contain_text('Profile Alpha')
                expect(b.locator('.guest-directory')).to_contain_text('Profile Beta')
                form=a.locator('.guest-admin-register')
                form.get_by_label('رقم الهاتف',exact=True).fill(phone)
                form.get_by_label('اسم الزائر — اختياري',exact=True).fill('Alpha updated')
                form.get_by_label('الجهة — اختياري',exact=True).fill('Alpha organization updated')
                form.locator('input[type=checkbox]').check()
                form.get_by_role('button',name='تسجيل / استرجاع الزائر',exact=True).click()
                expect(a.locator('.guest-directory')).to_contain_text('Alpha updated')
                b.reload();b.get_by_role('button',name='الزوار و QR',exact=True).click()
                expect(b.locator('.guest-directory')).to_contain_text('Profile Beta')
                expect(b.locator('.guest-directory')).not_to_contain_text('Alpha updated')
                for ident,name,other in [(events[0],'Alpha updated','Profile Beta'),(events[1],'Profile Beta','Alpha updated')]:
                    exported=context.request.get('/api/admin/events/'+ident+'/guests/export')
                    assert exported.ok and name in exported.text() and other not in exported.text()
                rows=[context.request.get('/api/admin/events/'+ident+'/guests').json()['guests'] for ident in events]
                assert rows[0][0]['guest_number']==passes[0] and rows[1][0]['guest_number']==passes[1]
                assert not errors,errors
                print('PASS Chromium same-phone event profiles, staff edit isolation, CSV scope and stable distinct passes')
            finally:browser.close()


if __name__=='__main__':main()
