"""Negative controls for the local HTTPS exercise; all clients are synthetic."""
from types import SimpleNamespace

import pytest

from tools import rehearse_http_readiness as rehearsal


def response(status, **fields):
    return SimpleNamespace(status_code=status, json=lambda: fields)


@pytest.mark.parametrize('origin,first,second,error', [
    (200, 200, 409, 'CROSS_ORIGIN_ACCEPTED'),
    (403, 200, 200, 'LAST_SEAT_CONFLICT'),
    (403, 409, 409, 'LAST_SEAT_CONFLICT'),
    (403, 200, 500, 'LAST_SEAT_CONFLICT'),
])
def test_cannot_count_wrong_outcome_as_evidence(origin, first, second, error):
    def post(url, **kwargs):
        if 'headers' in kwargs:
            return response(origin)
        return response(first if '/one/' in url else second)

    with pytest.raises(RuntimeError, match=error):
        rehearsal.last_seat(SimpleNamespace(post=post), '2030-01-01', ['one', 'two'])


@pytest.mark.parametrize('reason,number', [('WRONG_CONFLICT', 'test-pass'), ('DAY_CAPACITY_FULL', '')])
def test_conflict_must_prove_capacity_and_issue_one_pass(reason, number):
    def post(url, **kwargs):
        if 'headers' in kwargs:
            return response(403)
        if '/one/' in url:
            return response(200, guest_number=number)
        return response(409, detail=reason)

    with pytest.raises(RuntimeError, match='LAST_SEAT_RESULT'):
        rehearsal.last_seat(SimpleNamespace(post=post), '2030-01-01', ['one', 'two'])


def test_proxy_uses_only_pinned_local_image_and_public_ca(monkeypatch):
    commands = []
    image = 'caddy:2@sha256:' + 'a' * 64

    def docker(*args, **kwargs):
        commands.append(args)
        if args[0] == 'build':
            assert kwargs['source'].startswith('FROM ' + image + '\n') and '--network=none' in args
            return SimpleNamespace(stdout='sha256:' + 'a' * 64)
        if args[0] == 'run':
            assert '--read-only' in args and '--cap-drop=ALL' in args and '--pull=never' in args
            assert '10001:10001' in args and '--internal-certs' in args and '--disable-redirects' in args
            assert 'NO_PROXY=app' in args and '--insecure' not in args
            assert not any(a in args for a in ('--privileged', '-p', '--publish', '--network=host', '-v'))
        if args[0] == 'exec':
            assert args[-1].endswith('/root.crt')
            return SimpleNamespace(returncode=0, stdout='-----BEGIN CERTIFICATE-----')

    monkeypatch.setattr(rehearsal, 'docker', docker)
    assert rehearsal.start_proxy('image: ' + image + '\n', 'temporary') == '-----BEGIN CERTIFICATE-----'
    assert [cmd[0] for cmd in commands] == ['build', 'run', 'exec']


def test_invalid_proxy_build_never_starts_container(monkeypatch):
    def docker(*args, **_):
        assert args[0] == 'build'
        return SimpleNamespace(stdout='unexpected image reference')

    monkeypatch.setattr(rehearsal, 'docker', docker)
    with pytest.raises(RuntimeError, match='LOCAL_PROXY_BUILD_FAILED'):
        rehearsal.start_proxy('image: caddy:2@sha256:' + 'a' * 64 + '\n', 'temporary')
