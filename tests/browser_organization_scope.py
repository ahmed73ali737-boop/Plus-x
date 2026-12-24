"""Real browser organization list and authorized linking acceptance."""
import os
import json
from pathlib import Path
import tempfile
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server
from harness_support import sqlite_connection


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        with running_server(temp) as (base, _), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                credentials = json.loads((temp/'accounts.json').read_text())
                def session(index):
                    ctx = browser.new_context(base_url=base)
                    response = ctx.request.post('/api/auth/login', data=credentials[index])
                    assert response.ok, response.text()
                    ctx.set_extra_http_headers({'X-CSRF':response.json()['csrf'],'Origin':base})
                    return ctx, response.json()['user']
                platform, _ = session(0)
                organizer, user = session(1)
                event = user['scope_id']
                def org(slug):
                    r = platform.request.post('/api/admin/organizations',data={'name':slug,'slug':slug})
                    assert r.ok, r.text()
                    return r.json()['id']
                shared = org('scope-shared'); hidden = org('scope-hidden')
                r = platform.request.post('/api/admin/sites',data={'kind':'event','parent_id':'platform','title':'Private event','slug':'scope-private'})
                assert r.ok,r.text()
                other = r.json()['id']
                for eid, booth in [(event,'Visible booth'),(other,'SECRET FOREIGN BOOTH')]:
                    r = platform.request.post('/api/admin/events/'+eid+'/participations',data={'organization_id':shared,'booth':booth})
                    assert r.ok,r.text()
                hidden_result = organizer.request.post('/api/admin/events/'+event+'/participations',data={'organization_id':hidden})
                missing = organizer.request.post('/api/admin/events/'+event+'/participations',data={'organization_id':'missing'})
                assert hidden_result.status == missing.status == 404
                assert hidden_result.json() == missing.json()
                payload = organizer.request.get('/api/admin/organizations').json()
                assert other not in json.dumps(payload) and 'SECRET FOREIGN BOOTH' not in json.dumps(payload)
                errors = []
                def page_for(ctx):
                    page = ctx.new_page(); page.on('pageerror',lambda e:errors.append(str(e)))
                    page.add_init_script('sessionStorage.setItem("px-admin-site",'+json.dumps(event)+');')
                    page.goto('/admin'); page.get_by_role('button',name='المؤسسات والمشاركات',exact=True).click()
                    expect(page.get_by_role('heading',name='scope-shared',exact=True)).to_be_visible()
                    return page
                page = page_for(organizer)
                expect(page.locator('body')).to_contain_text('Visible booth')
                expect(page.locator('body')).not_to_contain_text('SECRET FOREIGN BOOTH')
                assert page.get_by_label('مؤسسة موجودة',exact=True).locator('option[value="'+hidden+'"]').count() == 0
                assert page.get_by_label('مؤسسة موجودة',exact=True).locator('option[value="'+shared+'"]').count() == 0
                expect(page.get_by_role('heading',name='إنشاء مؤسسة دائمة',exact=True)).to_be_visible()
                managed = org('scope-managed')
                with sqlite_connection(temp/'http.sqlite') as db:
                    db.execute("INSERT INTO px_memberships (user_id,organization_id,role,status,created_at) VALUES (?,?,?,?,?)", (user['id'],managed,'owner','active','2026-01-01'))
                    db.commit()
                page.reload(); page.get_by_role('button',name='المؤسسات والمشاركات',exact=True).click()
                page.get_by_label('مؤسسة موجودة',exact=True).select_option(managed)
                page.get_by_role('button',name='إضافة المشاركة',exact=True).click()
                expect(page.get_by_label('مؤسسة موجودة',exact=True).locator('option[value="'+managed+'"]')).to_have_count(0)
                admin = page_for(platform)
                admin.get_by_label('مؤسسة موجودة',exact=True).select_option(hidden)
                admin.get_by_role('button',name='إضافة المشاركة',exact=True).click()
                expect(admin.get_by_label('مؤسسة موجودة',exact=True).locator('option[value="'+hidden+'"]')).to_have_count(0)
                rows = platform.request.get('/api/admin/events/'+event+'/participations').json()
                assert hidden in json.dumps(rows)
                assert not errors,errors
                print('PASS Chromium organization scope, hidden ID rejection, creation access and authorized linking')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
