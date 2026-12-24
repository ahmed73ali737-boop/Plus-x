"""Real local request, explicit inbox ACK, and receipt-only sync on Chromium."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect,sync_playwright
from browser_analytics_history import open_metrics
from browser_tenant_communications import login,running_server,button
from tools.analytics_inbox import inbox


def main():
    with TemporaryDirectory(prefix='px-receipt-') as tmp:
        root=Path(tmp)
        folder=root/'inbox'
        folder.mkdir(mode=0o700)
        with running_server(root) as (_,session):
            account=json.loads((root/'accounts.json').read_text())[0]
            uid=session.post('/api/auth/login',json=account).json()['user']['id']
        routes=json.dumps([dict(site_id='platform',owner_id=uid,directory=str(folder))])
        with patch.dict(os.environ,{'PX_ANALYTICS_LOCAL_ROUTES':routes}), running_server(root) as (url,_), sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
            context,user=login(browser,url,account)
            assert user['id']==uid
            api='/api/admin/sites/platform/metrics'
            options=context.request.get(api).json()['local_alert_options']
            metric=next(row for row in options if row['section']=='counts' and row['metric']=='visit')
            api+='/history'
            rule=context.request.post(api+'/rules',data=dict(title='Receipt',metric_id=metric['id'],threshold=0,
                operator='gte',cooldown_minutes=15,request_key='receipt1')).json()['rule']
            assert context.request.post(api+'/rules/'+rule['id']+'/evaluate').ok
            page=context.new_page()
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            page.goto('/admin')
            panel=open_metrics(page)
            button(panel,'طلب تسليم مرجع التنبيه').click()
            sync=button(panel,'مطابقة إيصالات الإحالة المحلية')
            expect(sync).to_be_visible()
            request,=folder.glob('*.request')
            assert inbox('platform',uid,accept=request.stem)['state']=='accepted'
            sync.click()
            expect(panel).to_contain_text('تأكد قبول 1')
            expect(sync).to_have_count(0)
            page.reload()
            expect(open_metrics(page)).to_contain_text('قبله الموصل · المحاولة 1')
            panel.get_by_text('قياس زمن قبول الموصل',exact=True).click()
            target=panel.get_by_label('حد قبول الموصل بالثواني',exact=True)
            target.fill('٠')
            expect(panel).to_contain_text('حد غير صالح')
            target.fill('٣٦٠٠')
            timing=panel.get_by_label('زمن قبول الموصل',exact=True)
            timing.select_option('overdue')
            expect(panel).to_contain_text('لا توجد تنبيهات بهذه الحالة')
            percent=panel.get_by_label('نسبة القبول المطلوبة ضمن الحد (%)',exact=True)
            percent.fill('١٠٠٫٠١')
            expect(panel).to_contain_text('أدخل نسبة من')
            link=panel.get_by_role('link',name='تنزيل ملخص الهدف CSV')
            expect(link).to_have_count(0)
            percent.fill('٩٩٫٥')
            expect(panel).to_contain_text('تحقق الهدف · 100.00%')
            with page.expect_download() as report:
                link.click()
            import csv
            with open(report.value.path(),encoding='utf-8-sig') as stream:
                outcome,=csv.DictReader(stream)
            assert outcome['minimum_bps']=='9950' and outcome['result']=='met'
            assert outcome['events']==outcome['within']=='1' and 'event_id' not in outcome
            target.fill('')
            expect(link).to_have_count(0)
            target.fill('٣٦٠٠')
            timing.select_option('within')
            expect(panel).to_contain_text('القبول المؤكد في النتائج 1')
            with page.expect_download() as saved:
                panel.get_by_role('link',name='تنزيل قياس زمن القبول CSV').click()
            with open(saved.value.path(),encoding='utf-8-sig') as stream:
                row,=csv.DictReader(stream)
            assert row['timing']=='within' and row['target_seconds']=='3600'
            assert int(row['event_to_connector_ms'])>=0
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert len(list(folder.iterdir()))==2 and not errors,errors
            browser.close()
    print('PASS receipt-only match after manual local ACK, no redelivery, persisted after reload')


if __name__=='__main__':
    main()
