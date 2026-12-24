"""Real browser journeys on a loopback server with disposable accounts and SQLite."""
import os
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from test_admission_http_ack import running_server


def button(scope, name):
    return scope.get_by_role('button', name=name, exact=True)


def login(browser, base, credentials):
    context = browser.new_context(base_url=base)
    response = context.request.post('/api/auth/login', data=credentials)
    assert response.ok, response.status
    result = response.json()
    context.set_extra_http_headers({'X-CSRF': result['csrf'], 'Origin': base})
    return context, result['user']


def channels(owner, member, url):
    owner.goto(url + '/channel-operations')
    expect(owner.get_by_label('مزود البريد الإلكتروني', exact=True)).to_have_value('')
    button(owner, 'تنفيذ الإرسال').click()
    expect(owner.locator('main > [role="status"]')).to_have_text('أكد الإرسال أولًا')
    email_config = owner.get_by_role('heading', name='البريد الإلكتروني', exact=True).locator('..')
    expect(email_config.get_by_label('تفعيل الإشعارات الجديدة')).not_to_be_checked()
    button(email_config, 'حفظ الإعداد').click()
    expect(owner.locator('main > [role="status"]')).to_have_text('تم تحديث العملية.')
    owner.reload()
    expect(email_config.get_by_label('تفعيل الإشعارات الجديدة')).not_to_be_checked()
    expect(owner.get_by_text('لا توجد إشعارات في هذه الصفحة.', exact=True)).to_be_visible()
    owner.get_by_label('أوافق على إرسال إشعار خارجي واحد الآن').check()
    button(owner, 'تنفيذ الإرسال').click()
    expect(owner.locator('main > [role="status"]')).to_have_text('لا توجد إشعارات متاحة')
    member.goto(url + '/channel-operations')
    email = member.get_by_label('البريد الإلكتروني', exact=True)
    expect(email).not_to_be_checked()
    expect(member.get_by_role('heading', name='تشغيل القنوات')).to_have_count(0)
    for enabled in (True, False):
        email.set_checked(enabled)
        # Each channel has its own labelled checkbox and adjacent save button.
        button(email.locator('../..'), 'حفظ موافقتي').click()
        expect(member.get_by_role('status')).to_have_text('تم تحديث العملية.')
        member.reload()
        expect(email).to_be_checked(checked=enabled)


def chat(owner, member, excluded, url, member_name):
    room = 'Participant-only acceptance'
    message = 'Synthetic private message 473'
    content = b'Synthetic private attachment for local browser acceptance.\n'
    owner.goto(url + '/chat')
    owner.get_by_label('اسم المحادثة', exact=True).fill(room)
    owner.get_by_role('checkbox', name=member_name, exact=True).check()
    button(owner, 'إنشاء المحادثة').click()
    button(owner, room).click()
    owner.get_by_label('نص الرسالة', exact=True).fill(message)
    button(owner, 'إرسال الرسالة').click()
    card = owner.locator('article').filter(has_text=message)
    card.get_by_label('إرفاق ملف بالرسالة').set_input_files({
        'name': 'local-proof.txt', 'mimeType': 'text/plain', 'buffer': content})
    button(card, 'رفع المرفق').click()
    expect(owner.get_by_role('status').filter(has_text='تم إرفاق الملف.')).to_have_text('تم إرفاق الملف.')

    member.goto(url + '/chat')
    button(member, room).click()
    query = member.get_by_label('البحث في المحادثة')
    query.fill('no-such-message')
    button(member, 'بحث').click()
    expect(member.get_by_text('لا توجد نتائج.', exact=True)).to_be_visible()
    query.fill('473')
    button(member, 'بحث').click()
    expect(member.locator('article').filter(has_text=message)).to_have_count(2)
    with member.expect_download() as received:
        member.get_by_role('button', name='تنزيل local-proof.txt').click()
    assert received.value.suggested_filename == 'local-proof.txt'
    assert Path(received.value.path()).read_bytes() == content
    expect(member.get_by_text('تأكد وصول الملف كاملًا إلى المتصفح.',exact=True)).to_be_visible()
    receipt=owner.request.get('/api'+url+'/usage').json()['downloads_today'][0]
    assert receipt['confirmed']==1 and receipt['confirmed_bytes']==len(content)

    excluded.goto(url + '/chat')
    expect(excluded.get_by_text('لا توجد محادثات تشارك فيها.', exact=True)).to_be_visible()
    expect(button(excluded, room)).to_have_count(0)
    api = '/api' + url + '/chat/rooms'
    rid = owner.request.get(api).json()['rooms'][0]['id']
    room_path = api + '/' + rid
    fid = owner.request.get(room_path + '/files').json()['files'][0]['id']
    for endpoint in ('/files/' + fid, '/search?q=473'):
        assert excluded.request.get(room_path + endpoint).status == 404


