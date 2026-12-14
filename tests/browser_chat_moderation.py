"""Real Chromium moderation journey with synthetic local accounts and SQLite.

Run with PYTHONPATH=.:tests. PX_CHROMIUM_EXECUTABLE selects Chromium and
PX_QA_OUTPUT overrides qa/chat-moderation for browser.json and screenshots.
Only fixture provisioning uses direct API writes; consent renewal, reporting,
review, hiding, independent appeal delegation, restoration and revocation use the
rendered UI. Prepared for the deferred validation phase; no transport is configured.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import traceback
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from browser_tenant_communications import button, login, running_server


ROOT = Path(__file__).resolve().parents[1]
ROOM = 'Synthetic private moderation room'
REPORTED = 'Synthetic reported message for consented review 481'
NEIGHBOR = 'Synthetic surrounding message that the owner must never receive 482'
REPORT_REASON = 'Synthetic privacy report for this message only'
HIDE_REASON = 'Synthetic decision to hide the reported message'
APPEAL_REASON = 'Synthetic author appeal requesting reconsideration'
RESTORE_REASON = 'Synthetic review decision restoring this message'
FILENAME = 'synthetic-private-note.txt'
FILE_BYTES = b'Synthetic attachment; not shared with the moderation reviewer.\n'
HIDDEN = 'أُخفيت هذه الرسالة بعد مراجعة بلاغ.'


def json_ok(response):
    assert response.ok, f'Unexpected HTTP status {response.status}'
    return response.json()


def main():
    output = Path(os.environ.get('PX_QA_OUTPUT', str(ROOT / 'qa/chat-moderation'))).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {
        'status': 'failed', 'backend': 'SQLite', 'checks': [], 'screenshots': [],
        'page_errors': [], 'blocked_external_requests': [],
        'source_sha': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, check=True,
                                     capture_output=True, text=True).stdout.strip(),
        'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'limitations': ['Synthetic loopback accounts and disposable SQLite only',
                        'No provider activation or external message delivery',
                        'No PostgreSQL, physical device, production or deployment acceptance'],
    }

    def mark(name):
        report['checks'].append(name)
        print('PASS', name, flush=True)

    def screenshot(page, name):
        page.screenshot(path=str(output / name), full_page=True)
        report['screenshots'].append(name)

    try:
        with TemporaryDirectory(prefix='px-chat-moderation-browser-') as folder:
            temp = Path(folder)
            try:
                with running_server(temp) as (base, _), sync_playwright() as playwright:
                    options = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
                    executable = os.environ.get('PX_CHROMIUM_EXECUTABLE')
                    if executable:
                        options['executable_path'] = executable
                    browser = playwright.chromium.launch(**options)
                    pages = {}
                    try:
                        report['browser_version'] = browser.version
                        accounts = json.loads((temp / 'accounts.json').read_text())
                        owner_context, _ = login(browser, base, accounts[1])
                        author_context, author_user = login(browser, base, accounts[2])
                        reporter_context, reporter_user = login(browser, base, accounts[3])
                        reviewer_context, reviewer_user = login(browser, base, accounts[0])
                        contexts = {'owner': owner_context, 'author': author_context,
                                    'reporter': reporter_context, 'reviewer': reviewer_context}

                        def local_only(route):
                            if route.request.url.startswith(base + '/'):
                                route.continue_()
                            else:
                                report['blocked_external_requests'].append(urlsplit(route.request.url).netloc)
                                route.abort()

                        for context in contexts.values():
                            context.route('**/*', local_only)
                        tenant = json_ok(owner_context.request.post('/api/account/tenants', data={
                            'name': 'Synthetic moderation acceptance', 'request_key': uuid4().hex}))
                        api = '/api/account/tenants/' + tenant['id']
                        url = '/account/tenants/' + tenant['id'] + '/chat'
                        for context in (author_context, reporter_context, reviewer_context):
                            invitation = json_ok(owner_context.request.post(api + '/invitations', data={}))
                            json_ok(context.request.post('/api/account/tenants/invitations/accept',
                                                        data={'token': invitation['token']}))
                        room = json_ok(owner_context.request.post(api + '/chat/rooms', data={
                            'name': ROOM, 'participant_ids': [author_user['id'], reporter_user['id']],
                            'request_key': uuid4().hex}))
                        room_api = api + '/chat/rooms/' + room['id']
                        message = json_ok(author_context.request.post(room_api + '/messages', data={
                            'body': REPORTED, 'request_key': uuid4().hex}))
                        json_ok(author_context.request.post(room_api + '/messages', data={
                            'body': NEIGHBOR, 'request_key': uuid4().hex}))
                        attached = json_ok(author_context.request.post(
                            room_api + '/messages/' + message['id'] + '/files',
                            params={'filename': FILENAME, 'media_type': 'text/plain', 'request_key': uuid4().hex},
                            headers={'Content-Type': 'application/octet-stream'}, data=FILE_BYTES))
                        file_api = room_api + '/files/' + attached['id']
                        assert owner_context.request.get(room_api).status == 404
                        assert owner_context.request.get(file_api).status == 404
                        assert json_ok(owner_context.request.get(api + '/chat/rooms'))['rooms'] == []
                        assert not any(channel['enabled'] for channel in json_ok(
                            owner_context.request.get(api + '/channels'))['channels'])

                        navigations = {role: [] for role in contexts}
                        for role, context in contexts.items():
                            page = context.new_page()
                            page.set_viewport_size({'width': 1280, 'height': 960})
                            page.set_default_timeout(15000)
                            page.on('pageerror', lambda error, role=role: report['page_errors'].append(
                                {'actor': role, 'error': str(error)}))
                            page.on('framenavigated', lambda frame, role=role, page=page:
                                    navigations[role].append(frame.url) if frame == page.main_frame else None)
                            pages[role] = page
                            page.goto(url)
                            expect(page.get_by_role('heading', name='محادثات المساحة', exact=True)).to_be_visible()
                            if role in ('author', 'reporter'):
                                button(page, ROOM).click()
                                expect(page.get_by_text(REPORTED, exact=True)).to_be_visible()
                                expect(page.get_by_text(NEIGHBOR, exact=True)).to_be_visible()
                        owner, author, reporter = (pages[role] for role in ('owner', 'author', 'reporter'))
                        reviewer = pages['reviewer']
                        expect(reviewer.get_by_role('heading', name='البلاغات المسندة إليّ', exact=True)).to_be_visible()
                        expect(button(reviewer, ROOM)).to_have_count(0)
                        expect(owner.get_by_text('لا توجد محادثات تشارك فيها.', exact=True)).to_be_visible()
                        expect(button(owner, ROOM)).to_have_count(0)
                        expect(reporter.get_by_role('button', name='تنزيل ' + FILENAME)).to_be_visible()
                        initial_navigations = {role: len(values) for role, values in navigations.items()}
                        mark('owner_excluded_from_private_room_and_attachment')

                        reporter.bring_to_front()
                        card = reporter.locator('article.card').filter(has=reporter.get_by_text(REPORTED, exact=True))
                        button(card, 'الإبلاغ عن هذه الرسالة').click()
                        dialog = reporter.get_by_role('dialog', name='بلاغ عن رسالة محددة', exact=True)
                        expect(dialog.locator('blockquote')).to_have_text(REPORTED)
                        dialog.get_by_label('نوع البلاغ', exact=True).select_option('privacy')
                        dialog.get_by_label('سبب البلاغ', exact=True).fill(REPORT_REASON)
                        expect(dialog.get_by_label('من يراجع البلاغ؟', exact=True)).to_have_value('reported-message-v1')
                        consent = dialog.get_by_role('checkbox')
                        expect(consent).not_to_be_checked()
                        button(dialog, 'إرسال البلاغ').click()
                        expect(dialog.get_by_role('status')).to_have_text('اقرأ نطاق المشاركة ووافق عليه قبل إرسال البلاغ.')
                        assert json_ok(reporter_context.request.get(room_api + '/reports'))['reports'] == []
                        mark('explicit_consent_required_before_report_creation')
                        consent.check()
                        with reporter.expect_response(lambda response: response.url.endswith('/report')
                                                       and response.request.method == 'POST') as saved:
                            button(dialog, 'إرسال البلاغ').click()
                        report_id = json_ok(saved.value)['report']['id']
                        expect(dialog).to_have_count(0)

                        button(reporter, 'حالة بلاغاتي').click()
                        own = reporter.get_by_role('dialog', name='بلاغاتي في هذه المحادثة', exact=True)
                        expect(own.get_by_text('بانتظار المراجعة', exact=True)).to_be_visible()
                        button(own, 'تغيير نطاق مشاركة البلاغ').click()
                        renewal = reporter.get_by_role('dialog', name='نطاق مشاركة البلاغ', exact=True)
                        expect(renewal.get_by_label('من يراجع البلاغ؟', exact=True)).to_have_value('reported-message-v1')
                        renewal.get_by_label('من يراجع البلاغ؟', exact=True).select_option('reported-message-v2')
                        renewal.get_by_role('checkbox').check()
                        with reporter.expect_response(lambda response: response.url.endswith('/consent')
                                                       and response.request.method == 'POST') as renewed:
                            button(renewal, 'حفظ نطاق المشاركة').click()
                        assert json_ok(renewed.value)['consent_version'] == 'reported-message-v2'
                        expect(renewal).to_have_count(0)
                        expect(own.get_by_text('نطاق مشاركتك: المالك ومراجعون مفوضون لهذا البلاغ', exact=True)).to_be_visible()
                        mark('legacy_report_requires_explicit_reporter_renewal_before_delegation')
                        screenshot(reporter, 'reporter-pending-report.png')
                        button(own, '×').click()
                        mark('reporter_sees_own_pending_report')
                        reporter.get_by_label('البحث في المحادثة', exact=True).fill(REPORTED)
                        button(reporter, 'بحث').click()
                        expect(reporter.get_by_text(REPORTED, exact=True)).to_have_count(2)

                        owner.bring_to_front()
                        button(owner, 'تحديث البلاغات').click()
                        with owner.expect_response(lambda response: response.url.endswith('/moderation/' + report_id)) as viewed:
                            button(owner, 'مراجعة البلاغ').click()
                        detail = json_ok(viewed.value)
                        assert detail['policy']['attachments_shared'] is False
                        assert detail['policy']['surrounding_messages_shared'] is False
                        assert set(detail['message_snapshot']) == {'id', 'author_id', 'body', 'created_at'}
                        assert NEIGHBOR not in json.dumps(detail) and FILENAME not in json.dumps(detail)
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        expect(review.locator('blockquote')).to_have_text(REPORTED)
                        expect(review.get_by_text(NEIGHBOR, exact=True)).to_have_count(0)
                        expect(owner.get_by_text(FILENAME, exact=True)).to_have_count(0)
                        assert owner_context.request.get(room_api + '/search', params={'q': NEIGHBOR}).status == 404
                        screenshot(owner, 'owner-consented-snapshot.png')
                        mark('owner_reviews_only_consented_snapshot_without_room_or_files')
                        review.get_by_label('سبب القرار', exact=True).select_option('privacy')
                        review.get_by_label('تفسير القرار — يراه صاحب الرسالة والمبلّغ', exact=True).fill(HIDE_REASON)
                        with owner.expect_response(lambda response: response.url.endswith('/decision')
                                                   and response.request.method == 'POST') as hidden:
                            button(review, 'إخفاء الرسالة').click()
                        assert json_ok(hidden.value)['hidden'] is True
                        expect(review).to_have_count(0)

                        reporter.bring_to_front()
                        expect(reporter.get_by_text(HIDDEN, exact=True)).to_be_visible(timeout=15000)
                        expect(reporter.get_by_text(REPORTED, exact=True)).to_have_count(0)
                        expect(reporter.get_by_text(NEIGHBOR, exact=True)).to_be_visible()
                        expect(reporter.get_by_role('button', name='تنزيل ' + FILENAME)).to_have_count(0)
                        assert reporter_context.request.get(file_api).status == 404
                        assert len(navigations['reporter']) == initial_navigations['reporter']
                        screenshot(reporter, 'reporter-hidden-loaded-message.png')
                        mark('hide_updates_loaded_feed_search_and_attachment_list_without_navigation')

                        author.bring_to_front()
                        expect(author.get_by_text(HIDDEN, exact=True)).to_be_visible(timeout=15000)
                        expect(author.get_by_text(REPORTED, exact=True)).to_have_count(0)
                        button(author, 'القرار والاعتراض').click()
                        appeal = author.get_by_role('dialog', name='مراجعة قرار الرسالة', exact=True)
                        expect(appeal.get_by_text(HIDE_REASON, exact=True)).to_be_visible()
                        expect(appeal.get_by_text(REPORT_REASON, exact=True)).to_have_count(0)
                        appeal.get_by_label('سبب الاعتراض', exact=True).fill(APPEAL_REASON)
                        expect(appeal.get_by_label('من يراجع الاعتراض؟', exact=True)).to_have_value('reported-message-v1')
                        appeal.get_by_role('checkbox').check()
                        with author.expect_response(lambda response: response.url.endswith('/appeal')
                                                    and response.request.method == 'POST') as appealed:
                            button(appeal, 'تقديم الاعتراض').click()
                        assert json_ok(appealed.value)['state'] == 'appealed'
                        expect(appeal).to_have_count(0)
                        mark('author_submits_appeal_without_reporter_reason_disclosure')

                        owner.bring_to_front()
                        owner.get_by_label('حالة البلاغ', exact=True).select_option('appealed')
                        button(owner, 'مراجعة البلاغ').click()
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        expect(review.get_by_text('سبب الاعتراض: ' + APPEAL_REASON, exact=True)).to_be_visible()
                        expect(button(review, 'استعادة الظهور')).to_have_count(0)
                        expect(button(review, 'تعيين المراجع لمدة محددة')).to_be_disabled()
                        expect(review.get_by_text('من اتخذ قرارًا سابقًا لا يحسم الاعتراض عليه.', exact=False)).to_be_visible()
                        mark('prior_deciding_owner_is_blocked_and_appeal_consent_requirement_is_visible')
                        button(review, '×').click()

                        author.bring_to_front()
                        button(author, 'القرار والاعتراض').click()
                        appeal = author.get_by_role('dialog', name='مراجعة قرار الرسالة', exact=True)
                        button(appeal, 'تغيير نطاق مشاركة الاعتراض').click()
                        renewal = author.get_by_role('dialog', name='نطاق مشاركة الاعتراض', exact=True)
                        renewal.get_by_label('من يراجع الاعتراض؟', exact=True).select_option('reported-message-v2')
                        renewal.get_by_role('checkbox').check()
                        with author.expect_response(lambda response: response.url.endswith('/appeal-consent')
                                                    and response.request.method == 'POST') as renewed:
                            button(renewal, 'حفظ نطاق المشاركة').click()
                        assert json_ok(renewed.value)['consent_version'] == 'reported-message-v2'
                        expect(renewal).to_have_count(0)
                        expect(appeal).to_have_count(0)
                        mark('author_explicitly_renews_appeal_text_scope_separately')

                        owner.bring_to_front()
                        button(owner, 'تحديث البلاغات').click()
                        button(owner, 'مراجعة البلاغ').click()
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        review.get_by_label('المراجع المستقل', exact=True).select_option(reviewer_user['id'])
                        review.get_by_label('مدة التفويض بالدقائق', exact=True).fill('15')
                        with owner.expect_response(lambda response: response.url.endswith('/reviewers')
                                                   and response.request.method == 'POST') as assigned:
                            button(review, 'تعيين المراجع لمدة محددة').click()
                        grant_id = json_ok(assigned.value)['grant']['id']
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        expect(review.get_by_text('تفويض سارٍ', exact=True)).to_be_visible()
                        screenshot(owner, 'owner-independent-appeal-grant.png')
                        button(review, '×').click()

                        reviewer.bring_to_front()
                        button(reviewer, 'تحديث البلاغات').click()
                        button(reviewer, 'مراجعة البلاغ').click()
                        review = reviewer.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        expect(review.locator('blockquote')).to_have_text(REPORTED)
                        expect(review.get_by_text('سبب الاعتراض: ' + APPEAL_REASON, exact=True)).to_be_visible()
                        expect(review.get_by_label('المراجع المستقل', exact=True)).to_have_count(0)
                        assert reviewer_context.request.get(room_api).status == 404
                        assert reviewer_context.request.get(room_api + '/search', params={'q': NEIGHBOR}).status == 404
                        assert reviewer_context.request.get(file_api).status == 404
                        screenshot(reviewer, 'reviewer-scoped-independent-appeal.png')
                        mark('independent_reviewer_queue_and_detail_do_not_grant_room_or_attachment_access')
                        review.get_by_label('سبب القرار', exact=True).select_option('mistake')
                        review.get_by_label('تفسير القرار — يراه صاحب الرسالة والمبلّغ', exact=True).fill(RESTORE_REASON)
                        with reviewer.expect_response(lambda response: response.url.endswith('/decision')
                                                      and response.request.method == 'POST') as restored:
                            button(review, 'استعادة الظهور').click()
                        result = json_ok(restored.value)
                        assert result['state'] == 'restored' and result['hidden'] is False
                        expect(review).to_have_count(0)
                        for role, page in (('reporter', reporter), ('author', author)):
                            page.bring_to_front()
                            expect(page.get_by_text(REPORTED, exact=True)).to_be_visible(timeout=15000)
                            expect(page.get_by_text(HIDDEN, exact=True)).to_have_count(0)
                            assert len(navigations[role]) == initial_navigations[role]
                        expect(reporter.get_by_role('button', name='تنزيل ' + FILENAME)).to_be_visible()
                        assert reporter_context.request.get(file_api).body() == FILE_BYTES
                        screenshot(author, 'author-restored-message.png')
                        mark('restore_updates_loaded_messages_and_restores_attachment_access')

                        reporter.bring_to_front()
                        button(reporter, 'حالة بلاغاتي').click()
                        own = reporter.get_by_role('dialog', name='بلاغاتي في هذه المحادثة', exact=True)
                        expect(own.get_by_text('أُعيد إظهار الرسالة', exact=True)).to_be_visible()
                        expect(own.get_by_text(RESTORE_REASON, exact=True)).to_be_visible()
                        screenshot(reporter, 'reporter-restored-decision.png')
                        button(own, '×').click()
                        mark('reporter_sees_restored_decision_in_own_report_list')
                        final = json_ok(owner_context.request.get(api + '/chat/moderation/' + report_id))
                        assert [entry['action'] for entry in final['history']] == ['restore', 'appeal', 'hide']
                        assert final['message_snapshot']['body'] == REPORTED
                        assert owner_context.request.get(room_api).status == 404
                        assert owner_context.request.get(file_api).status == 404
                        assert not any(channel['enabled'] for channel in json_ok(
                            owner_context.request.get(api + '/channels'))['channels'])
                        mark('reversible_history_preserved_and_owner_access_not_expanded')
                        owner.bring_to_front()
                        owner.get_by_label('حالة البلاغ', exact=True).select_option('restored')
                        button(owner, 'مراجعة البلاغ').click()
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        with owner.expect_response(lambda response: response.url.endswith('/reviewers/' + grant_id + '/revoke')
                                                   and response.request.method == 'POST') as revoked:
                            button(review, 'إلغاء هذا التفويض').click()
                        assert json_ok(revoked.value)['grant']['status'] == 'revoked'
                        review = owner.get_by_role('dialog', name='مراجعة البلاغ', exact=True)
                        expect(review.get_by_text('أُلغي التفويض', exact=True)).to_be_visible()
                        button(review, '×').click()
                        reviewer.bring_to_front()
                        button(reviewer, 'تحديث البلاغات').click()
                        expect(button(reviewer, 'مراجعة البلاغ')).to_have_count(0)
                        assert reviewer_context.request.get(api + '/chat/moderation/' + report_id).status == 404
                        mark('explicit_revocation_removes_the_reviewer_queue_and_snapshot_authority')
                        assert not report['page_errors'], report['page_errors']
                        assert not report['blocked_external_requests'], report['blocked_external_requests']
                        mark('no_browser_errors_or_external_requests')
                        report['status'] = 'passed'
                    except Exception:
                        for role, page in pages.items():
                            try:
                                screenshot(page, 'failure-' + role + '.png')
                            except Exception:
                                pass
                        raise
                    finally:
                        browser.close()
            finally:
                if (temp / 'server.log').exists():
                    shutil.copyfile(temp / 'server.log', output / 'server.log')
    except Exception as error:
        report['error'] = {'type': type(error).__name__, 'message': str(error)}
        (output / 'failure.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        (output / 'browser.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print('Evidence:', output / 'browser.json', flush=True)


if __name__ == '__main__':
    main()
