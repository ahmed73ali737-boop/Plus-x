"""Prepared local campaign acceptance cases. Execution deferred by the owner.

No provider, paid advertising service or external-system fixture is used.
"""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, insert, select, update

from app.application import ad_campaigns as service
from app.application.audit_service import AuditedDenial
from app.application.ports import persistence
from app.domain import ad_campaigns as rules
from app.domain.errors import Conflict, InvalidInput
from app.domain.site_config import normalize_config
from app.infrastructure.persistence.ad_campaign_tables import campaigns, events, snapshots
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.tables import assignments, audit, make_engine, metadata, sites, submissions, users, versions
from app.infrastructure.persistence.tenant_tables import tenant_memberships, tenant_ownerships, tenants

AT = '2030-06-10T12:00:00.000000+00:00'
START = '2030-06-10T11:00:00.000000+00:00'
END = '2030-06-11T12:00:00.000000+00:00'


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(service, 'now', lambda: AT)
    engine = make_engine('sqlite:///' + str(tmp_path / 'campaigns.sqlite'))
    metadata.create_all(engine)
    config = normalize_config({'title': 'Campaign acceptance', 'records': [
        {'kind': 'ad', 'code': 'promo', 'title': 'APPROVED CREATIVE', 'body': 'APPROVED BODY',
         'url': 'https://example.invalid/approved', 'start': START, 'end': END, 'format': 'banner'},
        {'kind': 'ad', 'code': 'legacy', 'title': 'LEGACY UNBOUND', 'enabled': True}]})
    actor_rows = [
        dict(id='author', email='author@example.invalid', name='Author', role='organizer', scope_id='event', active=1),
        dict(id='reviewer', email='reviewer@example.invalid', name='Reviewer', role='member', scope_id=None, active=1),
        dict(id='outsider', email='outside@example.invalid', name='Outside', role='platform', scope_id=None, active=1)]
    with engine.begin() as tx:
        tx.execute(insert(sites).values(id='event', parent_id=None, event_id='event', kind='event', slug='campaign-event',
                                       draft=config, draft_rev=1, published_version=1))
        tx.execute(insert(versions).values(site_id='event', version=1, config=config, published_at=START))
        for actor in actor_rows:
            tx.execute(insert(users).values(**actor, password_hash='synthetic-unused', must_change_password=0))
        tx.execute(insert(tenants).values(id='tenant', owner_user_id='author', name='Campaign tenant',
                                          request_key='synthetic-creation-key', created_at=START))
        tx.execute(insert(tenant_ownerships).values(tenant_id='tenant', user_id='author', revision=1, state='active', state_revision=1))
        for uid in ('author', 'reviewer'):
            tx.execute(insert(tenant_memberships).values(tenant_id='tenant', user_id=uid, joined_at=START))
        tx.execute(insert(resource_ownerships).values(kind='event', resource_id='event', tenant_id='tenant'))
        tx.execute(insert(assignments).values(id='review-grant', user_id='reviewer', site_id='event', role='editor',
                                              status='active', valid_from=None, valid_until=None, created_at=START))
    yield {'engine': engine, 'config': config, **{actor['id']: actor for actor in actor_rows}}
    engine.dispose()


def create(env, *, sources=None, key=None):
    body = {'request_key': key or uuid4().hex, 'revision': 0, 'site_revision': 1,
            'record_code': 'promo', 'name': 'Local campaign', 'sources': sources or ['web', 'qr', 'kiosk']}
    with env['engine'].begin() as tx:
        return service.create(tx, env['author'], 'event', body), body


def change(env, campaign, action, actor='author', **values):
    body = {'request_key': uuid4().hex, 'revision': campaign['revision'], **values}
    with env['engine'].begin() as tx:
        return service.change(tx, env[actor], 'event', campaign['id'], action, body)['campaign']


def scheduled(env, **kwargs):
    result, _ = create(env, **kwargs)
    campaign = change(env, result['campaign'], 'submit')
    campaign = change(env, campaign, 'approve', 'reviewer')
    return change(env, campaign, 'schedule')


def projected(env, source='web', at=AT):
    with env['engine'].begin() as tx:
        site = persistence.sites.get(tx, 'event')
        config = persistence.sites.get_version(tx, 'event', site['published_version'])['config']
        return service.public_projection(tx, site, config, source=source, at=at)


def test_binding_hides_unreviewed_creative_and_keeps_unbound_legacy(env):
    create(env)
    config, meta = projected(env)
    assert [record['code'] for record in config['records']] == ['legacy']
    assert meta['bound_codes'] == ['promo']
    assert 'APPROVED BODY' not in json.dumps(config)


