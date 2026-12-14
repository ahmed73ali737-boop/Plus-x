"""Prepared cases for durable approval fencing after authorization round trips."""
from sqlalchemy import select
from app.application.ports import persistence
from app.infrastructure.persistence.authority_epochs import epochs
from tests.test_ad_campaigns import env, scheduled, projected


def test_site_grant_suspend_and_restore_requires_new_campaign_review(env):
    scheduled(env)
    assert any(row['code'] == 'promo' for row in projected(env)[0]['records'])
    with env['engine'].begin() as tx:
        persistence.committee.update_assignment(tx, 'review-grant', {'status': 'suspended'})
    with env['engine'].begin() as tx:
        persistence.committee.update_assignment(tx, 'review-grant', {'status': 'active'})
    assert not any(row['code'] == 'promo' for row in projected(env)[0]['records'])
    with env['engine'].connect() as tx:
        assert tx.execute(select(epochs.c.revision).where(epochs.c.kind == 'assignment', epochs.c.subject_id == 'review-grant')).scalar_one() == 2


def test_repeated_identical_grant_save_does_not_revoke_valid_approval(env):
    scheduled(env)
    with env['engine'].begin() as tx:
        persistence.committee.update_assignment(tx, 'review-grant', {'status': 'active'})
    assert any(row['code'] == 'promo' for row in projected(env)[0]['records'])


def test_account_reactivation_does_not_restore_old_campaign_approval(env):
    scheduled(env)
    with env['engine'].begin() as tx:
        persistence.identity.set_active(tx, 'reviewer', False)
    with env['engine'].begin() as tx:
        persistence.identity.set_active(tx, 'reviewer', True)
    assert not any(row['code'] == 'promo' for row in projected(env)[0]['records'])


def test_grant_change_and_generation_rollback_together(env):
    scheduled(env)
    tx = env['engine'].connect()
    transaction = tx.begin()
    try:
        persistence.committee.update_assignment(tx, 'review-grant', {'status': 'suspended'})
    finally:
        transaction.rollback()
        tx.close()
    assert any(row['code'] == 'promo' for row in projected(env)[0]['records'])
