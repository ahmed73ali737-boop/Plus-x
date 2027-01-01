import pytest

from app.domain.errors import InvalidInput
from app.domain.messaging_provider import validate
from app.domain.session_resources import require_schedule_workspace


@pytest.mark.parametrize('url,code', [
    ('https://example.org:0', 'MESSAGING_URL_INVALID'),
    ('https://example.org:', 'MESSAGING_URL_INVALID'),
    ('https://example.org:65536', 'MESSAGING_SETTINGS_INVALID'),
    ('https://example.org:notaport', 'MESSAGING_SETTINGS_INVALID'),
    ('https://example .org', 'MESSAGING_URL_INVALID'),
])
def test_messaging_input_errors(url, code):
    with pytest.raises(InvalidInput, match=code):
        validate(dict(provider='channel_gateway', url=url, key_ref='env:EXAMPLE_KEY'))


@pytest.mark.parametrize('kind,tenant', [('agency', 'owner'), ('event', None)])
def test_schedule_requires_event_owner(kind, tenant):
    with pytest.raises(InvalidInput, match='SESSION_WORKSPACE_REQUIRED'):
        require_schedule_workspace(kind, tenant)
