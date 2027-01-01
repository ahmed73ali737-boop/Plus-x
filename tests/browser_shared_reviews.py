"""Offline review outbox, checkpoint isolation, pagination and lost ACK on two gates."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_gate_reconciliation import pair
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        number = staff.post('/api/public/events/demo/guests/register', json={
            'phone':'777110279', 'country_code':'+967', 'consent':True, 'name':'ضيف تجريبي'
        }).raise_for_status().json()['guest_number']
        admin = next(a for a in json.loads((Path(folder)/'accounts.json').read_text()) if a['role']=='platform')
        auth = staff.post('/api/auth/login',json=admin).raise_for_status()
        staff.headers.update({'X-CSRF':auth.json()['csrf'],'Origin':base})
        devices = [staff.post('/api/admin/sites/event-demo/devices',json={
            'device_type':'operator','name':f'بوابة {n}'}).raise_for_status().json() for n in range(3)]
        staff.patch('/api/admin/sites/event-demo/devices/'+devices[2]['id'],
                    json={'metadata':{'checkpoints':['other']}}).raise_for_status()
        def post(index, body, path='gate-reviews'):
            return staff.post('/api/device/events/event-demo/'+path,json=body,
                              headers={'X-PulseX-Device-Token':devices[index]['device_token']}).raise_for_status().json()
        scans=[dict(guest_number=number,scan_id='review-'+str(i),direction='entry',checkpoint='main')
               for i in range(24)]
        receipts=post(0,{'items':scans},'guest-checkins')['receipts']
        assert receipts[0]['status']=='accepted'
        conflicts=receipts[1:]
        assert all(r['status']=='already_inside' for r in conflicts),conflicts[0]['status']
        page1=post(1,{})
        assert len(page1['items'])==20 and page1['next'] and number not in json.dumps(page1)
        page2=post(1,{'after':page1['next']})
        assert len(page2['items'])==3 and not page2['next']
        assert {r['id'] for r in page1['items']+page2['items']}=={r['review_id'] for r in conflicts}
        key=conflicts[0]['review_id']
        assert post(2,{'ack':[key],'known':[key]})=={'items':[],'next':None,'reviewed':{}}
        assert not post(1,{'known':[key]})['reviewed']
        assert post(0,{'items':[scans[1]]},'guest-checkins')['receipts'][0]['review_id']==key
        print('PASS bounded server pages, scoped acknowledgement, idempotent conflict',flush=True)
        browser=pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        a,b=[browser.new_page(base_url=base,locale='ar-YE',viewport={'width':390,'height':900},
                              service_workers='block') for _ in range(2)]
        errors=[]
        for i,page in enumerate([a,b]):
            page.on('pageerror',lambda e:errors.append(str(e)))
            pair(page,devices[i]['device_token'])
        # Load server-issued receipts into the originating device's local history.
        a.evaluate("""async rows=>{
            const m=await import('/assets/offline.mjs');
            const {deviceQueueBinding}=await import('/assets/guest.mjs');
            const binding=await deviceQueueBinding((await m.get('bundles','device-auth')).data.token);
            for(const r of rows)await m.put('checkin_receipts',{...r,id:r.scan_id,event_id:'event-demo',
              device_binding:binding,at:new Date().toISOString()});
        }""",conflicts)
        a.reload()
        review=a.locator('.gate-review')
        expect(review).to_contain_text('(23)')
        review.get_by_text('التالي',exact=True).click()
        expect(review).to_contain_text('2 / 5')
        a.context.set_offline(True)
        review.get_by_text('تأكيد المراجعة',exact=True).first.click()
        expect(review).to_contain_text('بانتظار تأكيد الخادم')
        local_id=a.evaluate("""async()=> (await (await import('/assets/offline.mjs')).all('checkin_receipts'))
                             .find(r=>r.review_pending).review_id""")
        assert not post(1,{'known':[local_id]})['reviewed']
        lost=[]
        def lose_response(route):
            if route.request.post_data_json.get('ack') and not lost:
                lost.append(route.fetch().status)
                route.abort()
            else:
                route.continue_()
        a.route('**/gate-reviews',lose_response)
        a.context.set_offline(False)
        expect(review).to_contain_text('(22)',timeout=17000)
        assert lost==[200]
        first=post(1,{'known':[local_id]})['reviewed'][local_id]
        assert post(1,{'ack':[local_id]})['reviewed'][local_id]==first
        b.locator('.gate-shared summary').click()
        shared=b.locator('.gate-shared')
        expect(shared.locator('article')).to_have_count(20)
        expect(shared).not_to_contain_text(number)
        shared.get_by_text('الصفحة التالية',exact=True).click()
        expect(shared.locator('article')).to_have_count(2)
        b.once('dialog',lambda d:d.accept())
        shared.get_by_text('تأكيد مراجعة البوابة',exact=True).first.click()
        expect(shared.locator('article')).to_have_count(1)
        expect(review).to_contain_text('(21)',timeout=19000)
        assert b.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        totals=staff.get('/api/admin/events/event-demo/guest-checkins').raise_for_status().json()
        assert totals['total_checkins']==totals['inside_count']==1
        summary=staff.get('/api/admin/events/event-demo/guest-checkins?summary=true').raise_for_status().json()
        assert summary=={'inside_count':1,'total_checkins':1,'pending_reviews':21,'admitted_people':0}
        assert all(totals[key]==value for key,value in summary.items())
        assert not errors,errors
        browser.close()
        print('PASS offline review retry after lost ACK, remote acknowledgement and invariant counts')


if __name__=='__main__':
    run()
