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
        context,_=login(browser,base,accounts[1])
        context.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base+'/') else route.abort())
        tenant=context.request.post('/api/account/tenants',data={'name':'Synthetic','request_key':uuid4().hex})
        assert tenant.ok
        tid=tenant.json()['id']
        engine=create_engine('sqlite:///'+str(temp/'http.sqlite'))
        with engine.begin() as tx:
            tx.execute(insert(resource_ownerships).values(kind='event',resource_id='event-demo',tenant_id=tid))
        page=context.new_page()
        page.set_viewport_size({'width':390,'height':844})
        page.goto('/account/tenants/'+tid+'/chat')
        page.get_by_label('اسم المحادثة', exact=True).fill('Briefing')
        button(page,'عرض فعاليات المساحة').click()
        page.get_by_label('ربط المحادثة بفعالية',exact=True).select_option('event-demo')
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
