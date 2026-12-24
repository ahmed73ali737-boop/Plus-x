"""Real Chromium + real bounded loopback relay; synthetic data, no external provider."""
import os
import re,json,socket,tempfile,threading,time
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
                    ops=api+'/channel-operations'
                    assert owner.request.put(ops+'/events/preferences/email',data={'enabled':True}).ok
                    assert owner.request.put(ops+'/events/policies/support/email',data={'revision':0,'enabled':True,'provider_ref':'event-relay','template_ref':'support-v1'}).ok
                    assert member.request.post(api+'/support',data={'kind':'request','subject':'Private','body':'Private cost source','request_key':uuid4().hex}).ok
                    event_id=owner.request.get(ops+'/events').json()['intents'][0]['id']
                    assert owner.request.post(ops+'/events/dispatch',data={'confirm_send':True,'intent_id':event_id}).ok
                    page=owner.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(url+'/channel-operations')
                    region=page.get_by_role('region',name='مصالحة تكلفة القنوات');expect(region).to_be_visible()
                    region.get_by_label('مرجع مزود السعر',exact=True).fill('event-relay')
                    region.get_by_label('عملة السعر',exact=True).select_option('KWD')
                    region.get_by_label('سعر الحزمة بأصغر وحدة نقدية',exact=True).fill('15')
                    region.get_by_label('عدد وحدات الحزمة',exact=True).fill('10')
                    region.get_by_role('button',name='نشر إصدار السعر',exact=True).click()
                    expect(region.get_by_text('نُشر إصدار السعر؛ الأسعار السابقة محفوظة.',exact=True)).to_be_visible()
                    source=region.get_by_role('article',name='استخدام محاولة مقبولة')
                    source.get_by_label('سعر الاستخدام',exact=True).select_option(index=1)
                    expect(source.get_by_label('وحدات الاستخدام',exact=True)).to_have_value('')
                    source.get_by_label('وحدات الاستخدام',exact=True).fill('3')
                    source.get_by_label('مرجع الاستخدام لدى المزود',exact=True).fill('browser-receipt')
                    source.get_by_role('button',name='تسجيل الاستخدام',exact=True).click()
                    expect(region.get_by_text('سُجل الاستخدام دون تحصيل.',exact=True)).to_be_visible()
                    expect(region.get_by_text('لم يرد في فاتورة',exact=True)).to_be_visible()
                    region.get_by_label('مرجع مزود الفاتورة',exact=True).fill('event-relay')
                    region.get_by_label('مرجع الفاتورة',exact=True).fill('BROWSER-1')
                    region.get_by_label('عملة الفاتورة',exact=True).select_option('KWD')
                    region.get_by_label('إجمالي الفاتورة بأصغر وحدة نقدية',exact=True).fill('5')
                    region.get_by_label('مرجع البند 1',exact=True).fill('L1')
                    region.get_by_label('مرجع الاستخدام لدى المزود 1',exact=True).fill('browser-receipt')
                    expect(region.get_by_label('وحدات البند 1',exact=True)).to_have_value('')
                    region.get_by_label('وحدات البند 1',exact=True).fill('3')
                    region.get_by_label('الاستخدام المرتبط 1',exact=True).select_option(index=1)
                    region.get_by_label('مبلغ البند بأصغر وحدة نقدية 1',exact=True).fill('5')
                    def change_draft_during_preview(route):
                        response=route.fetch();assert response.ok
                        region.get_by_label('إجمالي الفاتورة بأصغر وحدة نقدية',exact=True).evaluate("el=>{el.value='6';el.dispatchEvent(new Event('input',{bubbles:true}));}")
                        route.fulfill(response=response)
                    page.route('**/costs/invoices/preview',change_draft_during_preview)
                    region.get_by_role('button',name='معاينة الفاتورة',exact=True).click()
                    expect(region.get_by_text('تغيّرت بيانات الفاتورة أثناء المعاينة؛ أعد المعاينة.',exact=True)).to_be_visible()
                    page.unroute('**/costs/invoices/preview',change_draft_during_preview)
                    region.get_by_label('إجمالي الفاتورة بأصغر وحدة نقدية',exact=True).fill('5')
                    region.get_by_role('button',name='معاينة الفاتورة',exact=True).click()
                    expect(region.get_by_text('المعاينة: 1 مطابق، 0 يحتاج مراجعة.',exact=True)).to_be_visible()
                    lost=[]
                    def lose(route):
                        response=route.fetch();assert response.ok;lost.append(response.json());route.abort('failed')
                    page.route('**/costs/invoices',lose)
                    region.get_by_label('أؤكد إدخال الفاتورة المعاينة دون تحصيل',exact=True).check()
                    region.get_by_role('button',name='تأكيد إدخال الفاتورة',exact=True).click()
                    expect(region.get_by_label('أؤكد إدخال الفاتورة المعاينة دون تحصيل',exact=True)).not_to_be_checked()
                    expect(region.get_by_text('تعذر تأكيد النتيجة. راجع سجل الفواتير؛ إعادة نفس المرجع والبيانات لا تنشئ فاتورة أخرى.',exact=True)).to_be_visible()
                    assert len(lost)==1;page.unroute('**/costs/invoices',lose)
                    region.get_by_role('button',name='المقارنة الحالية',exact=True).first.click()
                    expect(region.get_by_text('المقارنة الحالية: 1 مطابق، 0 يحتاج مراجعة.',exact=True)).to_be_visible()
                    region.get_by_label('مرجع الفاتورة',exact=True).fill('BROWSER-2')
                    region.get_by_role('button',name='معاينة الفاتورة',exact=True).click()
                    expect(region.get_by_text('المعاينة: 0 مطابق، 1 يحتاج مراجعة.',exact=True)).to_be_visible()
                    region.get_by_label('أؤكد إدخال الفاتورة المعاينة دون تحصيل',exact=True).check()
                    region.get_by_role('button',name='تأكيد إدخال الفاتورة',exact=True).click()
                    expect(region.get_by_text('حُفظت الفاتورة دون تحصيل.',exact=True)).to_be_visible()
                    expect(region.get_by_text('المقارنة الحالية: 1 مطابق، 0 يحتاج مراجعة.',exact=True)).to_have_count(0)
                    usage=region.get_by_role('article',name='استخدام مسجل')
                    usage.get_by_label('الوحدات المصححة',exact=True).fill('4')
                    usage.get_by_label('سبب التصحيح',exact=True).fill('<img src=x onerror=alert(1)> evidence')
                    usage.get_by_role('button',name='حفظ تصحيح الاستخدام',exact=True).click()
                    expect(region.get_by_text('حُفظ التصحيح مع إبقاء السجل السابق.',exact=True)).to_be_visible()
                    region.get_by_role('button',name='المقارنة الحالية',exact=True).first.click()
                    expect(region.get_by_text('المقارنة الحالية: 0 مطابق، 1 يحتاج مراجعة.',exact=True)).to_be_visible()
                    expect(region.get_by_text('اختلاف المبلغ',exact=True)).to_be_visible()
                    region.get_by_role('button',name='سجل تصحيحات الاستخدام',exact=True).click()
                    expect(region.get_by_text('<img src=x onerror=alert(1)> evidence',exact=True)).to_be_visible()
                    expect(region.get_by_text('المرجع المالي: browser-receipt',exact=True)).to_have_count(2)
                    expect(region.get_by_text('المفوتر: 3 وحدة · 0.005 KWD',exact=True)).to_be_visible()
                    expect(region.get_by_text('المتوقع: 4 وحدة · 0.006 KWD',exact=True)).to_be_visible()
                    assert region.locator('img').count()==0
                    region.get_by_label('ربط البند L1',exact=True).select_option('')
                    region.get_by_label('سبب تصحيح ربط L1',exact=True).fill('unlinked evidence')
                    region.get_by_role('button',name='حفظ ربط L1',exact=True).click()
                    expect(region.get_by_text('حُفظ ربط البند مع تاريخ المراجعات دون تغيير الفاتورة.',exact=True)).to_be_visible()
                    expect(region.get_by_text('لا يوجد استخدام مسجل',exact=True)).to_be_visible()
                    region.get_by_role('button',name='تاريخ ربط L1',exact=True).click()
                    expect(region.get_by_text(re.compile(r'^ربط 2 · غير مربوط · unlinked evidence'))).to_be_visible()

                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    reader=member.new_page();reader.goto(url+'/channel-operations')
                    expect(reader.get_by_role('region',name='مصالحة تكلفة القنوات')).to_have_count(0)
                    assert not errors or all('net::ERR_FAILED' in e for e in errors),errors
                    browser.close()
            finally:
                server.should_exit=True;thread.join(timeout=15);assert not thread.is_alive();app.state.engine.dispose()
    finally:
        relay_server.shutdown();relay_server.server_close();relay_thread.join()
    print('PASS Chromium cost reconciliation: pricing, usage, invoice preview/import, lost acknowledgment, correction/history, differences, member isolation, mobile')

if __name__=='__main__':main()
