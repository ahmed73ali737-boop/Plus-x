"""Native browser support conversation on a disposable loopback server and SQLite."""
import os
import json
import tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server

ROOT=Path(__file__).resolve().parents[1]


def main():
    report={'status':'failed','checks':[]}
    output=ROOT/'qa/tenant-support-browser.json'
    output.parent.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='px-support-browser-') as folder:
            with running_server(Path(folder)) as (base,_), sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
                report['chromium']=browser.version
                accounts=json.loads((Path(folder)/'accounts.json').read_text())
                def signed(cred):
                    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                    login=ctx.request.post('/api/auth/login',data={'email':cred['email'],'password':cred['password']})
                    assert login.ok
                    return ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}
                owner,owner_auth=signed(accounts[1])
                visitor,visitor_auth=signed(accounts[2])
                def membership(ctx,headers):
                    issued=owner.request.post(path+'/invitations',data={},headers=owner_auth)
                    assert issued.ok
                    response=ctx.request.post('/api/account/tenants/invitations/accept',headers=headers,data={'token':issued.json()['token']})
                    assert response.ok
                created=owner.request.post('/api/account/tenants',headers=owner_auth,data={'name':'فريق الاختبار','request_key':uuid4().hex})
                assert created.ok
                path='/api/account/tenants/'+created.json()['id']
                url='/account/tenants/'+created.json()['id']+'/support'
                membership(visitor,visitor_auth)
                page=visitor.new_page()
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(url)
                expect(page.get_by_role('heading',name='الدعم والمتابعة · فريق الاختبار')).to_be_visible()
                expect(page.get_by_text('بلاغ فقد البطاقتين دون رمز سحب',exact=True)).to_have_count(0)
                def fill():
                    page.get_by_label('نوع التذكرة').select_option('complaint')
                    page.get_by_label('موضوع التذكرة').fill('تذكرة المتابعة')
                    page.get_by_label('تفاصيل التذكرة').fill('رسالة الزائر الخاصة')
                fill()
                # Commit via real HTTP and drop just the acknowledgement at the browser.
                def lose_ack(route):
                    if route.request.method!='POST':
                        route.continue_()
                        return
                    assert route.fetch().ok
                    route.abort('failed')
                page.route('**'+path+'/support',lose_ack)
                page.get_by_role('button',name='فتح تذكرة').click()
                expect(page.locator('form').filter(has=page.get_by_role('button',name='فتح تذكرة')).locator('[role=status]')).not_to_be_empty()
                page.unroute('**'+path+'/support',lose_ack)
                page.reload()
                fill()
                page.get_by_role('button',name='فتح تذكرة').click()
                expect(page.get_by_text('رسالة الزائر الخاصة',exact=True)).to_be_visible()
                assert len(owner.request.get(path+'/support').json()['tickets'])==1
                report['checks'].append('lost_create_ack_then_page_reload_reuses_one_ticket')
                page.get_by_label('نص الرد').fill('إضافة الزائر')
                page.get_by_role('button',name='إرسال الرد').click()
                expect(page.get_by_text('إضافة الزائر',exact=True)).to_be_visible()
                expect(page.locator('ol[aria-label="رسائل التذكرة"] strong').last).to_have_text('أنت')
                assert page.get_by_role('button',name='حفظ الإسناد والحالة').count()==0
                report['checks'].append('requester_can_reply_without_triage_controls')
                admin=owner.new_page();admin.on('pageerror',lambda error:errors.append(str(error)))
                admin.goto(url);admin.get_by_role('button',name='تذكرة المتابعة').click()
                admin.get_by_label('أولوية التذكرة').select_option('urgent')
                admin.get_by_label('موعد المتابعة بتوقيت UTC').fill('2020-01-02T03:04')
                admin.get_by_role('button',name='حفظ الإسناد والحالة').click()
                expect(admin.get_by_text('متأخرة منذ',exact=False)).to_be_visible()
                admin.get_by_role('button',name='قائمة التذاكر').click()
                admin.get_by_label('تصفية حسب الأولوية').select_option('urgent')
                admin.get_by_label('تصفية حسب التأخر').select_option('true')
                admin.get_by_role('button',name='تطبيق التصفية').click()
                admin.get_by_role('button',name='تذكرة المتابعة').click()
                expect(admin.get_by_label('أولوية التذكرة')).to_have_value('urgent')
                report['checks'].append('owner_sets_deadline_priority_and_filters_overdue_ticket')
                admin.get_by_label('حالة التذكرة').select_option('closed')
                admin.get_by_role('button',name='حفظ الإسناد والحالة').click()
                expect(admin.get_by_text('المحادثة مغلقة. يمكن لمالك المساحة إعادة فتحها.',exact=True)).to_be_visible()
                page.get_by_role('button',name='تحديث المحادثة').click()
                expect(page.get_by_text('المحادثة مغلقة. يمكن لمالك المساحة إعادة فتحها.',exact=True)).to_be_visible()
                assert page.get_by_label('نص الرد').count()==0
                assert admin.get_by_role('button',name='إرسال التقييم').count()==0
                page.get_by_label('درجة تقييم الخدمة').select_option('5')
                page.get_by_label('تعليق التقييم (اختياري)').fill('خدمة ممتازة <script>bad()</script>')
                page.route('**/rating',lose_ack)
                page.get_by_role('button',name='إرسال التقييم').click()
                expect(page.locator('form').filter(has=page.get_by_role('button',name='إرسال التقييم')).locator('[role=status]')).not_to_be_empty()
                page.unroute('**/rating',lose_ack)
                page.get_by_role('button',name='إرسال التقييم').click()
                expect(page.get_by_role('region',name='تقييم الخدمة المسجل')).to_contain_text('5 / 5')
                expect(page.get_by_text('خدمة ممتازة <script>bad()</script>',exact=True)).to_be_visible()
                assert page.get_by_role('button',name='إرسال التقييم').count()==0
                report['checks'].append('requester_rating_recovers_lost_ack_and_renders_comment_as_text')
                admin.get_by_label('حالة التذكرة').select_option('open')
                admin.get_by_role('button',name='حفظ الإسناد والحالة').click()
                expect(admin.get_by_label('نص الرد')).to_be_visible()
                page.get_by_role('button',name='تحديث المحادثة').click()
                expect(page.get_by_label('نص الرد')).to_be_visible()
                expect(page.get_by_role('region',name='تقييم الخدمة المسجل')).to_contain_text('5 / 5')
                report['checks'].append('owner_closes_and_reopens_with_visible_requester_state')
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                report['checks'].append('390px_mobile_no_horizontal_overflow')
                admin.goto(url)
                admin.get_by_text('بلاغ فقد البطاقتين دون رمز سحب',exact=True).click()
                admin.get_by_label('مرجع بلاغ الفقد',exact=True).fill('gl1-0000-0000-0000-0001-٠١')
                admin.get_by_label('أؤكد أن الطلب للمراجعة فقط ولا يثبت الهوية').check()
                admin.get_by_role('button',name='تسجيل البلاغ أو فتحه').click()
                expect(admin.get_by_text('مراجعة فقد فقط.',exact=False)).to_be_visible()
                expect(admin.get_by_role('heading',name='مراجعة فقد إثباتات الضيف',exact=False)).to_be_visible()
                assert admin.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                report['checks'].append('owner_only_guest_loss_no_access')
                assert not errors,errors
                report['checks'].append('no_uncaught_browser_errors')
                browser.close()
                report['status']='passed'
    finally:
        output.write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    main()