def test_approval_is_independent_and_snapshot_does_not_follow_later_site_text(env):
    result, _ = create(env)
    submitted = change(env, result['campaign'], 'submit')
    with pytest.raises(AuditedDenial, match='AD_CAMPAIGN_INDEPENDENT_REVIEW_REQUIRED'):
        change(env, submitted, 'approve')
    approved = change(env, submitted, 'approve', 'reviewer')
    running = change(env, approved, 'schedule')
    with env['engine'].begin() as tx:
        later = copy.deepcopy(env['config'])
        later['records'][0].update(title='UNREVIEWED LATER TITLE', body='UNREVIEWED PRIVATE DRAFT')
        tx.execute(update(sites).where(sites.c.id == 'event').values(draft=later, draft_rev=2, published_version=2))
        tx.execute(insert(versions).values(site_id='event', version=2, config=later, published_at=AT))
    config, _ = projected(env)
    creative = next(record for record in config['records'] if record['code'] == 'promo')
    assert creative['title'] == 'APPROVED CREATIVE' and creative['body'] == 'APPROVED BODY'
    assert creative['campaign']['approved_revision'] == submitted['revision']
    assert 'UNREVIEWED' not in json.dumps(config)
    assert running['state'] == 'scheduled' and running['delivery_state'] == 'running'


def test_pause_resume_window_end_archive_and_source_are_authoritative(env):
    campaign = scheduled(env, sources=['qr'])
    assert all(record['code'] != 'promo' for record in projected(env, 'web')[0]['records'])
    assert any(record.get('campaign') for record in projected(env, 'qr')[0]['records'])
    paused = change(env, campaign, 'pause', reason_code='maintenance')
    assert all(record['code'] != 'promo' for record in projected(env, 'qr')[0]['records'])
    resumed = change(env, paused, 'resume')
    assert all(record['code'] != 'promo' for record in projected(env, 'qr', at=END)[0]['records'])
    ended = change(env, resumed, 'end')
    archived = change(env, ended, 'archive')
    assert archived['state'] == 'archived' and archived['actions'] == []
    assert all(record['code'] != 'promo' for record in projected(env, 'qr')[0]['records'])
    with pytest.raises(Conflict, match='AD_CAMPAIGN_RECORD_ALREADY_BOUND'):
        create(env)


def test_membership_generation_and_tenant_lifecycle_do_not_revive_approval(env):
    campaign = scheduled(env)
    with env['engine'].begin() as tx:
        tx.execute(delete(tenant_memberships).where(tenant_memberships.c.tenant_id == 'tenant', tenant_memberships.c.user_id == 'reviewer'))
        tx.execute(insert(tenant_memberships).values(tenant_id='tenant', user_id='reviewer', joined_at=AT))
    assert all(record['code'] != 'promo' for record in projected(env)[0]['records'])
    with env['engine'].begin() as tx:
        detail = service.detail(tx, env['author'], 'event', campaign['id'])['campaign']
        assert detail['delivery_state'] == 'authority_changed'
    revised = change(env, campaign, 'revise', reason_code='scope_changes')
    submitted = change(env, revised, 'submit')
    approved = change(env, submitted, 'approve', 'reviewer')
    current = change(env, approved, 'schedule')
    with env['engine'].begin() as tx:
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id == 'tenant').values(state='suspended', state_revision=2))
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id == 'tenant').values(state='active', state_revision=3))
    assert current['approved_revision'] != campaign['approved_revision']
    assert all(record['code'] != 'promo' for record in projected(env)[0]['records'])


def test_current_site_grants_and_cross_tenant_access_are_rechecked(env):
    campaign = scheduled(env)
    with env['engine'].begin() as tx:
        tx.execute(update(assignments).where(assignments.c.id == 'review-grant').values(status='revoked'))
    assert all(record['code'] != 'promo' for record in projected(env)[0]['records'])
    with env['engine'].begin() as tx:
        with pytest.raises(AuditedDenial):
            service.detail(tx, env['outsider'], 'event', campaign['id'])


def test_reject_edit_resubmit_and_explicit_revoke_require_fresh_review(env):
    result, _ = create(env)
    submitted = change(env, result['campaign'], 'submit')
    rejected = change(env, submitted, 'reject', 'reviewer', reason_code='creative_changes')
    draft = copy.deepcopy(rejected['draft'])
    draft['creative']['body'] = 'REVISED BODY'
    saved = change(env, rejected, 'save', **draft)
    resubmitted = change(env, saved, 'submit')
    approved = change(env, resubmitted, 'approve', 'reviewer')
    running = change(env, approved, 'schedule')
    revoked = change(env, running, 'revoke', 'reviewer', reason_code='not_suitable')
    assert revoked['state'] == 'revoked' and revoked['approved_revision'] is None
    assert all(record['code'] != 'promo' for record in projected(env)[0]['records'])
    with pytest.raises(Conflict, match='AD_CAMPAIGN_STATE_CONFLICT'):
        change(env, revoked, 'resume')
    with env['engine'].begin() as tx:
        original = service.snapshot(tx, env['author'], 'event', running['id'], submitted['revision'])['snapshot']
    assert original['creative']['body'] == 'APPROVED BODY'


