"""Real Chromium + real bounded loopback relay; synthetic data, no external provider."""
import os
import json,socket,tempfile,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import httpx,uvicorn
from playwright.sync_api import expect,sync_playwright
from app.server import create_app
from app.infrastructure.tenant_channel_relay import RelayRegistry


def main():
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));received.append(data)
            self.send_response(202);self.end_headers();self.wfile.write(json.dumps({'version':2,'idempotency_key':data['idempotency_key'],
                'status':'delivered' if data.get('operation')=='receipt' else 'accepted','receipt_ref':'browser-receipt'}).encode())
        def log_message(self,*args):pass
    relay_server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    relay_thread=threading.Thread(target=relay_server.serve_forever,daemon=True);relay_thread.start()
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}';registry=RelayRegistry(allow_local_test=True)
    try:
        with tempfile.TemporaryDirectory(prefix='px-event-browser-') as folder,patch.dict('os.environ',{'PX_BROWSER_EVENT_TOKEN':'synthetic-only'}):
            with patch.object(RelayRegistry,'from_env',return_value=registry):
                app=create_app('sqlite:///'+str(Path(folder)/'test.sqlite'),origin=base,seed_demo=True)
            server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error'))
            thread=threading.Thread(target=server.run,daemon=True);thread.start()
            try:
                with httpx.Client(trust_env=False) as probe:
                    for _ in range(100):
                        try:
                            if probe.get(base+'/api/health/ready').status_code==200:break
                        except httpx.HTTPError:pass
                        time.sleep(.1)
                    else:raise RuntimeError('server not ready')
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox']);contexts=[]
                    for cred in app.state.seed_credentials[1:3]:
                        ctx=browser.new_context(base_url=base,viewport={'width':390,'height':844})
                        response=ctx.request.post('/api/auth/login',data=cred);assert response.ok
                        result=response.json();ctx.set_extra_http_headers({'X-CSRF':result['csrf'],'Origin':base})
                        contexts.append((ctx,result['user']))
                    (owner,owner_user),(member,_)=contexts
                    tid=owner.request.post('/api/account/tenants',data={'name':'أحداث الاختبار','request_key':uuid4().hex}).json()['id']
                    api='/api/account/tenants/'+tid;url='/account/tenants/'+tid
                    token=owner.request.post(api+'/invitations',data={}).json()['token']
                    assert member.request.post('/api/account/tenants/invitations/accept',data={'token':token}).ok
                    registry.entries['event-relay']={'tenant_id':tid,'channels':['email'],'version':2,'event_templates':['support-v1'],
                        'url':f'http://127.0.0.1:{relay_server.server_port}/v2/notifications','ip':'127.0.0.1','token_env':'PX_BROWSER_EVENT_TOKEN'}
                    registry.verified_emails[owner_user['id']]=owner_user['email']
                    page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/channel-operations')
                    region=page.get_by_role('region',name='إرسال أحداث النظام')
                    expect(region).to_be_visible()
                    choice=region.get_by_label('قالب الدعم · البريد الإلكتروني',exact=True)
                    choice.select_option('event-relay|support-v1')
                    region.get_by_label('تفعيل الدعم · البريد الإلكتروني',exact=True).check()
                    region.get_by_role('button',name='حفظ الدعم · البريد الإلكتروني',exact=True).click()
                    expect(region.get_by_text('حُفظت السياسة دون إرسال.',exact=True)).to_be_visible()
                    assert received==[]
                    checkbox=page.get_by_label('أحداث الدعم والاشتراك عبر البريد الإلكتروني',exact=True);checkbox.check()
                    checkbox.locator('../..').get_by_role('button',name='حفظ موافقة الأحداث · البريد الإلكتروني',exact=True).click()
                    expect(page.get_by_text('حُفظت موافقة الأحداث دون إرسال.',exact=True)).to_be_visible()
                    response=member.request.post(api+'/support',data={'kind':'request','subject':'Private subject','body':'Private text','request_key':uuid4().hex});assert response.ok
                    region.get_by_role('button',name='تحديث أحداث النظام',exact=True).click()
                    expect(region.get_by_text('بانتظار الإرسال',exact=True)).to_be_visible()
                    assert 'Private' not in region.inner_text() and received==[]
                    region.get_by_role('button',name='إرسال حدث واحد',exact=True).click()
                    expect(region.get_by_text('أكد إرسال الحدث أولًا.',exact=True)).to_be_visible();assert received==[]
                    region.get_by_label('أوافق على إرسال حدث نظام واحد الآن',exact=True).check()
                    region.get_by_role('button',name='إرسال حدث واحد',exact=True).click()
                    expect(region.get_by_text('اكتملت المحاولة؛ راجع حالتها وإيصالها.',exact=True)).to_be_visible()
                    assert len(received)==1 and received[0]['notification']['category']=='support'
                    region.get_by_role('button',name='محاولات الحدث',exact=True).click()
                    expect(region.get_by_text('إيصال المزود: browser-receipt',exact=True)).to_be_visible()
                    region.get_by_role('button',name='طلب إيصال التسليم من المزود',exact=True).click()
                    expect(region.get_by_text('تسليم مؤكد بإيصال المزود',exact=True)).to_be_visible()
                    assert len(received)==2 and received[-1]['operation']=='receipt'
                    for _ in range(2):
                        assert member.request.post(api+'/support',data={'kind':'request','subject':'Other private','body':'Other private','request_key':uuid4().hex}).ok
                    region.get_by_role('button',name='تحديث أحداث النظام',exact=True).click()
                    expect(region.get_by_text('بانتظار الإرسال',exact=True)).to_have_count(2)
                    lost=[]
                    def lose_ack(route):
                        response=route.fetch();assert response.ok;lost.append(response.json());route.abort('failed')
                    page.route('**/channel-operations/events/dispatch',lose_ack)
                    region.get_by_label('أوافق على إرسال حدث نظام واحد الآن',exact=True).check()
                    region.get_by_role('button',name='إرسال حدث واحد',exact=True).click()
                    expect(region.get_by_label('أوافق على إرسال حدث نظام واحد الآن',exact=True)).not_to_be_checked()
                    expect(region.get_by_text('تعذر تأكيد نتيجة المحاولة. راجع السجل؛ لن يُرسل حدث آخر دون تأكيد جديد.',exact=True)).to_be_visible()
                    assert len(lost)==1 and len(received)==3
                    page.unroute('**/channel-operations/events/dispatch',lose_ack)
                    region.get_by_role('button',name='إرسال حدث واحد',exact=True).click()
                    expect(region.get_by_text('أكد إرسال الحدث أولًا.',exact=True)).to_be_visible()
                    assert len(received)==3
                    assert owner.request.put(api+'/channel-operations/events/policies/support/email',data={
                        'revision':1,'enabled':False,'provider_ref':None,'template_ref':None}).ok
                    region.get_by_role('button',name='حفظ الدعم · البريد الإلكتروني',exact=True).click()
                    expect(region.get_by_text('تغيّرت السياسة؛ حُمّلت القيم الحالية. راجعها ثم احفظ.',exact=True)).to_be_visible()
                    expect(region.get_by_label('تفعيل الدعم · البريد الإلكتروني',exact=True)).not_to_be_checked()
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    reader=member.new_page();reader.goto(url+'/channel-operations')
                    expect(reader.get_by_role('region',name='إرسال أحداث النظام')).to_have_count(0)
                    assert not errors,errors
                    browser.close()
            finally:
                server.should_exit=True;thread.join(timeout=15);assert not thread.is_alive();app.state.engine.dispose()
    finally:
        relay_server.shutdown();relay_server.server_close();relay_thread.join()
    print('PASS Chromium event channels: settings, consent, scoped event, explicit transport, receipt, stale edit, member permissions, mobile')

if __name__=='__main__':main()
