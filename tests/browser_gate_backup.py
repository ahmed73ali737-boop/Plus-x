"""Exercise encrypted export, scope checks and idempotent restore with real local Chromium."""
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_gate_reconciliation import pair, scan_offline
from test_admission_http_ack import running_server


def run():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        root=Path(folder)
        admin=next(a for a in json.loads((root/'accounts.json').read_text()) if a['role']=='platform')
        number=staff.post('/api/public/events/demo/guests/register',json={
            'phone':'777110293','country_code':'+967','name':'ضيف الاختبار','consent':True
        }).raise_for_status().json()['guest_number']
        auth=staff.post('/api/auth/login',json=admin).raise_for_status()
        staff.headers.update({'Origin':base,'X-CSRF':auth.json()['csrf']})
        devices='/api/admin/sites/event-demo/devices'
        one,two=[staff.post(devices,json={'device_type':'operator','name':'بوابة '+str(i)}).raise_for_status().json() for i in (1,2)]
        token=one['device_token']
        browser=pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'))
        errors=[]
        def new_page():
            ctx=browser.new_context(base_url=base,service_workers='block',locale='ar-YE',viewport={'width':390,'height':915})
            assert ctx.request.post('/api/auth/login',data=admin).ok
            p=ctx.new_page()
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.set_default_timeout(8000)
            return p
        route='/admin?site=event-demo&tab=settings'
        source=new_page()
        pair(source,token)
        scan_offline(source,number,'entry')
        source.close()
        p=source.context.new_page()
        p.context.set_offline(False)
        p.goto(route)
        archive=p.locator('.gate-archive')
        expect(archive).to_contain_text('حركات معلّقة 1')
        # A failed re-pair must not discard the working authorization or the queue.
        p.once('dialog',lambda d:d.accept())
        assert p.evaluate("""async token=>{
          const m=await import('/assets/offline.mjs');
          try{await m.saveDeviceToken('bad-'.repeat(10),'event-demo');return false;}catch{}
          return (await m.get('bundles','device-auth')).data.token===token &&
                 (await m.all('checkin_outbox')).length===1;
        }""",token)
        password='local QA pass number 10'
        check='/api/device/events/event-demo/guest-checkins'
        headers={'X-PulseX-Device-Token':token}
        receipt=staff.post(check,headers=headers,json={'items':[{
            'guest_number':number,'scan_id':'qa-outside','direction':'exit','checkpoint':'main'
        }]}).raise_for_status().json()['receipts'][0]
        assert receipt['status']=='already_outside'
        p.evaluate("""async ([row,token,number])=>{
            const m=await import('/assets/offline.mjs');
            const guest=await import('/assets/guest.mjs');
            await m.put('checkin_receipts',{...row,id:row.scan_id,event_id:'event-demo',guest_number:number,
                device_binding:await guest.deviceQueueBinding(token),review_pending:true,
                at:new Date().toISOString(),checkpoint:'main',direction:'exit'});
        }""",[receipt,token,number])
        p.context.set_offline(True)
        archive.get_by_label('كلمة مرور النسخة').fill(password)
        with p.expect_download() as file:
            archive.get_by_text('تنزيل نسخة مشفّرة').click()
        path=root/'copy.json'
        file.value.save_as(path)
        raw=path.read_text()
        assert all(value not in raw for value in (token,password,number,'777110293','guest_number','event-demo'))
        assert set(json.loads(raw))=={'format','salt','iv','data'}
        p.context.close()
        dest=new_page()
        dest.goto('/admin?site=event-demo&tab=devices')
        dest.get_by_role('button',name='نسخ طابور البوابة واستعادته',exact=True).click()
        def bind(value):
            dest.evaluate("""async token=>(await import('/assets/offline.mjs')).saveDeviceToken(token,'event-demo')""",value)
        bind(two['device_token'])
        panel=dest.locator('.gate-archive')
        status=panel.locator('[role=status]')
        panel.get_by_label('ملف الاستعادة').set_input_files(path)
        def inspect(key=password):
            panel.get_by_label('كلمة مرور النسخة').fill(key)
            panel.get_by_text('فحص النسخة',exact=True).click()
        inspect()
        expect(status).to_contain_text('تعذّر فتح النسخة')
        panel.locator('summary').click()
        panel.get_by_label('رمز الطرفية الأصلي').fill(token)
        panel.get_by_text('التحقق وربط الطرفية').click()
        expect(panel).to_contain_text('تم التحقق من الطرفية')
        expect(panel.get_by_label('رمز الطرفية الأصلي')).to_have_value('')
        panel.locator('summary').click()
        inspect('wrong password for the file')
        expect(status).to_contain_text('تعذّر فتح النسخة')
        damaged=root/'bad.json'
        packet=json.loads(raw)
        packet['data']=('A' if packet['data'][0]!='A' else 'B')+packet['data'][1:]
        damaged.write_text(json.dumps(packet))
        panel.get_by_label('ملف الاستعادة').set_input_files(damaged)
        inspect()
        expect(status).to_contain_text('تعذّر فتح النسخة')
        panel.get_by_label('ملف الاستعادة').set_input_files(path)
        inspect()
        expect(status).to_contain_text('ستُضاف 2')
        def size():
            return dest.evaluate("async ()=>(await (await import('/assets/offline.mjs')).all('checkin_outbox')).length")
        assert size()==0
        if out:=os.getenv('PX_QA_OUTPUT'):
            panel.get_by_text('تحديث الأعداد').click()
            expect(panel).to_contain_text('حركات معلّقة 0')
            for width in (390,1280):
                dest.set_viewport_size({'width':width,'height':980})
                assert dest.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                panel.screenshot(path=Path(out)/f'backup10-{width}.png')
        def commit():
            dest.once('dialog',lambda d:d.accept())
            panel.get_by_text('استعادة إلى الطابور').click()
        # Permission is re-checked even after successful preview.
        endpoint=devices+'/'+one['id']
        staff.patch(endpoint,json={'status':'disabled'}).raise_for_status()
        commit()
        expect(status).to_contain_text('تعذّر تأكيد')
        assert size()==0
        staff.patch(endpoint,json={'status':'active'}).raise_for_status()
        inspect()
        expect(status).to_contain_text('ستُضاف 2')
        commit()
        expect(status).to_contain_text('تمت استعادة 2')
        assert size()==1
        def inspect_again():
            panel.get_by_label('ملف الاستعادة').set_input_files(path)
            inspect()
            expect(status).to_contain_text('موجودة مسبقًا 2')
            expect(panel.get_by_text('استعادة إلى الطابور')).to_be_hidden()
        inspect_again()
        dest.route('**/guest-checkins',lambda route:route.abort())
        dest.goto('/e/demo/scan')
        expect(dest.locator('.scanner-tools')).to_contain_text('حركات مستعادة')
        lookup=dest.locator('.scanner-tools input')
        lookup.fill(number)
        lookup.press('Enter')
        dest.get_by_role('button',name='تسجيل دخول',exact=True).click()
        expect(dest.locator('#toasts')).to_contain_text('قبل مطابقة الحركة المستعادة')
        assert size()==1
        dest.unroute('**/guest-checkins')
        with dest.expect_response(lambda r:r.url.endswith('/guest-checkins') and r.request.method=='POST') as sync:
            dest.get_by_role('button',name='مزامنة الآن',exact=True).click()
        assert sync.value.json()['receipts'][0]['status']=='accepted'
        expect(dest.locator('.scanner-preflight')).to_contain_text('0 معلّق')
        dest.wait_for_function("""async ()=>(await (await import('/assets/offline.mjs'))
          .get('checkin_receipts','qa-outside'))?.reviewed_at""",timeout=18000)
        dest.goto(route)
        inspect_again()
        assert size()==0
        totals=staff.get('/api/admin/events/event-demo/guest-checkins?summary=true').raise_for_status().json()
        assert totals['pending_reviews']==0
        assert totals['total_checkins']==totals['inside_count']==1
        assert not errors,errors
        browser.close()
        print('PASS offline backup, invalid pairing, wrong device/password, tampering, revoked access, atomic replay and single admission')


if __name__=='__main__':
    run()
