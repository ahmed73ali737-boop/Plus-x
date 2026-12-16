from contextlib import closing
import gzip
import hashlib
import json
import sqlite3
import zipfile

import pytest
from tools import backup_local, backup_self_certificates
from tools.backup_capacity import reserved_archive
from tools.storage_review import review


def configure(tmp_path, monkeypatch, size=1 << 20):
    root=tmp_path/'archives'
    root.mkdir()
    config=dict(root=str(root),reserve_bytes=size,weights={'a':1,'b':1},limits={'a':size//2,'b':size//2})
    policy=tmp_path/'policy.json'
    policy.write_text(json.dumps(config))
    monkeypatch.setenv('PX_BACKUP_BUDGET_FILE',str(policy))
    monkeypatch.setenv('BACKUP_DIR',str(root))
    monkeypatch.setenv('MEDIA_DIR',str(tmp_path/'media'))
    db=tmp_path/'test.db'
    with closing(sqlite3.connect(db)) as connection:
        connection.execute('CREATE TABLE saved(data TEXT,attachment BLOB)')
        connection.execute('INSERT INTO saved VALUES(?,?)',(json.dumps({'names':['قيمة مفقودة']}),b'lost'))
        connection.commit()
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(db))
    return root,policy,config,db


def scan(root):
    return review([dict(root=str(root),tenant_id=None,category='backups')],
                  excluded_sha256=[hashlib.sha256(v).hexdigest() for v in (b'lost','قيمة مفقودة'.encode())])


def test_capacity_and_private_restore_values(tmp_path,monkeypatch):
    root,policy,config,db=configure(tmp_path,monkeypatch)
    archive=backup_local.backup()
    assert archive.is_file() and not (root/'.px-reserved').exists()
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
    with pytest.raises(RuntimeError,match='CAPACITY_EXCEEDED'):
        backup_local.backup()
    assert list(root.iterdir())==[archive]
    (root/'renamed').write_bytes(db.read_bytes())
    (root/'second').write_bytes(gzip.compress(db.read_bytes()))
    report=scan(root)
    assert report['requires_review']
    assert report['databases']['images']==3 and report['databases']['reappeared_values']==6
    text=json.dumps(report,ensure_ascii=False)
    assert all(s not in text for s in ('قيمة مفقودة','lost',str(root),'renamed'))
    assert not report['databases']['unresolved']


def test_overrun_lock_policy_change_and_no_clobber(tmp_path,monkeypatch):
    root,policy,config,_=configure(tmp_path,monkeypatch,64)
    with pytest.raises(RuntimeError,match='RESERVATION_EXCEEDED'):
        backup_local.backup()
    assert not list(root.iterdir())
    path=root/'next.zip'
    with pytest.raises(RuntimeError,match='SCOPE_CHANGED'):
        with reserved_archive(path) as (staged,limit):
            staged.touch()
            with pytest.raises(RuntimeError,match='BUSY'):
                with reserved_archive(path):
                    pytest.fail('another writer admitted')
            policy.write_text(json.dumps(dict(config,reserve_bytes=32)))
    assert not list(root.iterdir())
    path.touch()
    with pytest.raises(FileExistsError):
        with reserved_archive(path) as (staged,limit):
            staged.touch()
    assert path.read_bytes()==b''


def test_budget_rejects_ambiguous_or_incomplete_scope(tmp_path,monkeypatch):
    root,policy,config,_=configure(tmp_path,monkeypatch)
    for value in (dict(config,root=str(tmp_path)),dict(config,reserve_bytes=True),dict(config,limits={'a':4})):
        policy.write_text(json.dumps(value))
        with pytest.raises(ValueError):
            backup_local.backup()
    policy.write_text(json.dumps(config))
    (root/'alias').hardlink_to(policy)
    with pytest.raises(ValueError,match='AMBIGUOUS'):
        backup_local.backup()


def test_certificate_archive_budget_and_opaque_dump(tmp_path,monkeypatch):
    root,_,_,_=configure(tmp_path,monkeypatch,16 << 20)
    data=tmp_path/'data'
    data.mkdir()
    (data/'item').write_bytes(b'synthetic')
    monkeypatch.setattr(backup_self_certificates,'run_checked',lambda args,stdout:stdout.write(b'PGDMPtest'))
    path=root/'pg.zip'
    result=backup_self_certificates.backup('container','operator','db',data,path,writers_stopped=True)
    assert result['artifact']==str(path)
    assert 'database.dump' in backup_self_certificates.verify(path)['files']
    report=scan(root)
    assert report['requires_review'] and report['databases']['unresolved']=={'postgres_restore_required':1}


def test_unreadable_and_clean_sqlite_are_distinct(tmp_path):
    with closing(sqlite3.connect(tmp_path/'source')) as db:
        db.execute('CREATE TABLE example(x text)')
        db.execute("INSERT INTO example VALUES('unrelated')")
        db.commit()
    output=scan(tmp_path)
    assert not output['requires_review'] and output['databases']['checked_values']==1
    (tmp_path/'renamed').write_bytes(b'SQLite format 3\0truncated')
    assert scan(tmp_path)['requires_review']
