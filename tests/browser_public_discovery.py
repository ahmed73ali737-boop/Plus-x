"""Public discovery journeys against a disposable local server in real Chromium.

Run after integrating the public UI, people projection and typed fact schema:
    PYTHONPATH=.:tests python tests/browser_public_discovery.py

CHROMIUM_PATH or PX_QA_CHROMIUM may select an installed Chromium executable.
PX_QA_OUTPUT chooses the report/screenshot directory (default qa/public-discovery).
All profiles and submissions are synthetic. Native browser transport and DOM are
used; service workers are blocked to avoid stale test assets. This is not an
offline cache, provider, production or deployment acceptance test. Two deliberate
response overrides exercise omission and failure handling without changing the
backend's publication/version contract.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_admission_http_ack import running_server


ROOT = Path(__file__).resolve().parents[1]
AGENCY_ID = 'agency-01'
AGENCY_PATH = '/e/demo/p/agency-01'
PERSON_NAME = 'سارة الاكتشاف التجريبية'
HIDDEN_NAME = 'شخص مخفي للاختبار فقط'
PRIVATE_EMAIL = 'synthetic-private-contact@public-qa.test'
PRIVATE_PHONE = '+967777990701'


def published_config(staff, site_id, config):
    current = staff.get('/api/admin/sites/' + site_id)
    current.raise_for_status()
    saved = staff.put('/api/admin/sites/' + site_id,
                     json={'draft_rev': current.json()['draft_rev'], 'config': config})
    saved.raise_for_status()
    published = staff.post('/api/admin/sites/' + site_id + '/publish',
                           json={'draft_rev': saved.json()['draft_rev']})
    published.raise_for_status()
    return published.json()


def fixture_records():
    now = datetime.now(timezone.utc)
    stamp = lambda days: (now + timedelta(days=days)).isoformat()
    return [
        {'kind': 'service', 'code': 'service-platform', 'title': 'منصة سداد تجريبية',
         'body': 'تجربة منشورة لاكتشاف الخدمات.', 'subtype': 'platform', 'tag': 'مدفوعات', 'order': 1},
        {'kind': 'service', 'code': 'service-app', 'title': 'تطبيق المتابعة التجريبي',
         'body': 'خدمة ثانية بصفة مختلفة.', 'subtype': 'app', 'order': 2},
        {'kind': 'service', 'code': 'service-hidden', 'title': 'خدمة غير منشورة للاختبار',
         'subtype': 'service', 'enabled': False, 'order': 3},
        {'kind': 'fact', 'code': 'fact-ratio', 'title': 'نسبة تجريبية منشورة',
         'display': 'donut', 'value': 25, 'maximum': 100, 'source': 'مرجع اصطناعي', 'order': 4},
        {'kind': 'fact', 'code': 'fact-comparison', 'title': 'مقارنة قيم منشورة',
         'display': 'comparison', 'unit': 'وحدة', 'source': 'مرجع اصطناعي', 'order': 5,
         'series': [{'label': 'القيمة السالبة', 'value': -10}, {'label': 'القيمة الموجبة', 'value': 20}]},
        {'kind': 'fact', 'code': 'fact-trend', 'title': 'اتجاه نقاط منشورة',
         'display': 'trend', 'unit': 'وحدة', 'source': 'مرجع اصطناعي', 'order': 6,
         'series': [{'label': 'البداية', 'value': 4}, {'label': 'الوسط', 'value': 7}, {'label': 'النهاية', 'value': 6}]},
        {'kind': 'fact', 'code': 'fact-timeline', 'title': 'مراحل مؤرخة منشورة',
         'display': 'timeline', 'source': 'مرجع اصطناعي', 'order': 7,
         'timeline': [{'date': '2026-02-04', 'title': 'مرحلة البداية', 'body': 'وصف منشور.'},
                      {'date': '2026-05-04', 'title': 'مرحلة المتابعة', 'body': ''}]},
        {'kind': 'fact', 'code': 'fact-legacy', 'title': 'قيمة مفردة قديمة',
         'display': 'trend', 'value': 17, 'unit': 'عنصر', 'source': 'مرجع اصطناعي', 'order': 8},
        {'kind': 'fact', 'code': 'fact-invalid-ratio', 'title': 'قيمة تتجاوز الحد',
         'display': 'donut', 'value': 150, 'maximum': 100, 'source': 'مرجع اصطناعي', 'order': 9},
        {'kind': 'offer', 'code': 'offer-current', 'title': 'عرض متاح للاختبار',
         'start': stamp(-1), 'end': stamp(1), 'order': 10},
        {'kind': 'offer', 'code': 'offer-future', 'title': 'عرض مستقبلي للاختبار',
         'start': stamp(2), 'end': stamp(3), 'order': 11},
        {'kind': 'offer', 'code': 'offer-expired', 'title': 'عرض منته للاختبار',
         'start': stamp(-3), 'end': stamp(-2), 'order': 12},
        {'kind': 'poll', 'code': 'poll-synthetic', 'title': 'ما الخدمة التجريبية التي تفضلها؟',
         'qtype': 'single_choice', 'status': 'open', 'show_results': True, 'poll_style': 'quick',
         'options': [{'key': 'one', 'label': 'الخيار الأول'}, {'key': 'two', 'label': 'الخيار الثاني'}], 'order': 13},
    ]


def main():
    output = Path(os.environ.get('PX_QA_OUTPUT', str(ROOT / 'qa/public-discovery'))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    checks, page_errors, external_requests, screenshots, contrast_checks = [], [], [], [], []

    def mark(name):
        checks.append(name)
        print('PASS', name, flush=True)

    with TemporaryDirectory(prefix='px-public-discovery-') as directory:
        temp = Path(directory)
        with running_server(temp) as (origin, staff), sync_playwright() as playwright:
            credentials = next(account for account in json.loads((temp / 'accounts.json').read_text())
                               if account['email'] == 'admin@pulsex.test')
            auth = staff.post('/api/auth/login', json={'email': credentials['email'], 'password': credentials['password']})
            auth.raise_for_status()
            staff.headers.update({'X-CSRF': auth.json()['csrf'], 'Origin': origin})
            (temp / 'media').mkdir(parents=True, exist_ok=True)
            for source, name in [('icon-192.png', 'synthetic-logo.png'), ('icon-512.png', 'synthetic-logo-dark.png'),
                                 ('icon-192.png', 'synthetic-favicon.png')]:
                shutil.copyfile(ROOT / 'web' / source, temp / 'media' / name)

            config = deepcopy(staff.get('/api/admin/sites/' + AGENCY_ID).json()['draft'])
            config.update(title='جهة الاكتشاف التجريبية', subtitle='محتوى اصطناعي لاختبار الرحلات',
                          description='نبذة منشورة تبقى قابلة للقراءة عند تعذر الوسائط.', welcome=False,
                          template='fintech', logo='/media/synthetic-logo.png', logo_dark='/media/synthetic-logo-dark.png',
                          favicon='/media/synthetic-favicon.png', cover='/media/missing-synthetic-cover.mp4', cover_type='video',
                          records=fixture_records())
            published_config(staff, AGENCY_ID, config)
            event_config = deepcopy(staff.get('/api/admin/sites/event-demo').json()['draft'])
            event_config.update(title='فعالية الاكتشاف التجريبية', welcome=False, expected_entities=50,
                                public_participation_policy='archive-v1',
                                start=(datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
                                end=(datetime.now(timezone.utc) + timedelta(days=12)).isoformat())
            published_config(staff, 'event-demo', event_config)
            organization = next(item for item in staff.get('/api/admin/organizations').json()['organizations']
                                if item['id'] == 'org-01')
            participation = organization['participations'][0]
            updated = staff.patch('/api/admin/participations/' + participation['id'], json={'booth': 'QA-42'})
            updated.raise_for_status()
            person = staff.post('/api/admin/organizations/org-01/people', json={
                'name': PERSON_NAME, 'job_title': 'متحدثة تجريبية', 'person_role': 'speaker',
                'public_visible': True, 'email': PRIVATE_EMAIL, 'phone': PRIVATE_PHONE,
            })
            person.raise_for_status()
            person_id = person.json()['id']
            hidden = staff.post('/api/admin/organizations/org-01/people', json={'name': HIDDEN_NAME, 'public_visible': False})
            hidden.raise_for_status()
            public_bundle = staff.get('/api/public/site/agency-01').json()
            published_person = next(item for item in public_bundle['people'] if item['id'] == person_id)
            serialized = json.dumps(public_bundle['people'], ensure_ascii=False)
            assert PRIVATE_EMAIL not in serialized and PRIVATE_PHONE not in serialized and HIDDEN_NAME not in serialized
            mark('safe_public_people_projection_with_upcoming_archive_event')

            executable = os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_PATH') or os.environ.get('PX_QA_CHROMIUM') or shutil.which('chromium')
            browser = playwright.chromium.launch(executable_path=executable, args=['--no-sandbox', '--disable-dev-shm-usage'])
            context = browser.new_context(locale='ar', timezone_id='America/Los_Angeles',
                                          viewport={'width': 390, 'height': 844}, service_workers='block')
            context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=origin)

            def local_only(route):
                if route.request.url.startswith(origin + '/'):
                    route.continue_()
                else:
                    external_requests.append(route.request.url)
                    route.abort()

            context.route('**/*', local_only)
            page = context.new_page()
            page.on('pageerror', lambda error: page_errors.append(str(error)))

            def go(fragment='', path=AGENCY_PATH):
                page.goto(origin + path + fragment)
                expect(page.locator('#main-content')).to_be_visible(timeout=15000)

            def refresh_visible():
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")

            def screenshot(name):
                path = output / name
                page.screenshot(path=str(path), full_page=True)
                screenshots.append(str(path))

            def readable_dark_text(template, selector):
                # Check computed foregrounds against the colors painted by these
                # solid/gradient surfaces, including alpha layers and text opacity.
                # Screenshot review remains necessary for layout and occlusion.
                samples = page.locator(selector).evaluate_all(r"""nodes => nodes.map(node => {
                    const canvas = document.createElement('canvas');
                    canvas.width = canvas.height = 1;
                    const context = canvas.getContext('2d', {willReadFrequently:true});
                    const rgba = value => {
                        context.clearRect(0,0,1,1);
                        context.fillStyle = value;
                        context.fillRect(0,0,1,1);
                        return Array.from(context.getImageData(0,0,1,1).data, channel => channel/255);
                    };
                    const over = (front, back) => front.slice(0,3).map((value,i) =>
                        value*front[3]+back[i]*(1-front[3])).concat(1);
                    const layers = value => {
                        const result=[];let depth=0,start=0;
                        for(let i=0;i<value.length;i++) {
                            if(value[i]==='(')depth++;
                            if(value[i]===')')depth--;
                            if(value[i]===','&&depth===0){result.push(value.slice(start,i));start=i+1;}
                        }
                        result.push(value.slice(start));return result;
                    };
                    const ancestors=[];
                    for(let element=node;element;element=element.parentElement)ancestors.unshift(element);
                    let backgrounds=[[1,1,1,1]],opacity=1;
                    for(const element of ancestors) {
                        const style=getComputedStyle(element);
                        opacity*=Number(style.opacity);
                        const base=rgba(style.backgroundColor);
                        backgrounds=backgrounds.map(background=>over(base,background));
                        if(style.backgroundImage!=='none') {
                            for(const layer of layers(style.backgroundImage).reverse()) {
                                if(layer.trim()==='none')continue;
                                const stops=layer.match(/(?:rgba?|color)\([^()]*\)/g);
                                if(!stops?.length)throw new Error('Unsupported contrast background: '+layer);
                                backgrounds=backgrounds.flatMap(background=>stops.map(stop=>over(rgba(stop),background)));
                            }
                        }
                    }
                    const foreground=rgba(getComputedStyle(node).color);
                    foreground[3]*=opacity;
                    const luminance=color=>color.slice(0,3).reduce((sum,channel,index)=>
                        sum+[.2126,.7152,.0722][index]*(channel<=.04045?channel/12.92:((channel+.055)/1.055)**2.4),0);
                    const ratios=backgrounds.map(background=>{
                        const first=luminance(over(foreground,background)),second=luminance(background);
                        return (Math.max(first,second)+.05)/(Math.min(first,second)+.05);
                    });
                    return {text:node.textContent.trim(),minimum_ratio:Math.min(...ratios)};
                })""")
                assert samples, (template, selector, 'missing contrast target')
                for sample in samples:
                    assert sample['minimum_ratio'] >= 4.5, (template, selector, sample)
                    contrast_checks.append({'template': template, 'selector': selector, **sample})

            def fact(title):
                return page.locator('article.fact').filter(has=page.get_by_role('heading', name=title, exact=True))

            go('#section/people')
            search = page.get_by_role('searchbox', name='ابحث بالاسم أو الصفة أو الجهة')
            search.fill('سارة')
            page.get_by_label('الصفة المنشورة', exact=True).select_option('speaker')
            expect(page.locator('.person-card')).to_have_count(1)
            page.get_by_role('link', name='عرض البطاقة التعريفية', exact=True).click()
            expect(page.get_by_role('heading', name=PERSON_NAME, exact=True, level=1)).to_be_visible()
            assert PRIVATE_EMAIL not in page.locator('#main-content').inner_text()
            assert PRIVATE_PHONE not in page.locator('#main-content').inner_text()
            expect(page.get_by_text(HIDDEN_NAME, exact=True)).to_have_count(0)
            page.get_by_role('button', name='نسخ رابط البطاقة', exact=True).click()
            assert page.evaluate('navigator.clipboard.readText()') == origin + published_person['detail_path']
            screenshot('person-detail-mobile.png')
            page.get_by_role('link', name='العودة إلى دليل الأشخاص', exact=True).click()
            expect(search).to_have_value('سارة')
            expect(page.get_by_label('الصفة المنشورة', exact=True)).to_have_value('speaker')
            mark('person_hash_detail_safe_fields_canonical_share_and_filter_return')

            page.get_by_role('link', name='عرض البطاقة التعريفية', exact=True).click()
            withdrawn = staff.patch('/api/admin/organizations/org-01/people/' + person_id, json={'public_visible': False})
            withdrawn.raise_for_status()
            refresh_visible()
            expect(page.get_by_role('heading', name='هذا المحتوى غير متاح', exact=True, level=1)).to_be_visible()
            expect(page.get_by_text(PERSON_NAME, exact=True)).to_have_count(0)
            expect(page.locator('[data-nav-key="people"]')).to_have_count(0)
            mark('person_withdrawal_clears_open_detail_and_navigation')
            restored = staff.patch('/api/admin/organizations/org-01/people/' + person_id, json={'public_visible': True})
            restored.raise_for_status()
            refresh_visible()
            expect(page.get_by_role('heading', name=PERSON_NAME, exact=True, level=1)).to_be_visible()
            context.set_offline(True)
            expect(page.get_by_role('heading', name='هذا المحتوى غير متاح', exact=True, level=1)).to_be_visible()
            context.set_offline(False)
            refresh_visible()
            expect(page.get_by_role('heading', name=PERSON_NAME, exact=True, level=1)).to_be_visible(timeout=15000)
            mark('people_hidden_on_connection_loss_and_revalidated_on_return')

            go('#section/services')
            service_search = page.get_by_role('searchbox', name='ابحث في الخدمات والمنتجات')
            service_search.fill('مَنصة سداد')
            page.get_by_label('نوع ما يتم عرضه', exact=True).select_option('platform')
            expect(page.locator('.directory-results article.card')).to_have_count(1)
            expect(page.get_by_text('خدمة غير منشورة للاختبار', exact=True)).to_have_count(0)
            page.get_by_role('link', name='عرض التفاصيل', exact=True).click()
            expect(page.get_by_role('heading', name='منصة سداد تجريبية', exact=True, level=1)).to_be_visible()
            page.get_by_role('link', name='العودة إلى القسم', exact=True).click()
            expect(service_search).to_have_value('مَنصة سداد')
            expect(page.get_by_label('نوع ما يتم عرضه', exact=True)).to_have_value('platform')
            page.reload()
            expect(service_search).to_have_value('مَنصة سداد')
            assert 'type=platform' in page.url
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
            screenshot('services-filter-mobile.png')
            service_search.fill('لا يوجد تطابق اصطناعي')
            expect(page.get_by_text('لا توجد نتائج مطابقة', exact=True)).to_be_visible()
            page.get_by_role('button', name='مسح البحث والتصفية', exact=True).click()
            expect(page.locator('.directory-results article.card')).to_have_count(2)
            mark('published_service_subtypes_arabic_search_state_and_empty_reset')

            go('#section/event', '/e/demo')
            page.get_by_role('searchbox', name='ابحث باسم الجهة أو الجناح أو التصنيف').fill('QA-42')
            expect(page.locator('.directory-results .agency-card')).to_have_count(1)
            expect(page.get_by_role('heading', name='جهة الاكتشاف التجريبية', exact=True)).to_be_visible()
            go('', '/e/demo')
            available_agencies = len(staff.get('/api/public/site/demo').json()['agencies'])
            expect(page.locator('.event-stats > strong')).to_have_text(str(available_agencies))
            expect(page.locator('.event-stats')).to_contain_text('عدد الجهات المخطط له: 50')
            go('#section/events', '/')
            page.get_by_role('searchbox', name='ابحث عن فعالية').fill('الاكتشاف')
            page.get_by_label('موعد الفعالية', exact=True).select_option('upcoming')
            expect(page.locator('.directory-results .event-card')).to_have_count(1)
            mark('agency_booth_search_and_published_event_status_filter')

            go('#section/facts')
            ratio = fact('نسبة تجريبية منشورة')
            expect(ratio.get_by_role('img')).to_be_visible()
            background = ratio.locator('.fact-donut-chart').evaluate('node => getComputedStyle(node).backgroundImage')
            assert 'conic-gradient' in background and '25%' in background
            comparison = fact('مقارنة قيم منشورة')
            expect(comparison.get_by_role('table')).to_be_visible()
            bars = comparison.locator('.fact-comparison-bar')
            widths = bars.evaluate_all('nodes => nodes.map(node => node.getBoundingClientRect().width)')
            assert len(widths) == 2 and widths[0] > 0 and abs(widths[1] - widths[0] * 2) <= 2
            trend = fact('اتجاه نقاط منشورة')
            expect(trend.get_by_role('table')).to_be_visible()
            points = trend.locator('polyline').get_attribute('points').split()
            assert len(points) == 3 and len({point.split(',')[1] for point in points}) > 1
            legacy = fact('قيمة مفردة قديمة')
            expect(legacy).to_contain_text('قيمة منشورة مفردة')
            expect(legacy.locator('svg,progress,.fact-donut-chart')).to_have_count(0)
            invalid_ratio = fact('قيمة تتجاوز الحد')
            expect(invalid_ratio).to_contain_text('لا يمكن رسم نسبة')
            expect(invalid_ratio.locator('.fact-donut-chart')).to_have_count(0)
            day = page.evaluate("new Intl.NumberFormat('ar-YE').format(4)")
            expect(page.locator('time[datetime="2026-02-04"]')).to_contain_text(day)
            page.set_viewport_size({'width': 1440, 'height': 1000})
            # Cards keep their own rectangular layout; only the inner ratio
            # visualization receives the ring background and pseudo-element.
            assert ratio.evaluate("node => getComputedStyle(node, '::before').content") in ('none', 'normal')
            assert invalid_ratio.evaluate("node => getComputedStyle(node, '::before').content") in ('none', 'normal')
            assert page.locator('#app').evaluate("node => [...node.childNodes].filter(x => x.nodeType === Node.TEXT_NODE).every(x => !['null','undefined'].includes(x.textContent.trim()))")
            screenshot('published-facts-desktop.png')
            mark('real_ratio_signed_comparison_ordered_trend_timeline_and_scalar_fallback')

            go('#section/about')
            video = page.locator('.about-block video')
            expect(video).to_have_attribute('controls', '')
            expect(video).to_have_attribute('preload', 'metadata')
            assert video.get_attribute('autoplay') is None
            expect(page.locator('.about-block .media-unavailable')).to_be_visible(timeout=15000)
            expect(page.locator('.about-block')).to_contain_text('نبذة منشورة تبقى قابلة للقراءة')
            expect(page.locator('link[rel="icon"]')).to_have_attribute('href', '/media/synthetic-favicon.png')
            page.emulate_media(color_scheme='dark')
            expect(page.locator('.site-topbar [data-logo-context="header"]')).to_have_attribute('src', '/media/synthetic-logo-dark.png')
            page.emulate_media(color_scheme='light')
            expect(page.locator('.site-topbar [data-logo-context="header"]')).to_have_attribute('src', '/media/synthetic-logo.png')
            mark('native_cover_video_controls_error_fallback_favicon_and_dark_logo')

            for fragment in ['', '#section/offers']:
                go(fragment)
                expect(page.get_by_role('heading', name='عرض متاح للاختبار', exact=True)).to_be_visible()
                expect(page.get_by_text('عرض مستقبلي للاختبار', exact=True)).to_have_count(0)
                expect(page.get_by_text('عرض منته للاختبار', exact=True)).to_have_count(0)
            for code in ['offer-future', 'offer-expired']:
                go('#item/agency-01/' + code)
                expect(page.get_by_role('heading', name='هذا المحتوى غير متاح', exact=True, level=1)).to_be_visible()
            mark('offer_windows_match_home_section_and_direct_detail')

            go('#item/agency-01/poll-synthetic')
            first_choice = page.get_by_label('الخيار الأول', exact=True)
            first_choice.check()
            page.get_by_role('button', name='إرسال التصويت', exact=True).click()
            results = page.locator('[data-results="poll-synthetic"]')
            expect(results).to_contain_text('1 أصوات مستلمة', timeout=15000)
            result_pattern = '**/api/public/site/agency-01/results'
            response = staff.get('/api/public/site/agency-01/results').json()

            def omit_result(route):
                route.fulfill(json={**response, 'polls': {}})

            page.route(result_pattern, omit_result)
            refresh_visible()
            expect(results).to_contain_text('لم تعد نتائج هذا التصويت متاحة')
            expect(results).not_to_contain_text('1 أصوات مستلمة')
            page.unroute(result_pattern, omit_result)
            refresh_visible()
            expect(results).to_contain_text('1 أصوات مستلمة')
            mark('authoritative_result_omission_clears_previous_numbers')

            def fail_result(route):
                route.fulfill(status=503, json={'detail': 'SYNTHETIC_UNAVAILABLE'})

            page.route(result_pattern, fail_result)
            refresh_visible()
            expect(results).to_contain_text('أُخفيت الأرقام السابقة')
            expect(results).not_to_contain_text('1 أصوات مستلمة')
            page.unroute(result_pattern, fail_result)
            refresh_visible()
            expect(results).to_contain_text('1 أصوات مستلمة')
            mark('result_transport_failure_clears_previous_numbers_and_recovers')

            second_choice = page.get_by_label('الخيار الثاني', exact=True)
            second_choice.check()
            withdrawn_results = deepcopy(config)
            next(record for record in withdrawn_results['records'] if record['code'] == 'poll-synthetic')['show_results'] = False
            published_config(staff, AGENCY_ID, withdrawn_results)
            refresh_visible()
            expect(page.get_by_role('button', name='تحميل النسخة المنشورة', exact=True)).to_be_visible(timeout=15000)
            expect(page.get_by_role('button', name='إرسال التصويت', exact=True)).to_be_disabled()
            expect(second_choice).to_be_checked()
            expect(results).not_to_contain_text('1 أصوات مستلمة')
            screenshot('poll-version-change-open-detail.png')
            page.get_by_role('button', name='تحميل النسخة المنشورة', exact=True).click()
            expect(page.get_by_role('heading', name='ما الخدمة التجريبية التي تفضلها؟', exact=True, level=1)).to_be_visible()
            expect(page.locator('[data-results]')).to_have_count(0)
            expect(page.get_by_text('نتائج هذا التصويت غير منشورة للجمهور.', exact=True)).to_be_visible()
            assert page.url.endswith('#item/agency-01/poll-synthetic')
            mark('publication_mismatch_disables_old_poll_preserves_answer_and_reload_route')

            for template, stage in [('rts_tech', '.expo-rts-stage'), ('easy_finance', '.expo-easy-stage'), ('tharawat_finance', '.expo-tharawat-stage')]:
                authored = {**deepcopy(config), 'template': template, 'cover': ''}
                published_config(staff, AGENCY_ID, authored)
                go()
                expect(page.locator(stage)).to_be_visible()
                expect(page.get_by_text('عرض مستقبلي للاختبار', exact=True)).to_have_count(0)
                expect(page.get_by_text('عرض منته للاختبار', exact=True)).to_have_count(0)
                empty_config = {**authored, 'records': []}
                published_config(staff, AGENCY_ID, empty_config)
                page.reload()
                expect(page.locator(stage + ' .expo-empty')).to_be_visible()
                text = page.locator(stage).inner_text()
                for invented in ['Digital Transformation', 'FinTech Platforms', 'الحصالة والكسر المباشر', '360°']:
                    assert invented not in text
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                if template != 'easy_finance':
                    readable_dark_text(template, stage + ' h1')
                else:
                    readable_dark_text(template, '.expo-easy-phone .expo-empty p')
                readable_dark_text(template, '.exhibition-closing p')
                if template == 'rts_tech':
                    readable_dark_text(template, '.exhibition-footer p, .exhibition-footer small, .exhibition-footer .text-btn')
                screenshot('empty-' + template + '-mobile.png')
                mark('authored_only_' + template + '_with_honest_empty_state')

            assert not page_errors, page_errors
            assert not external_requests, external_requests
            browser.close()

    report = {'status': 'passed', 'scope': 'native Chromium public UI with synthetic local server and isolated SQLite',
              'checks': checks, 'passed': len(checks), 'page_errors': page_errors,
              'external_requests': external_requests, 'screenshots': screenshots, 'dark_surface_contrast': contrast_checks,
              'limitations': ['service workers blocked', 'no provider or production calls',
                              'result omission and failure are explicit response fault injections']}
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
