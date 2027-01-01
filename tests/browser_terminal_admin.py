"""Real local device queue warnings, checkpoint scoping and terminal retirement."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        account = next(a for a in json.loads((Path(folder)/'accounts.json').read_text()) if a['role']=='platform')
        session = staff.post('/api/auth/login',json=account).raise_for_status().json()
        staff.headers.update({'X-CSRF':session['csrf'],'Origin':base})
        path='/api/admin/sites/event-demo/devices'
        name='بوابة المدخل الشرقي'
        terminal=staff.post(path,json={'name':name,'device_type':'operator'}).raise_for_status().json()

        def heartbeat(n):
            staff.post('/api/device/heartbeat',headers={'X-PulseX-Device-Token':terminal['device_token']},
                       json={'pending_count':n,'app_version':'1.0.1'}).raise_for_status()

        heartbeat(2)
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page=browser.new_page(base_url=base,locale='ar-YE',service_workers='block',viewport={'width':1440,'height':1050})
        page.set_default_timeout(6500)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        assert page.request.post('/api/auth/login',data=account).ok
        page.goto('/admin?site=event-demo&tab=devices')
        card=page.locator('.card.mini').filter(has=page.get_by_text(name,exact=True))
        expect(card).to_contain_text('المعلّقة حسب آخر اتصال · 2')
        if os.getenv('PX_QA_OUTPUT'):
            page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/'terminal10.png')
        page.set_viewport_size({'width':390,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        status=card.get_by_label('الحالة',exact=True)
        save=card.get_by_role('button',name='حفظ الحالة')
        status.select_option('disabled')
        heartbeat(3)
        notices=[]
        def reject(dialog):
            notices.append(dialog.message)
            dialog.dismiss()
        page.once('dialog',reject)
        save.click()
        expect(save).to_be_enabled()
        assert len(notices)==1 and '3' in notices[0],notices
        def record():
            return next(d for d in staff.get(path).json()['devices'] if d['id']==terminal['id'])
        assert record()['status']=='active'
        status.select_option('active')
        card.get_by_label('نطاق نقاط الوصول').select_option('selected')
        save.click()
        expect(page.locator('#toasts')).to_contain_text('اختر نقطة وصول')
        card.get_by_role('checkbox',name='البوابة الرئيسية · main').check()
        start=card.get_by_label('بداية الصلاحية')
        end=card.get_by_label('نهاية الصلاحية')
        start.fill('2031-01-01T11:00')
        end.fill('2031-01-01T10:00')
        save.click()
        expect(page.locator('#toasts')).to_contain_text('بعد بدايتها')
        start.fill('')
        end.fill('')
        with page.expect_response(lambda r:r.request.method=='PATCH') as changed:
            save.click()
        assert changed.value.ok and record()['metadata_json']['checkpoints']==['main']
        expect(card).to_contain_text('المعلّقة حسب آخر اتصال · 3')
        status.select_option('retired')
        page.once('dialog',lambda d:d.accept())
        with page.expect_response(lambda r:r.request.method=='PATCH') as retired:
            save.click()
        assert retired.value.ok and record()['status']=='retired'
        expect(card).to_contain_text('مسحوب نهائيًا')
        expect(card.get_by_role('button',name='حفظ الحالة')).to_have_count(0)
        assert not errors,errors
        browser.close()
        print('PASS pending count refresh and cancellation, scoped checkpoint and shift validation, irreversible retirement')


if __name__=='__main__':
    run()
