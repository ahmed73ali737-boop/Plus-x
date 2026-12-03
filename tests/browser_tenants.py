"""Native Chromium exercise of tenant creation, signed-out invitation and removal."""
import json
import os
from pathlib import Path
import tempfile

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        with running_server(temp) as (base, _), sync_playwright() as pw:
            accounts = json.loads((temp/'accounts.json').read_text())
            browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE'),
                                         args=['--no-sandbox','--disable-dev-shm-usage'])
            try:
                admin = browser.new_context()
                recipient = browser.new_context(viewport={'width':390,'height':844})
                assert admin.request.post(base+'/api/auth/login',data=accounts[0]).ok
                page = admin.new_page()
                page.goto(base+'/account')
                page.get_by_role('link',name='مساحات العمل',exact=True).click()
                page.get_by_label('اسم المساحة',exact=True).fill('Tenant browser')
                page.get_by_role('button',name='إنشاء مساحة',exact=True).click()
                expect(page.get_by_role('heading',name='Tenant browser')).to_be_visible()
                detail_url = page.url
                page.get_by_role('button',name='إنشاء رابط دعوة',exact=True).click()
                link = page.get_by_label('رابط الدعوة الخاص',exact=True).input_value()
                expect(page.get_by_role('dialog')).to_be_visible()
                join = recipient.new_page()
                join.goto(link)
                expect(join.get_by_role('link',name='تسجيل الدخول',exact=True)).to_be_visible()
                assert '#' not in join.url
                with join.expect_popup() as popup:
                    join.get_by_role('link',name='تسجيل الدخول',exact=True).click()
                login = popup.value
                login.get_by_label('رقم الهاتف',exact=True).fill(accounts[1]['email'])
                login.get_by_label('كلمة المرور',exact=True).fill(accounts[1]['password'])
                login.get_by_role('button',name='تسجيل الدخول',exact=True).click()
                login.locator('#admin-nav').wait_for()
                login.close()
                join.get_by_role('button',name='متابعة بعد تسجيل الدخول',exact=True).click()
                expect(join.get_by_text('Tenant browser',exact=True)).to_be_visible()
                join.get_by_role('button',name='قبول الدعوة والانضمام',exact=True).click()
                expect(join.get_by_role('heading',name='عضويتي')).to_be_visible()
                assert join.url == detail_url
                assert join.get_by_role('button',name='إنشاء رابط دعوة').count()==0
                page.reload()
                page.once('dialog',lambda dialog:dialog.accept())
                page.get_by_role('button',name='إزالة العضو',exact=True).click()
                expect(page.get_by_role('button',name='إزالة العضو')).to_have_count(0)
                join.reload()
                expect(join.get_by_role('alert')).to_contain_text('هذه المساحة غير متاحة لحسابك.')
                print('PASS Chromium tenant directory, create, single-use invitation, explicit acceptance following sign-in, removal and access denial')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