def faq(editor, anonymous, reader, page_url, published_url, entries):
    editor.once('dialog', lambda dialog: dialog.accept())
    for i, (question, answer, audience) in enumerate(entries, start=1):
        button(editor, 'إضافة سؤال').click()
        editor.get_by_label(f'السؤال {i}', exact=True).fill(question)
        editor.get_by_label(f'الإجابة {i}', exact=True).fill(answer)
        editor.get_by_label(f'جمهور السؤال {i}', exact=True).select_option(audience)
    publish = button(editor, 'نشر الأسئلة المحفوظة')
    expect(publish).to_be_disabled()
    button(editor, 'حفظ مسودة الأسئلة').click()
    expect(editor.get_by_text('حُفظت المسودة؛ لم تُنشر بعد.', exact=True)).to_be_visible()
    anonymous.goto(published_url)
    expect(anonymous.get_by_text('لا توجد أسئلة منشورة مطابقة.', exact=True)).to_be_visible()
    publish.click()
    expect(editor.get_by_text('نُشرت الأسئلة المحفوظة.', exact=True)).to_be_visible()
    anonymous.reload()
    public = anonymous.get_by_role('region', name='الأسئلة المنشورة')
    question, answer, _ = entries[0]
    public.get_by_text(question, exact=True).click()
    expect(public.get_by_text(answer, exact=True)).to_be_visible()
    for question, answer, audience in entries:
        if audience == 'members':
            expect(public.get_by_text(question, exact=True)).to_have_count(0)
            expect(public.get_by_text(answer, exact=True)).to_have_count(0)
            reader.goto(page_url)
            reader.get_by_label('البحث في الأسئلة').fill(question)
            button(reader, 'بحث').click()
            results = reader.get_by_role('region', name='الأسئلة المنشورة')
            expect(results.locator('summary')).to_have_count(1)
            results.get_by_text(question, exact=True).click()
            expect(results.get_by_text(answer, exact=True)).to_be_visible()
            expect(button(reader, 'إضافة سؤال')).to_have_count(0)


