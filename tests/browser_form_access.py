"""Keyboard-only setup, native inline validation and focus restoration on local HTTP."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, _), sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page=browser.new_page(base_url=base,locale='ar-YE',service_workers='block',viewport={'width':1440,'height':1080})
        page.set_default_timeout(6500)
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        accounts=json.loads((Path(tmp)/'accounts.json').read_text())
        assert page.request.post('/api/auth/login',data=next(a for a in accounts if a['role']=='platform')).ok
        page.goto('/admin?site=event-demo&tab=overview')
        trigger=page.get_by_role('button',name='إنشاء فعالية أو صفحة جهة',exact=True)
        trigger.press('Enter')
        expect(page.get_by_label('نوع المساحة',exact=True)).to_be_focused()
        page.keyboard.press('Escape')
        expect(trigger).to_be_focused()
        page.goto('/admin?site=event-demo&tab=setup')
        steps=page.locator('.setup-step')
        steps.first.press('ArrowLeft')
        expect(steps.nth(1)).to_be_focused()
        page.keyboard.press('End')
        expect(steps.last).to_be_focused()
        page.keyboard.press('Home')
        expect(steps.first).to_be_focused()
        page.keyboard.press('ArrowLeft')
        page.keyboard.press('Enter')
        expect(page.locator('.setup-panel')).to_be_focused()
        expect(steps.nth(1)).to_have_attribute('aria-current','step')
        steps.first.press('Enter')
        title=page.get_by_label('اسم الفعالية',exact=True)
        place=page.get_by_label('مكان الفعالية',exact=True)
        start=page.get_by_label('بداية الفعالية',exact=True)
        end=page.get_by_label('نهاية الفعالية',exact=True)
        title.fill('ملتقى آفاق المعرفة')
        place.fill('')
        start.fill('2031-04-21T12:00')
        end.fill('2031-04-21T10:00')
        page.get_by_role('button',name='حفظ ومتابعة').press('Enter')
        expect(place).to_be_focused()
        summary=page.locator('.setup-errors')
        expect(summary.get_by_role('button')).to_have_count(2)
        expect(page.locator('.setup-basics .field-error')).to_have_count(2)
        assert end.get_attribute('aria-errormessage') in end.get_attribute('aria-describedby').split()
        summary.get_by_role('button',name='نهاية الفعالية').press('Enter')
        expect(end).to_be_focused()
        if out:=os.getenv('PX_QA_OUTPUT'):
            page.screenshot(path=Path(out)/'forms10.png',full_page=True)
        page.set_viewport_size({'width':390,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        start.fill('2031-04-21T08:00')
        expect(summary.get_by_role('button')).to_have_count(1)
        assert not end.get_attribute('aria-invalid') and not end.get_attribute('aria-describedby')
        place.fill('قاعة اللقاء')
        expect(summary).to_be_hidden()
        expect(page.locator('.setup-basics .field-error')).to_have_count(0)
        page.get_by_role('button',name='حفظ ومتابعة').press('Enter')
        expect(page.locator('.setup-panel h2')).to_have_text('التسجيل')
        assert not errors,errors
        browser.close()
        print('PASS keyboard setup, modal return, RTL arrows, linked errors, corrected dates and saving at 390px')


if __name__=='__main__':
    run()
