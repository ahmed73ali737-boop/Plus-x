"""Real Chromium acceptance of internal inbox, policy and plan-selection screens."""
import os
import json
import tempfile
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    report={'status':'failed','checks':[]}
    output=Path('qa/tenant-workflows-browser.json');output.parent.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix='px-workflows-browser-') as folder:
            with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
                accounts=json.loads((Path(folder)/'accounts.json').read_text())
                contexts=[]
                for cred in accounts[:3]:
                    ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                    r=ctx.request.post('/api/auth/login',data={'email':cred['email'],'password':cred['password']});assert r.ok
                    contexts.append((ctx,{'X-CSRF':r.json()['csrf'],'Origin':base}))
                (admin,ah),(owner,oh),(member,mh)=contexts
                r=owner.request.post('/api/account/tenants',headers=oh,data={'name':'فريق الرحلات','request_key':uuid4().hex});assert r.ok
                tid=r.json()['id'];path='/api/account/tenants/'+tid;url='/account/tenants/'+tid
                invite=owner.request.post(path+'/invitations',headers=oh,data={}).json()
                assert member.request.post('/api/account/tenants/invitations/accept',headers=mh,data={'token':invite['token']}).ok
                r=member.request.post(path+'/support',headers=mh,data={'kind':'request','subject':'متابعة الرحلة','body':'رسالة خاصة','request_key':uuid4().hex});assert r.ok
                ticket=r.json()['id'];page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url+'/notifications');expect(page.get_by_role('heading',name='مركز الإشعارات')).to_be_visible()
                page.get_by_role('button',name='تمييز كمقروء',exact=True).click()
                expect(page.get_by_text('غير المقروءة في المساحة: 0',exact=True)).to_be_visible()
                expect(page.get_by_label('إشعارات الدعم',exact=True)).to_be_visible()
                pref=path+'/notifications/preferences/support'
                assert owner.request.put(pref,headers=oh,data={'enabled':False,'revision':0}).ok
                assert owner.request.put(pref,headers=oh,data={'enabled':True,'revision':1}).ok
                page.get_by_label('إشعارات الدعم',exact=True).select_option('false')
                page.get_by_role('button',name='حفظ الدعم',exact=True).click()
                expect(page.get_by_text('تغيّرت تفضيلات الإشعارات في جلسة أخرى. حُمّلت القيم الحالية؛ راجع اختيارك ثم احفظه.',exact=True)).to_be_visible()
                report['checks'].append('arabic_preference_conflict_reloads_current_values')
                page.get_by_role('link',name='طلب دعم جديد').click();expect(page.get_by_text('رسالة خاصة',exact=True)).to_be_visible()
                report['checks'].append('inbox_read_and_authorized_ticket_deep_link')
                page.goto(url+'/support-policy');expect(page.get_by_role('heading',name='سياسة الدعم · فريق الرحلات')).to_be_visible()
                page.get_by_label('المنطقة الزمنية',exact=True).fill('Asia/Riyadh')
                page.get_by_label('بداية الاثنين',exact=True).fill('09:30')
                page.get_by_label('نهاية الاثنين',exact=True).fill('12:00')
                page.get_by_role('button',name='إضافة فترة · الاثنين',exact=True).click()
                page.get_by_label('بداية الاثنين · الفترة 2',exact=True).fill('13:00')
                page.get_by_label('نهاية الاثنين · الفترة 2',exact=True).fill('17:30')
                page.get_by_role('button',name='إضافة استثناء بتاريخ',exact=True).click()
                page.get_by_label('تاريخ الاستثناء 1',exact=True).fill('2026-12-25')
                page.get_by_label('نهاية الجمعة',exact=True).fill('00:00')
                page.get_by_role('button',name='حفظ سياسة الدعم').click()
                expect(page.get_by_text('حُفظت السياسة دون تغيير التذاكر.',exact=True)).to_be_visible()
                saved=owner.request.get(path+'/support-policy').json()['policy']
                assert saved['week'][0]==[[570,720],[780,1050]] and saved['week'][4]==[[540,1440]]
                assert saved['exceptions']=={'2026-12-25':[]}
                page.reload()
                expect(page.get_by_label('بداية الاثنين · الفترة 2',exact=True)).to_have_value('13:00')
                expect(page.get_by_label('تاريخ الاستثناء 1',exact=True)).to_have_value('2026-12-25')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.get_by_role('button',name='إضافة استثناء بتاريخ',exact=True).click()
                page.get_by_label('تاريخ الاستثناء 2',exact=True).fill('2026-12-25')
                page.get_by_role('button',name='حفظ سياسة الدعم').click()
                expect(page.get_by_text('تاريخ الاستثناء مكرر؛ اجمع فتراته في استثناء واحد.',exact=True)).to_be_visible()
                assert owner.request.get(path+'/support-policy').json()['policy']['revision']==1
                page.get_by_role('button',name='حذف الاستثناء 2',exact=True).click()
                page.get_by_label('بداية الاثنين · الفترة 2',exact=True).fill('11:00')
                page.get_by_role('button',name='حفظ سياسة الدعم').click()
                expect(page.get_by_role('status').filter(has_text='دون تداخل')).to_be_visible()
                assert owner.request.get(path+'/support-policy').json()['policy']['revision']==1
                page.get_by_label('بداية الاثنين · الفترة 2',exact=True).fill('13:00')
                assert owner.request.get(path+'/support/'+ticket).json()['ticket']['due_at'] is None
                page.get_by_role('button',name='معاينة الموعد',exact=True).click();expect(page.get_by_role('button',name='تطبيق الموعد المعروض')).to_be_visible()
                page.get_by_role('button',name='تطبيق الموعد المعروض').click();expect(page.get_by_text('طُبق الموعد.',exact=True)).to_be_visible()
                assert owner.request.get(path+'/support/'+ticket).json()['ticket']['due_at']
                report['checks'].append('calendar_save_preview_explicit_apply')
                definition={'name':'باقة الرحلات','limits':{'sites':2,'devices':2,'users':4},'features':{},'price':{'amount_minor':0,'currency':'SAR','interval':'month'}}
                assert admin.request.put('/api/admin/commercial/plans/journey',headers=ah,data={'revision':0,'definition':definition}).ok
                assert admin.request.post('/api/admin/commercial/plans/journey/publish',headers=ah,data={'revision':1}).ok
                page.goto('/account/plan-selection?plan=journey&version=1');page.get_by_role('link',name='فريق الرحلات',exact=True).click()
                expect(page.get_by_role('heading',name='تأكيد الباقة والتجديد المجدول')).to_be_visible()
                page.get_by_label('بداية الفترة — UTC',exact=True).fill('2027-01-31T12:30')
                page.get_by_role('checkbox').check();page.get_by_role('button',name='تأكيد الاشتراك الجديد').click()
                expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_visible()
                assert owner.request.get(path+'/billing').json()['subscription']['status']=='active'
                def pending_renewal(route):
                    if route.request.method=='POST':
                        expect(page.get_by_label('الإصدار المنشور',exact=True)).to_be_disabled()
                        expect(page.get_by_label('بداية الفترة — UTC',exact=True)).to_be_disabled()
                        expect(page.get_by_role('checkbox').first).to_be_disabled()
                        expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_disabled()
                    route.continue_()
                page.route('**/renewals',pending_renewal)
                page.get_by_role('checkbox').nth(1).check()
                page.get_by_role('checkbox').first.check();page.get_by_role('button',name='تأكيد جدولة تجديد واحد').click()
                expect(page.get_by_role('button',name='إلغاء التجديد المجدول')).to_be_visible()
                assert owner.request.get(path+'/renewals').json()['renewals'][0]['worker_consent'] is True
                page.get_by_role('button',name='إلغاء التجديد المجدول').click()
                expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_visible()
                page.get_by_role('checkbox').nth(2).check()
                page.get_by_label('عدد الدورات — من 2 إلى 24',exact=True).fill('2')
                page.get_by_label('سقف المبلغ الإجمالي بأصغر وحدة للعملة',exact=True).fill('0')
                page.get_by_role('checkbox').nth(1).check();page.get_by_role('checkbox').first.check()
                page.get_by_role('button',name='تأكيد جدولة تجديد واحد').click()
                expect(page.get_by_text('اختر سياسة التعامل مع الفترات المنتهية قبل التأكيد.',exact=True)).to_be_visible()
                page.get_by_label('التعامل مع الفترات المنتهية',exact=True).select_option('skip_expired')
                page.get_by_role('checkbox').nth(1).check();page.get_by_role('checkbox').first.check()
                page.get_by_role('button',name='تأكيد جدولة تجديد واحد').click()
                expect(page.get_by_text('سلسلة محدودة:',exact=False)).to_be_visible()
                recurring=owner.request.get(path+'/renewals').json()['renewals'][0]
                assert recurring['request']['period_start']=='2027-02-28T12:30:00+00:00' and recurring['request']['period_end']=='2027-03-31T12:30:00+00:00'
                assert recurring['recurrence']['cycles']==2 and recurring['recurrence']['late_policy']=='skip_expired'
                assert recurring['recurrence']['anchor']==owner.request.get(path+'/billing').json()['subscription']['period_start']
                page.reload();expect(page.get_by_text('سلسلة محدودة:',exact=False)).to_be_visible()
                page.get_by_role('button',name='إلغاء التجديد المجدول').click()
                expect(page.get_by_role('button',name='تأكيد جدولة تجديد واحد')).to_be_visible()
                report['checks'].append('published_plan_selection_enroll_schedule_cancel_and_locked_pending_terms')
                report['checks'].append('finite_series_explicit_consent_anchor_late_policy_reload_cancel')
                assert not errors,errors
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'mobile overflow'
                browser.close();report['status']='passed'
    finally:output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
