import os
import pytest
from tools.physical_inventory import allocated_bytes, inventory


def allocation(path):
    info = path.stat()
    return info.st_blocks * 512 if hasattr(info, 'st_blocks') else allocated_bytes(path, info)


def test_unique_allocation_and_partial_scan(tmp_path):
    media, backup = tmp_path / 'media', tmp_path / 'backup'
    media.mkdir()
    backup.mkdir()
    item = media / 'upload'
    item.write_bytes(b'x' * 8193)
    (backup / 'copy').hardlink_to(item)
    if os.name == 'nt':
        import subprocess
        subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(media/'loop'), str(backup)],
                       check=True, capture_output=True)
    else:
        (media / 'loop').symlink_to(tmp_path, target_is_directory=True)
    result = inventory({'media': media, 'backups': backup})
    assert allocation(item) > 0
    assert result['incomplete_scan'] and not result['tenant_allocated']
    assert result['allocated_unique_bytes'] == allocation(item)
    assert result['categories']['media']['excluded'] == 1
    assert result['categories']['media']['logical_bytes'] == 8193
    assert result['categories']['media']['hardlink_aliases'] == 1
    assert 'database' in result['unmeasured']
    with pytest.raises(ValueError):
        inventory({'database': tmp_path, 'media': media})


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
    assert result['assigned_bytes']=={'tenant2':allocation(tmp_path/'tenant2'/'part')}
    assert result['unassigned_bytes']==allocation(item)+allocation(tmp_path/'None'/'part')
    assert sum(result['assigned_bytes'].values())+result['unassigned_bytes']==result['allocated_unique_bytes']
    assert result['financial_effect']=='none'
    with pytest.raises(ValueError):
        reconcile(scopes+[scopes[0]])


def test_unavailable_physical_size_never_bills_logical_bytes(tmp_path, monkeypatch):
    from tools import physical_inventory as meter
    def unavailable(path, item):
        raise OSError('unsupported volume')
    monkeypatch.setattr(meter, 'allocated_bytes', unavailable)
    (tmp_path/'document').write_bytes(b'12345')
    result = meter.reconcile([dict(tenant_id='tenant', category='exports', root=str(tmp_path))])
    assert result['incomplete_scan'] and not result['tenant_allocated']
    assert result['allocated_unique_bytes'] == 0 and result['assigned_bytes'] == {}
    assert result['categories']['exports']['logical_bytes'] == 5
    assert result['categories']['exports']['read_errors'] == 1


def test_reparse_directory_is_excluded_before_descent(tmp_path, monkeypatch):
    from tools import physical_inventory as meter
    folder = tmp_path/'mount'
    folder.mkdir()
    (folder/'hidden').write_bytes(b'do not count')
    inode = folder.stat().st_ino
    monkeypatch.setattr(meter, 'redirected', lambda item: item.st_ino == inode)
    result = inventory({'media':tmp_path})
    assert result['categories']['media']['excluded'] == 1
    assert not result['categories']['media']['files']
    with pytest.raises(ValueError):
        inventory({'media':folder})
