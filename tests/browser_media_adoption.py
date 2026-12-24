"""Mobile component with live isolated API, draft and public media directory."""
import os
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect,sync_playwright
from test_admission_http_ack import running_server


def main():
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base,_), sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
        accounts=json.loads((Path(folder)/'accounts.json').read_text())
        contexts=[]
        for account in accounts[:2]:
            context=browser.new_context(base_url=base,viewport={'width':360,'height':820})
            response=context.request.post('/api/auth/login',data=account)
            assert response.ok,response.text()
            contexts.append((context,{'X-CSRF':response.json()['csrf'],'Origin':base}))
        (admin,auth),(owner,headers)=contexts
        def send(context,auth,path,data,method='POST'):
            response=context.request.fetch(path,headers=auth,method=method,data=data)
            assert response.ok,response.text()
            return response.json()
        plan='/api/admin/commercial/plans/legacy'
        definition=dict(name='Test',limits=dict(sites=5,devices=2,users=5),features={},
                        price=dict(amount_minor=0,currency='KWD',interval='month'))
        send(admin,auth,plan,dict(revision=0,definition=definition),'PUT')
        send(admin,auth,plan+'/publish',dict(revision=1))
        tid=send(owner,headers,'/api/account/tenants',dict(name='Review',request_key=uuid4().hex))['id']
        start=datetime.now(timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
        end=start.replace(year=start.year+1,month=1) if start.month==12 else start.replace(month=start.month+1)
        send(owner,headers,'/api/account/tenants/'+tid+'/billing/enroll',dict(plan_code='legacy',version=1,
             request_key=uuid4().hex,revision=0,period_start=start.isoformat(),period_end=end.isoformat()))
        sid=send(owner,headers,'/api/admin/sites',dict(parent_id='event-demo',kind='agency',slug='review-'+uuid4().hex,
                                                      title='Media',tenant_id=tid))['id']
        path='/api/admin/sites/'+sid
        site=owner.request.get(path).json()
        data=b'\x89PNG\r\n\x1a\n'+b'legacy'
        name=hashlib.sha256(data).hexdigest()+'.png'
        (Path(folder)/'media'/name).write_bytes(data)
        site['draft']['logo']='/media/'+name
        send(owner,headers,path,dict(draft_rev=site['draft_rev'],config=site['draft']),'PUT')
        page=owner.new_page()
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        def open_panel():
            page.goto('/admin')
            page.evaluate("""async ([siteId,token])=>{
              const ui=await import('/assets/ui.mjs');
              const module=await import('/assets/registered-media.mjs');
              ui.setCSRF(token);module.openRegisteredMediaUpload({siteId});
            }""",[sid,headers['X-CSRF']])
            page.get_by_role('button',name='فحص وسائط المسودة',exact=True).click()
        open_panel()
        page.get_by_role('button',name='تسجيل الملف للمستأجر',exact=True).click()
        expect(page.get_by_text('حُفظ القرار.',exact=False)).to_be_visible()
        open_panel()
        expect(page.get_by_text('مسجل لهذه الصفحة.',exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not errors,errors
        browser.close()
    print('PASS 360px, legacy draft media, owner confirmation and linked state after reload')


if __name__=='__main__':
    main()
