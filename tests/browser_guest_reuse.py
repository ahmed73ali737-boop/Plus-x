"""Explicit temporary profile reuse across two real published events, disposable SQLite."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_admission_http_ack import running_server


def exercise(base, staff, temp, browser):
    admin = next(row for row in json.loads((temp/'accounts.json').read_text())
                 if row['email'] == 'admin@pulsex.test')
    auth = staff.post('/api/auth/login', json={'email': admin['email'], 'password': admin['password']})
    auth.raise_for_status()
    staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': base})
    site = staff.post('/api/admin/sites', json={'kind': 'event', 'parent_id': 'platform',
                                                'slug': 'next-demo', 'title': 'ملتقى ثان'})
    site.raise_for_status()
    ident = site.json()['id']
    path = '/api/admin/sites/'+ident
    draft = staff.get(path).json()
    draft['draft']['privacy'] = 'سياسة الملتقى الثاني'
    saved = staff.put(path, json={'draft_rev': draft['draft_rev'], 'config': draft['draft']})
    saved.raise_for_status()
    staff.post(path+'/publish', json={'draft_rev': saved.json()['draft_rev']}).raise_for_status()
    version = staff.get(path).json()['published_version']

    context = browser.new_context(viewport={'width': 360, 'height': 800}, locale='ar-YE')
    page = context.new_page()
    errors, submissions = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: submissions.append(r.post_data_json)
            if r.url.endswith('/guests/sync') else None)
    source = base+'/e/demo/guest'
    target = base+'/e/next-demo/guest'
    page.goto(source)
    panel = page.locator('.guest-draft')
    name = page.get_by_label('الاسم — اختياري', exact=True)
    org = page.get_by_label('الجهة / الشركة — اختياري', exact=True)
    job = page.get_by_label('المسمى الوظيفي — اختياري', exact=True)
    phone = page.get_by_label('رقم الهاتف', exact=True)
    key = 'px-guest-draft-v1:/assets/'

    def stored():
        return page.evaluate('key=>sessionStorage.getItem(key)', key)

    def submit():
        for check in page.locator('.guest-register-card input[type=checkbox]').all():
            check.check()
        page.locator('.guest-submit').click()
        return page.locator('.guest-number strong').inner_text()

    phone.fill('777888123')
    name.fill('زائر تجريبي')
    org.fill('جهة أولى')
    job.fill('مراجع')
    assert stored() is None
    panel.locator('summary').click()
    panel.get_by_label('البيانات التي أريد حفظها').select_option('work')
    panel.get_by_text('حفظ مسودة مؤقتة').click()
    assert json.loads(stored())['values'] == {'organization': 'جهة أولى', 'job_title': 'مراجع'}
    assert not submissions
    first = submit()
    expect(panel.locator('summary')).to_contain_text('لديك مسودة مؤقتة')
    other = context.new_page()
    other.goto(target)
    expect(other.locator('.guest-draft summary')).not_to_contain_text('لديك مسودة')
    other.close()

    page.goto(target)
    expect(name).to_have_value('')
    expect(phone).to_have_value('')
    expect(job).to_have_value('')
    expect(org).to_have_value('')
    expect(page.locator('details.event-consent-notice')).to_contain_text('سياسة الملتقى الثاني')
    expect(page.locator('.guest-register-card input[type=checkbox]')).to_have_count(2)
    org.fill('جهة أخرى')
    for check in page.locator('.guest-register-card input[type=checkbox]').all():
        check.check()
    panel.locator('summary').click()
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    expect(panel).not_to_contain_text('جهة أولى')
    panel.get_by_text('معاينة المسودة لهذه الفعالية').click()
    expect(panel).to_contain_text('ملتقى ثان')
    expect(panel).to_contain_text('جهة أولى')
    expect(job).to_have_value('')
    assert len(submissions) == 1
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    panel.locator('summary').click()
    panel.locator('summary').click()
    expect(panel).not_to_contain_text('جهة أولى')
    panel.get_by_text('معاينة المسودة لهذه الفعالية').click()
    panel.get_by_text('تعبئة الحقول الفارغة').click()
    expect(job).to_have_value('مراجع')
    expect(org).to_have_value('جهة أخرى')
    expect(name).to_have_value('')
    expect(phone).to_have_value('')
    expect(page.locator('.guest-register-card input:checked')).to_have_count(0)
    assert stored() is None and len(submissions) == 1
    phone.fill('777888123')
    name.fill('ضيف ثان')
    assert first != submit()
    assert len(submissions) == 2
    body = submissions[-1]['items'][0]
    assert 'جهة أولى' not in str(body) and 'زائر تجريبي' not in str(body)
    assert body['notice_version'] == version and body['notice_consent'] is True
    assert body['consent'] and body['pass_token'] != submissions[0]['items'][0]['pass_token']
    rows = staff.get('/api/admin/events/'+ident+'/guests').json()['guests']
    assert len(rows) == 1 and rows[0]['job_title'] == 'مراجع' and rows[0]['name'] == 'ضيف ثان'
    print('PASS per-field opt-in, independent tab, destination review, fresh consent and two distinct passes')

    page.get_by_text('ربط بطاقتين بموافقة مستقلة').click()
    page.get_by_label('رمز الفعالية الأخرى').fill('demo')
    page.get_by_label('رقم بطاقتك الأخرى').fill(first)
    page.get_by_text('مراجعة حالة الربط').click()
    expect(page.get_by_text('لا توجد موافقة نشطة · الإصدار 0')).to_be_visible()
    permission = page.get_by_label('أوافق على ربط البطاقتين')
    expect(permission).not_to_be_checked()
    page.get_by_text('تأكيد الربط').click()
    expect(page.get_by_text('الموافقة المستقلة مطلوبة.')).to_be_visible()
    permission.check()
    page.get_by_text('تأكيد الربط').click()
    expect(page.get_by_text('الربط مفعّل · الإصدار 1')).to_be_visible()
    page.get_by_role('button', name='سجل الموافقات والسحب').click()
    expect(page.get_by_text('الإصدار 1 · موافقة على الربط',exact=False)).to_be_visible()
    page.get_by_role('button', name='سحب الموافقة', exact=True).click()
    expect(page.get_by_text('لا توجد موافقة نشطة · الإصدار 2')).to_be_visible()
    permission.check()
    page.get_by_text('تأكيد الربط').click()
    expect(page.get_by_text('الربط مفعّل · الإصدار 3')).to_be_visible()
    page.get_by_label('رقم بطاقتك الأخرى').fill('')
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_text('سحب الربط عند فقد البطاقة الأخرى').click()
    expect(page.get_by_text('تمت معالجة الطلب.',exact=False)).to_be_visible()
    page.get_by_label('رقم بطاقتك الأخرى').fill(first)
    page.get_by_text('مراجعة حالة الربط').click()
    expect(page.get_by_text('لا توجد موافقة نشطة · الإصدار 4')).to_be_visible()
    permission.check()
    page.get_by_text('تأكيد الربط').click()
    expect(page.get_by_text('الربط مفعّل · الإصدار 5')).to_be_visible()
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_text('إصدار رمز للسحب عند الفقد').click()
    output=page.locator('code').filter(has_text='PXW1-')
    code=output.inner_text()
    assert len(code)==69 and code not in str(stored())
    page.get_by_text('إخفاء الرمز').click()
    expect(output).to_have_count(0)
    page.get_by_text('مراجعة حالة الربط').click()
    expect(page.get_by_text('يتوفر رمز سحب منذ',exact=False)).to_be_visible()
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_text('إبطال رمز السحب فقط').click()
    expect(page.get_by_text('أُبطل رمز السحب وبقي الربط',exact=False)).to_be_visible()
    expect(page.get_by_text('إبطال رمز السحب فقط')).to_be_hidden()
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_text('إصدار رمز للسحب عند الفقد').click()
    replacement=output.inner_text()
    assert replacement!=code and len(replacement)==69
    code=replacement
    page.get_by_text('إخفاء الرمز').click()
    clean=browser.new_context(viewport={'width':360,'height':800})
    isolated=clean.new_page()
    isolated.goto(source)
    isolated.get_by_text('فقدت البطاقتين ولا أملك رمز السحب',exact=True).click()
    generate=isolated.get_by_role('button',name='إنشاء مرجع محلي للبلاغ')
    isolated.context.set_offline(True)
    generate.click()
    reference=isolated.locator('bdi').filter(has_text='GL1-')
    raw=reference.inner_text()
    prefix,*parts,check=raw.split('-')
    assert prefix=='GL1' and len(raw)==26 and int(''.join(parts),16)%97==int(check)
    generate.click()
    expect(reference).to_have_text(raw)
    isolated.get_by_role('button',name='إخفاء مرجع البلاغ').click()
    expect(reference).to_have_count(0)
    isolated.context.set_offline(False)
    isolated.get_by_text('سحب الربط بعد فقد البطاقتين').click()
    isolated.get_by_label('رمز السحب المحفوظ').fill(code)
    isolated.once('dialog',lambda dialog:dialog.accept())
    isolated.get_by_text('تنفيذ سحب الربط').click()
    expect(isolated.get_by_text('عولج الطلب دون كشف حالة الربط.',exact=False)).to_be_visible()
    expect(isolated.get_by_label('رمز السحب المحفوظ')).to_have_value('')
    clean.close()
    page.get_by_text('مراجعة حالة الربط').click()
    expect(page.get_by_text('لا توجد موافقة نشطة · الإصدار 6')).to_be_visible()
    page.get_by_label('مدة موافقة الربط').select_option('7')
    permission.check()
    page.get_by_text('تأكيد الربط').click()
    expect(page.get_by_text('الربط مفعّل · الإصدار 7 · موعد الانتهاء',exact=False)).to_be_visible()
    page.get_by_label('رمز الفعالية الأخرى').fill('')
    page.get_by_label('رقم بطاقتك الأخرى').fill('')
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_role('button',name='سحب جميع روابط هذه البطاقة').click()
    expect(page.get_by_text('عولج طلب سحب روابط البطاقة',exact=False)).to_be_visible()
    page.get_by_label('رمز الفعالية الأخرى').fill('demo')
    page.get_by_label('رقم بطاقتك الأخرى').fill(first)
    page.get_by_text('مراجعة حالة الربط').click()
    expect(page.get_by_text('لا توجد موافقة نشطة · الإصدار 8')).to_be_visible()
    print('PASS selected expiry and pass-wide withdrawal without a peer identifier')
    print('PASS no implicit linking after reuse, separate verified grant and withdrawal')

    page.goto(source)
    name.fill('للحذف')
    panel.locator('summary').click()
    panel.get_by_text('حفظ مسودة مؤقتة').click()
    assert json.loads(stored())['values'] == {'name': 'للحذف'}
    page.reload()
    panel.locator('summary').click()
    panel.get_by_text('حذف المسودة').click()
    assert stored() is None
    name.fill('مسودة سابقة')
    panel.get_by_text('حفظ مسودة مؤقتة').click()
    page.goto(target)
    panel.locator('summary').click()
    panel.get_by_text('معاينة المسودة لهذه الفعالية').click()
    page.evaluate('key=>sessionStorage.removeItem(key)', key)
    panel.get_by_text('تعبئة الحقول الفارغة').click()
    expect(panel).to_contain_text('تغيّرت المسودة')
    expect(name).to_have_value('')
    assert len(submissions) == 2
    page.clock.install()
    name.fill('تنتهي')
    panel.get_by_label('صلاحية المسودة').select_option('5')
    panel.get_by_text('حفظ مسودة مؤقتة').click()
    assert stored()
    page.clock.fast_forward(300001)
    assert stored() is None
    print('PASS saved draft revocation across reload and five-minute expiry')

    page.evaluate('key=>sessionStorage.setItem(key,JSON.stringify({values:{phone:"x"},saved:Date.now(),minutes:5}))', key)
    page.goto(target)
    expect(phone).to_have_value('')
    assert stored() is None
    page.add_init_script('Object.defineProperty(window,"sessionStorage",{get(){throw Error("blocked")}})')
    page.goto(source)
    panel.locator('summary').click()
    expect(panel).to_contain_text('يمكنك التسجيل يدويًا')
    phone.fill('777888124')
    assert submit().startswith('G-')
    assert not errors, errors
    print('PASS disallowed fields discarded and registration with unavailable tab storage')
    context.close()


if __name__ == '__main__':
    with TemporaryDirectory() as folder, running_server(Path(folder)) as (base, staff), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PX_CHROMIUM_EXECUTABLE'), args=['--no-sandbox'])
        try:
            exercise(base, staff, Path(folder), browser)
        finally:
            browser.close()
