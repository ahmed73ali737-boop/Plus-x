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


@pytest.mark.skipif(not hasattr(__import__('os').stat_result, 'st_blocks'), reason='POSIX allocation')
def test_dedicated_roots_and_shared_bytes_do_not_double_charge(tmp_path):
    from tools.physical_inventory import reconcile
    scopes=[]
    for tid in ('tenant1','tenant2',None):
        root=tmp_path/str(tid)
        root.mkdir()
        (root/'part').write_bytes(b'x'*4097)
        scopes.append(dict(tenant_id=tid,category='backups' if tid else 'database',root=str(root)))
    item=tmp_path/'tenant1'/'part'
    (tmp_path/'tenant2'/'alias').hardlink_to(item)
    result=reconcile(scopes)
    assert result==reconcile(scopes[::-1])
    assert result['assigned_bytes']=={'tenant2':(tmp_path/'tenant2'/'part').stat().st_blocks*512}
    assert result['unassigned_bytes']==(item.stat().st_blocks+(tmp_path/'None'/'part').stat().st_blocks)*512
    assert sum(result['assigned_bytes'].values())+result['unassigned_bytes']==result['allocated_unique_bytes']
    assert result['financial_effect']=='none'
    with pytest.raises(ValueError):
        reconcile(scopes+[scopes[0]])
