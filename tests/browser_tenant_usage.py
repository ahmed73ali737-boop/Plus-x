"""Real mobile Chromium acceptance, deliberately not executed before integration."""
import os
import json,os,tempfile
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with tempfile.TemporaryDirectory(prefix='px-usage-browser-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            accounts=json.loads((Path(folder)/'accounts.json').read_text())
            sessions=[]
            for account in accounts[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                login=ctx.request.post('/api/auth/login',data=account);assert login.ok
                sessions.append((ctx,{'X-CSRF':login.json()['csrf'],'Origin':base}))
            (admin,auth),(owner,owner_auth)=sessions
            page=admin.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('/admin');page.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
            page.get_by_label('رمز الباقة',exact=True).fill('usage-browser')
            page.get_by_label('اسم الباقة',exact=True).fill('باقة الحصص')
            page.get_by_label('عملة السعر',exact=True).select_option('SAR')
            page.get_by_label('فترة السعر',exact=True).select_option('month')
            page.get_by_label('السعر بأصغر وحدة نقدية',exact=True).fill('0')
            page.get_by_role('checkbox',name='تفعيل حصص الاستخدام لهذا الإصدار',exact=True).check()
            page.get_by_label('رسائل الشات',exact=True).fill('1')
            page.get_by_label('مهام التصدير الخلفية',exact=True).fill('1')
            page.get_by_label('التخزين المحتفظ به بالبايت',exact=True).fill('8')
            page.get_by_label('بايتات ملفات التصدير الخلفية المُنجزة',exact=True).fill('4096')
            page.get_by_role('button',name='حفظ مسودة الباقة',exact=True).click()
            page.get_by_role('button',name='نشر المسودة المحفوظة',exact=True).click()
            expect(page.get_by_text('الإصدار 1 · باقة الحصص',exact=True)).to_be_visible()
            tid=owner.request.post('/api/account/tenants',headers=owner_auth,data={'name':'Usage','request_key':uuid4().hex}).json()['id']
            path='/api/account/tenants/'+tid
            start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
            end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
            enrolled=owner.request.post(path+'/billing/enroll',headers=owner_auth,data={'plan_code':'usage-browser','version':1,'revision':0,'request_key':uuid4().hex,'period_start':start.isoformat(),'period_end':end.isoformat()})
            assert enrolled.ok,enrolled.text()
            members=owner.request.get(path).json()['members'];uid=members[0]['user_id']
            room=owner.request.post(path+'/chat/rooms',headers=owner_auth,data={'name':'Usage','participant_ids':[uid],'request_key':uuid4().hex});assert room.ok,room.text()
            messages=path+'/chat/rooms/'+room.json()['id']+'/messages'
            sent=owner.request.post(messages,headers=owner_auth,data={'body':'one','request_key':uuid4().hex})
            assert sent.ok
            if os.name=='posix':
                for data in (b'abc',b'def'):
                    uploaded=owner.request.post(messages+'/'+sent.json()['id']+'/files',headers=owner_auth,data=data,
                        params={'filename':'private.txt','media_type':'text/plain','request_key':uuid4().hex})
                    assert uploaded.ok,uploaded.text()
            blocked=owner.request.post(messages,headers=owner_auth,data={'body':'two','request_key':uuid4().hex})
            assert blocked.status==409 and blocked.json()['detail']=='TENANT_USAGE_CHAT_MESSAGES_EXCEEDED'
            work=owner.new_page();work.on('pageerror',lambda e:errors.append(str(e)));work.goto('/account/tenants/'+tid+'/billing')
            zero,one,cap=work.evaluate("[0,1,4096].map(n=>new Intl.NumberFormat('ar-YE').format(n))")
            panel=work.get_by_role('region',name='حصص الاستخدام',exact=True)
            expect(panel.get_by_text(f'رسائل الشات: {one} / {one}',exact=False)).to_be_visible()
            expect(panel.get_by_text(f'بايتات ملفات التصدير الخلفية المُنجزة: {zero} / {cap}',exact=False)).to_be_visible()
            expect(panel.get_by_role('heading',name='سجل احتساب الاستخدام',exact=True)).to_be_visible()
            expect(panel.get_by_text(f'المستهلك: {one} · المحجوز: {zero} · نفدت الحصة.',exact=False)).to_be_visible()
            expect(panel.get_by_text('الفترة النافذة',exact=False)).to_be_visible()
            expect(panel.get_by_text('ضمن المخزون المحتفظ به',exact=False)).to_be_visible()
            expect(panel.get_by_text('الحجز القانوني غير مفعّل',exact=False)).to_be_visible()
            check=panel.get_by_role('region',name='مطابقة الملفات المسجلة')
            check.get_by_role('button',name='بدء المطابقة',exact=True).click()
            expect(check.get_by_text('لا توجد ملفات متاحة للفحص في هذه الدفعة.')).to_be_visible()
            if os.name=='posix':
                check.get_by_label('صنف الملفات').select_option('chat_files')
                check.get_by_label('عدد الملفات في الدفعة').select_option('1')
                check.get_by_role('button',name='بدء المطابقة',exact=True).click()
                expect(check.get_by_text('تطابق الحجم والبصمة',exact=True)).to_be_visible()
                assert work.evaluate('document.documentElement.scrollWidth<=innerWidth')
                work.route('**/usage/reconciliation?*',lambda route:route.fulfill(status=503,json={'detail':'UNAVAILABLE'}),times=1)
                check.get_by_role('button',name='فحص الدفعة التالية').click()
                expect(check.get_by_text('تطابق الحجم والبصمة',exact=True)).to_have_count(0)
                check.get_by_role('button',name='إعادة فحص الدفعة').click()
                expect(check.get_by_text('تطابق الحجم والبصمة',exact=True)).to_be_visible()
                expect(check.get_by_text('نهاية النتائج',exact=False)).to_be_visible()
            work.route('**/usage/reconciliation?*',lambda route:route.fulfill(status=403,json={'detail':'FORBIDDEN'}),times=1)
            check.get_by_role('button',name='بدء المطابقة من جديد').click()
            expect(panel.get_by_role('heading',name='سجل احتساب الاستخدام',exact=True)).to_have_count(0)
            panel.get_by_role('button',name='إعادة تحميل الاستخدام',exact=True).click()
            expect(panel.get_by_role('heading',name='سجل احتساب الاستخدام',exact=True)).to_be_visible()
            work.route('**/usage?*',lambda route:route.fulfill(status=403,json={'detail':'FORBIDDEN'}),times=1)
            panel.get_by_role('button',name='تحديث الاستخدام',exact=True).click()
            expect(panel.get_by_role('heading',name='سجل احتساب الاستخدام',exact=True)).to_have_count(0)
            expect(panel.get_by_text('الفترة النافذة',exact=False)).to_have_count(0)
            panel.get_by_role('button',name='إعادة تحميل الاستخدام',exact=True).click()
            expect(panel.get_by_role('heading',name='سجل احتساب الاستخدام',exact=True)).to_be_visible()
            panel.get_by_role('button',name='تحديث الاستخدام',exact=True).click()
            expect(panel.get_by_text(f'رسائل الشات: {one} / {one}',exact=False)).to_be_visible()
            assert work.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium usage: plan settings, quota rejection, usage history, storage checks, retry, revoked access, reload, mobile RTL')


if __name__=='__main__':main()
