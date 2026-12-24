"""Anonymous published catalog, privacy and responsive rendering in real Chromium."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server
from test_commercial_plan_catalog import DEFINITION


def main():
    with TemporaryDirectory(prefix='px-public-plans-') as directory:
        temp = Path(directory)
        with running_server(temp) as (origin, _), sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_PATH'), args=['--no-sandbox'])
            guest = browser.new_context(locale='ar', viewport={'width':375,'height':812})
            page = guest.new_page()
            page.goto(origin+'/plans')
            expect(page.get_by_text('لا توجد باقات منشورة حاليًا.')).to_be_visible()
            account = next(a for a in json.loads((temp/'accounts.json').read_text()) if a['role']=='platform')
            admin = browser.new_context()
            auth = admin.request.post(origin+'/api/auth/login',data={'email':account['email'],'password':account['password']}).json()
            headers = {'X-CSRF':auth['csrf'],'Origin':origin}
            url = origin+'/api/admin/commercial/plans/pilot'
            unsafe = '<img src=x onerror="window.catalogXss=true">'
            assert admin.request.put(url,headers=headers,data={'revision':0,'definition':{**DEFINITION,'name':unsafe}}).status == 200
            assert guest.request.get(origin+'/api/public/commercial/plans').json()['plans'] == []
            assert admin.request.post(url+'/publish',headers=headers,data={'revision':1}).status == 200
            assert admin.request.put(url,headers=headers,data={'revision':1,'definition':{**DEFINITION,'name':'PRIVATE DRAFT'}}).status == 200
            for code, currency, amount in [('yen','JPY',500),('dollar','USD',1234),('large','KWD',9007199254740991)]:
                plan_url = origin+'/api/admin/commercial/plans/'+code
                definition = {**DEFINITION,'name':code,'price':{'currency':currency,'amount_minor':amount,'interval':'year'}}
                assert admin.request.put(plan_url,headers=headers,data={'revision':0,'definition':definition}).status == 200
                assert admin.request.post(plan_url+'/publish',headers=headers,data={'revision':1}).status == 200
            page.reload()
            for amount in ['500 JPY','12.34 USD','9007199254740.991 KWD']:
                expect(page.get_by_text(amount,exact=False)).to_be_visible()
            expect(page.get_by_role('heading',name=unsafe)).to_be_visible()
            expect(page.get_by_text('4.150 KWD',exact=False)).to_be_visible()
            expect(page.get_by_text('الإصدار المنشور 1 · pilot',exact=True)).to_be_visible()
            expect(page.get_by_text('PRIVATE DRAFT')).to_have_count(0)
            assert not page.evaluate('Boolean(window.catalogXss)')
            assert page.locator('main img').count() == 0
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            expect(page.get_by_role('link',name='إنشاء حساب')).to_have_attribute('href','/account/signup')
            assert guest.request.get(origin+'/api/admin/commercial/plans').status == 401
            page.route('**/api/public/commercial/plans*',lambda route:route.fulfill(status=503,json={'detail':'unavailable'}))
            page.reload()
            expect(page.get_by_role('alert')).to_contain_text('تعذر تحميل الباقات')
            page.unroute('**/api/public/commercial/plans*')
            page.get_by_role('button',name='إعادة المحاولة').click()
            expect(page.get_by_role('heading',name=unsafe)).to_be_visible()
            page.set_viewport_size({'width':1440,'height':900})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.goto(origin+'/')
            expect(page.get_by_role('link',name='الباقات',exact=True)).to_have_attribute('href','/plans')
            browser.close()
            print('PASS Chromium: anonymous, empty, draft privacy, snapshot, KWD exponent, XSS, mobile, retry')


if __name__ == '__main__':
    main()
