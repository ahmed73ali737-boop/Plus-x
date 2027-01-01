"""Focused two-device acceptance using isolated local accounts and Chromium."""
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
        admin = next(a for a in json.loads((Path(tmp)/'accounts.json').read_text()) if a['role']=='platform')
        errors = []
        def device(width):
            page = browser.new_page(locale='ar-YE', viewport={'width':width,'height':900}, service_workers='block')
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.set_default_timeout(8500)
            assert page.request.post(base+'/api/auth/login',data=admin).ok
            page.goto(base+'/admin?site=event-demo&tab=overview')
            expect(page.locator('.studio-shortcuts')).to_be_visible()
            return page

        def capture(page, name):
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            if os.getenv('PX_QA_OUTPUT'):
                page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/(name+'.jpg'),quality=90)

        def click(page,name):
            page.get_by_role('button',name=name,exact=True).first.click()

        def nav(page,name):
            click(page.locator('#admin-nav'),name)

        desktop,phone=device(1440),device(390)
        for page in (desktop,phone):
            click(page,'تقرير مخصّص')
            expect(page.locator('.report-builder [role=status]')).to_contain_text('المزامنة')
        desktop.get_by_label('اسم القالب',exact=True).fill('ملخص النشاط')
        desktop.locator('.report-columns input').last.uncheck()
        click(desktop,'حفظ القالب')
        expect(desktop.locator('.report-builder [role=status]')).to_contain_text('حُفظ')
        capture(desktop,'reports')
        phone.get_by_label('اسم القالب',exact=True).fill('قالب الجوال')
        click(phone,'حفظ القالب')
        expect(phone.locator('.report-builder [role=status]')).to_contain_text('جهاز آخر')
        click(phone,'مزامنة القوالب')
        phone.get_by_label('قوالب هذا القسم').select_option(label='ملخص النشاط')
        expect(phone.locator('.report-columns input').last).not_to_be_checked()
        capture(phone,'report-mobile')
        with phone.expect_download() as dl:
            click(phone,'تنزيل CSV')
        content=dl.value.path().read_text(encoding='utf-8-sig')
        assert 'المؤشر' in content and 'القيمة' not in content
        print('PASS server templates, simultaneous edit protection, CSV',flush=True)
        for page in (desktop,phone):
            page.keyboard.press('Escape')
            nav(page,'الهوية والقالب')
            expect(page.locator('.draft-status')).to_be_visible()
        def title(page):
            return page.get_by_label('اسم المنصة / الفعالية / الجهة',exact=True)
        def save(value):
            title(desktop).fill(value)
            click(desktop,'حفظ الهوية والتصميم كمسودة')
            expect(desktop.locator('.draft-status')).to_contain_text('حُفظت')
        desktop.locator('.template-card').nth(1).click()
        save('نسخة الحاسوب')
        click(phone,'مزامنة المسودة')
        expect(title(phone)).to_have_value('نسخة الحاسوب')
        expect(phone.locator('.template-card').nth(1)).to_have_attribute('aria-pressed','true')
        title(phone).fill('نص محلي')
        save('تغيير ثان')
        click(phone,'مزامنة المسودة')
        expect(phone.locator('.draft-status')).to_contain_text('جلسة أخرى')
        expect(title(phone)).to_have_value('نص محلي')
        print('PASS draft sync, selected template and local edit retention',flush=True)
        nav(desktop,'النتائج والتقارير')
        expect(desktop.locator('.metrics-summary .kpi').first).to_be_visible()
        click(desktop,'تقرير مخصّص')
        expect(desktop.get_by_label('قوالب هذا القسم').locator('option')).to_have_count(1)
        assert not errors,errors
        print('PASS per-section scope')
        browser.close()


def operations():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        admin = browser.new_page(locale='ar-YE',viewport={'width':390,'height':900},service_workers='block')
        user = next(a for a in json.loads((Path(tmp)/'accounts.json').read_text()) if a['role']=='platform')
        assert admin.request.post(base+'/api/auth/login',data=user).ok
        admin.goto(base+'/admin?site=event-demo&tab=ratings')
        expect(admin.locator('.rating-editor')).to_be_visible()
        admin.get_by_role('button',name='فعالية',exact=True).click()
        expect(admin.locator('.studio-publish')).to_be_disabled()
        admin.get_by_role('button',name='حفظ معايير التقييم').click()
        expect(admin.locator('.draft-status')).to_contain_text('حُفظت')
        for label in ['الحسابات','الأجهزة والطرفيات']:
            admin.locator('#admin-nav').get_by_role('button',name=label,exact=True).click()
            query=admin.get_by_label('بحث بالاسم',exact=True)
            query.fill('unmatched-000')
            expect(admin.locator('.report-list > :visible')).to_have_count(0)
            admin.locator('.section-filters').get_by_role('button',name='مسح التصفية').click()
            expect(query).to_have_value('')
            assert admin.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),label
        print('PASS ratings draft, account and device list controls')
        browser.close()


