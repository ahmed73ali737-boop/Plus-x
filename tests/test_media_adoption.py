"""Temporary file-backed inventory, isolated tenant and authorization fixtures."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import update, select

from app.domain.registered_media import draft_names
from app.infrastructure.persistence.tables import sites
from app.infrastructure.persistence.registered_storage_tables import media_receipts, media
from app.infrastructure.storage_verifier import StorageVerifier
from tests.test_registered_storage_usage import configure, snapshot, add_site, system


ADOPT='/api/admin/media/adopt'
DATA=b'\x89PNG\r\n\x1a\n'+b'legacy'
NAME=hashlib.sha256(DATA).hexdigest()+'.png'


def saved(state,sid,rev=1):
    with state['app'].state.engine.begin() as tx:
        tx.execute(update(sites).where(sites.c.id==sid).values(draft_rev=rev,
                   draft={'title':'Draft','logo':'/media/'+NAME,'cover':'/media/'+NAME}))


def prepare(system,tmp_path,monkeypatch,capacity=1000):
    state=configure(system,tmp_path,storage=capacity)
    original=StorageVerifier.public_candidate
    def local(self,name):
        self.roots['public_media']=state['root']
        return original(self,name)
    monkeypatch.setattr(StorageVerifier,'public_candidate',local)
    state['artifacts'].write(NAME,DATA)
    sid=state['site_id']
    saved(state,sid)
    body=dict(tenant_id=state['tenant_id'],site_id=sid,revision=1,name=NAME,
              bytes=len(DATA),request_key=uuid4().hex,confirmed=True)
    return state,'/api/admin/sites/'+sid+'/media-candidates?tenant_id='+state['tenant_id'],body


def test_adopt_only_reviewed_current_scoped_draft(system,tmp_path,monkeypatch):
    app,admin,owner,other=system
    state,url,body=prepare(system,tmp_path,monkeypatch)
    assert other.get(url).status_code==403
    assert other.post(ADOPT,json=body).status_code==403
    assert owner.get(url+'&offset=5').status_code==409
    assert owner.post(ADOPT,json=body,headers={'X-CSRF':'bad'}).status_code==403
    assert owner.get(url).json()['items']==[dict(state='new',name=NAME,bytes=len(DATA),added_bytes=len(DATA))]
    for change,status in [({'confirmed':False},403),({'bytes':True},422),({'bytes':12},409),
                          ({'tenant_id':'other'},409),({'revision':2},409),({'root':'tmp'},422),
                          ({'name':'0'*64+'.png'},409)]:
        assert owner.post(ADOPT,json=dict(body,**change)).status_code==status
    assert snapshot(system,state)['storage_inventory']['public_media']==0
    original=(state['root']/NAME).stat().st_mtime_ns
    with ThreadPoolExecutor(2) as pool:
        replies=list(pool.map(lambda _:owner.post(ADOPT,json=body),range(2)))
    assert replies[0].is_success,replies[0].text
    assert replies[0].json()==replies[1].json()
    assert owner.post(ADOPT,json=dict(body,bytes=1)).status_code==409
    assert owner.get(url).json()['items'][0]['state']=='linked'
    assert (state['root']/NAME).stat().st_mtime_ns==original
    saved(state,state['site_id'],2)
    assert owner.post(ADOPT,json=body).json()==replies[0].json()
    assert owner.post(ADOPT,json=dict(body,request_key='late')).status_code==409
    sid=add_site(state)
    saved(state,sid)
    report=owner.get(url.replace(state['site_id'],sid)).json()
    assert report['items'][0]['state']=='shared' and report['items'][0]['added_bytes']==0
    assert owner.post(ADOPT,json=dict(body,site_id=sid)).json()['storage']['logical_added_bytes']==0
    assert snapshot(system,state)['storage_inventory']['public_media']==len(DATA)
    audit=owner.get(state['base']+'/audit?action=tenant_media_adopted')
    assert audit.is_success and 'tenant_media_adopted' in audit.text and NAME not in audit.text
    with app.state.engine.begin() as tx:
        assert len(tx.execute(select(media_receipts)).all())==2


def test_missing_changed_and_full_rollback(system,tmp_path,monkeypatch):
    app,_,owner,_=system
    state,url,body=prepare(system,tmp_path,monkeypatch,len(DATA)-1)
    blocked=owner.post(ADOPT,json=body)
    assert blocked.status_code==409 and blocked.json()['detail']=='TENANT_USAGE_STORAGE_BYTES_EXCEEDED'
    path=state['root']/NAME
    path.write_bytes(b'!'*len(DATA))
    for _ in range(2):
        assert owner.get(url).json()['items'][0]['state']=='unavailable'
        assert owner.post(ADOPT,json=body).json()['detail']=='MEDIA_CANDIDATE_CHANGED'
        path.unlink(missing_ok=True)
    assert not path.exists()
    with app.state.engine.begin() as tx:
        for table in (media_receipts,media):
            assert not tx.execute(select(table)).all()


def test_discovery_is_field_specific():
    url='/media/'+NAME
    assert draft_names({'details':url,'url':url,'cover':'https://example.org'+url,
                        'logo':'/media/one-demo.svg'})==[]
    assert draft_names({'records':[{'options':[{'media':url}]}],'logo_dark':url})==[NAME]


def test_inventory_compares_versions_drafts_and_unreferenced_without_attribution(system,tmp_path,monkeypatch):
    import json
    from sqlalchemy import insert
    from app.infrastructure.media_inventory import inventory
    from app.infrastructure.persistence.tables import versions
    app,_,owner,_=system
    state,url,body=prepare(system,tmp_path,monkeypatch)
    root=state['root']
    names=[]
    for i in range(2):
        value=DATA+bytes([i])
        name=hashlib.sha256(value).hexdigest()+'.png'
        names.append(name)
        state['artifacts'].write(name,value)
    (root/'sensitive.tmp').write_text('unclassified')
    with app.state.engine.begin() as tx:
        tx.execute(insert(versions).values(site_id=state['site_id'],version=1,
            config={'cover':'/media/'+names[0],'logo':'/media/'+'0'*64+'.jpg'},
            published_at='2026-12-16T00:00:00Z'))
        report=inventory(tx,root,2)
        assert report['counts']=={'draft_only':1,'version_only':1,'no_known_reference':1,'missing':1}
        assert report['omitted']==2 and report['excluded_entries']==1 and report['requires_review']
        assert report['registrations_added']==report['deleted_files']==0
        assert all(text not in json.dumps(report) for text in ('sensitive.tmp',str(root),state['tenant_id']))
        assert not tx.execute(select(media)).all()
    assert owner.post(ADOPT,json=body).is_success
    with app.state.engine.begin() as tx:
        report=inventory(tx,root,0)
        assert report['counts']['registered']==1 and report['registered_logical_bytes']==len(DATA)
        assert report['omitted']==3 and report['review_items']==[]
    assert len(list(root.iterdir()))==4


def test_cli_readonly_snapshot_omits_unknown_names(tmp_path,monkeypatch,capsys):
    import json
    import sqlite3
    import sys
    from contextlib import closing
    from app.infrastructure.media_inventory import main
    db=tmp_path/'offline.sqlite'
    root=tmp_path/'frozen'
    root.mkdir()
    (root/NAME).write_bytes(DATA)
    with closing(sqlite3.connect(db)) as connection:
        connection.executescript('''
            CREATE TABLE px_sites(draft JSON);
            CREATE TABLE px_site_versions(config JSON);
            CREATE TABLE px_registered_public_media(asset_name TEXT, sha256 TEXT, size_bytes INTEGER);
        ''')
    original=db.read_bytes()
    monkeypatch.setattr(sys,'argv',['inventory','--sqlite',str(db),'--media',str(root),'--limit','0'])
    assert main()==1
    payload=capsys.readouterr().out
    assert json.loads(payload)['counts']=={'no_known_reference':1}
    assert str(root) not in payload and NAME[:64] not in payload
    assert original==db.read_bytes()
