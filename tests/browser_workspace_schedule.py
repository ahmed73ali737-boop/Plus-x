"""Focused integration of new controls. Run named scenes to diagnose only changed paths."""
import argparse
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server


def run(scenes):
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (origin, client), sync_playwright() as pw:
        output = Path(os.environ.get('PX_QA_OUTPUT') or folder)
        output.mkdir(parents=True, exist_ok=True)
        account = next(a for a in json.loads((Path(folder)/'accounts.json').read_text()) if a['role'] == 'platform')
        auth = client.post('/api/auth/login', json=account).raise_for_status().json()
        client.headers.update({'Origin': origin, 'X-CSRF': auth['csrf']})
        tenant = client.post('/api/account/tenants', json={'name':'مختبر الفعاليات','request_key':uuid4().hex}).raise_for_status().json()['id']
        site = client.post('/api/admin/sites', json=dict(kind='event', title='منتدى التصميم', slug='design-forum',
                                                       tenant_id=tenant, parent_id='platform')).raise_for_status().json()['id']
        url = '/api/admin/sites/'+site
        draft = client.get(url).raise_for_status().json()['draft']
        draft.update(welcome=False, records=[dict(kind='session', code='lab', room='قاعة النور',
            title='التصميم المتاح للجميع', speakers=['ريم سالم','مازن سليم'], start='2030-03-10T09:00:00+03:00',
            end='2030-03-10T10:00:00+03:00', buffer_minutes=10, room_ref='HALL-1', speaker_refs=['SP-1','SP-2'])])
        client.put(url, json=dict(draft_rev=1, config=draft)).raise_for_status()
        client.post(url+'/publish', json={'draft_rev': 2}).raise_for_status()
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE') or shutil.which('chromium'),
                                     args=['--no-sandbox','--disable-dev-shm-usage'])
        failures = []
        errors = []

        def open_page(path, login=True):
            page = browser.new_page(locale='ar-YE',timezone_id='Asia/Aden',service_workers='block',
                                    viewport={'width':1360,'height':940})
            page.set_default_timeout(8000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            if login:
                assert page.context.request.post(origin+'/api/auth/login', data=account).ok
            page.goto(origin+path)
            return page

        def shoot(page, key, element):
            for width in [1360, 390, 320]:
                page.set_viewport_size({'width':width,'height':940})
                page.evaluate('document.fonts.ready')
                element.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), (key, width)
                assert element.evaluate('el=>el.clientWidth+2>=el.scrollWidth'), ('overflow',key,width)
                if width!=320:
                    page.screenshot(path=str(output/(key+'-'+str(width)+'.png')))
            page.set_viewport_size({'width':1360,'height':940})

        def keyboard(button):
            button.focus()
            button.press('Enter')

        def organizer():
            page=open_page('/admin')
            page.get_by_label('مساحة العمل',exact=True).select_option(site)
            nav=page.locator('#admin-nav')
            nav.get_by_role('button',name='الفعالية والخدمات',exact=True).click()
            keyboard(page.locator('.resource-planner').get_by_role('button',name='تعديل الموعد'))
            panel=page.get_by_role('dialog')
            refs=panel.locator('.schedule-extra')
            expect(refs.get_by_label('رمز القاعة في المساحة')).to_have_value('HALL-1')
            panel.get_by_label('المتحدثون',exact=True).fill('مازن سليم\nريم سالم')
            expect(refs.get_by_label('رمز المتحدث · مازن سليم')).to_have_value('SP-2')
            refs.locator('input[type=number]').fill('25')
            expect(panel.locator('.session-review')).to_contain_text('الموارد متاحة مجددًا')
            shoot(page,'workspace-codes',refs)
            keyboard(panel.get_by_role('button',name='فحص وحفظ المادة'))
            expect(panel).to_have_count(0)
            record=client.get(url).json()['draft']['records'][0]
            assert record['speaker_refs']==['SP-2','SP-1'] and record['buffer_minutes']==25
            page.close()

        def provider():
            page=open_page('/admin')
            page.locator('#admin-nav').get_by_role('button',name='مزود الرسائل',exact=True).click()
            page.get_by_label('مزود رسائل التحقق').select_option('channel_gateway')
            page.get_by_label('عنوان البوابة').fill('https://gateway.invalid')
            page.get_by_label('مرجع المفتاح').fill('env:EXAMPLE_NOT_CONFIGURED_13')
            keyboard(page.get_by_role('button',name='فحص دون اتصال'))
            feedback=page.get_by_text('المفتاح غير متاح على الخادم.',exact=False)
            expect(feedback).to_be_visible()
            expect(page.get_by_role('button',name='اختبار البوابة المحفوظة')).to_be_disabled()
            shoot(page,'provider-check',feedback)
            assert client.get('/api/admin/integrations/messaging').json()['source']!='settings'
            page.close()

        def visitor():
            page=open_page('/e/design-forum#section/agenda',False)
            sub=page.get_by_role('button',name='اشتراك التقويم')
            keyboard(sub)
            panel=page.get_by_role('dialog')
            address=panel.get_by_label('رابط تقويم الفعالية').input_value()
            assert address==origin+'/api/public/site/design-forum/schedule.ics'
            response=page.context.request.get(address)
            assert response.ok and 'SP-1' not in response.text()
            (output/'subscription.ics').write_bytes(response.body())
            shoot(page,'subscribe',panel)
            page.keyboard.press('Escape')
            expect(sub).to_be_focused()
            keyboard(page.locator('.agenda-toggle'))
            keyboard(page.get_by_role('button',name='نقل جدولي'))
            shoot(page,'transfer',panel)
            page.keyboard.press('Escape')
            page.emulate_media(media='print')
            page.pdf(path=str(output/'programme.pdf'),format='A4')
            page.close()

        def paired():
            # Two independent origins' storage partitions. Emulate the shared drive by
            # copying only newly written files between their private Chromium directories.
            first=open_page('/e/design-forum#section/agenda',False)
            second=open_page('/e/design-forum#section/agenda',False)
            for page in [first,second]:
                page.add_init_script("window.showDirectoryPicker=()=>navigator.storage.getDirectory()")
                page.reload()
                page.locator('.agenda-toggle').wait_for()
            def connect(page):
                keyboard(page.get_by_role('button',name='نقل جدولي'))
                panel=page.get_by_role('dialog')
                panel.locator('summary').click()
                keyboard(panel.get_by_role('button',name='اختيار مجلد ومزامنة الجدول'))
                expect(page.locator('.agenda-sync-panel')).to_contain_text('نشطة')
            def files(page):
                return page.evaluate("""async id=>{
                  const root=await navigator.storage.getDirectory();
                  const folder=await root.getDirectoryHandle('Eventna-'+id,{create:true});
                  const result={};
                  for await (const [name,file] of folder.entries())result[name]=await (await file.getFile()).text();
                  return result;
                }""",site)
            def exchange(sender,receiver,expected):
                sender.wait_for_function("""async ([id,value])=>{
                  const root=await navigator.storage.getDirectory();
                  const folder=await root.getDirectoryHandle('Eventna-'+id);
                  for await(const file of folder.values()){
                    const data=JSON.parse(await (await file.getFile()).text()||'{}');
                    if(data.changes?.some(c=>c[2]===value))return true;
                  }
                  return false;
                }""",arg=[site,expected])
                changes=files(sender)
                for data in changes.values():
                    obj=json.loads(data)
                    assert set(obj)=={'format','origin','event','revision','writer','changes'}
                    assert not any(s in data for s in ('SP-1','ريم','التصميم','pass_token','invite'))
                await_copy="""async ([id,files])=>{
                  const folder=await (await navigator.storage.getDirectory()).getDirectoryHandle('Eventna-'+id,{create:true});
                  for(const [name,content] of Object.entries(files)){
                    const writer=await (await folder.getFileHandle(name,{create:true})).createWritable();
                    await writer.write(content);await writer.close();
                  }
                }"""
                receiver.evaluate(await_copy,[site,changes])
            keyboard(first.locator('.agenda-toggle'))
            connect(first)
            exchange(first,second,True)
            connect(second)
            expect(second.locator('.agenda-toggle')).to_contain_text('إزالة')
            shoot(second,'sync',second.locator('.agenda-sync-panel'))
            keyboard(second.locator('.agenda-toggle'))
            exchange(second,first,False)
            expect(first.locator('.agenda-toggle')).to_contain_text('أضف',timeout=12000)
            keyboard(first.get_by_role('button',name='إيقاف المزامنة'))
            before=files(first)
            keyboard(first.locator('.agenda-toggle'))
            assert before==files(first)
            first.close()
            second.close()

        def newer_file():
            page=open_page('/e/design-forum#section/agenda',False)
            page.add_init_script("window.showDirectoryPicker=()=>navigator.storage.getDirectory()")
            page.reload()
            keyboard(page.get_by_role('button',name='نقل جدولي'))
            panel=page.get_by_role('dialog')
            panel.locator('summary').click()
            shoot(page,'folder-choice',panel.locator('.schedule-extra'))
            keyboard(panel.get_by_role('button',name='اختيار مجلد ومزامنة الجدول'))
            expect(page.locator('.agenda-sync-panel')).to_contain_text('نشطة')
            expect(page.locator('.agenda-details')).not_to_contain_text('المتصفح فقط')
            shoot(page,'connected',page.locator('.agenda-sync-panel'))
            page.evaluate("""async id=>{
              const root=await navigator.storage.getDirectory();
              const folder=await root.getDirectoryHandle('Eventna-'+id);
              const writer=crypto.randomUUID();
              const file=await folder.getFileHandle('choices-'+writer+'.json',{create:true});
              const stream=await file.createWritable();
              await stream.write(JSON.stringify({format:'eventna.live/1',origin:location.origin,event:id,
                revision:99,writer,changes:[['lab',10,true]]}));
              await stream.close();
            }""",site)
            expect(page.locator('.agenda-feedback')).to_contain_text('أحدث نسخة',timeout=12000)
            expect(page.locator('.agenda-sync-panel')).to_be_hidden()
            expect(page.locator('.agenda-toggle')).to_contain_text('أضف')
            page.close()

        def camera():
            from browser_gate_reconciliation import pair
            token=client.post('/api/admin/sites/event-demo/devices',json={
                'device_type':'operator','name':'جهاز تجريبي'}).raise_for_status().json()['device_token']
            page=browser.new_context(base_url=origin,locale='ar-YE',service_workers='block').new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script("""window.framesSeen=0;
                window.BarcodeDetector=class {async detect(){window.framesSeen++;return [];}};
                navigator.mediaDevices.getUserMedia=async options=>{
                  if(options.audio!==false)throw new Error('Audio unexpected');
                  const canvas=document.createElement('canvas');
                  window.currentTrack=canvas.captureStream().getVideoTracks()[0];
                  return new MediaStream([window.currentTrack]);
                };""")
            pair(page,token)
            page.wait_for_function('()=>window.framesSeen>0',timeout=8000)
            keyboard(page.get_by_role('button',name='إيقاف الكاميرا'))
            assert page.evaluate("window.currentTrack.readyState==='ended'")
            keyboard(page.get_by_role('button',name='تشغيل الكاميرا'))
            expect(page.get_by_role('button',name='إيقاف الكاميرا')).to_be_visible()
            page.evaluate("window.dispatchEvent(new Event('px-device-authorization-revoked'))")
            expect(page.get_by_role('button',name='تشغيل الكاميرا')).to_be_disabled()
            assert page.evaluate("window.currentTrack.readyState==='ended'")
            page.close()

        def review_batch():
            # UI paging only, separate from the real two-device policy/receipt test.
            from browser_gate_reconciliation import pair
            token=client.post('/api/admin/sites/event-demo/devices',json={
                'device_type':'operator','name':'البوابة الشرقية'}).raise_for_status().json()['device_token']
            page=browser.new_context(base_url=origin,locale='ar-YE',service_workers='block').new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            pair(page,token)
            checkpoint=page.get_by_label('نقطة الوصول',exact=True).input_value()
            page.evaluate("""async ([token,point])=>{
                const api=await import('/assets/guest.mjs'), store=await import('/assets/offline.mjs');
                const device_binding=await api.deviceQueueBinding(token);
                for(let i=0;i<6;i++)await store.put('checkin_receipts',{
                  id:crypto.randomUUID(),event_id:'event-demo',device_binding,guest_number:'G-X000000'+i,
                  checkpoint:point,direction:'entry',status:'already_inside',at:new Date(1900000000000+i).toISOString()});
            }""",[token,checkpoint])
            page.reload()
            review=page.locator('.gate-review')
            expect(review.get_by_role('button')).to_have_count(5)
            expect(review).to_contain_text('(6)')
            expect(review).not_to_contain_text('G-X000')
            shoot(page,'gate-review',review.locator('article').first)
            keyboard(review.get_by_role('button').first)
            expect(review).to_contain_text('(5)')
            expect(review.get_by_role('button')).to_have_count(5)
            expect(review.get_by_role('button').first).to_be_focused()
            page.close()

        def retention():
            page=open_page('/account/tenants/'+tenant)
            keyboard(page.get_by_role('button',name='معاينة بيانات الاحتفاظ والمتطلبات المتبقية'))
            panel=page.get_by_role('dialog')
            export=panel.get_by_role('button',name='تنزيل ملخص المراجعة')
            expect(export).to_be_enabled()
            shoot(page,'retention',export)
            with page.expect_download() as task:
                keyboard(export)
            content=Path(task.value.path()).read_text()
            report=json.loads(content)
            assert report['categories'] and report['blockers'] and not report['erasure_authorized']
            assert tenant not in content and account['email'] not in content
            page.close()

        try:
            for action in [organizer, provider, visitor, retention, paired, review_batch, newer_file, camera]:
                if scenes and action.__name__ not in scenes:
                    continue
                try:
                    action()
                    print('PASS',action.__name__,flush=True)
                except Exception as exc:
                    failures.append(action.__name__)
                    print('FAIL',action.__name__,str(exc)[:540],flush=True)
            assert not failures and not errors, (failures, errors[:3])
        finally:
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('scenes',nargs='*')
    run(parser.parse_args().scenes)
