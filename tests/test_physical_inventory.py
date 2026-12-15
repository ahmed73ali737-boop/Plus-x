import pytest
from tools.physical_inventory import inventory


@pytest.mark.skipif(not hasattr(__import__('os').stat_result, 'st_blocks'), reason='POSIX allocation')
def test_unique_allocation_and_partial_scan(tmp_path):
    media, backup = tmp_path / 'media', tmp_path / 'backup'
    media.mkdir()
    backup.mkdir()
    item = media / 'upload'
    item.write_bytes(b'x' * 8193)
    (backup / 'copy').hardlink_to(item)
    (media / 'loop').symlink_to(tmp_path, target_is_directory=True)
    result = inventory({'media': media, 'backups': backup})
    assert result['incomplete_scan'] and not result['tenant_allocated']
    assert result['allocated_unique_bytes'] == item.stat().st_blocks * 512
    assert result['categories']['media']['excluded'] == 1
    assert result['categories']['media']['logical_bytes'] == 8193
    assert result['categories']['media']['hardlink_aliases'] == 1
    assert 'database' in result['unmeasured']
    with pytest.raises(ValueError):
        inventory({'database': tmp_path, 'media': media})
