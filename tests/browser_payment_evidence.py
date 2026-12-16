"""Two real Chromium sessions on a disposable local server. No provider."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with TemporaryDirectory(prefix='px-evidence-') as folder:
        with running_server(Path(folder)) as (base,_),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("PX_CHROMIUM_EXECUTABLE"),args=['--no-sandbox'])
            sessions=[]
            errors=[]
            for account in json.loads((Path(folder)/'accounts.json').read_text())[:2]:
                ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                auth=ctx.request.post('/api/auth/login',data=account)
                assert auth.ok
                page=ctx.new_page()
                page.on('pageerror',lambda exc:errors.append(str(exc)))
                page.on('dialog',lambda d:d.accept())
                sessions.append((page,{'X-CSRF':auth.json()['csrf'],'Origin':base}))
            (admin,staff),(owner,user)=sessions
            plan='/api/admin/commercial/plans/proof'
            definition=dict(name='Review',limits=dict(sites=1,devices=1,users=2),features={},
                            price=dict(amount_minor=1050,currency='KWD',interval='month'))
            assert admin.request.put(plan,headers=staff,data=dict(revision=0,definition=definition)).ok
            assert admin.request.post(plan+'/publish',headers=staff,data=dict(revision=1)).ok
            tid=owner.request.post('/api/account/tenants',headers=user,data=dict(name='Test',request_key=uuid4().hex)).json()['id']
            path='/account/tenants/'+tid+'/billing'
            start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
            end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
            result=owner.request.post('/api'+path+'/enroll',headers=user,data=dict(plan_code='proof',version=1,
                request_key='start',revision=0,period_start=start.isoformat(),period_end=end.isoformat()))
            assert result.ok,result.text()
            admin.goto('/admin')
            admin.locator('#admin-nav').get_by_role('button',name='دليل الباقات',exact=True).click()
            admin.get_by_label('معرّف المستأجر للمصالحة',exact=True).fill(tid)
            def click(page,label):
                page.get_by_role('button',name=label,exact=True).click()
            for index,amount in enumerate((1050,350)):
                owner.goto(path)
                reference='external/entry-'+str(index)
                owner.get_by_label('مرجع الحركة الخارجية',exact=True).fill(reference)
                if index:
                    owner.get_by_label('المبلغ المسترد بالوحدات الصغرى',exact=True).fill(str(amount))
                click(owner,'تقديم إثبات استلام الاسترداد' if index else 'تقديم إثبات السداد')
                expect(owner.get_by_text(reference,exact=True)).to_be_visible()
                click(admin,'عرض فواتير المستأجر')
                expect(admin.get_by_text(reference,exact=True)).to_be_visible()
                admin.get_by_text('مقارنة اختيارية بكشف CSV',exact=True).click()
                admin.get_by_label('رمز الحساب البديل',exact=True).fill('local')
                movement='-0.350' if index else '1.050'
                content='date,account,currency,reference,amount,balance,status\n'+f'2026-12-16,local,KWD,{reference},{movement},3,BOOK'
                admin.get_by_label('كشف الإثبات CSV',exact=True).set_input_files(
                    dict(name='redacted.csv',mimeType='text/csv',buffer=content.encode()))
                click(admin,'مقارنة الكشف دون اعتماد')
                expect(admin.get_by_text('حركة مطابقة بتاريخ 2026-12-16')).to_be_visible()
                admin.get_by_label('المرجع من الكشف',exact=True).fill(reference)
                admin.get_by_label('المبلغ من الكشف',exact=True).fill(str(amount))
                click(admin,'اعتماد المطابقة')
                expect(admin.get_by_text('لا توجد إثباتات مطابقة.',exact=True)).to_be_visible()
                expect(admin.get_by_text('KWD · فواتير 1 · محصّل 1050 · مسترد '+('350 · صافي 700' if index else '0 · صافي 1050'),exact=True)).to_be_visible()
            owner.goto(path)
            with owner.expect_download() as saved:
                click(owner,'تنزيل ملخص التسويات CSV')
            assert 'KWD,1,1050,350,700' in Path(saved.value.path()).read_text()
            owner.get_by_text('مراجعة حركات فاتورة مسوّاة',exact=True).click()
            owner.get_by_label('رمز حساب الفاتورة',exact=True).fill('local')
            text=('date,account,currency,reference,amount,balance,status\n'
                  '2026-12-16,local,KWD,external/entry-0,1.050,4.050,BOOK\n'
                  '2026-12-16,local,KWD,external/entry-1,-0.350,3.700,BOOK')
            owner.get_by_label('كشف الفاتورة CSV',exact=True).set_input_files(
                dict(name='invoice.csv',mimeType='text/csv',buffer=text.encode()))
            owner.get_by_label('رسوم الفاتورة',exact=True).fill('٥٠')
            payout=owner.get_by_label('التحويل الصافي الفعلي',exact=True)
            payout.fill('651')
            click(owner,'مطابقة حركات الفاتورة')
            expect(owner.get_by_text('المطابقة غير مكتملة',exact=True)).to_be_visible()
            payout.fill('650')
            expect(owner.get_by_text('المطابقة غير مكتملة',exact=True)).to_have_count(0)
            click(owner,'مطابقة حركات الفاتورة')
            expect(owner.get_by_text('تطابقت الحركات المطلوبة',exact=True)).to_be_visible()
            with owner.expect_download() as report:
                click(owner,'تنزيل مراجعة الحركات CSV')
            review=Path(report.value.path()).read_text()
            assert 'refund,2,-350,KWD,1,-350,KWD' in review and 'external/' not in review
            assert '700,50,650,650,0,true' in review
            click(owner,'معاينة قيد التسوية')
            click(owner,'إرسال التسوية للمراجعة')
            expect(owner.get_by_text('طلب تسوية بانتظار القرار · 1',exact=True)).to_be_visible()
            admin.get_by_text('طلبات التسوية حسب الفاتورة',exact=True).click()
            click(admin,'عرض طلبات التسوية')
            admin.get_by_role('button',name='طلب تسوية · فاتورة').click()
            expect(admin.get_by_text('طلب تسوية بانتظار القرار · 1',exact=True)).to_be_visible()
            expect(admin.get_by_role('button',name='اعتماد قيد التسوية')).to_have_count(0)
            admin.get_by_text('مراجعة حركات فاتورة مسوّاة',exact=True).click()
            admin.get_by_label('رمز حساب الفاتورة',exact=True).fill('local')
            admin.get_by_label('كشف الفاتورة CSV',exact=True).set_input_files(
                dict(name='other-copy.csv',mimeType='text/csv',buffer=text.encode()))
            admin.get_by_label('رسوم الفاتورة',exact=True).fill('50')
            admin.get_by_label('التحويل الصافي الفعلي',exact=True).fill('650')
            click(admin,'مطابقة حركات الفاتورة')
            click(admin,'اعتماد قيد التسوية')
            expect(admin.get_by_text('التسوية النشطة رقم 2',exact=True)).to_be_visible()
            click(owner,'تحديث سجل التسوية')
            owner.locator('summary').filter(has_text='2 · اعتماد · تسوية').click()
            with owner.expect_download() as export:
                click(owner,'تنزيل القيد المعتمد CSV')
            ledger=Path(export.value.path()).read_text()
            assert 'KWD,bank,650,0' in ledger and 'KWD,fees,50,0' in ledger and 'external/' not in ledger
            click(owner,'طلب عكس التسوية')
            expect(owner.get_by_text('طلب عكس بانتظار القرار · 3',exact=True)).to_be_visible()
            click(admin,'تحديث سجل التسوية')
            click(admin,'اعتماد عكس التسوية')
            expect(admin.get_by_text('لا توجد تسوية نشطة.',exact=True)).to_be_visible()
            print('PASS independent approval, balanced local book export and compensating reversal')
            for page in [owner,admin]:
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not errors,errors
            browser.close()
    print('PASS Chromium mobile: payment evidence, admin decision, partial refund, net CSV')


if __name__=='__main__':
    main()
