"""Exercise mobile report paging with synthetic directory data and the real local app."""
import csv
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, insert, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.db import guest_checkins, event_guests, guest_presence
from app.domain import now
from test_admission_http_ack import running_server


def seed_history(tmp,staff):
    number=staff.post('/api/public/events/demo/guests/register',json={
        'phone':'777110279','country_code':'+967','consent':True,'name':'ضيف تجريبي'
    }).raise_for_status().json()['guest_number']
    engine=create_engine('sqlite:///'+str(Path(tmp)/'http.sqlite'))
    try:
        with engine.begin() as tx:
            guest_id=tx.scalar(select(event_guests.c.guest_id).where(event_guests.c.pass_number==number))
            tx.execute(insert(guest_checkins),[
                dict(id='report-scan-'+str(i),guest_id=guest_id,event_id='event-demo',guest_number=number,
                     source='device',direction='entry' if i%2==0 else 'exit',scanned_at=now())
                for i in range(503)])
            last=dict(state='inside',last_scan_id='report-scan-502',last_direction='entry',
                      last_checkpoint='main',updated_at=now())
            tx.execute(sqlite_insert(guest_presence).values(event_id='event-demo',guest_id=guest_id,**last)
                       .on_conflict_do_update(index_elements=['event_id','guest_id'],set_=last))
    finally:
        engine.dispose()
    return number


def run():
    with TemporaryDirectory() as tmp, running_server(Path(tmp)) as (base, staff), sync_playwright() as pw:
        number=seed_history(tmp,staff)
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        page = browser.new_page(locale='ar-YE', viewport={'width': 390, 'height': 850}, service_workers='block')
        page.set_default_timeout(7000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        admin = next(a for a in json.loads((Path(tmp)/'accounts.json').read_text()) if a['role']=='platform')
        assert page.request.post(base+'/api/auth/login', data=admin).ok
        users = [dict(id=str(i), name='عضو '+str(i), role='member', active=i%2==0,
                      email='private@example.test') for i in range(1, 54)]
        page.route('**/api/admin/sites/event-demo/users', lambda route: route.fulfill(json={'users': users}))
        page.goto(base+'/admin?site=event-demo&tab=users')
        expect(page.locator('.report-list > *')).to_have_count(53)

        def click(name):
            page.get_by_role('button', name=name, exact=True).click()

        click('تقرير مخصّص')
        report = page.locator('.report-builder')
        expect(report.locator('[role=status]')).to_contain_text('المزامنة')
        expect(report).to_contain_text('لتصفية الدليل')
        expect(report.locator('.report-attendance')).to_have_count(0)
        preview = report.locator('tbody tr')
        expect(preview).to_have_count(50)
        click('التالي')
        expect(preview).to_have_count(3)
        expect(preview.last).to_contain_text('عضو 53')
        page.get_by_label('اتجاه الترتيب').select_option('desc')
        expect(preview.first).to_contain_text('عضو 53')
        page.get_by_label('عمود الترتيب').select_option(label='الحالة')
        page.get_by_label('تصفية النتائج').fill('نشط')
        expect(preview).to_have_count(26)
        report.locator('.report-columns input').last.uncheck()
        expect(report.get_by_role('button', name='تنزيل CSV')).to_be_disabled()
        click('مسح البحث والترتيب')
        expect(preview).to_have_count(50)
        click('تحديد الكل')
        click('إلغاء تحديد الكل')
        expect(report.get_by_role('button', name='تنزيل CSV')).to_be_disabled()
        click('تحديد الكل')
        with page.expect_download() as download:
            click('تنزيل CSV')
        text = download.value.path().read_text(encoding='utf-8-sig')
        assert len(list(csv.reader(text.splitlines()))) == 54
        assert 'private@example.test' not in text
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.keyboard.press('Escape')
        page.goto(base+'/admin?site=event-demo&tab=overview')
        expect(page.locator('.admission-live[data-state=current]')).to_be_visible()
        click('تقرير مخصّص')
        click('الحضور والبوابات')
        expect(report.locator('details').first).not_to_have_attribute('open','')
        expect(preview).to_have_count(4)
        expect(preview.last).to_contain_text('تعارضات')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        with page.expect_download() as dl:
            click('تنزيل CSV')
        rows=list(csv.reader(dl.value.path().read_text(encoding='utf-8-sig').splitlines()))
        assert [r[1] for r in rows[1:]]==['1','0','503','0']
        expect(report).to_contain_text('الحركات المتزامنة')
        full=report.locator('.report-attendance')
        full.locator('summary').click()
        expect(full).to_contain_text('الاسم والهاتف')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        totals=page.request.get(base+'/api/admin/events/event-demo/guest-checkins').json()
        assert len(totals['checkins'])==500 and totals['total_checkins']==503
        endpoint='**/api/admin/events/event-demo/guests/export'
        page.route(endpoint,lambda route:route.fulfill(status=403),times=1)
        click('تنزيل سجل الحضور الكامل')
        expect(full).to_contain_text('تعذّر اعتماد التصدير')
        page.route(endpoint,lambda route:route.fulfill(status=200,content_type='text/html',body='sign in'),times=1)
        click('تنزيل سجل الحضور الكامل')
        expect(full).to_contain_text('تحقّق من الاتصال')
        with page.expect_download() as all_guests:
            click('تنزيل سجل الحضور الكامل')
        rows=list(csv.DictReader(all_guests.value.path().read_text(encoding='utf-8-sig').splitlines()))
        guest=next(r for r in rows if r['guest_number']==number)
        assert (guest['entries'],guest['exits'])==('252','251')
        expect(report).not_to_contain_text(number)
        if os.getenv('PX_QA_OUTPUT'):
            page.set_viewport_size({'width':1280,'height':1050})
            report.evaluate('el=>el.closest("dialog").scrollTop=0')
            page.screenshot(path=Path(os.environ['PX_QA_OUTPUT'])/'reports10.png')
        click('جدول الجلسات')
        expect(preview.first).to_be_visible()
        expect(report.locator('thead')).to_contain_text('القاعة')
        click('ملخص مساحة العمل')
        expect(preview).to_have_count(1)
        report.locator('summary').first.click()
        expect(page.get_by_label('مصدر التقرير')).to_have_value('overview')
        page.keyboard.press('Escape')
        page.route('**/guest-checkins?summary=true',lambda route:route.fulfill(status=503))
        page.locator('.admission-live button').click()
        expect(page.locator('.admission-live')).to_have_attribute('data-state','stale')
        click('تقرير مخصّص')
        expect(report.get_by_role('button',name='الحضور والبوابات')).to_have_count(0)
        expect(report).not_to_contain_text('تعارضات بانتظار المراجعة')
        page.keyboard.press('Escape')
        def limited(route):
            response=route.fetch()
            data=response.json()
            for event in data['events']:
                event['permissions']=[p for p in event['permissions'] if p!='guests.export']
            route.fulfill(response=response,json=data)
        page.route('**/api/admin/admission/events',limited)
        page.reload()
        expect(page.locator('.admission-live')).to_be_visible()
        click('تقرير مخصّص')
        expect(report).to_be_visible()
        expect(report.locator('.report-attendance')).to_have_count(0)
        assert not errors, errors
        browser.close()
        print('PASS 53-row report, paging, selected-column sort, filters, privacy, CSV, mobile layout, attendance, sessions and stale-state filtering, complete 503-movement export and denied permission')


if __name__ == '__main__':
    run()
