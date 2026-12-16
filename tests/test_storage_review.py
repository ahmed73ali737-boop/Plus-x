import hashlib
import json
import pytest

from tools import storage_review as storage
from tools.physical_inventory import allocated_bytes


def test_exact_shared_pool_and_changed_manifest(tmp_path):
    assert storage.apportion(5, {'c':1,'b':1,'a':1}) == {'a':2,'b':2,'c':1}
    for weights in ({}, {'a':True}, {'a':0}, {'a':-1}):
        with pytest.raises(ValueError):
            storage.apportion(4, weights)
    with pytest.raises(ValueError):
        json.loads('{"a":1,"a":2}',object_pairs_hook=storage.unique_pairs)
    entries=[]
    for name, tid in [('backups',None),('media','b')]:
        folder=tmp_path/name
        folder.mkdir()
        (folder/'asset').write_bytes(b'x'*8193)
        entries.append(dict(tenant_id=tid,root=str(folder),category=name))
    asset=tmp_path/'backups'/'asset'
    size=allocated_bytes(asset,asset.stat())
    policy={'backups':dict(expected_bytes=size,weights={'a':1,'b':2})}
    result=storage.review(entries,shared=policy)
    assert not result['requires_review'] and result['financial_effect']=='none'
    assert sum(result['proposed_bytes'].values())==result['inventory']['allocated_unique_bytes']
    assert result['proposed_bytes']['a']==(size+1)//3
    assert result==storage.review(entries[::-1],shared=policy)
    policy['backups']['expected_bytes']+=1
    with pytest.raises(ValueError):
        storage.review(entries,shared=policy)
    (tmp_path/'alias').hardlink_to(asset)
    with pytest.raises(ValueError):
        storage.review(entries,shared=policy)


def test_expanded_restore_detects_reappearance_without_exposing_paths(tmp_path,monkeypatch):
    entry=[dict(tenant_id=None,category='backups',root=str(tmp_path))]
    excluded=[hashlib.sha256(b'forgotten').hexdigest()]
    def scan():
        return storage.review(entry,excluded_sha256=excluded)
    assert scan()['requires_review']
    asset=tmp_path/'different-name'
    asset.write_bytes(b'other')
    assert not scan()['requires_review']
    asset.write_bytes(b'forgotten')
    (tmp_path/'second-name').hardlink_to(asset)
    report=scan()
    assert report['checked_files']==report['reappeared_files']==1
    assert report['requires_review'] and report['deleted_files']==0
    assert excluded[0] not in str(report) and str(tmp_path) not in str(report)
    assert asset.read_bytes()==b'forgotten'
    def unavailable(*args):
        raise OSError()
    monkeypatch.setattr(storage,'digest_file',unavailable)
    assert scan()['requires_review'] and scan()['inventory']['incomplete_scan']
    for bad in ([],excluded*2,['unknown']):
        with pytest.raises(ValueError):
            storage.review(entry,excluded_sha256=bad)


def test_path_and_handle_timestamps_are_stable_with_different_precision(tmp_path, monkeypatch):
    from types import SimpleNamespace
    target = tmp_path/'asset'
    target.write_bytes(b'unchanged')
    observed = target.lstat()
    def handle_info(fd):
        return SimpleNamespace(st_dev=observed.st_dev, st_ino=observed.st_ino,
                               st_size=observed.st_size, st_nlink=observed.st_nlink,
                               st_mtime_ns=observed.st_mtime_ns-1, st_ctime_ns=observed.st_ctime_ns-1)
    with monkeypatch.context() as patch:
        patch.setattr(storage.os,'fstat',handle_info)
        assert storage.digest_file(target, observed) == hashlib.sha256(b'unchanged').hexdigest()


def test_content_change_during_digest_blocks_allocation(tmp_path, monkeypatch):
    target = tmp_path/'asset'
    target.write_bytes(b'original')
    original = hashlib.file_digest
    def changing(stream, algorithm):
        result = original(stream, algorithm)
        target.write_bytes(b'changed while reading')
        return result
    monkeypatch.setattr(hashlib,'file_digest',changing)
    with pytest.raises(OSError, match='changed during'):
        storage.digest_file(target, target.lstat())


def test_backup_budget_exact_boundary_scope_and_overflow(tmp_path):
    item=tmp_path/'copy'
    item.write_bytes(b'b'*8192)
    size=allocated_bytes(item,item.stat())
    entries=[dict(tenant_id='one',category='backups',root=str(tmp_path))]
    budget={'one':dict(limit=size+12,additional=12)}
    report=storage.review(entries,backup_budgets=budget)
    assert report['within_backup_limits'] and report['backup_capacity']['one']['remaining']==12
    budget['one']['additional']+=1
    result=storage.review(entries,backup_budgets=budget)
    assert result['requires_review'] and result['backup_capacity']['one']['excess']==1
    for invalid in ({}, {'other':budget['one']}, {'one':dict(limit=0,additional=True)}):
        with pytest.raises(ValueError):
            storage.review(entries,backup_budgets=invalid)
    entries[0]['tenant_id']=None
    with pytest.raises(ValueError):
        storage.review(entries,backup_budgets=budget)
    shared={'backups':dict(expected_bytes=size,weights={'one':1})}
    assert storage.review(entries,shared=shared,backup_budgets=budget)['requires_review']
