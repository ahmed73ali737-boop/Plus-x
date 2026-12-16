"""Prepared real Chromium/HTTP analytics acceptance; not executed during implementation.

Run only in the separately authorized verification phase with PYTHONPATH=.:tests.
PX_CHROMIUM_EXECUTABLE selects Chromium; PX_QA_OUTPUT selects the artifact directory.
Fixtures append a synthetic published schema and received rows to the disposable
SQLite database. Report, snapshot, CSV and rule actions then use real HTTP/UI.
This does not exercise collection, publication, tenant billing or provider delivery.
"""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from harness_support import sqlite_connection
from test_admission_http_ack import running_server


ROOT = Path(__file__).resolve().parents[1]
SITE = 'agency-01'
METRICS = '/api/admin/sites/platform/metrics'
HISTORY = METRICS + '/history'
SNAPSHOT_NAME = 'Synthetic retained aggregate'
RULE_NAME = 'Synthetic received-visit threshold'
PRIVATE_EMAIL = 'PRIVATE_METRICS_CONTACT@example.test'
PRIVATE_NOTE = 'PRIVATE_METRICS_WRITTEN_NOTE'


def json_ok(response):
    assert response.ok, f'Unexpected HTTP {response.status}: {response.text()}'
    return response.json()


def no_private(value):
    encoded = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    assert 'PRIVATE_METRICS_' not in encoded, 'Aggregate output contains a synthetic private sentinel'


