"""Prepared cases; executed only in the final verification phase."""
import pytest
from sqlalchemy import select

from app.application.event_lookup import consent_notice_receipt, event_by_id_or_slug
from app.db import audit
from app.domain import DomainError
from tests.test_invitations import notice_event


def test_explicit_guest_acknowledgement_is_bound_to_the_published_notice(notice_event):
    engine, public, version = notice_event
    body = {'phone': '777220001', 'consent': True, 'notice_version': version,
            'notice_consent': True, 'assurance': 'verified', 'attested_by': 'forged'}
    result = public.post('/api/public/events/demo/guests/register', json=body)
    result.raise_for_status()
    with engine.connect() as tx:
        row = tx.execute(select(audit.c.details).where(audit.c.site_id == 'event-demo',
            audit.c.action == 'guest_registration_consent')).scalar_one()
        event = event_by_id_or_slug(tx, event_id='event-demo')
        actual = consent_notice_receipt(tx, event, body)
    ack = row['notice_acknowledgement']
    assert row['notice_version'] == version
    assert ack['notice_hash'] == actual['notice_acknowledgement']['notice_hash']
    assert len(ack['notice_hash']) == 64
    assert ack['assurance'] == 'self_declared' and ack['identity_verified'] is False
    assert ack['version_rule'] == 'presented_published_version'
    assert 'attested_by' not in ack
    assert ack['published_at'] and ack['received_at'] and row['registration_id']


def test_historical_published_notice_can_be_acknowledged_after_offline_registration(notice_event):
    engine, public, version = notice_event
    response = public.post('/api/public/events/demo/guests/sync', json={'items': [{
        'client_id': 'explicit-offline', 'phone': '777220002', 'consent': True,
        'notice_version': version - 1, 'notice_consent': True}]})
    response.raise_for_status()
    assert response.json()['receipts'][0]['status'] == 'accepted'
    with engine.connect() as tx:
        row = tx.execute(select(audit.c.details).where(audit.c.site_id == 'event-demo',
            audit.c.action == 'guest_registration_consent')).scalar_one()
    assert row['notice_version'] == version - 1
    assert row['notice_acknowledgement']['version_rule'] == 'presented_published_version'


def test_legacy_phone_consent_keeps_only_its_original_version_reference(notice_event):
    engine, _, version = notice_event
    with engine.connect() as tx:
        event = event_by_id_or_slug(tx, event_id='event-demo')
        receipt = consent_notice_receipt(tx, event, {'consent': True, 'notice_version': version})
    assert receipt == {'notice_version': version}


def test_staff_attestation_is_chosen_by_the_server_not_by_the_public_body(notice_event):
    engine, _, version = notice_event
    with engine.connect() as tx:
        event = event_by_id_or_slug(tx, event_id='event-demo')
        receipt = consent_notice_receipt(tx, event, {'consent': True, 'notice_version': version,
            'notice_consent': True, 'attested_by': 'forged'}, attested_by='reception-user')
    ack = receipt['notice_acknowledgement']
    assert ack['assurance'] == 'operator_attested'
    assert ack['attested_by'] == 'reception-user' and ack['identity_verified'] is False


@pytest.mark.parametrize('body', [
    {'notice_consent': 'true'}, {'notice_consent': True, 'consent': False},
    {'notice_consent': True, 'consent': True},
])
def test_incomplete_explicit_acknowledgement_is_not_downgraded_to_legacy(notice_event, body):
    engine, _, _ = notice_event
    with engine.connect() as tx:
        event = event_by_id_or_slug(tx, event_id='event-demo')
        with pytest.raises(DomainError, match='PUBLISHED_NOTICE_ACK_INVALID'):
            consent_notice_receipt(tx, event, body)


def test_a_future_or_unpublished_notice_cannot_receive_explicit_acknowledgement(notice_event):
    engine, _, version = notice_event
    with engine.connect() as tx:
        event = event_by_id_or_slug(tx, event_id='event-demo')
        with pytest.raises(DomainError, match='PUBLISHED_NOTICE_VERSION_INVALID'):
            consent_notice_receipt(tx, event, {'consent': True, 'notice_consent': True,
                'notice_version': version + 1})
