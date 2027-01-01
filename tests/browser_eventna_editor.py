"""Real browser checks with an isolated seeded SQLite database."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page = browser.new_page(locale='ar-YE', service_workers='block')
        page.set_default_timeout(6000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))

        def inspect(name):
            for width in (1440, 1280, 1191, 1024, 768, 390, 320):
                page.set_viewport_size({'width': width, 'height': 950})
                page.evaluate("scrollTo({top:0,behavior:'instant'})")
                if name == 'directory':
                    page.get_by_role('searchbox', name='ابحث عن فعالية').evaluate(
                        "el=>scrollBy({top:el.getBoundingClientRect().top-170,behavior:'instant'})")
                page.evaluate('document.fonts.ready')
                diff = page.evaluate('document.documentElement.scrollWidth-innerWidth')
                assert diff <= 1, (name, width, diff)
                if width in (1440, 390) and os.getenv('PX_QA_OUTPUT'):
                    page.screenshot(path=Path(os.environ['PX_QA_OUTPUT']) / f'{name}-{width}.jpg',
                                    animations='disabled', quality=91)
            page.set_viewport_size({'width': 1440, 'height': 950})
            print('PASS layout', name, flush=True)

        page.goto(base + '/')
        expect(page.locator('.event-card')).to_be_visible()
        inspect('home')
        user = next(a for a in json.loads((Path(tmp) / 'accounts.json').read_text()) if a['role']=='platform')
        auth = page.request.post(base + '/api/auth/login', data=user)
        assert auth.ok
        path = base + '/api/admin/sites/event-demo'
        def site():
            return page.request.get(path).json()

        page.goto(base + '/admin?site=event-demo&tab=overview')
        expect(page.locator('.studio-shortcuts')).to_be_visible()
        inspect('overview')
        def nav(name):
            page.locator('#admin-nav').get_by_role('button', name=name, exact=True).click()
        nav('الهوية والقالب')
        title = page.get_by_label('اسم المنصة / الفعالية / الجهة', exact=True)
        expect(title).to_be_visible()
        inspect('identity')
        previous = site()['draft']['title']
        title.fill('ملتقى الابتكار')
        page.get_by_label('المكان', exact=True).fill('قاعة النخيل')
        page.locator('.template-card').nth(1).click()
        expect(title).to_have_value('ملتقى الابتكار')
        expect(page.locator('.studio-publish')).to_be_disabled()
        page.once('dialog', lambda d: d.dismiss())
        nav('أقسام الصفحة')
        expect(title).to_have_value('ملتقى الابتكار')
        route = page.url
        page.once('dialog', lambda d: d.dismiss())
        page.go_back()
        expect(page).to_have_url(route)
        expect(title).to_have_value('ملتقى الابتكار')
        selector = page.get_by_label('مساحة العمل', exact=True)
        page.once('dialog', lambda d: d.dismiss())
        selector.select_option(index=0)
        expect(selector).to_have_value('event-demo')
        assert site()['draft']['title'] == previous
        page.get_by_role('button', name='حفظ الهوية والتصميم كمسودة').click()
        expect(page.locator('.draft-status')).to_contain_text('حُفظت')
        expect(page.locator('.studio-publish')).to_be_enabled()
        assert site()['draft']['title'] == 'ملتقى الابتكار'
        def published():
            return next(e for e in page.request.get(base + '/api/public/site/platform').json()['events']
                        if e['id'] == 'event-demo')
        assert published()['location'] != 'قاعة النخيل'
        assert page.request.post(path + '/publish', headers={'X-CSRF': auth.json()['csrf'], 'Origin': base},
                                 data={'draft_rev': site()['draft_rev']}).ok
        assert published()['location'] == 'قاعة النخيل'
        page.reload()
        nav('أقسام الصفحة')
        rows = page.locator('.section-edit')
        expect(rows.first).to_be_visible()
        expect(page.locator('#toasts .toast')).to_have_count(0, timeout=9000)
        inspect('sections')
        total = rows.count()
        rows.first.get_by_label('اسم القسم').fill('')
        page.get_by_role('searchbox', name='بحث في الأقسام').fill('تصفية')
        page.get_by_role('button', name='حفظ إعدادات الأقسام').click()
        expect(rows.first.get_by_label('اسم القسم')).to_be_focused()
        rows.first.get_by_label('اسم القسم').fill('محور الابتكار')
        query = page.get_by_role('searchbox', name='بحث في الأقسام')
        query.fill('غير موجود')
        expect(page.locator('.section-edit:visible')).to_have_count(0)
        page.get_by_role('button', name='حفظ إعدادات الأقسام').click()
        expect(page.locator('.draft-status')).to_contain_text('حُفظت')
        sections = site()['draft']['sections']
        assert sections[0]['title'] == 'محور الابتكار' and len(sections) == total
        query.fill('محور')
        expect(page.locator('.section-edit:visible')).to_have_count(1)
        concurrent = site()
        concurrent['draft']['title'] = 'نسخة أخرى'
        assert page.request.put(path, headers={'X-CSRF': auth.json()['csrf'], 'Origin': base},
                                data={'draft_rev': concurrent['draft_rev'], 'config': concurrent['draft']}).ok
        rows.first.get_by_label('اسم القسم').fill('تعديل محلي')
        page.get_by_role('button', name='حفظ إعدادات الأقسام').click()
        expect(page.locator('.draft-status')).to_contain_text('جلسة أخرى')
        expect(rows.first.get_by_label('اسم القسم')).to_have_value('تعديل محلي')
        assert site()['draft']['title'] == 'نسخة أخرى'
        page = browser.new_page(locale='ar-YE', service_workers='block')
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(base + '/')
        search = page.get_by_role('searchbox', name='ابحث عن فعالية')
        search.fill('قاعة النخيل')
        expect(page.locator('.event-card')).to_contain_text('قاعة النخيل')
        inspect('directory')
        page.context.grant_permissions(['clipboard-read','clipboard-write'])
        page.get_by_role('button', name='نسخ رابط الفعالية').click()
        assert page.evaluate('navigator.clipboard.readText()') == base + '/e/' + published()['slug']
        page.get_by_role('link', name='زيارة موقع الفعالية').click()
        expect(page).to_have_url(base + '/e/' + published()['slug'])
        expect(page.get_by_role('heading', name='ملتقى الابتكار').first).to_be_visible()
        assert not errors, errors
        browser.close()
        print('PASS template preserves edits, navigation, draft isolation, filtering and write conflict')


if __name__ == '__main__':
    run()
