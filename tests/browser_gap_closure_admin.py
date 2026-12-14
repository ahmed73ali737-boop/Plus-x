"""Real HTTP + Chromium acceptance for connected editor and reporting journeys."""
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from test_admission_http_ack import running_server

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get('PX_QA_OUTPUT', str(ROOT / 'qa/gap-closure-20261214'))).resolve()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    checks = []
    with tempfile.TemporaryDirectory(prefix='plusx-gap-admin-') as folder:
        temp = Path(folder)
        with running_server(temp) as (base, staff), sync_playwright() as pw:
            accounts = json.loads((temp / 'accounts.json').read_text())
            admin = next(account for account in accounts if account['role'] == 'platform')
            launch = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
            if os.environ.get('PX_CHROMIUM_EXECUTABLE'):
                launch['executable_path'] = os.environ['PX_CHROMIUM_EXECUTABLE']
            browser = pw.chromium.launch(**launch)
            try:
                context = browser.new_context(base_url=base, locale='ar-YE', timezone_id='Asia/Aden',
                                              viewport={'width': 1280, 'height': 900})
                auth = context.request.post('/api/auth/login', data=admin)
                assert auth.ok, auth.text()
                context.set_extra_http_headers({'X-CSRF': auth.json()['csrf'], 'Origin': base})
                person = context.request.post('/api/admin/organizations/org-01/people', data={
                    'name': 'Synthetic Public Speaker', 'job_title': 'Speaker', 'person_role': 'speaker',
                    'public_visible': True, 'email': 'never-public@example.test',
                })
                assert person.ok, person.text()
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.add_init_script('sessionStorage.setItem("px-admin-site","agency-01");')
                page.goto('/admin')
                nav = page.locator('#admin-nav')
                nav.get_by_role('button', name='المؤسسات والمشاركات', exact=True).click()
                original = context.request.get('/api/admin/organizations/org-01').json()
                card = page.locator('article.card').filter(has=page.get_by_role('heading', name=original['name'], exact=True))
                card.get_by_role('button', name='تعديل ملف المؤسسة', exact=True).click()
                dialog = page.get_by_role('dialog')
                dialog.get_by_label('اسم المؤسسة', exact=True).fill('Updated Synthetic Organization')
                dialog.get_by_label('نبذة المؤسسة', exact=True).fill('Reusable organization profile')
                dialog.get_by_role('button', name='حفظ ملف المؤسسة', exact=True).click()
                expect(dialog).to_have_count(0)
                expect(page.get_by_role('heading', name='Updated Synthetic Organization', exact=True)).to_be_visible()
                assert context.request.get('/api/admin/organizations/org-01').json()['name'] == 'Updated Synthetic Organization'
                checks.append('profile_editor_updates_reusable_organization')

                # Responses can arrive out of order while the user changes workspace.
                workspace = page.get_by_label('مساحة العمل', exact=True)
                second = context.request.get('/api/admin/sites/agency-02').json()
                third = context.request.get('/api/admin/sites/agency-03').json()
                delayed = []
                page.route('**/api/admin/sites/agency-02', lambda route: delayed.append(route))
                with page.expect_request(lambda request: request.url.endswith('/api/admin/sites/agency-02')):
                    workspace.select_option('agency-02')
                workspace.select_option('agency-03')
                expect(page.locator('.admin-heading')).to_contain_text(third['draft']['title'])
                assert delayed
                delayed[0].fulfill(json=second)
                expect(workspace).to_have_value('agency-03')
                expect(page.locator('.admin-heading')).to_contain_text(third['draft']['title'])
                page.unroute('**/api/admin/sites/agency-02')
                workspace.select_option('agency-01')
                expect(page.get_by_role('heading', name='Updated Synthetic Organization', exact=True)).to_be_visible()
                checks.append('late_workspace_response_does_not_replace_newer_selection')

                card = page.locator('article.card').filter(has=page.get_by_role('heading', name='Updated Synthetic Organization', exact=True))
                card.get_by_role('button', name='الفريق / أعضاء بدون حساب', exact=True).click()
                person_row = page.get_by_role('dialog').locator('article').filter(has_text='Synthetic Public Speaker')
                person_row.get_by_role('button', name='تعديل الشخص', exact=True).click()
                editor = page.get_by_role('dialog').last
                editor.get_by_label('اسم العضو / الممثل', exact=True).fill('Updated Synthetic Speaker')
                editor.get_by_label('إظهار الاسم والمسمى والصفة في دليل الجهة العام', exact=True).uncheck()
                editor.locator('button[type=submit]').click()
                expect(page.get_by_role('dialog')).to_have_count(1)
                expect(page.get_by_role('dialog')).to_contain_text('Updated Synthetic Speaker')
                assert context.request.get('/api/public/site/agency-01').json()['people'] == []
                page.keyboard.press('Escape')
                checks.append('person_editor_changes_name_and_withdraws_public_visibility')

                nav.get_by_role('button', name='الحقائق والأرقام', exact=True).click()
                page.get_by_role('button', name='+ الحقائق والإحصائيات', exact=True).click()
                editor = page.get_by_role('dialog')
                editor.get_by_label('رمز ثابت — أحرف وأرقام إنجليزية', exact=True).fill('measured-series')
                editor.get_by_label('العنوان', exact=True).fill('Approved comparison')
                editor.get_by_label('الوحدة مثل % / خدمة', exact=True).fill('units')
                editor.get_by_label('مصدر الرقم أو الحقيقة', exact=True).fill('Synthetic approved data')
                editor.get_by_label('طريقة العرض', exact=True).select_option('comparison')
                editor.get_by_role('button', name='+ قيمة للمقارنة أو الاتجاه', exact=True).click()
                editor.get_by_label('عنوان القيمة 1', exact=True).fill('Earlier')
                editor.get_by_label('القيمة 1', exact=True).fill('-2')
                editor.get_by_role('button', name='+ قيمة للمقارنة أو الاتجاه', exact=True).click()
                editor.get_by_label('عنوان القيمة 2', exact=True).fill('Later')
                editor.get_by_label('القيمة 2', exact=True).fill('4.5')
                editor.get_by_role('button', name='فحص وحفظ المادة', exact=True).click()
                expect(editor).to_have_count(0)
                page.get_by_role('button', name='نشر التغييرات', exact=True).click()
                expect(page.locator('#toasts')).to_contain_text('نُشرت نسخة جديدة')
                published = context.request.get('/api/public/site/agency-01').json()
                fact = next(item for item in published['config']['records'] if item['code'] == 'measured-series')
                assert fact['series'] == [{'label': 'Earlier', 'value': -2}, {'label': 'Later', 'value': 4.5}]
                checks.append('fact_editor_publishes_explicit_signed_series')

                from datetime import datetime, timezone
                def submit(kind, payload, target=''):
                    envelope = {'id': str(uuid4()), 'site_id': 'agency-01', 'version': published['version'],
                                'kind': kind, 'source': 'web', 'visitor_id': str(uuid4()), 'session_id': str(uuid4()),
                                'client_time': datetime.now(timezone.utc).isoformat(), 'target': target, 'payload': payload}
                    response = context.request.post('/api/collect', data={'items': [envelope]})
                    assert response.ok, response.text()
                    assert response.json()['receipts'][0]['status'] == 'accepted', response.text()
                submit('visit', {})
                submit('follow', {'name': 'Private Metrics Contact', 'email': 'metrics-secret@example.test',
                                  'message': 'Private follow content', 'consent': True, 'marketing': False})
                nav.get_by_role('button', name='النتائج والتقارير', exact=True).click()
                expect(page.locator('.metrics-dashboard')).to_contain_text('آخر تحديث ناجح')
                expect(page.locator('.metrics-dashboard')).to_contain_text('metrics-secret@example.test')
                page.get_by_label('نوع البيانات', exact=True).select_option('follow')
                page.get_by_role('button', name='تطبيق الفلاتر', exact=True).click()
                export = page.get_by_role('link', name='تنزيل ملخص الأرقام CSV — بالفلاتر المطبقة', exact=True)
                expect(export).to_have_attribute('href', '/api/admin/sites/agency-01/metrics.csv?kind=follow&bucket=auto&comparison=none&group_by=none')
                csv = context.request.get(export.get_attribute('href'))
                assert csv.ok
                assert 'metrics-secret@example.test' not in csv.text() and 'Private follow content' not in csv.text()
                checks.append('filtered_report_and_aggregate_csv_keep_private_fields_out_of_export')

                page.route('**/api/admin/sites/agency-01/metrics?*', lambda route: route.fulfill(status=503, json={'detail': 'SYNTHETIC_UNAVAILABLE'}))
                page.get_by_role('button', name='تحديث الآن', exact=True).click()
                expect(page.locator('.metrics-dashboard')).to_contain_text('الأرقام المعروضة قديمة')
                expect(page.locator('.metrics-dashboard')).not_to_contain_text('metrics-secret@example.test')
                expect(export).to_have_count(0)
                page.unroute('**/api/admin/sites/agency-01/metrics?*')
                page.get_by_role('button', name='تحديث الآن', exact=True).click()
                expect(export).to_be_visible()
                expect(page.locator('.metrics-dashboard')).to_contain_text('metrics-secret@example.test')
                checks.append('failed_refresh_marks_stale_and_clears_private_rows_until_recovery')
                page.screenshot(path=str(OUT / 'admin-metrics.png'), full_page=True)
                assert not errors, errors
                report = {'status': 'passed', 'backend': 'SQLite', 'browser': browser.version, 'checks': checks,
                          'network': 'local application only; one explicitly simulated refresh failure',
                          'provider_acceptance': False}
                (OUT / 'admin-browser.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
                print(json.dumps(report, ensure_ascii=False))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