def devices(owner):
    sites = owner.request.get('/api/admin/sites').json()['sites']
    sid = next(site['id'] for site in sites if site['kind'] == 'event')
    path = '/api/admin/sites/' + sid + '/devices'
    enrollment = owner.request.post(path, data={'name': 'Local acceptance', 'device_type': 'operator'})
    assert enrollment.ok, enrollment.status
    device = enrollment.json()
    owner.goto('/admin')
    owner.get_by_label('مساحة العمل', exact=True).select_option(sid)
    button(owner.locator('#admin-nav'), 'الأجهزة والطرفيات').click()
    panel = owner.locator('.device-operations')
    # Hold the selected report to reproduce a slow network deterministically.
    # Controls from the previous render must not accept edits for a new selection.
    expect(panel.get_by_label('دليل المشغل / الملاحظات (دون أسرار)').first).to_be_visible()
    pending=[]
    report_url='**'+path+'/'+device['id']+'/operations'
    owner.route(report_url,lambda route: pending.append(route))
    try:
        with owner.expect_request(report_url):
            panel.get_by_label('الطرفية', exact=True).select_option(device['id'])
        expect(button(panel,'حفظ محضر الاختبارات')).to_have_count(0)
        expect(panel.get_by_label('دليل المشغل / الملاحظات (دون أسرار)')).to_have_count(0)
        assert len(pending)==1
    finally:
        for route in pending:route.continue_()
        owner.unroute(report_url)
    expect(panel).to_contain_text('لم يسجل')
    # Record the operator's actual state: none of these hardware checks was run.
    panel.get_by_label('دليل المشغل / الملاحظات (دون أسرار)').first.fill('Synthetic browser; no camera test performed.')
    button(panel, 'حفظ محضر الاختبارات').click()
    expect(panel).to_contain_text('مسجل لهذه الإعدادات')
    persisted=owner.request.get(path+'/'+device['id']+'/operations').json()
    assert persisted['device_id']==device['id']
    assert persisted['acceptance']['evidence']['checks']['camera']['notes']=='Synthetic browser; no camera test performed.'
    panel.get_by_text('عرض المحضر المسجل', exact=True).click()
    expect(panel.get_by_text('اختبار الكاميرا والمسح: not_tested — Synthetic browser; no camera test performed.', exact=True)).to_be_visible()
    owner.once('dialog', lambda dialog: dialog.accept())
    button(panel, 'تدوير رمز الطرفية').click()
    expect(panel.get_by_text('احفظ الرمز الآن؛ يظهر مرة واحدة فقط.', exact=True)).to_be_visible()
    token = panel.locator('code').inner_text()
    assert token and token != device['device_token']
    button(panel, 'إخفاء الرمز وتحديث').click()
    expect(panel.locator('code')).to_have_count(0)
    expect(panel).to_contain_text('قديم — أعد الاختبارات')
    heartbeat = '/api/device/heartbeat'
    for credential, status in ((device['device_token'], 401), (token, 200)):
        assert owner.request.post(heartbeat, headers={'X-PulseX-Device-Token': credential},
                                  data={'synced': True}).status == status
    button(panel, 'إعادة ضبط المحضر').click()
    expect(panel).to_contain_text('لم يسجل')


def main():
    with TemporaryDirectory() as directory, sync_playwright() as pw:
        temp = Path(directory)
        with running_server(temp) as (base, _):
            browser = pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                accounts = json.loads((temp / 'accounts.json').read_text())
                admin_context, _ = login(browser, base, accounts[0])
                owner_context, _ = login(browser, base, accounts[1])
                member_context, member_user = login(browser, base, accounts[2])
                other_context, _ = login(browser, base, accounts[3])
                public_context = browser.new_context(base_url=base)
                created = owner_context.request.post('/api/account/tenants', data={
                    'name': 'Communications acceptance', 'request_key': uuid4().hex})
                assert created.ok, created.status
                tid = created.json()['id']
                url = '/account/tenants/' + tid
                for context in (member_context, other_context):
                    invitation = owner_context.request.post('/api' + url + '/invitations', data={})
                    assert invitation.ok, invitation.status
                    accepted = context.request.post('/api/account/tenants/invitations/accept',
                                                    data={'token': invitation.json()['token']})
                    assert accepted.ok, accepted.status
                admin, owner, member, other, public = (
                    context.new_page() for context in
                    (admin_context, owner_context, member_context, other_context, public_context))
                errors = []
                for page in (admin, owner, member, other, public):
                    page.on('pageerror', lambda error: errors.append(str(error)))
                channels(owner, member, url)
                chat(owner, member, other, url, member_user['name'])
                owner.goto(url + '/faqs')
                faq(owner, public, member, url + '/faqs', '/help?tenant_id=' + tid, [
                    ('Public tenant question', 'Public tenant answer', 'public'),
                    ('Private tenant question', 'Private tenant answer', 'members')])
                admin.goto('/admin')
                button(admin.locator('#admin-nav'), 'الأسئلة الشائعة').click()
                faq(admin, public, None, None, '/help', [
                    ('Public platform question', 'Public platform answer', 'public')])
                expect(public.locator('summary')).to_have_count(1)
                devices(owner)
                assert not errors, errors
                print('PASS Chromium channel consent, private chat file/search isolation, FAQ publication/audiences, device evidence/rotation/reset')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
