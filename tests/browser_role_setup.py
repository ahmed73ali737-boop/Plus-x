"""Committee role picker, shift status and review workflow on disposable data."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from app.domain.authorization import EVENT_ROLE_PERMISSIONS
from browser_role_matrix import seed
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, _), sync_playwright() as pw:
        seed(Path(folder))
        accounts=json.loads((Path(folder)/'accounts.json').read_text())
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page=browser.new_page(base_url=base,locale='ar-YE',service_workers='block',viewport={'width':390,'height':910})
        page.set_default_timeout(6500)
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        assert page.request.post('/api/auth/login',data=next(a for a in accounts if a['role']=='organizer')).ok
        url='/api/admin/events/event-demo/committee'
        data=page.request.get(url).json()
        assert data['role_permissions']=={role:sorted(grants) for role,grants in EVENT_ROLE_PERMISSIONS.items()}
        page.goto('/admin?site=event-demo&tab=committee')
        row=page.locator('.committee-admin tbody tr').filter(has_text='matrix-scanner')
        row.get_by_text('تعديل التكليف').click()
        expect(page.locator('.committee-preview .tag')).to_have_count(2)
        page.get_by_label('بداية المناوبة — اختياري').fill('2098-01-01T12:00')
        page.get_by_text('حفظ التكليف',exact=True).click()
        expect(row).to_contain_text('مناوبة قادمة')
        page.get_by_text('إضافة عضو إلى اللجنة',exact=True).click()
        dialog=page.locator('dialog[open]')
        detail=dialog.locator('.committee-preview')
        picker=dialog.get_by_label('دور العضو',exact=True)
        for role,grants in EVENT_ROLE_PERMISSIONS.items():
            picker.select_option(role)
            expect(detail.locator('.tag')).to_have_count(len(grants))
            assert ('تصدير بيانات الزوار' in detail.inner_text())==('guests.export' in grants)
        dialog.get_by_role('button',name='مسح البطاقات',exact=True).click()
        expect(picker).to_have_value('scanner')
        expect(detail).to_contain_text('تأكيد الدخول والخروج')
        expect(detail).not_to_contain_text('تسجيل الزوار')
        assert dialog.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        if out:=os.getenv('PX_QA_OUTPUT'):
            page.set_viewport_size({'width':1280,'height':1030})
            page.screenshot(path=Path(out)/'roles9.png')
        dialog.get_by_label('رقم هاتف العضو').fill('777118977')
        dialog.locator('input[type=checkbox]').check()
        dialog.get_by_label('اسم العضو الجديد').fill('عضو اختبار')
        with page.expect_response(lambda r:r.url.endswith(url) and r.request.method=='POST') as submit:
            dialog.get_by_text('حفظ التكليف',exact=True).click()
        assert submit.value.ok and submit.value.request.post_data_json['role']=='scanner'
        expect(dialog).to_contain_text('بانتظار موافقة المشرف')
        assert len(page.request.get(url).json()['assignments'])==len(data['assignments'])
        assert not errors,errors
        browser.close()
        print('PASS six role templates, permission details, future shift, pending review and mobile dialog')


if __name__=='__main__':
    run()