def test_action_retries_are_exact_once_and_revision_conflicts_do_not_write(env):
    result, _ = create(env)
    campaign = result['campaign']
    body = {'request_key': uuid4().hex, 'revision': campaign['revision']}
    def submit():
        with env['engine'].begin() as tx:
            return service.change(tx, env['author'], 'event', campaign['id'], 'submit', body)
    with ThreadPoolExecutor(2) as workers:
        responses = list(workers.map(lambda _: submit(), range(2)))
    assert sorted(response['replayed'] for response in responses) == [False, True]
    assert responses[0]['receipt'] == responses[1]['receipt']
    with env['engine'].begin() as tx:
        assert len(tx.execute(select(snapshots).where(snapshots.c.campaign_id == campaign['id'])).all()) == 1
        assert len(tx.execute(select(events).where(events.c.campaign_id == campaign['id'])).all()) == 2
        with pytest.raises(Conflict, match='AD_CAMPAIGN_IDEMPOTENCY_CONFLICT'):
            service.change(tx, env['author'], 'event', campaign['id'], 'submit', {**body, 'revision': 2})
    with pytest.raises(Conflict, match='AD_CAMPAIGN_REVISION_CONFLICT'):
        change(env, campaign, 'submit')


def test_only_server_attributed_current_snapshot_facts_enter_measurement(env):
    campaign = scheduled(env)
    config, _ = projected(env)
    record = next(item for item in config['records'] if item.get('campaign'))
    marker = record['campaign']
    payload = {'campaign_id': marker['id'], 'approved_revision': marker['approved_revision'], 'snapshot_hash': marker['snapshot_hash']}
    with env['engine'].begin() as tx:
        site = persistence.sites.get(tx, 'event')
        clean = service.collection_payload(tx, site, env['config'], 'promo', 'web', payload)
        assert clean['tenant_id'] == 'tenant' and clean['measurement'] == 'client_reported_not_verified_reach'
        with pytest.raises(Conflict, match='AD_CAMPAIGN_REFRESH_REQUIRED'):
            service.collection_payload(tx, site, env['config'], 'promo', 'web', {**payload, 'snapshot_hash': '0' * 64})
        with pytest.raises(Conflict, match='AD_CAMPAIGN_REFRESH_REQUIRED'):
            service.collection_payload(tx, site, env['config'], 'promo', 'web', {})
        for index, kind in enumerate(('ad_view', 'ad_click')):
            tx.execute(insert(submissions).values(id=str(uuid4()), site_id='event', event_id='event', version=1,
                kind=kind, visitor_id='synthetic-visitor', session_id='synthetic-session', source='web', target='promo',
                payload=clean, client_time=START, received_at='2030-06-10T11:59:00.000000+00:00', fingerprint=str(index)))
        measured = service.measurement(tx, env['author'], 'event', campaign['id'])
        assert measured['totals']['views'] == measured['totals']['clicks'] == 1
        assert measured['unique_people'] is None and measured['click_to_view_ratio'] == 1
        assert 'synthetic-visitor' not in json.dumps(measured) and 'synthetic-session' not in json.dumps(measured)
        audit_dump = json.dumps([dict(row) for row in tx.execute(select(audit)).mappings()])
        assert 'APPROVED BODY' not in audit_dump and 'https://example.invalid/approved' not in audit_dump


def test_source_targeting_is_bounded_and_remote_media_cannot_be_approved():
    for sources in ([], ['email'], ['web', 'web'], {'email': 'private@example.invalid'}):
        with pytest.raises(InvalidInput):
            rules.selected_sources(sources)
    draft = rules.draft_fields({'name': 'bounded', 'sources': ['web'], 'creative': {
        'kind': 'ad', 'code': 'a', 'title': 'Static', 'media': 'https://example.invalid/mutable.png',
        'start': START, 'end': END}}, 'a')
    with pytest.raises(InvalidInput, match='AD_CAMPAIGN_IMMUTABLE_MEDIA_REQUIRED'):
        rules.require_ready(draft, AT)
    with pytest.raises(InvalidInput, match='AD_CAMPAIGN_INPUT_INVALID'):
        rules.request_fields({'request_key': uuid4().hex, 'revision': 1, 'email_targets': ['private@example.invalid']}, 'submit')


def test_public_campaign_authority_reads_stay_set_based(env):
    scheduled(env)
    statements = []
    def observed(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)
    with env['engine'].begin() as tx:
        site = persistence.sites.get(tx, 'event')
        event.listen(env['engine'], 'before_cursor_execute', observed)
        try:
            service.public_projection(tx, site, env['config'], source='web', at=AT)
        finally:
            event.remove(env['engine'], 'before_cursor_execute', observed)
    assert len(statements) <= 6


def test_campaign_authority_retains_member_without_grant_and_all_local_grants(env):
    with env['engine'].begin() as tx:
        site = persistence.sites.get(tx, 'event')
        for ident, user in [('extra', 'reviewer'), ('foreign', 'outsider')]:
            tx.execute(insert(assignments).values(id=ident, user_id=user, site_id='event',
                                                  role='viewer', status='inactive', created_at=START))
        facts = persistence.ad_campaigns.authority_context(tx, site, ['author', 'reviewer', 'outsider'])
        assert set(facts['actors']) == {'author', 'reviewer'}
        assert facts['actors']['reviewer']['role'] == 'member'
        assert {(row['id'], row['role'], row['status']) for row in facts['assignments']} == {
            ('review-grant', 'editor', 'active'), ('extra', 'viewer', 'inactive')}
