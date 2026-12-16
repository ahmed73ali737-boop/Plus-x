"""Only synthetic restores in disposable directories. No archive extraction."""
import gzip
import hashlib
from io import BytesIO
import json
import subprocess
import sys
import zipfile

import pytest

from tools.storage_review import review

LOST = b'previously removed'
EXCLUDED = hashlib.sha256(LOST).hexdigest()


def spec(root):
    return dict(entries=[dict(tenant_id=None, category='backups', root=str(root))],
                excluded_sha256=[EXCLUDED])


def zipped(*payloads):
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for number, payload in enumerate(payloads):
            archive.writestr('private-name-' + str(number), payload)
    return output.getvalue()


def test_renamed_archives_do_not_leak_paths_or_materialize_members(tmp_path):
    archive = zipped(LOST, b'other')
    (tmp_path/'one').write_bytes(archive)
    (tmp_path/'two').write_bytes(gzip.compress(b'a' * 200_000) + gzip.compress(LOST))
    result = review(**spec(tmp_path))
    assert result['checked_files'] == 2 and result['reappeared_files'] == 0
    report = result['archives']
    assert report['detected'] == 2 and report['checked_members'] == 4
    assert report['reappeared_members'] == 2 and not report['unresolved']
    assert result['requires_review'] and result['deleted_files'] == 0
    assert not any(x in json.dumps(result) for x in (str(tmp_path), EXCLUDED, 'private-name'))
    assert sorted(p.name for p in tmp_path.iterdir()) == ['one','two']
    assert (tmp_path/'one').read_bytes() == archive


@pytest.mark.parametrize('payload,reason', [
    (zipped(gzip.compress(LOST)), 'nested_archive'),
    (gzip.compress(b'ok')[:-3], 'truncated_gzip'),
    (b'PK\x03\x04', 'unreadable_archive'),
    (b'unknown', 'unrecognized_archive'),
])
def test_unresolved_prevents_distribution(tmp_path, payload, reason):
    target = tmp_path/'one.zip'
    target.write_bytes(payload)
    request = spec(tmp_path)
    size = review(**request)['inventory']['allocated_unique_bytes']
    result = review(**request, shared={'backups':dict(expected_bytes=size, weights={'t':1})})
    assert result['requires_review'] and 'proposed_bytes' not in result
    assert result['archives']['unresolved'] == {reason:1}


def test_encrypted_zip_entry_blocks_review(tmp_path):
    data = bytearray(zipped(LOST))
    data[data.index(b'PK\x01\x02') + 8] |= 1
    data[6] |= 1
    (tmp_path/'archive').write_bytes(data)
    result = review(**spec(tmp_path))
    assert result['requires_review']
    assert result['archives']['unresolved'] == {'encrypted':1}


@pytest.mark.parametrize('content',[gzip.compress(b'hello'), zipped(b'hello')])
def test_expanded_limits_across_files_and_exact_boundary(tmp_path,content):
    (tmp_path/'one').write_bytes(content)
    limits = dict(expanded_bytes=5)
    clean = review(**spec(tmp_path), archive_limits=limits)
    assert not clean['requires_review'] and clean['archives']['expanded_bytes'] == 5
    (tmp_path/'two').write_bytes(content)
    partial = review(**spec(tmp_path), archive_limits=limits)
    assert partial['requires_review']
    assert partial['archives']['unresolved'] == {'expanded_bytes_limit':1}
    assert partial['archives']['expanded_bytes'] == 5


@pytest.mark.parametrize('limits',[{'archives':False}, {'members':0}, {'extra':100}, {'packed_bytes':2**40}])
def test_invalid_limits_are_rejected(tmp_path, limits):
    with pytest.raises(ValueError):
        review(**spec(tmp_path), archive_limits=limits)


def test_cli_caps_member_count_even_for_empty_content(tmp_path):
    root = tmp_path/'restore'
    root.mkdir()
    (root/'archive').write_bytes(zipped(b'', LOST))
    manifest = tmp_path/'review.json'
    manifest.write_text(json.dumps(dict(**spec(root),archive_limits={'members':1})), encoding='utf-8')
    result = subprocess.run([sys.executable, '-m', 'tools.storage_review', str(manifest)],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 1
    assert json.loads(result.stdout)['archives']['unresolved'] == {'members_limit':1}


@pytest.mark.parametrize('name,content,reason', [
    ('private.sqlite-wal', b'broken', 'sqlite_sidecar_or_format'),
    ('renamed', b'\x37\x7f\x06\x82' + b'x'*30, 'sqlite_sidecar_or_format'),
    ('renamed', b'\xd9\xd5\x05\xf9\x20\xa1\x63\xd7', 'sqlite_sidecar_or_format'),
    ('private.DB', b'broken', 'unrecognized_database'),
])
def test_restored_sidecars_and_broken_images_require_review(tmp_path, name, content, reason):
    (tmp_path/name).write_bytes(content)
    with zipfile.ZipFile(tmp_path/'second.zip', 'w') as archive:
        archive.writestr('nested/' + name, content)
    result = review(**spec(tmp_path))
    assert result['requires_review']
    assert result['databases']['unresolved'] == {reason: 2}
    assert name not in json.dumps(result)


def test_nested_opaque_member_blocks_review_without_extraction(tmp_path):
    with zipfile.ZipFile(tmp_path/'one.zip', 'w') as archive:
        archive.writestr('private/path/archive.ZIP', b'broken')
    result = review(**spec(tmp_path))
    assert result['requires_review']
    assert result['archives']['unresolved'] == {'nested_archive': 1}
    assert 'private' not in json.dumps(result)
