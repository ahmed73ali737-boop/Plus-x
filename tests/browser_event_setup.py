"""Guided preparation against disposable local HTTP data, including a second session."""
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
        accounts = json.loads((Path(tmp)/'accounts.json').read_text())
        admin = next(a for a in accounts if a['role']=='platform')
        errors=[]
        def login():
            p=browser.new_page(base_url=base,locale='ar-YE',service_workers='block',viewport={'width':1440,'height':980})
            p.set_default_timeout(6500)
            p.on('pageerror',lambda e:errors.append(str(e)))
            assert p.request.post('/api/auth/login',data=admin).ok
            return p
        page=login()
        def click(name):
            page.get_by_role('button',name=name,exact=True).click()
        def capture(name):
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
            if out:=os.getenv('PX_QA_OUTPUT'):
                page.screenshot(path=Path(out)/(name+'.png'),full_page=True)
        page.goto('/admin?site=event-demo&tab=overview')
        click('إنشاء فعالية أو صفحة جهة')
        page.get_by_label('نوع المساحة',exact=True).select_option('event')
        page.get_by_label('الاسم',exact=True).fill('ملتقى آفاق المعرفة')
        page.get_by_label('رمز الرابط بالإنجليزية').fill('eventna-qa')
        click('إنشاء')
        panel=page.locator('.setup-panel')
        expect(panel).to_be_visible()
        site=next(x['id'] for x in page.request.get('/api/admin/sites').json()['sites'] if x['slug']=='eventna-qa')
        endpoint='/api/admin/sites/'+site
        def fetch():
            return page.request.get(endpoint).json()
        first=fetch()
        assert first['published_version']==0
        page.get_by_label('مكان الفعالية').fill('صنعاء · قاعة الأندلس')
        page.get_by_label('بداية الفعالية').fill('2030-05-01T09:00')
        end=page.get_by_label('نهاية الفعالية')
        end.fill('2030-04-30T12:00')
        click('حفظ ومتابعة')
        assert not end.evaluate('x=>x.validity.valid') and fetch()['draft_rev']==first['draft_rev']
        end.fill('2030-05-01T16:00')
        capture('setup9')
        page.set_viewport_size({'width':390,'height':915})
        capture('setup9-mobile')
        click('حفظ ومتابعة')
        expect(panel.locator('h2')).to_have_text('التسجيل')
        saved=fetch()
        assert saved['draft']['location']=='صنعاء · قاعة الأندلس' and saved['published_version']==0
        assert first['draft']['sections']==saved['draft']['sections']
        page.reload()
        expect(panel.locator('h2')).to_have_text('التسجيل')
        click('التالي')
        expect(panel.locator('h2')).to_have_text('الفريق')
        click('إدارة اللجنة')
        expect(page.locator('.committee-admin')).to_be_visible()
        click('العودة إلى إعداد الفعالية')
        expect(panel.locator('h2')).to_have_text('الفريق')
        click('التالي')
        expect(panel.locator('.setup-state')).to_contain_text('طرفيات')
        click('التالي')
        expect(panel.locator('h2')).to_have_text('المراجعة')
        expect(panel.locator('.setup-state')).to_have_count(3)
        expect(panel).to_contain_text('تكليفات سارية')
        expect(panel).to_contain_text('طرفيات مشغّل')
        expect(panel).to_contain_text('سياسة الدعوات غير مفعّلة')
        page.set_viewport_size({'width':1440,'height':980})
        capture('review9')
        expect(panel.locator('.needs-review')).to_have_count(2)
        click('مراجعة البوابات')
        expect(panel.locator('h2')).to_have_text('البوابات')
        page.route('**/admission-policy',lambda r:r.fulfill(status=503,json={}),times=1)
        click('التالي')
        click('إعادة الفحص')
        expect(panel).to_contain_text('سياسة الدعوات غير مفعّلة')
        click('معاينة المسودة')
        expect(page.locator('iframe.preview-frame')).to_be_visible()
        click('العودة إلى إعداد الفعالية')
        expect(panel.locator('h2')).to_have_text('المراجعة')
        page.once('dialog',lambda d:d.dismiss())
        click('نشر المسودة')
        assert fetch()['published_version']==0
        page.once('dialog',lambda d:d.accept())
        click('نشر المسودة')
        expect(panel.locator('.setup-version')).to_contain_text('آخر إصدار منشور 1')
        assert page.request.get('/api/public/site/eventna-qa').json()['config']['location']==saved['draft']['location']
        second=login()
        second.goto('/admin?site='+site+'&tab=setup')
        expect(second.get_by_label('مكان الفعالية')).to_have_value(saved['draft']['location'])
        second.get_by_label('مكان الفعالية').fill('تعديل متزامن')
        page.goto('/admin?site='+site+'&tab=setup')
        page.locator('.setup-step').first.click()
        page.get_by_label('مكان الفعالية').fill('الموقع المعدّل')
        click('حفظ ومتابعة')
        expect(panel.locator('h2')).to_have_text('التسجيل')
        second.get_by_role('button',name='حفظ ومتابعة').click()
        expect(second.locator('.draft-status')).to_contain_text('تغيّرت المسودة')
        assert fetch()['draft']['location']=='الموقع المعدّل'
        page.goto('/admin?site='+site+'&tab=settings')
        search=page.get_by_label('بحث في الإعدادات')
        search.fill('البوابات')
        expect(page.locator('.studio-shortcut:visible')).to_have_count(1)
        search.fill('zzz')
        expect(page.locator('.settings-search')).to_contain_text('لا توجد إعدادات')
        page.locator('.settings-search button').click()
        page.set_viewport_size({'width':1440,'height':980})
        capture('settings9')
        assert not errors,errors
        browser.close()
        print('PASS creation, dates, mobile, revision, team return, publish, two sessions and settings')


if __name__=='__main__':
    run()
