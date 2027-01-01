"""Role-safe server diagnostics, offline statuses, draft and shared terminal privacy."""
import json
import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit
from ops.prepare_development_web import prepare
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def check_mount(page, base, tmp):
    """Serve the real transformed browser assets and emulate prefix stripping locally."""
    web = tmp/'mounted'
    web.mkdir()
    for source in Path('web').rglob('*'):
        if source.is_file() and source.suffix in {'.mjs','.js','.html','.css','.webmanifest'}:
            dest=web/source.relative_to('web')
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,dest)
    prepare(web)
    missed=[]
    def proxy(route):
        url=urlsplit(route.request.url)
        if not url.path.startswith('/plusx/'):
            missed.append(url.path)
            return route.abort()
        path=url.path[len('/plusx'):]
        if route.request.resource_type=='document':
            return route.fulfill(path=web/'index.html',content_type='text/html')
        if path.startswith('/assets/'):
            local=(web/path[len('/assets/'):]).resolve()
            if local.is_relative_to(web.resolve()) and local.is_file():
                return route.fulfill(path=local)
        if path=='/api/admin/runtime-settings':
            response=route.fetch(url=base+path)
            return route.fulfill(response=response,json={**response.json(),'public_base':base+'/plusx'})
        route.continue_(url=base+path+('?' + url.query if url.query else ''))
    page.route('**/*',proxy)
    for name,selector in (('help','.faq-main'),('plans','.published-plans-main'),
                          ('admin?site=event-demo&tab=runtime','.runtime-grid')):
        page.goto('/plusx/'+name)
        expect(page.locator(selector)).to_be_visible()
    expect(page.locator('.runtime-grid article').last.locator('.pass')).to_be_visible()
    page.goto('/plusx/?kiosk=1',wait_until='networkidle')
    expect(page.locator('.app-tools')).to_have_count(0)
    assert not missed,missed[:10]


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        accounts = json.loads((Path(folder)/'accounts.json').read_text())
        api = '/api/admin/runtime-settings'
        assert staff.get(api).status_code == 401
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        for role in ('organizer','platform'):
            page = browser.new_context(base_url=base, locale='ar-YE', service_workers='block',
                                    viewport={'width':1440,'height':1000}).new_page()
            errors = []
            page.on('pageerror',lambda exc:errors.append(str(exc)))
            assert page.request.post('/api/auth/login',data=next(a for a in accounts if a['role']==role)).ok
            response = page.request.get(api)
            page.goto('/admin?site=event-demo&tab=runtime')
            expect(page.locator('#admin-nav')).to_be_visible()
            if role=='organizer':
                assert response.status==403
                expect(page.locator('[data-tab=runtime]')).to_have_count(0)
                expect(page.locator('.runtime-grid')).to_have_count(0)
                page.context.close()
                continue
            assert response.ok and 'no-store' in response.headers['cache-control']
            assert set(response.json())=={'environment','public_base','public_site','demo',
                                          'idle_seconds','workers','postgres_required'}
            assert response.json()['public_base']==base
            cards=page.locator('.runtime-grid')
            expect(cards).to_contain_text('جاهزة للطلبات')
            expect(cards).to_contain_text('sqlite')
            expect(cards).to_contain_text('متطابقة')
            field=page.get_by_label('نطاق الخادم')
            save=page.get_by_role('button',name='تنزيل مسودة الإعدادات')
            for invalid in ('127.0.0.1','https://host.test','host.test/path','a.test;TOKEN=bad'):
                field.fill(invalid)
                expect(save).to_be_disabled()
            field.fill('event.example.org')
            workers=page.get_by_label('عدد العمّال')
            workers.fill('1')
            expect(save).to_be_disabled()
            workers.fill('3')
            with page.expect_download() as dl:
                save.click()
            assert dl.value.path().read_text().splitlines()==['DOMAIN=event.example.org','WEB_WORKERS=3',
                'SESSION_IDLE_SECONDS='+str(response.json()['idle_seconds'])]
            assert page.request.get(api).json()==response.json()
            for width in (1440,390):
                page.set_viewport_size({'width':width,'height':960})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                if os.getenv('PX_QA_OUTPUT'):
                    page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/f'runtime-{width}.png',full_page=True)
            page.route('**/api/health/ready',lambda r:r.fulfill(status=503, json={'status':'not_ready'}))
            page.get_by_role('button',name='تحديث الحالة').click()
            expect(cards).to_contain_text('تعذّر تأكيد الجاهزية')
            expect(field).to_have_value('event.example.org')
            page.goto('/admin?site=event-demo&tab=overview')
            expect(page.locator('.admission-live')).to_have_attribute('data-state','current')
            expect(page.locator('.admission-live .kpi')).to_have_count(4)
            expect(page.locator('.mini code')).to_have_text(base+'/e/demo?source=qr')
            # Observe only requests initiated by the terminal, not the Studio inbox.
            page = page.context.new_page()
            page.on("pageerror",lambda exc:errors.append(str(exc)))
            calls=[]
            page.on('request',lambda req:calls.append((req.frame.url,req.url)) if '/api/account/notifications' in req.url else None)
            for path in ('/live/demo','/e/demo/scan','/e/demo/guest','/?kiosk=1'):
                page.goto(path,wait_until='networkidle')
                expect(page.get_by_role('button',name='المظهر والإشعارات')).to_have_count(0)
            assert not calls and not errors,(calls,errors)
            check_mount(page,base,Path(folder))
            assert not errors,errors
            page.context.close()
        browser.close()
        print('PASS runtime roles, health degradation, draft, mobile layout, canonical URL and shared terminals')


if __name__=='__main__':
    run()
