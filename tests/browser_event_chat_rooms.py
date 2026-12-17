"""Chromium loopback event chat from creation through ownership loss."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, delete, insert

from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from browser_tenant_communications import button, login, running_server


def run(temp):
    with running_server(temp) as (base,_), sync_playwright() as api:
        browser=api.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE'))
        accounts=json.loads((temp/'accounts.json').read_text())
        context,original=login(browser,base,accounts[1])
        context.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base+'/') else route.abort())
        tenant=context.request.post('/api/account/tenants',data={'name':'Synthetic','request_key':uuid4().hex})
        assert tenant.ok
        tid=tenant.json()['id']
        engine=create_engine('sqlite:///'+str(temp/'http.sqlite'))
        with engine.begin() as tx:
            tx.execute(insert(resource_ownerships).values(kind='event',resource_id='event-demo',tenant_id=tid))
        member,user=login(browser,base,accounts[2])
        successor,new_owner=login(browser,base,accounts[3])
        api_base='/api/account/tenants/'+tid
        for other in [member,successor]:
            other.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base+'/') else route.abort())
            invite=context.request.post(api_base+'/invitations',data={})
            assert invite.ok
            assert other.request.post('/api/account/tenants/invitations/accept',data={'token':invite.json()['token']}).ok
        page=context.new_page()
        page.set_viewport_size({'width':390,'height':844})
        page.goto('/account/tenants/'+tid+'/chat')
        page.get_by_label('اسم المحادثة', exact=True).fill('Briefing')
        button(page,'عرض فعاليات المساحة').click()
        page.get_by_label('ربط المحادثة بفعالية',exact=True).select_option('event-demo')
        page.get_by_role('checkbox',name=user['name'],exact=True).check()
        button(page,'إنشاء المحادثة').click()
        room=button(page,'Briefing · فعالية event-demo · داخل المنصة فقط')
        room.click()
        page.get_by_label('نص الرسالة',exact=True).fill('Synthetic private message')
        button(page,'إرسال الرسالة').click()
        message=page.get_by_text('Synthetic private message',exact=True)
        expect(message).to_be_visible()
        page.reload()
        room.click()
        expect(message).to_be_visible()
        page.on('dialog',lambda dialog:dialog.accept())
        button(page,'أرشفة غرفة الفعالية').click()
        archived=button(page,'مؤرشفة · Briefing · فعالية event-demo · داخل المنصة فقط')
        expect(archived).to_be_visible()
        page.reload()
        filters=page.get_by_label('حالة المحادثات',exact=True)
        filters.select_option('false')
        expect(page.get_by_text('لا توجد محادثات مطابقة.',exact=True)).to_be_visible()
        filters.select_option('true')
        archived.click()
        expect(message).to_be_visible()
        expect(button(page,'إرسال الرسالة')).to_be_hidden()
        expect(button(page,'رفع المرفق')).to_be_hidden()
        expect(button(page,'إضافة إلى المحادثة')).to_have_count(0)
        button(page,'إعادة فتح غرفة الفعالية').click()
        expect(button(page,'إرسال الرسالة')).to_be_visible()
        expect(page.get_by_text('لا توجد محادثات مطابقة.',exact=True)).to_be_visible()
        filters.select_option('')
        expect(room).to_be_visible()
        delegate=page.get_by_label('تفويض إعادة الفتح بعد نقل الملكية',exact=True)
        expect(delegate).to_have_value('')
        delegate.select_option(user['id'])
        button(page,'أرشفة غرفة الفعالية').click()
        expect(archived).to_be_visible()
        expect(delegate).to_have_value(user['id'])
        delegate.select_option('')
        button(page,'حفظ تفويض إعادة الفتح').click()
        expect(page.get_by_text('تم سحب التفويض.',exact=True)).to_be_visible()
        delegate.select_option(user['id'])
        button(page,'حفظ تفويض إعادة الفتح').click()
        expect(page.get_by_text('تم حفظ التفويض.',exact=True)).to_be_visible()
        expect(button(page,'إرسال الرسالة')).to_be_hidden()
        # The new owner should be able to continue only in a separate, empty room.
        archived_id=context.request.post(api_base+'/chat/rooms',data=dict(name='Private archive',
            event_id='event-demo',participant_ids=[original['id']],request_key=uuid4().hex)).json()['id']
        source=api_base+'/chat/rooms/'+archived_id
        assert context.request.put(source+'/archive',data=dict(archived=True,revision=0)).ok
        assert context.request.delete(source+'/participants/'+original['id']).ok
        proposal=context.request.post(api_base+'/chat/rooms',data=dict(name='Second archive',
            event_id='event-demo',participant_ids=[original['id'],user['id']],request_key=uuid4().hex)).json()['id']
        old=api_base+'/chat/rooms/'+proposal
        assert context.request.put(old+'/archive',data=dict(archived=True,revision=0)).ok
        transfers=api_base+'/ownership-transfers'
        offer=context.request.post(transfers,data={'target_user_id':new_owner['id'],'request_key':uuid4().hex})
        assert offer.ok and successor.request.post(transfers+'/'+offer.json()['transfer']['id']+'/accept').ok
        reader=member.new_page()
        reader.set_viewport_size({'width':390,'height':844})
        reader.goto('/account/tenants/'+tid+'/chat')
        button(reader,'مؤرشفة · Briefing · فعالية event-demo · داخل المنصة فقط').click()
        reader.on('dialog',lambda dialog:dialog.accept())
        button(reader,'إعادة فتح غرفة الفعالية').click()
        expect(button(reader,'إرسال الرسالة')).to_be_visible()
        expect(reader.get_by_text('Synthetic private message',exact=True)).to_be_visible()
        assert successor.request.get(api_base+'/chat/rooms').json()['rooms']==[]
        recovery=successor.new_page()
        recovery.set_viewport_size({'width':390,'height':844})
        recovery.goto('/account/tenants/'+tid+'/chat')
        recovery.on('dialog',lambda dialog:dialog.accept())
        button(recovery,'عرض الغرف دون مشاركين').click()
        button(recovery,'إنشاء غرفة متابعة').click()
        expect(button(recovery,'إرسال الرسالة')).to_be_visible()
        expect(recovery.get_by_text('لا توجد غرف مؤرشفة دون مشاركين نشطين.',exact=True)).to_be_visible()
        assert successor.request.get(source).status==404
        assert 'Private archive' not in recovery.locator('body').inner_text()
        recovery.reload()
        button(recovery,'متابعة الفعالية · فعالية event-demo · داخل المنصة فقط').click()
        expect(button(recovery,'إرسال الرسالة')).to_be_visible()
        button(reader,'مؤرشفة · Second archive · فعالية event-demo · داخل المنصة فقط').click()
        reader.get_by_label('مدة موافقتي قبل قرار المالك').select_option('7')
        button(reader,'الموافقة على استعادة الكتابة').click()
        expect(reader.get_by_text('تنتهي موافقتك في')).to_be_visible()
        expect(reader.get_by_text('الموافقات 1 من 2',exact=True)).to_be_visible()
        button(reader,'الاعتراض على استعادة الكتابة').click()
        expect(button(reader,'سحب اعتراضي')).to_be_visible()
        expect(reader.get_by_text('تنتهي موافقتك في')).to_have_count(0)
        expect(button(reader,'الموافقة على استعادة الكتابة')).to_have_count(0)
        assert context.request.get(old).json()['recovery']['blocked']
        button(recovery,'عرض طلبات الاستعادة').click()
        expect(recovery.get_by_text('لا توجد طلبات مكتملة الموافقات.',exact=True)).to_be_visible()
        button(reader,'سحب اعتراضي').click()
        expect(reader.get_by_text('الموافقات 0 من 2',exact=True)).to_be_visible()
        button(reader,'الموافقة على استعادة الكتابة').click()
        expect(reader.get_by_text('الموافقات 1 من 2',exact=True)).to_be_visible()
        old_state=context.request.get(old).json()['recovery']
        assert context.request.put(old+'/recovery',data=dict(revision=old_state['revision'],
            scope=old_state['scope'],agree=True)).ok
        button(recovery,'عرض طلبات الاستعادة').click()
        button(recovery,'اعتماد استعادة الكتابة').click()
        expect(recovery.get_by_text('استؤنفت الكتابة للمشاركين.',exact=True)).to_be_visible()
        assert successor.request.get(old).status==404
        assert 'Second archive' not in recovery.locator('body').inner_text()
        expect(button(reader,'إرسال الرسالة')).to_be_visible(timeout=12000)
        button(reader,'إيقاف الكتابة وإعادة الأرشفة').click()
        expect(button(reader,'إرسال الرسالة')).to_be_hidden(timeout=12000)
        expect(reader.get_by_text('الموافقات 0 من 2',exact=True)).to_be_visible()
        print('PASS unanimous writing recovery and pause without new owner access')
        button(reader,'طلب غرفة جديدة مع المالك').click()
        expect(button(reader,'سحب طلب غرفة المتابعة')).to_be_visible()
        reader.get_by_label('معرّف الفعالية للمتابعة',exact=True).fill('event-demo')
        button(reader,'عرض طلباتي المعلّقة').click()
        expect(button(reader,'فتح الأرشيف الأصلي')).to_be_visible()
        button(reader,'سحب هذا الطلب').click()
        expect(reader.get_by_text('لا توجد طلبات متابعة متاحة.',exact=True)).to_be_visible()
        button(recovery,'عرض طلبات المتابعة').click()
        expect(recovery.get_by_text('لا توجد طلبات متابعة متاحة.',exact=True)).to_be_visible()
        button(reader,'طلب غرفة جديدة مع المالك').click()
        expect(button(reader,'سحب طلب غرفة المتابعة')).to_be_visible()
        recovery.get_by_label('معرّف الفعالية للمتابعة',exact=True).fill('other-event')
        button(recovery,'عرض طلبات المتابعة').click()
        expect(recovery.get_by_text('لا توجد طلبات متابعة متاحة.',exact=True)).to_be_visible()
        recovery.get_by_label('تصفية طلبات المتابعة حسب المشارك',exact=True).select_option(user['id'])
        recovery.get_by_label('معرّف الفعالية للمتابعة',exact=True).fill('event-demo')
        button(recovery,'عرض طلبات المتابعة').click()
        button(recovery,'رفض طلب المتابعة').click()
        expect(recovery.get_by_text('لا توجد طلبات متابعة متاحة.',exact=True)).to_be_visible()
        expect(reader.get_by_text('لا يوجد طلب قائم.',exact=False)).to_be_visible(timeout=10000)
        button(reader,'طلب غرفة جديدة مع المالك').click()
        expect(button(reader,'سحب طلب غرفة المتابعة')).to_be_visible()
        button(recovery,'عرض طلبات المتابعة').click()
        button(recovery,'قبول طلب المتابعة').click()
        expect(button(recovery,'فريق متابعة الفعالية · فعالية event-demo · داخل المنصة فقط')).to_be_visible()
        expect(reader.get_by_text('أُنشئت غرفة متابعة مستقلة.',exact=False)).to_be_visible(timeout=10000)
        button(reader,'الانتقال إلى غرفة المتابعة').click()
        expect(button(reader,'إرسال الرسالة')).to_be_visible()
        expect(reader.get_by_role('heading',name='فريق متابعة الفعالية · فعالية event-demo · داخل المنصة فقط',exact=True)).to_be_visible()
        assert successor.request.get(old).status==404
        assert 'Second archive' not in recovery.locator('body').inner_text()
        recovery.close()
        reader.close()
        page.reload()
        room.click()
        expect(message).to_be_visible()
        with engine.begin() as tx:
            tx.execute(delete(resource_ownerships).where(resource_ownerships.c.tenant_id==tid))
        expect(message).to_have_count(0,timeout=10000)
        expect(room).to_have_count(0)
        engine.dispose()
        print('PASS', browser.version, 'event chat on mobile viewport, reload and revocation')
        browser.close()


if __name__=='__main__':
    with TemporaryDirectory(prefix='px-event-chat-') as folder:
        run(Path(folder))
