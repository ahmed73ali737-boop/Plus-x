"""Complete private audit snapshots, no partial artifacts or stale authority."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import insert
from test_tenant_audit import app, actors, space, BASE
from app.infrastructure.persistence.tables import audit


def populate(app,path,uid,count=507):
    tid=path.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(audit),[dict(id=f'export-{tid}-{i:05}',user_id=uid,site_id=None,
            action='tenant_support_created',at='2099-01-01T00:00:00+00:00',
            details={'tenant_id':tid,'ticket_id':'private-ticket','kind':'request','revision':1,
                     'body':'SECRET_BODY','token':'SECRET_TOKEN'}) for i in range(count)])


def test_complete_filtered_private_export_and_authority(app,actors):
    (admin,_),(owner,uid),(member,mid)=actors
    path=space(owner);foreign=space(member)
    populate(app,path,uid);populate(app,foreign,mid,2)
    invitation=owner.post(path+'/invitations').json()
    assert member.post(BASE+'/invitations/accept',json={'token':invitation['token']}).is_success
    response=owner.get(path+'/audit/export',params={'action':'tenant_support_created','actor_id':uid})
    assert response.status_code==200,response.text
    data=response.json()
    assert data['scope']=='complete_filtered_snapshot' and data['count']==507
    assert [e['id'] for e in data['events']]==[f"export-{path.split('/')[-1]}-{i:05}" for i in reversed(range(507))]
    assert data['filters']=={'action':'tenant_support_created','actor_id':uid}
    assert 'SECRET_' not in response.text and invitation['token'] not in response.text
    assert 'attachment;' in response.headers['content-disposition']
    assert 'no-store' in response.headers['cache-control']
    assert owner.get(path+'/audit/export',params={'actor_id':'absent'}).json()['count']==0
    assert owner.get(path+'/audit/export',params={'action':'login'}).status_code==422
    assert member.get(path+'/audit/export').status_code==403
    assert admin.get(path+'/audit/export').status_code==404
    assert owner.get(foreign+'/audit/export').status_code==404
    assert owner.post(path+'/lifecycle',json={'state':'suspended','revision':1}).is_success
    assert owner.get(path+'/audit/export').is_success


def test_export_limit_never_delivers_partial_attachment(app,actors,monkeypatch):
    from app.application import tenant_audit_export
    (_, _),(owner,uid),_=actors
    path=space(owner);populate(app,path,uid,4)
    monkeypatch.setattr(tenant_audit_export,'MAX_EXPORT_BYTES',300)
    response=owner.get(path+'/audit/export')
    assert response.status_code==422
    assert response.json()['detail']=='TENANT_AUDIT_EXPORT_TOO_LARGE'
    assert 'content-disposition' not in response.headers
    assert 'events' not in response.text


def test_snapshot_excludes_concurrent_backdated_insert(app,actors,monkeypatch):
    from app.application.ports import persistence
    (_, _),(owner,uid),_=actors
    path=space(owner);populate(app,path,uid)
    original=persistence.audit.tenant_activity
    futures=[]
    def add():
        with app.state.engine.begin() as tx:
            tx.execute(insert(audit).values(id='concurrent-new',user_id=uid,site_id=None,
                action='tenant_support_created',at='2000',details={'tenant_id':path.split('/')[-1]}))
    with ThreadPoolExecutor(1) as pool:
        def intercept(*args,**kwargs):
            result=original(*args,**kwargs)
            if not futures:
                futures.append(pool.submit(add))
                if app.state.engine.dialect.name=='postgresql': futures[0].result(timeout=10)
            return result
        monkeypatch.setattr(persistence.audit,'tenant_activity',intercept)
        response=owner.get(path+'/audit/export',params={'action':'tenant_support_created'})
        assert response.is_success,response.text
        assert response.json()['count']==507
        futures[0].result(timeout=10)
    assert owner.get(path+'/audit',params={'action':'tenant_support_created','before_at':'2001','before_id':'x'}).json()['events'][0]['id']=='concurrent-new'


@pytest.mark.parametrize('revoke,expected', [('ownership',403),('session',401),('account',401)])
def test_live_authority_rechecked_before_delivery(app,actors,monkeypatch,revoke,expected):
    from app.application import tenant_audit_export
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships
    from app.infrastructure.persistence.tables import sessions, users
    (_, _),(owner,uid),(member,mid)=actors
    path=space(owner)
    invite=owner.post(path+'/invitations').json()
    assert member.post(BASE+'/invitations/accept',json={'token':invite['token']}).is_success
    original=tenant_audit_export.prepare
    def change_after_snapshot(*args,**kwargs):
        data=original(*args,**kwargs)
        with app.state.engine.begin() as tx:
            if revoke=='ownership':
                tx.execute(tenant_ownerships.update().where(tenant_ownerships.c.tenant_id==path.split('/')[-1]).values(user_id=mid))
            elif revoke=='session':
                tx.execute(sessions.delete().where(sessions.c.user_id==uid))
            else:
                tx.execute(users.update().where(users.c.id==uid).values(active=0))
        return data
    monkeypatch.setattr(tenant_audit_export,'prepare',change_after_snapshot)
    response=owner.get(path+'/audit/export')
    assert response.status_code==expected and 'content-disposition' not in response.headers