def event_reports():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, _), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        user = next(a for a in json.loads((Path(tmp)/'accounts.json').read_text()) if a['role']=='platform')
        page = browser.new_page(locale='ar-YE',viewport={'width':1440,'height':950},service_workers='block')
        page.set_default_timeout(8000)
        errors=[]
        page.on('pageerror', lambda e: errors.append(str(e)))
        assert page.request.post(base+'/api/auth/login',data=user).ok
        page.goto(base+'/admin?site=event-demo&tab=sections')
        query=page.get_by_role('searchbox',name='بحث في الأقسام')
        section=page.locator('.section-edit').first.get_by_label('اسم القسم').input_value()
        query.fill(section)
        page.locator('.report-open').click()
        expect(page.locator('.report-builder tbody tr')).to_have_count(page.locator('.section-edit:visible').count())
        page.get_by_label('ترتيب العمود الأول').select_option('desc')
        page.get_by_label('مصدر التقرير').select_option('overview')
        expect(page.locator('.report-builder tbody tr')).to_have_count(1)
        page.keyboard.press('Escape')
        nav=page.locator('#admin-nav')
        nav.get_by_role('button',name='النتائج والتقارير',exact=True).click()
        expect(page.locator('.metrics-summary .kpi').first).to_be_visible()
        page.locator('.report-open').click()
        expect(page.locator('.report-builder [role=status]')).to_contain_text('المزامنة')
        page.get_by_label('ترتيب العمود الأول').select_option('asc')
        page.get_by_label('تصفية النتائج').fill('جلسات تصفح الصفحات')
        expect(page.locator('.report-builder tbody tr')).to_have_count(1)
        page.get_by_label('تصفية النتائج').fill('')
        page.get_by_label('اسم القالب',exact=True).fill('مؤشرات الفعالية')
        page.get_by_role('button',name='حفظ القالب',exact=True).click()
        expect(page.locator('.report-builder [role=status]')).to_contain_text('حُفظ')
        if os.getenv('PX_QA_OUTPUT'):
            for width,file in [(1440,'reports'),(390,'report-mobile')]:
                page.set_viewport_size({'width':width,'height':950})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/(file+'.jpg'),quality=90)
        page.once('dialog',lambda d:d.accept())
        page.get_by_role('button',name='حذف القالب',exact=True).click()
        expect(page.locator('.report-builder [role=status]')).to_contain_text('حُذف')
        page.keyboard.press('Escape')
        print('PASS event aggregate and filtered sections, ordering and template deletion',flush=True)
        nav.get_by_role('button',name='التصويت',exact=True).click()
        page.get_by_role('button',name='+ تصويت جديد').click()
        title=page.get_by_label('سؤال التصويت',exact=True)
        title.fill('نص غير محفوظ')
        page.once('dialog',lambda d:d.dismiss())
        page.keyboard.press('Escape')
        expect(title).to_have_value('نص غير محفوظ')
        page.once('dialog',lambda d:d.accept())
        page.keyboard.press('Escape')
        expect(title).to_have_count(0)
        other=browser.new_page()
        assert other.request.post(base+'/api/auth/login',data=user).ok
        page.goto(base+'/account')
        page.get_by_role('button',name='عرض وتحديث الجلسات').click()
        panel=page.locator('.session-panel')
        expect(panel).to_contain_text('الجلسات الأخرى المفتوحة: 1')
        page.once('dialog',lambda d:d.accept())
        panel.get_by_role('button',name='إنهاء جلساتي الأخرى').click()
        expect(panel).to_contain_text('الجلسات الأخرى المفتوحة: 0')
        assert other.request.get(base+'/api/auth/me').status==401
        assert page.request.get(base+'/api/auth/me').ok
        assert not errors,errors
        print('PASS poll discard confirmation, session count and isolated sign-out')
        browser.close()


if __name__ == '__main__':
    run()
    operations()
    event_reports()
