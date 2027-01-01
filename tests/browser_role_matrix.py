"""Cross-role Studio navigation on disposable local data, without remote providers."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, insert

from app.core.security import digest
from app.db import assignments, sessions, users
from app.domain import now
from test_admission_http_ack import running_server

ROLES = ('scanner', 'reception', 'committee_supervisor', 'analyst', 'auditor',
         'site_manager', 'event_manager', 'organizer', 'agency', 'platform', 'attendee')
GRANTS = dict(guests='guests.read', invitations='invitations.manage', committee='committee.manage')


def seed(tmp):
    engine = create_engine('sqlite:///' + str(tmp/'http.sqlite'))
    with engine.begin() as tx:
        for role in ROLES:
            if role in ('platform','organizer','agency'):
                continue
            uid = 'matrix-' + role
            tx.execute(insert(users).values(id=uid, email=uid+'@example.test', name=uid,
                       role='attendee' if role=='attendee' else 'member', scope_id='event-demo',
                       password_hash='unused', active=1, must_change_password=0))
            if role != 'attendee':
                tx.execute(insert(assignments).values(id=uid, user_id=uid, site_id='event-demo',
                           role=role, status='active', created_at=now()))
            tx.execute(insert(sessions).values(token_hash=digest(uid), user_id=uid, csrf=uid,
                       expires_at='2999-01-01T00:00:00+00:00'))
    engine.dispose()


def run():
    out = os.getenv('PX_QA_OUTPUT')
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, _), sync_playwright() as pw:
        tmp = Path(folder)
        seed(tmp)
        accounts = json.loads((tmp/'accounts.json').read_text())
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        matrix, failures = {}, []
        for role in ROLES:
            if os.getenv('PX_MATRIX_ROLES') and role not in os.environ['PX_MATRIX_ROLES'].split(','):
                continue
            page = browser.new_page(locale='ar-YE', service_workers='block', viewport={'width':1440,'height':950})
            page.set_default_timeout(6500)
            errors = []
            page.on('pageerror',lambda e: errors.append(str(e)))
            page.on('response',lambda r: errors.append((r.status,urlsplit(r.url).path)) if r.status>=400 and '/api/' in r.url else None)
            if role in ('platform','organizer','agency'):
                assert page.request.post(base+'/api/auth/login',data=next(a for a in accounts if a['role']==role)).ok
            else:
                page.context.add_cookies([dict(name='px_session',value='matrix-'+role,url=base)])
            try:
                if role=='attendee':
                    page.goto(base+'/admin')
                    expect(page).to_have_url(base+'/account')
                    expect(page.locator('#admin-nav')).to_have_count(0)
                    matrix[role]=['account']
                    continue
                site='event-demo' if role!='agency' else page.request.get(base+'/api/admin/sites').json()['sites'][0]['id']
                events=page.request.get(base+'/api/admin/admission/events').json()['events']
                grants=next((e['permissions'] for e in events if e['id']==site),[])
                page.goto(base+'/admin?site='+site+'&tab=identity')
                nav=page.locator('#admin-nav')
                expect(nav).to_be_visible()
                keys=nav.locator('[data-tab]').evaluate_all('els=>els.map(el=>el.dataset.tab)')
                matrix[role]=keys
                assert len(keys)==len(set(keys))
                expect(nav).not_to_contain_text('null')
                for key,grant in GRANTS.items():
                    assert (key in keys)==(grant in grants),(key,grants)
                editor=role in ('site_manager','event_manager','organizer','agency','platform')
                assert ('identity' in keys)==editor and ('messaging' in keys)==(role=='platform')
                assert ('metrics' in keys)==(editor or role in ('analyst','auditor'))
                assert ('users' in keys)==(editor and role!='agency')
                if not editor:
                    expect(page.locator('.admin-main')).to_have_attribute('data-tool','guests')
                    expect(page.locator('.studio-publish')).to_have_count(0)
                    expect(page.locator('.role-desk .admission-live')).to_be_visible()
                    expect(page.locator('.inv-reception')).to_have_count(int('guests.register' in grants))
                    expect(page.locator('.role-desk')).not_to_contain_text('تصدير CSV')
                for key in keys:
                    if key=='certificates':
                        continue  # Separate full-page application, checked after the Studio tabs.
                    nav.locator('[data-tab="'+key+'"]').click()
                    expect(page.locator('.admin-main')).to_have_attribute('data-tool',key)
                    page.wait_for_load_state('domcontentloaded')
                    page.wait_for_timeout(120)
                    if key=='settings' and site=='event-demo':
                        expect(page.locator('.role-summary')).to_be_visible()
                        assert ('تصدير الزوار' in page.locator('.role-summary').inner_text())==('guests.export' in grants)
                    if key=='overview':
                        create=page.get_by_role('button',name='إنشاء فعالية أو صفحة جهة')
                        if role=='platform':
                            create.click()
                            parent=page.get_by_label('المساحة الأعلى')
                            assert parent.input_value()==site
                            page.get_by_label('نوع المساحة',exact=True).select_option('event')
                            assert parent.input_value()!=site and parent.locator('option').count()==1
                            page.once('dialog',lambda d:d.accept())
                            page.keyboard.press('Escape')
                            expect(page.locator('dialog[open]')).to_have_count(0)
                    if role in ('scanner','organizer','agency','platform','analyst'):
                        page.set_viewport_size({'width':390,'height':900})
                        if page.evaluate('document.documentElement.scrollWidth>innerWidth+1'):
                            errors.append(('overflow',key))
                        if out and key=='settings' and role in ('scanner','organizer'):
                            page.screenshot(path=Path(out)/(role+'.jpg'),quality=90)
                        page.set_viewport_size({'width':1440,'height':950})
                if 'certificates' in keys:
                    nav.locator('[data-tab=certificates]').click()
                    page.wait_for_timeout(350)
                    assert '/certificates' in page.url or 'tab=certificates' in page.url
            except Exception as exc:
                errors.append(str(exc)[:285])
            finally:
                page.context.close()
                print(role,len(matrix.get(role,[])),errors,flush=True)
                if errors:
                    failures.append((role,errors))
        browser.close()
        if out:
            (Path(out)/'roles.json').write_text(json.dumps(matrix,indent=2))
        assert not failures,failures


def workspaces():
    """Each link offered by the membership directory must resolve for that member."""
    from uuid import uuid4
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, _), sync_playwright() as pw:
        tmp=Path(folder)
        accounts=json.loads((tmp/'accounts.json').read_text())
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        def login(role):
            page=browser.new_page(locale='ar-YE',service_workers='block',viewport={'width':390,'height':900})
            page.set_default_timeout(6000)
            auth=page.request.post(base+'/api/auth/login',data=next(a for a in accounts if a['role']==role))
            assert auth.ok
            return page,{'Origin':base,'X-CSRF':auth.json()['csrf']}
        owner,headers=login('organizer')
        member,other=login('agency')
        path='/account/tenants'
        tid=owner.request.post(base+'/api'+path,headers=headers,data={'name':'فريق التنظيم','request_key':uuid4().hex}).json()['id']
        home=path+'/'+tid
        token=owner.request.post(base+'/api'+home+'/invitations',headers=headers).json()['token']
        assert member.request.post(base+'/api'+path+'/invitations/accept',headers=other,data={'token':token}).ok
        failures=[]
        for role,page in [('member',member),('owner',owner)]:
            page.on('pageerror',lambda e:failures.append(str(e)))
            page.goto(base+home)
            expect(page.locator('.workspace-group').first).to_be_visible()
            links=page.locator('.workspace-group a').evaluate_all('els=>els.map(el=>el.pathname)')
            assert (home+'/audit' in links)==(role=='owner')
            assert (home+'/service-settings' in links)==(role=='owner')
            assert len(set(links))==len(links)
            for href in links:
                if os.getenv('PX_WORKSPACE_TOOL') and not href.endswith('/'+os.environ['PX_WORKSPACE_TOOL']):
                    continue
                page.goto(base+href)
                try:
                    expect(page.locator('main a[href="'+home+'"]').first).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),'overflow'
                except Exception as e:
                    failures.append((role,href.split('/')[-1],str(e)[:70],page.locator('main').inner_text()[:60]))
            print(role,len(links),failures,flush=True)
        member.goto(base+home+'/audit')
        expect(member.locator('main [role=alert]')).to_be_visible()
        expect(member.locator('main a[href="/account/tenants"]')).to_be_visible()
        browser.close()
        assert not failures,failures


def changes_during_use():
    from sqlalchemy import update
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, _), sync_playwright() as pw:
        tmp=Path(folder)
        seed(tmp)
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        def session(role):
            page=browser.new_page(locale='ar-YE',service_workers='block')
            page.set_default_timeout(6500)
            uid='matrix-'+role
            page.context.add_cookies([dict(name='px_session',value=uid,url=base)])
            return page
        manager=session('event_manager')
        manager.goto(base+'/admin?site=event-demo&tab=users')
        expect(manager.locator('.report-list .record-line').first).to_be_visible()
        expect(manager.get_by_role('button',name='إعادة تعيين كلمة المرور')).to_have_count(0)
        expect(manager.get_by_role('button',name='إيقاف',exact=True)).to_have_count(0)
        endpoint=base+'/api/admin/sites/event-demo/users/'
        assert manager.request.patch(endpoint+'matrix-analyst',data={'active':False},
            headers={'Origin':base,'X-CSRF':'matrix-event_manager'}).status==403
        organizer=browser.new_page()
        account=next(a for a in json.loads((tmp/'accounts.json').read_text()) if a['role']=='organizer')
        auth=organizer.request.post(base+'/api/auth/login',data=account).json()
        headers={'Origin':base,'X-CSRF':auth['csrf']}
        uid=organizer.request.get(base+'/api/auth/me').json()['user']['id']
        assert organizer.request.patch(endpoint+uid,data={'active':False},headers=headers).status==409
        for active in (False,True):
            assert organizer.request.patch(endpoint+'matrix-analyst',data={'active':active},headers=headers).ok
        print('PASS scoped account actions and self protection',flush=True)

        page=session('scanner')
        page.goto(base+'/admin?site=event-demo&tab=settings')
        def switch(route):
            response=route.fetch()
            page.locator('#admin-nav [data-tab=settings]').click()
            route.fulfill(response=response)
        page.route('**/events/event-demo/guests',switch,times=1)
        page.locator('#admin-nav [data-tab=guests]').click()
        expect(page.locator('.role-summary')).to_be_visible()
        expect(page.locator('.admission-live')).to_have_count(0)
        page.route('**/events/event-demo/guests',lambda r:r.fulfill(status=503,json={'detail':'unavailable'}),times=1)
        page.locator('#admin-nav [data-tab=guests]').click()
        page.get_by_role('button',name='إعادة المحاولة',exact=True).click()
        expect(page.locator('.admission-live')).to_be_visible()
        engine=create_engine('sqlite:///'+str(tmp/'http.sqlite'))
        with engine.begin() as tx:
            tx.execute(update(assignments).where(assignments.c.id=='matrix-scanner').values(status='suspended'))
        engine.dispose()
        expect(page.locator('.admin-main [role=alert]')).to_contain_text('صلاحية الوصول',timeout=15000)
        expect(page.locator('.admission-live')).to_have_count(0)
        expect(page.locator('.guest-admin-grid')).to_have_count(0)
        print('PASS late response, temporary failure recovery and revoked access',flush=True)
        browser.close()


if __name__=='__main__':
    run()
    workspaces()
    changes_during_use()