def received_row(db, version, kind, at, payload, target=''):
    ident = uuid4().hex
    db.execute('''INSERT INTO px_submissions
        (id,site_id,event_id,version,kind,visitor_id,session_id,source,target,payload,
         client_time,received_at,fingerprint,dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (ident, SITE, 'event-demo', version, kind, 'PRIVATE_METRICS_BROWSER_' + ident,
         'PRIVATE_METRICS_SESSION_' + ident, 'web', target, json.dumps(payload),
         at.isoformat(), at.isoformat(), hashlib.sha256(ident.encode()).hexdigest(), 'analytics-qa-' + ident))


def seed_received_fixture(database):
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(hours=1)
    start = end - timedelta(hours=1)
    options = [{'key': 'north', 'label': 'North'}, {'key': 'south', 'label': 'South'}]

    def question(code, qtype, **values):
        return {'kind': 'question', 'code': code, 'title': 'Synthetic ' + code,
                'qtype': qtype, 'form_id': 'main', 'enabled': True, 'required': True, **values}

    with sqlite_connection(database) as db:
        original, version = db.execute('SELECT draft,published_version FROM px_sites WHERE id=?', (SITE,)).fetchone()
        config = json.loads(original)
        version += 1
        config['records'] = [
            question('segment', 'single_choice', options=[{'key': 'a', 'label': 'Segment A'}, {'key': 'b', 'label': 'Segment B'}]),
            question('matrix', 'matrix', rows=['Clarity', 'Value'], min=1, max=5),
            question('allocation', 'allocation', options=options),
            question('ranking', 'ranking', options=options),
            question('scale', 'rating', min=1, max=5),
            question('recommend', 'nps'), question('comment', 'long_text'),
        ]
        config['rating_criteria'] = [{'key': 'quality', 'label': 'Synthetic quality', 'weight': 100}]
        config['rating_scoring'] = 'weighted'
        encoded = json.dumps(config, ensure_ascii=False)
        db.execute('INSERT INTO px_site_versions(site_id,version,config,published_at) VALUES (?,?,?,?)',
                   (SITE, version, encoded, (start - timedelta(days=1)).isoformat()))
        db.execute('UPDATE px_sites SET draft=?,draft_rev=draft_rev+1,published_version=? WHERE id=?',
                   (encoded, version, SITE))
        for current, count in ((True, 6), (False, 3)):
            at = start + timedelta(minutes=10) if current else start - timedelta(minutes=50)
            for _ in range(count):
                received_row(db, version, 'survey', at, {'answers': {
                    'segment': 'a', 'matrix': {'Clarity': 4 if current else 2, 'Value': 2 if current else 4},
                    'allocation': {'north': 70 if current else 25, 'south': 30 if current else 75},
                    'ranking': ['north', 'south'] if current else ['south', 'north'],
                    'scale': 4 if current else 2, 'recommend': 9 if current else 6,
                    'comment': 'PRIVATE_METRICS_SURVEY_TEXT',
                }}, 'main')
            for _ in range(2 if current else 1):
                received_row(db, version, 'visit', at, {})
        received_row(db, version, 'follow', start + timedelta(minutes=15), {
            'name': 'PRIVATE_METRICS_NAME', 'email': PRIVATE_EMAIL, 'message': PRIVATE_NOTE,
            'consent': True, 'marketing': False,
        })
        received_row(db, version, 'feedback', start + timedelta(minutes=15), {
            'rating': 4, 'criteria': {'quality': 5}, 'note': PRIVATE_NOTE,
        }, SITE + ':general')
    return {'start': start, 'end': end, 'version': version, 'cohort': f'{SITE} / v{version} / segment'}


def ui_json(page, action, path, method='GET', query_matches=lambda query: True):
    with page.expect_response(lambda response: response.request.method == method
                              and urlsplit(response.url).path == path
                              and query_matches(parse_qs(urlsplit(response.url).query))) as observed:
        action()
    response = observed.value
    assert response.ok, f'Unexpected UI HTTP {response.status}: {response.text()}'
    return response.json()


def open_metrics(page):
    page.locator('#admin-nav').get_by_role('button', name='النتائج والتقارير', exact=True).click()
    expect(page.locator('.metrics-dashboard')).to_contain_text('آخر تحديث ناجح')
    history = page.locator('.metrics-history')
    expect(history.get_by_role('button', name='تحديث سجل التقارير والتنبيهات', exact=True)).to_be_enabled()
    return history


def main():
    output = Path(os.environ.get('PX_QA_OUTPUT', str(ROOT / 'qa/analytics-history'))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    result = {'status': 'failed', 'backend': 'SQLite', 'checks': [], 'screenshots': [],
              'page_errors': [], 'blocked_external_requests': [],
              'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'source_sha': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, check=True,
                                           capture_output=True, text=True).stdout.strip(),
              'limitations': ['Synthetic loopback accounts and fixture rows only',
                              'Fixture provisioning does not establish collection or publication acceptance',
                              'Platform history avoids tenant quota and legal-hold fixture setup',
                              'No provider, PostgreSQL, mobile accessibility or deployment acceptance']}

    def mark(name):
        result['checks'].append(name)
        print('PASS', name, flush=True)

    def screenshot(page, filename):
        page.screenshot(path=str(output / filename), full_page=True)
        result['screenshots'].append(filename)

    try:
        with TemporaryDirectory(prefix='px-analytics-browser-') as folder:
            temp = Path(folder)
            try:
                with running_server(temp) as (base, _), sync_playwright() as playwright:
                    fixture = seed_received_fixture(temp / 'http.sqlite')
                    options = {'headless': True, 'args': ['--no-sandbox', '--disable-dev-shm-usage']}
                    if os.environ.get('PX_CHROMIUM_EXECUTABLE'):
                        options['executable_path'] = os.environ['PX_CHROMIUM_EXECUTABLE']
                    browser = playwright.chromium.launch(**options)
                    try:
                        result['browser_version'] = browser.version
                        context = browser.new_context(base_url=base, locale='ar-YE', timezone_id='UTC',
                                                      service_workers='block', viewport={'width': 1360, 'height': 1000})

                        def local_only(route):
                            if route.request.url.startswith(base + '/'):
                                route.continue_()
                            else:
                                result['blocked_external_requests'].append(urlsplit(route.request.url).netloc)
                                route.abort()

                        context.route('**/*', local_only)
                        accounts = json.loads((temp / 'accounts.json').read_text())
                        admin = next(account for account in accounts if account['role'] == 'platform')
                        auth = json_ok(context.request.post('/api/auth/login', data={
                            'email': admin['email'], 'password': admin['password']}))
                        context.set_extra_http_headers({'X-CSRF': auth['csrf'], 'Origin': base})
                        page = context.new_page()
                        page.set_default_timeout(20000)
                        page.on('pageerror', lambda error: result['page_errors'].append(str(error)))
                        page.on('dialog', lambda dialog: dialog.accept())
                        page.goto('/admin')
                        workspace = page.get_by_label('مساحة العمل', exact=True)
                        expect(workspace).to_have_value('platform')
                        history = open_metrics(page)
                        dashboard = page.locator('.metrics-dashboard')
                        expect(dashboard).not_to_contain_text(PRIVATE_EMAIL)
                        expect(history).to_contain_text('30 يومًا')
                        expect(history).to_contain_text('20 لقطة')
                        expect(history).to_contain_text('السجلات المالية وسجلات الإثبات')

                        page.get_by_label('المقارنة الزمنية', exact=True).select_option('previous_period')
                        page.get_by_role('button', name='تطبيق الفلاتر', exact=True).click()
                        expect(dashboard).to_contain_text('حدد بداية ونهاية صريحتين')
                        page.get_by_label('الاستلام من — توقيت جهازك', exact=True).fill(fixture['start'].strftime('%Y-%m-%dT%H:%M'))
                        page.get_by_label('الاستلام قبل — توقيت جهازك', exact=True).fill(fixture['end'].strftime('%Y-%m-%dT%H:%M'))
                        page.get_by_label('نوع البيانات', exact=True).select_option('survey')
                        page.get_by_label('مصدر البيانات', exact=True).select_option('web')
                        page.get_by_label('فترات الرسم حسب UTC', exact=True).select_option('hour')
                        page.get_by_label('تجميع السجلات', exact=True).select_option('question')
                        page.get_by_label('السؤال الفئوي والنسخة', exact=True).select_option(fixture['cohort'])
                        filtered = ui_json(page, lambda: page.get_by_role('button', name='تطبيق الفلاتر', exact=True).click(),
                                           METRICS, query_matches=lambda query: query.get('kind') == ['survey']
                                           and query.get('cohort') == [fixture['cohort']])
                        key = lambda code: f"{SITE} / v{fixture['version']} / {code}"
                        assert filtered['counts'] == {'survey': 6}
                        assert filtered['matrix'][key('matrix')]['rows'][0]['average'] == 4
                        assert filtered['allocations'][key('allocation')]['total_points'] == 600
                        assert filtered['rankings'][key('ranking')]['options'][0]['mean_rank'] == 1
                        assert filtered['scales'][key('scale')]['average'] == 4
                        assert filtered['comparison']['duration_seconds'] == 3600
                        assert datetime.fromisoformat(filtered['comparison']['previous']['received_until']) == fixture['start']
                        assert filtered['time_series']['bucket'] == 'hour'
                        assert filtered['groups']['not_people'] is True and filtered['groups']['identity_join'] is False
                        assert filtered['groups']['rows'][0]['record_count'] == 6
                        assert all(not score['suppressed'] for score in filtered['groups']['rows'][0]['scores'])
                        no_private(filtered)
                        expect(dashboard.get_by_role('heading', name='مقارنة الفترة السابقة المتساوية', exact=True)).to_be_visible()
                        dashboard.get_by_text('عرض توزيع درجات كل صف', exact=True).click()
                        expect(dashboard.get_by_role('columnheader', name='مقام الصف', exact=True)).to_be_visible()
                        export_link = page.get_by_role('link', name='تنزيل ملخص الأرقام CSV — بالفلاتر المطبقة', exact=True)
                        query = parse_qs(urlsplit(export_link.get_attribute('href')).query)
                        assert query['comparison'] == ['previous_period'] and query['bucket'] == ['hour']
                        assert query['kind'] == ['survey'] and query['source'] == ['web'] and query['cohort'] == [fixture['cohort']]
                        mark('advanced_filters_render_versioned_matrix_allocation_ranking_scale_utc_and_safe_groups')

                        # Include the private-bearing receipt kinds in the saved calculation.
                        page.get_by_label('نوع البيانات', exact=True).select_option('')
                        current = ui_json(page, lambda: page.get_by_role('button', name='تطبيق الفلاتر', exact=True).click(),
                                          METRICS, query_matches=lambda query: 'kind' not in query and query.get('cohort') == [fixture['cohort']])
                        assert current['counts']['follow'] == 1 and current['counts']['feedback'] == 1
                        expect(history.get_by_role('button', name='حفظ لقطة جديدة للفلاتر المطبقة', exact=True)).to_be_enabled()
                        history.get_by_label('اسم اللقطة', exact=True).fill(SNAPSHOT_NAME)
                        created = ui_json(page, lambda: history.get_by_role('button', name='حفظ لقطة جديدة للفلاتر المطبقة', exact=True).click(),
                                          HISTORY + '/snapshots', 'POST')['snapshot']
                        snapshot_path = HISTORY + '/snapshots/' + created['id']
                        assert datetime.fromisoformat(created['expires_at']) - datetime.fromisoformat(created['created_at']) == timedelta(days=30)
                        expect(history.get_by_text(SNAPSHOT_NAME, exact=True)).to_be_visible()
                        saved = ui_json(page, lambda: history.get_by_role('button', name='عرض اللقطة', exact=True).click(), snapshot_path)
                        assert saved['report']['counts']['follow'] == 1
                        assert 'follow_requests' not in saved['report'] and 'feedback_notes' not in saved['report']
                        no_private(saved)
                        expect(history.get_by_role('heading', name='لقطة محفوظة · ' + SNAPSHOT_NAME, exact=True)).to_be_visible()
                        with page.expect_download() as downloaded:
                            history.get_by_role('link', name='تنزيل كامل مجاميع اللقطة CSV', exact=True).click()
                        csv_path = output / 'aggregate-snapshot.csv'
                        downloaded.value.save_as(str(csv_path))
                        csv_text = csv_path.read_text(encoding='utf-8-sig')
                        no_private(csv_text)
                        csv_rows = list(csv.DictReader(io.StringIO(csv_text)))
                        assert {'matrix', 'allocations', 'rankings', 'comparison'} <= {row['section'] for row in csv_rows}
                        with sqlite_connection(temp / 'http.sqlite') as db:
                            payload, size, tenant = db.execute('SELECT payload,size_bytes,tenant_id FROM px_analytics_snapshots WHERE id=?', (created['id'],)).fetchone()
                            assert size == len(payload.encode('utf-8')) <= 524288 and tenant is None
                            assert json.loads(payload) == saved['report']
                            received_row(db, fixture['version'], 'visit', fixture['start'] + timedelta(minutes=25), {})
                        assert json_ok(context.request.get(snapshot_path))['report']['counts']['visit'] == 2
                        refreshed = ui_json(page, lambda: page.get_by_role('button', name='تحديث الآن', exact=True).click(), METRICS)
                        assert refreshed['counts']['visit'] == 3
                        screenshot(page, 'saved-aggregate.png')
                        page.reload()
                        history = open_metrics(page)
                        expect(history.get_by_text(SNAPSHOT_NAME, exact=True)).to_be_visible()
                        saved_again = ui_json(page, lambda: history.get_by_role('button', name='عرض اللقطة', exact=True).click(), snapshot_path)
                        assert saved_again['report'] == saved['report']
                        mark('snapshot_persists_across_reload_stays_immutable_and_downloads_private_free_csv')

                        report = json_ok(context.request.get(METRICS))
                        counter = next(item for item in report['local_alert_options'] if item['section'] == 'counts' and item['metric'] == 'visit')
                        history.get_by_label('اسم قاعدة التنبيه', exact=True).fill(RULE_NAME)
                        history.get_by_label('المؤشر المحفوظ', exact=True).select_option(counter['id'])
                        history.get_by_label('شرط المقارنة', exact=True).select_option('gte')
                        history.get_by_label('قيمة الحد', exact=True).fill('1')
                        history.get_by_label('نافذة الاستلام — آخر عدد من الساعات', exact=True).fill('24')
                        history.get_by_label('فترة التهدئة بين تنبيهين — دقائق', exact=True).fill('60')
                        rule = ui_json(page, lambda: history.get_by_role('button', name='إضافة قاعدة محلية', exact=True).click(),
                                       HISTORY + '/rules', 'POST')['rule']
                        rule_path = HISTORY + '/rules/' + rule['id']
                        card = history.locator('section.card.mini').filter(has=page.get_by_role('heading', name=RULE_NAME, exact=True))
                        monitor = history.locator('.schedule-monitor')
                        state_filter = monitor.get_by_label('حالة الجدولة')
                        state_filter.select_option('due')
                        expect(history.get_by_text('لا توجد قواعد بهذه الحالة.')).to_be_visible()
                        state_filter.select_option('unconfigured')
                        card.get_by_text('اختيار جدولة جديدة أو إعادة تأكيدها').click()
                        card.get_by_label('الفاصل الذي تختاره').fill('30')
                        consent = card.locator('.analytics-schedule input[type=checkbox]')
                        expect(consent).not_to_be_checked()
                        consent.check()
                        enabled = ui_json(page, lambda: card.get_by_role('button', name='حفظ الموافقة وتفعيل الجدولة المحلية').click(),
                                          rule_path + '/schedule', 'PUT')
                        assert enabled['schedule']['status'] == 'scheduled'
                        expect(card.get_by_role("button", name="إيقاف الجدولة")).to_be_visible()
                        state_filter.select_option('scheduled')
                        expect(card.get_by_role('button', name='إيقاف الجدولة')).to_be_visible()
                        first = ui_json(page, lambda: card.get_by_role('button', name='تقييم الآن', exact=True).click(), rule_path + '/evaluate', 'POST')
                        assert first['evaluation']['status'] == 'triggered' and first['evaluation']['delivery'] == 'in_app_only'
                        assert first['evaluation']['value'] == 4
                        page.reload()
                        history = open_metrics(page)
                        card = history.locator('section.card.mini').filter(has=page.get_by_role('heading', name=RULE_NAME, exact=True))
                        history.locator('.schedule-monitor').get_by_label('حالة الجدولة').select_option('scheduled')
                        stopped = ui_json(page, lambda: card.get_by_role('button', name='إيقاف الجدولة').click(),
                                          rule_path + '/schedule', 'PUT')
                        assert stopped['schedule']['state'] == 'paused'
                        expect(card.get_by_text('الجدولة موقوفة', exact=True)).to_be_visible()
                        mark('schedule_monitor_filter_explicit_consent_reload_and_pause')
                        second = ui_json(page, lambda: card.get_by_role('button', name='تقييم الآن', exact=True).click(), rule_path + '/evaluate', 'POST')
                        assert second['evaluation']['status'] == 'cooldown'
                        assert second['rule']['last_triggered_at'] == first['rule']['last_triggered_at']
                        paused = ui_json(page, lambda: card.get_by_role('button', name='إيقاف القاعدة', exact=True).click(), rule_path, 'PATCH')
                        assert paused['rule']['enabled'] is False
                        disabled = ui_json(page, lambda: card.get_by_role('button', name='تقييم الآن', exact=True).click(), rule_path + '/evaluate', 'POST')
                        assert disabled['evaluation']['status'] == 'disabled'
                        assert disabled['rule']['last_triggered_at'] == first['rule']['last_triggered_at']
                        screenshot(page, 'local-rule-cooldown.png')
                        ui_json(page, lambda: card.get_by_role('button', name='حذف القاعدة', exact=True).click(), rule_path, 'DELETE')
                        expect(card).to_have_count(0)
                        with sqlite_connection(temp / 'http.sqlite') as db:
                            assert db.execute('SELECT count(*) FROM px_analytics_rules WHERE id=?', (rule['id'],)).fetchone()[0] == 0
                            assert db.execute('SELECT count(*) FROM px_analytics_events WHERE rule_id=?', (rule['id'],)).fetchone()[0] == 1
                        assert len(json_ok(context.request.get(HISTORY))['events']) == 1
                        alert = json_ok(context.request.get(HISTORY))['events'][0]
                        assert alert['review']['state'] == 'open'
                        expect(history).to_contain_text('لا يوجد مسار إحالة مهيأ')
                        expect(history.get_by_role('button', name='طلب تسليم مرجع التنبيه')).to_have_count(0)
                        delivery = history.get_by_label('حالة إحالة التنبيه')
                        delivery.select_option('due')
                        expect(history).to_contain_text('لا توجد تنبيهات بهذه الحالة.')
                        delivery.select_option('none')
                        expect(history).to_contain_text('دون طلب إحالة')
                        attempts = history.get_by_label('عدد محاولات الإحالة')
                        evidence = history.get_by_role('link', name='تنزيل حالات التنبيهات المصفاة CSV')
                        attempts.select_option('repeated')
                        expect(evidence).to_have_count(0)
                        attempts.select_option('all')
                        with page.expect_download() as download:
                            evidence.click()
                        raw = Path(download.value.path()).read_text(encoding='utf-8-sig')
                        data = list(csv.DictReader(io.StringIO(raw)))
                        assert len(data)==1 and data[0]['event_id']==alert['id']
                        assert data[0]['handoff_status']=='none' and PRIVATE_EMAIL not in raw and RULE_NAME not in raw
                        delivery.select_option('all')
                        review_url = HISTORY + '/events/' + alert['id'] + '/review'
                        history.get_by_label('مدة التأجيل بالدقائق').fill('30')
                        delayed = ui_json(page, lambda: history.get_by_role('button', name='تأجيل التنبيه').click(), review_url, 'PUT')
                        assert delayed['review']['state'] == 'snoozed'
                        expect(history).to_contain_text('مؤجل حتى')
                        history.get_by_label('حالة مراجعة التنبيهات').select_option('open')
                        expect(history).to_contain_text('لا توجد تنبيهات بهذه الحالة.')
                        history.get_by_label('حالة مراجعة التنبيهات').select_option('snoozed')
                        ack = ui_json(page, lambda: history.get_by_role('button', name='تأكيد مراجعة التنبيه').click(), review_url, 'PUT')
                        assert ack['review']['state'] == 'acknowledged'
                        page.reload()
                        history = open_metrics(page)
                        expect(history).to_contain_text('تمت المراجعة · آخر تعديل')
                        screenshot(page, 'private-alert-review.png')
                        reopened = ui_json(page, lambda: history.get_by_role('button', name='إعادة فتح التنبيه').click(), review_url, 'PUT')
                        assert reopened['review']['state'] == 'open' and reopened['review']['revision'] == 3
                        mark('in_app_alert_snooze_filter_acknowledge_reload_reopen')
                        mark('explicit_rule_evaluation_persists_one_event_and_cooldown_across_reload_then_disables_and_deletes')

                        workspace = page.get_by_label('مساحة العمل', exact=True)
                        workspace.select_option(SITE)
                        expect(page.locator('.metrics-dashboard')).to_contain_text(PRIVATE_EMAIL)
                        expect(page.get_by_role('link', name='تصدير السجلات الأصلية الخاصة بهذه المساحة', exact=True)).to_have_attribute('href', '/api/admin/sites/' + SITE + '/export')
                        delayed = []
                        agency_metrics = '/api/admin/sites/' + SITE + '/metrics'

                        def hold_response(route):
                            response = route.fetch()
                            assert response.ok, response.text()
                            assert PRIVATE_EMAIL in response.text()
                            delayed.append((route, response))

                        page.route('**' + agency_metrics, hold_response)
                        with page.expect_request(lambda request: urlsplit(request.url).path == agency_metrics):
                            page.get_by_role('button', name='تحديث الآن', exact=True).click()
                        expect(page.locator('.metrics-dashboard')).not_to_contain_text(PRIVATE_EMAIL)
                        workspace.select_option('platform')
                        expect(page.locator('.metrics-dashboard')).to_contain_text('ملخص المساحات المسموح بها لحسابك')
                        assert delayed, 'The outgoing private report request was not captured'
                        # Match the held request itself and wait for its body before checking the UI.
                        with page.expect_request_finished(lambda request: request == delayed[0][0].request) as stale:
                            delayed[0][0].fulfill(response=delayed[0][1])
                        assert stale.value.response().ok
                        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                        page.unroute('**' + agency_metrics, hold_response)
                        expect(workspace).to_have_value('platform')
                        expect(page.locator('.metrics-dashboard')).not_to_contain_text(PRIVATE_EMAIL)
                        expect(page.locator('.metrics-dashboard')).not_to_contain_text(PRIVATE_NOTE)
                        expect(page.locator('a[href="/api/admin/sites/agency-01/export"]')).to_have_count(0)
                        expect(page.locator('.metrics-history').get_by_text(SNAPSHOT_NAME, exact=True)).to_be_visible()
                        screenshot(page, 'context-isolation.png')
                        mark('late_private_agency_response_cannot_restore_sensitive_rows_or_export_controls_after_context_switch')
                        assert not result['page_errors'], result['page_errors']
                        result['status'] = 'passed'
                    finally:
                        browser.close()
            finally:
                if (temp / 'server.log').exists():
                    shutil.copy2(temp / 'server.log', output / 'server.log')
    except BaseException:
        result['error'] = traceback.format_exc()
        raise
    finally:
        (output / 'browser.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
