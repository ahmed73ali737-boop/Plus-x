import hashlib
import io
import urllib.error
from unittest.mock import Mock

import pytest

from tools.build_android_apk import download_verified_dependency

PAYLOAD = b'verified dependency'
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()
URL = 'https://example.invalid/dependency.jar'


@pytest.mark.parametrize('code', [429, 500, 502, 503, 504])
def test_transient_download_failure_retries_before_atomic_install(tmp_path, monkeypatch, code):
    target = tmp_path / 'decoder.jar'
    fetch = Mock(side_effect=[urllib.error.HTTPError(URL, code, 'temporary', {}, None), io.BytesIO(PAYLOAD)])
    sleep = Mock()
    monkeypatch.setattr('tools.build_android_apk.urllib.request.urlopen', fetch)
    monkeypatch.setattr('tools.build_android_apk.time.sleep', sleep)
    download_verified_dependency(URL, target, DIGEST)
    assert target.read_bytes() == PAYLOAD
    assert fetch.call_count == 2
    sleep.assert_called_once_with(5)
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize('error', [urllib.error.HTTPError(URL, 404, 'missing', {}, None),
                                  urllib.error.HTTPError(URL, 429, 'busy', {}, None),
                                  urllib.error.URLError('disconnected')])
def test_failure_leaves_no_partial_dependency(tmp_path, monkeypatch, error):
    fetch = Mock(side_effect=error)
    monkeypatch.setattr('tools.build_android_apk.urllib.request.urlopen', fetch)
    monkeypatch.setattr('tools.build_android_apk.time.sleep', Mock())
    with pytest.raises(urllib.error.URLError):
        download_verified_dependency(URL, tmp_path / 'decoder.jar', DIGEST)
    assert fetch.call_count == (1 if getattr(error, 'code', None) == 404 else 3)
    assert not list(tmp_path.iterdir())


def test_hash_mismatch_is_never_installed_or_retried(tmp_path, monkeypatch):
    fetch = Mock(return_value=io.BytesIO(b'wrong'))
    monkeypatch.setattr('tools.build_android_apk.urllib.request.urlopen', fetch)
    with pytest.raises(RuntimeError, match='HASH_MISMATCH'):
        download_verified_dependency(URL, tmp_path / 'decoder.jar', DIGEST)
    fetch.assert_called_once()
    assert not list(tmp_path.iterdir())


def test_cached_dependency_is_verified_without_network(tmp_path, monkeypatch):
    target = tmp_path / 'decoder.jar'
    target.write_bytes(PAYLOAD)
    fetch = Mock()
    monkeypatch.setattr('tools.build_android_apk.urllib.request.urlopen', fetch)
    download_verified_dependency(URL, target, DIGEST)
    target.write_bytes(b'changed')
    with pytest.raises(RuntimeError, match='HASH_MISMATCH'):
        download_verified_dependency(URL, target, DIGEST)
    fetch.assert_not_called()


@pytest.mark.parametrize('payload', [PAYLOAD, b'wrong digest'])
def test_pinned_central_mirror_preserves_digest_and_retry_limit(tmp_path, monkeypatch, payload):
    from tools.build_android_apk import ZXING_PRIMARY, ZXING_MIRROR
    busy = urllib.error.HTTPError(ZXING_PRIMARY, 429, 'busy', {}, None)
    fetch = Mock(side_effect=[busy, busy, io.BytesIO(payload)])
    monkeypatch.setattr('tools.build_android_apk.urllib.request.urlopen', fetch)
    monkeypatch.setattr('tools.build_android_apk.time.sleep', Mock())
    target = tmp_path / 'decoder.jar'
    if payload == PAYLOAD:
        download_verified_dependency(ZXING_PRIMARY, target, DIGEST)
        assert target.read_bytes() == PAYLOAD
    else:
        with pytest.raises(RuntimeError, match='HASH_MISMATCH'):
            download_verified_dependency(ZXING_PRIMARY, target, DIGEST)
        assert not list(tmp_path.iterdir())
    assert [call.args[0] for call in fetch.call_args_list] == [ZXING_PRIMARY, ZXING_PRIMARY, ZXING_MIRROR]
