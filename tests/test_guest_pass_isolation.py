"""Regression coverage for event-scoped bearer passes using synthetic guests."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.application.guest_service import (
    EVENT_PASS_PATTERN,
    backfill_event_pass_numbers,
    event_guest_by_number,
)
from app.db import event_guests, guest_checkins, guests
from test_tenant_ownership import app as isolated_app


@pytest.fixture
def environment(isolated_app):
    app=isolated_app
    admin=TestClient(app)
    public=TestClient(app)
    credential=next(item for item in app.state.seed_credentials if item["email"]=="admin@pulsex.test")
    auth=admin.post("/api/auth/login",json={"email":credential["email"],"password":credential["password"]})
    assert auth.status_code==200,auth.text
    admin.headers.update({"Origin":"http://testserver","X-CSRF":auth.json()["csrf"]})
    created=admin.post("/api/admin/sites",json={"kind":"event","parent_id":"platform","slug":"isolation-b","title":"Synthetic event B"})
    assert created.status_code==200,created.text
    second_id=created.json()["id"]
    published=admin.post(f"/api/admin/sites/{second_id}/publish",json={"draft_rev":1})
    assert published.status_code==200,published.text
    yield app,admin,public,second_id
    admin.close()
    public.close()
    app.state.engine.dispose()


def register(client,slug="demo",**changes):
    payload={"phone":"+967700001234","name":"Synthetic original attendee","organization":"Private profile","consent":True,**changes}
    response=client.post(f"/api/public/events/{slug}/guests/register",json=payload)
    assert response.status_code==200,response.text
    return response.json()


def test_same_phone_gets_independent_event_credentials_with_one_internal_identity(environment):
    app,admin,public,b_id=environment
    a=register(public)
    b=register(public,"isolation-b",name="Unverified overwrite")
    assert a["guest_number"]!=b["guest_number"]
    assert EVENT_PASS_PATTERN.fullmatch(a["guest_number"])
    assert EVENT_PASS_PATTERN.fullmatch(b["guest_number"])
    assert a["pass_token"]!=b["pass_token"]
    for receipt in (a,b):
        assert not {"phone","phone_e164","name","organization","id","internal_guest_number"}&receipt.keys()
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(guests)).scalar_one()==1
        stored=conn.execute(select(guests)).mappings().one()
        assert stored["name"] is None
        assert conn.execute(select(event_guests.c.name).where(event_guests.c.pass_number == a["guest_number"])).scalar_one()=="Synthetic original attendee"
        assert conn.execute(select(event_guests.c.name).where(event_guests.c.pass_number == b["guest_number"])).scalar_one()=="Unverified overwrite"
        assert stored["guest_number"] not in {a["guest_number"],b["guest_number"]}
        registrations=conn.execute(select(event_guests)).mappings().all()
        assert {row["pass_number"] for row in registrations}=={a["guest_number"],b["guest_number"]}


@pytest.mark.parametrize("suffix",["","/qr"])
def test_known_phone_in_other_event_cannot_recover_original_event_qr(environment,suffix):
    app,admin,public,b_id=environment
    a=register(public)
    b=register(public,"isolation-b")
    assert public.get(f"/api/public/events/demo/guests/{a['guest_number']}{suffix}").status_code==200
    assert public.get(f"/api/public/events/demo/guests/{b['guest_number']}{suffix}").status_code==404
    assert public.get(f"/api/public/events/isolation-b/guests/{a['guest_number']}{suffix}").status_code==404
    with app.state.engine.connect() as conn:
        internal=conn.execute(select(guests.c.guest_number)).scalar_one()
    for slug in ("demo","isolation-b"):
        assert public.get(f"/api/public/events/{slug}/guests/{internal}{suffix}").status_code==404


def test_pass_recovery_token_is_scoped_and_public_view_is_minimal(environment):
    app,admin,public,b_id=environment
    a=register(public)
    b=register(public,"isolation-b")
    for slug,foreign,owner in (("demo",b,a),("isolation-b",a,b)):
        denied=register(public,slug,pass_token=foreign["pass_token"])
        assert denied["status"]=="verification_required"
        assert not {"guest_number","qr_url","pass_token"}&denied.keys()
        recovered=register(public,slug,pass_token=owner["pass_token"])
        assert recovered["guest_number"]==owner["guest_number"]
        view=public.get(f"/api/public/events/{slug}/guests/{owner['guest_number']}").json()
        assert set(view)=={"guest_number","status","event_slug","event_title"}


def test_staff_list_manifest_and_scanner_use_only_event_pass(environment):
    app,admin,public,b_id=environment
    a=register(public)
    b=register(public,"isolation-b")
    device=admin.post("/api/admin/sites/event-demo/devices",json={"name":"Synthetic gate","device_type":"operator"})
    assert device.status_code==200,device.text
    headers={"X-PulseX-Device-Token":device.json()["device_token"]}
    manifest=public.get("/api/device/events/event-demo/guest-manifest",headers=headers)
    assert manifest.status_code==200,manifest.text
    assert [row["guest_number"] for row in manifest.json()["guests"]]==[a["guest_number"]]
    listing=admin.get("/api/admin/events/event-demo/guests").json()["guests"]
    assert listing[0]["guest_number"]==a["guest_number"]
    assert "internal_guest_number" not in listing[0]
    with app.state.engine.connect() as conn:
        internal=conn.execute(select(guests.c.guest_number)).scalar_one()
    for wrong in (b["guest_number"],internal):
        result=public.post("/api/device/events/event-demo/guest-checkins",headers=headers,json={"items":[{"scan_id":str(uuid.uuid4()),"guest_number":wrong,"mode":"entry","checkpoint":"main"}]})
        assert result.status_code==200,result.text
        assert result.json()["receipts"][0]["status"]=="rejected"
    scan_id=str(uuid.uuid4())
    body={"items":[{"scan_id":scan_id,"guest_number":a["guest_number"],"mode":"entry","checkpoint":"main"}]}
    accepted=public.post("/api/device/events/event-demo/guest-checkins",headers=headers,json=body)
    assert accepted.json()["receipts"][0]["status"]=="accepted"
    replay=public.post("/api/device/events/event-demo/guest-checkins",headers=headers,json=body)
    assert replay.json()["receipts"][0]["status"]=="duplicate"
    with app.state.engine.connect() as conn:
        scans=conn.execute(select(guest_checkins)).mappings().all()
        assert len(scans)==1 and scans[0]["guest_number"]==a["guest_number"]


def test_offline_registration_retry_keeps_same_event_pass_only(environment):
    app,admin,public,b_id=environment
    supplied="synthetic-client-owned-token-"+uuid.uuid4().hex
    item={"client_id":"lost-ack","phone":"+967700009876","consent":True,"pass_token":supplied}
    paths=["/api/public/events/demo/guests/sync","/api/public/events/isolation-b/guests/sync"]
    issued=[]
    for path in paths:
        first=public.post(path,json={"items":[item]}).json()["receipts"][0]
        retry=public.post(path,json={"items":[item]}).json()["receipts"][0]
        assert first["status"]==retry["status"]=="accepted"
        assert first["guest_number"]==retry["guest_number"]
        issued.append(first["guest_number"])
    assert issued[0]!=issued[1]


@pytest.mark.parametrize("legacy_pass",[None,"","G-1111-2222-3333-4444"])
def test_legacy_backfill_is_durable_idempotent_and_has_no_global_alias(environment,legacy_pass):
    app,admin,public,b_id=environment
    original=register(public)
    with app.state.engine.begin() as conn:
        conn.execute(update(event_guests).values(pass_number=legacy_pass))
        assert backfill_event_pass_numbers(conn)==1
        new_pass=conn.execute(select(event_guests.c.pass_number)).scalar_one()
        internal=conn.execute(select(guests.c.guest_number)).scalar_one()
        assert backfill_event_pass_numbers(conn)==0
    assert EVENT_PASS_PATTERN.fullmatch(new_pass)
    assert new_pass!=original["guest_number"]
    with app.state.engine.connect() as conn:
        assert event_guest_by_number(conn,"event-demo",internal) is None
        assert event_guest_by_number(conn,"event-demo",original["guest_number"]) is None
        found=event_guest_by_number(conn,"event-demo",new_pass)
        assert found["guest_number"]==new_pass
        assert found["internal_guest_number"]==internal
    assert admin.get("/api/admin/events/event-demo/guests").json()["guests"][0]["guest_number"]==new_pass


def test_authorized_recovery_lazily_allocates_missing_legacy_pass(environment):
    app,admin,public,b_id=environment
    a=register(public)
    with app.state.engine.begin() as conn:
        conn.execute(update(event_guests).values(pass_number=None))
    recovered=register(public,pass_token=a["pass_token"])
    assert recovered["guest_number"]!=a["guest_number"]
    with app.state.engine.connect() as conn:
        assert conn.execute(select(event_guests.c.pass_number)).scalar_one()==recovered["guest_number"]


def test_public_registration_cannot_inject_server_owned_admission_metadata(environment):
    app,admin,public,b_id=environment
    register(public,metadata={"invitation_id":"somebody-elses-invitation","selected_days":["2030-01-01"],"party_size":50,"entitlement_id":"other-entitlement","admission_managed":True,"source":"synthetic"})
    with app.state.engine.connect() as conn:
        metadata=conn.execute(select(event_guests.c.metadata_json)).scalar_one()
    assert metadata=={"source":"synthetic"}


def test_guest_pair_requires_both_passes_replay_and_withdrawal(environment):
    app, _, public, second = environment
    first = register(public)
    peer = register(public, 'isolation-b', name='Another event')
    def proof(row):
        return dict(number=row['guest_number'], proof=row['pass_token'])
    path='/api/public/events/demo/guests/link-choice'
    body=dict(first=proof(first), second=proof(peer), purpose='self_history_v1', other_event='isolation-b',
              action='grant', revision=0, consent=True)
    assert public.post(path,json=dict(body,consent=False)).status_code==422
    assert public.post(path,json=dict(body,second=proof(first))).status_code==403
    foreign=register(public,'isolation-b',phone='+967700002345')
    assert public.post(path,json=dict(body,second=proof(foreign))).status_code==403
    saved=public.post(path,json=body)
    assert saved.is_success,saved.text
    assert saved.json()['linked'] and not saved.json()['profile_shared']
    assert saved.json()==public.post(path,json=body).json()
    assert not public.post(path,json=dict(body,action='withdraw',revision=1)).json()['linked']
    assert public.post(path,json=body).status_code==409
    assert public.post(path,json=dict(body,action='status')).json()['revision']==2
    assert public.post(path,json=dict(body,revision=2)).json()['linked']
    lost=dict(body,action='withdraw_only',second=dict(number=peer['guest_number']))
    assert public.post(path,json=dict(lost,first=proof(foreign))).status_code==403
    unrelated=public.post(path,json=dict(lost,second=dict(number=foreign['guest_number']))).json()
    assert public.post(path,json=dict(body,action='status')).json()['linked']
    ack=public.post(path,json=lost).json()
    assert ack==unrelated==public.post(path,json=lost).json()
    assert ack==dict(request_processed=True,grants_access=False,profile_shared=False)
    state=public.post(path,json=dict(body,action='status')).json()
    assert state['revision']==4 and not state['linked']
    request=dict(body,action='history',revision=4)
    result=public.post(path,json=request)
    assert 'no-store' in result.headers['cache-control'].split(', ')
    history=result.json()['items']
    assert [r['decision'] for r in history]==['withdraw','grant','withdraw','grant']
    assert all(set(r)=={'decision','revision','created_at'} for r in history)
    assert public.post(path,json=dict(request,before=3)).json()['items']==history[2:]
    assert public.post(path,json=dict(request,revision=2)).status_code==409
    assert public.post(path,json=dict(request,second=proof(foreign))).status_code==403


def test_withdraw_pair_without_second_number_has_uniform_response(environment):
    _,_,client,_=environment
    first=register(client)
    def proof(card):
        return dict(number=card['guest_number'],proof=card['pass_token'])
    path='/api/public/events/demo/guests/link-choice'
    lost=dict(action='withdraw_event',first=proof(first),purpose='self_history_v1',other_event='isolation-b')
    empty=client.post(path,json=lost)
    assert empty.json()==dict(request_processed=True,grants_access=False,profile_shared=False)
    peer=register(client,'isolation-b')
    grant=dict(lost,action='grant',second=proof(peer),consent=True,revision=0)
    assert client.post(path,json=grant).json()['linked']
    assert client.post(path,json=dict(lost,first=dict(proof(first),proof='bad'))).status_code==403
    assert client.post(path,json=dict(lost,action='status')).status_code==422
    assert client.post(path,json=dict(lost,second=proof(peer))).status_code==422
    assert client.post(path,json=dict(grant,action='status')).json()['linked']
    reverse='/api/public/events/isolation-b/guests/link-choice'
    assert client.post(reverse,json=dict(lost,first=proof(peer),other_event='demo')).json()==empty.json()
    assert client.post(path,json=lost).json()==empty.json()
    assert client.post(path,json=grant).status_code==409
    state=client.post(path,json=dict(grant,action='status')).json()
    assert not state['linked'] and state['revision']==2


def test_withdrawal_code_lost_passes_rotation_and_no_regrant(environment):
    from concurrent.futures import ThreadPoolExecutor
    from app.infrastructure.persistence.tables import link_withdrawal_codes
    app,_,client,_=environment
    def proof(card):
        return dict(number=card['guest_number'],proof=card['pass_token'])
    path='/api/public/events/demo/guests/link-choice'
    url='/api/public/guests/link-withdrawal'
    body=dict(first=proof(register(client)),second=proof(register(client,'isolation-b')),
              other_event='isolation-b',purpose='self_history_v1')
    issue=dict(body,action='issue_withdrawal',revision=1,confirm_replace=True)
    assert client.post(path,json=issue).status_code==409
    grant=dict(body,action='grant',consent=True,revision=0)
    assert client.post(path,json=grant).json()['linked']
    assert client.post(path,json=dict(issue,confirm_replace=False)).status_code==422
    assert client.post(path,json=dict(issue,second=body['first'])).status_code==403
    old=client.post(path,json=issue).json()['code']
    result=client.post(path,json=issue)
    assert 'no-store' in result.headers['cache-control']
    fresh=result.json()['code']
    assert old!=fresh
    with app.state.engine.connect() as tx:
        record=tx.execute(select(link_withdrawal_codes)).one()
        assert old not in str(record) and fresh not in str(record)
    assert client.post(url,json=dict(code=fresh)).status_code==422
    def withdraw(code):
        return client.post(url,json=dict(code=code,confirm_withdraw=True)).json()
    ack=withdraw('PXW1-'+'0'*64)
    assert withdraw(old)==ack
    assert client.post(path,json=dict(body,action='status')).json()['linked']
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(withdraw,[fresh,fresh]))==[ack,ack]
    assert ack==dict(request_processed=True,grants_access=False,profile_shared=False)
    assert client.post(path,json=dict(body,action='status')).json()['revision']==2
    assert client.post(path,json=dict(grant,revision=2)).json()['linked']
    assert withdraw(fresh)==ack
    assert client.post(path,json=dict(body,action='status')).json()['linked']


def test_consent_expiry_exact_boundary_and_no_silent_renewal(environment,monkeypatch):
    from app.application import guest_service as service
    _,_,client,_=environment
    one,two=register(client),register(client,'isolation-b')
    def proof(row):
        return dict(number=row['guest_number'],proof=row['pass_token'])
    path='/api/public/events/demo/guests/link-choice'
    base=dict(first=proof(one),second=proof(two),purpose='self_history_v1',other_event='isolation-b')
    grant=dict(base,revision=0,consent=True,action='grant',valid_days=1)
    clock='2026-12-16T06:30:00+00:00'
    monkeypatch.setattr(service,'now',lambda:clock)
    for bad in (True,0,'1',-1,365):
        assert client.post(path,json=dict(grant,valid_days=bad)).status_code==422
    saved=client.post(path,json=grant).json()
    assert saved['linked'] and saved['expires_at']=='2026-12-17T06:30:00+00:00'
    clock='2026-12-17T06:29:59+00:00'
    assert client.post(path,json=grant).json()==saved
    assert client.post(path,json=dict(grant,valid_days=7)).status_code==409
    issued=client.post(path,json=dict(base,action='issue_withdrawal',revision=1,confirm_replace=True)).json()
    active=client.post(path,json=dict(base,action='status')).json()
    assert active['withdrawal_code']==issued['withdrawal_code'] and active['expires_at']==saved['expires_at']
    clock=saved['expires_at']
    result=client.post(path,json=dict(base,action='status')).json()
    assert not result['linked'] and result['expired'] and result['revision']==1
    assert result['withdrawal_code'] is None
    # A late code cancellation must not tell the guest an expired grant is active.
    cancel=dict(base,action='cancel_withdrawal_code',revision=1,confirm_cancel=True,
                code_version=issued['withdrawal_code']['version'])
    late=client.post(path,json=cancel).json()
    assert late['expired'] and not late['linked'] and late['withdrawal_code'] is None
    assert client.post(path,json=grant).status_code==409
    assert client.post(path,json=dict(base,action='issue_withdrawal',revision=1,confirm_replace=True)).status_code==409
    updated=client.post(path,json=dict(grant,revision=1,valid_days=7)).json()
    assert updated['linked'] and updated['revision']==2
    assert updated['expires_at']=='2026-12-24T06:30:00+00:00'
    rows=client.post(path,json=dict(base,action='history',revision=2)).json()['items']
    assert [r['expires_at'] for r in rows]==[updated['expires_at'],saved['expires_at']]


def test_withdraw_pass_links_keeps_peer_pair_and_replay_safe(environment):
    from concurrent.futures import ThreadPoolExecutor
    from app.infrastructure.persistence.tables import guest_withdrawal_receipts
    app,admin,client,_=environment
    third=admin.post('/api/admin/sites',json=dict(kind='event',parent_id='platform',slug='isolation-c',title='Event C')).json()
    admin.post('/api/admin/sites/'+third['id']+'/publish',json=dict(draft_rev=1)).raise_for_status()
    cards={}
    for slug in ['demo','isolation-b','isolation-c']:
        guest=register(client,slug)
        cards[slug]=dict(number=guest['guest_number'],proof=guest['pass_token'])
    pairs=[('demo','isolation-b'),('isolation-c','demo'),('isolation-b','isolation-c')]
    def decide(pair,action,revision=0):
        first,second=pair
        return client.post('/api/public/events/'+first+'/guests/link-choice',json=dict(
            first=cards[first],second=cards[second],purpose='self_history_v1',other_event=second,
            action=action,revision=revision,consent=True)).json()
    assert all(decide(pair,'grant')['linked'] for pair in pairs)
    endpoint='/api/public/events/demo/guests/withdraw-links'
    body=dict(cards['demo'],request_key=uuid.uuid4().hex,confirm_withdraw_all=True)
    assert client.post(endpoint,json=dict(body,proof=cards['isolation-b']['proof'])).status_code==403
    assert client.post(endpoint,json=dict(body,confirm_withdraw_all=1)).status_code==422
    assert client.post(endpoint,json=dict(body,other_event='demo')).status_code==422
    with ThreadPoolExecutor(2) as pool:
        replies=list(pool.map(lambda _:client.post(endpoint,json=body),range(2)))
    ack=dict(request_processed=True,grants_access=False,profile_shared=False)
    assert all(r.json()==ack and 'no-store' in r.headers['cache-control'] for r in replies)
    assert [decide(pair,'status')['linked'] for pair in pairs]==[False,False,True]
    assert decide(pairs[0],'grant',2)['linked']
    assert client.post(endpoint,json=body).json()==ack
    assert decide(pairs[0],'status')['linked']
    with app.state.engine.connect() as tx:
        row=tx.execute(select(guest_withdrawal_receipts)).one()
        assert all(s not in str(row) for s in (*cards['demo'].values(),body['request_key']))


def test_cancel_only_current_withdrawal_code_preserves_grant_and_audit(environment):
    from app.infrastructure.persistence.tables import audit, link_withdrawal_codes
    app,_,client,_=environment
    def proof(card):
        return dict(number=card['guest_number'],proof=card['pass_token'])
    path='/api/public/events/demo/guests/link-choice'
    body=dict(first=proof(register(client)),second=proof(register(client,'isolation-b')),
              other_event='isolation-b',purpose='self_history_v1')
    assert client.post(path,json=dict(body,action='grant',consent=True,revision=0)).is_success
    issue=dict(body,action='issue_withdrawal',revision=1,confirm_replace=True)
    status=dict(body,action='status')
    assert client.post(path,json=status).json()['withdrawal_code'] is None
    first=client.post(path,json=issue).json()
    cancel=dict(body,action='cancel_withdrawal_code',revision=1,confirm_cancel=True,
                code_version=first['withdrawal_code']['version'])
    assert client.post(path,json=dict(cancel,confirm_cancel=False)).status_code==422
    assert client.post(path,json=dict(cancel,second=body['first'])).status_code==403
    assert client.post(path,json=dict(cancel,revision=2)).status_code==409
    latest=client.post(path,json=issue).json()
    assert client.post(path,json=cancel).status_code==409
    state=client.post(path,json=status)
    assert 'no-store' in state.headers['cache-control']
    assert state.json()['withdrawal_code']==latest['withdrawal_code']
    assert set(latest['withdrawal_code'])=={'version','issued_at'}
    with app.state.engine.connect() as tx:
        fingerprint=tx.execute(select(link_withdrawal_codes.c.code_hash)).scalar_one()
        assert fingerprint not in state.text and latest['code'] not in state.text
    cancel['code_version']=latest['withdrawal_code']['version']
    result=client.post(path,json=cancel)
    assert result.is_success and result.json()['withdrawal_code'] is None
    assert result.json()==client.post(path,json=cancel).json()
    assert result.json()['linked'] and not result.json()['profile_shared']
    assert not result.json()['grants_access']
    response=client.post('/api/public/guests/link-withdrawal',
                         json=dict(code=latest['code'],confirm_withdraw=True))
    assert response.json()['request_processed']
    assert client.post(path,json=status).json()==result.json()
    assert client.post(path,json=dict(body,action='history',revision=1)).json()['items'][0]['decision']=='grant'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(link_withdrawal_codes)).first() is None
        entries=tx.execute(select(audit.c.details).where(
            audit.c.action=='guest_withdrawal_code_cancelled')).scalars().all()
        assert entries==[{'revision':1}]


def test_guest_consent_does_not_revive_after_scope_roundtrip(environment):
    from sqlalchemy import delete, insert
    from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as resources
    from test_tenant_ownership import login, PREFIX
    app, _, client, second = environment
    owner, _ = login(app, 1)
    tenants=[owner.post(PREFIX,json=dict(name='Space '+str(i),request_key=uuid.uuid4().hex)).json()['id']
             for i in range(2)]
    def proof(row):
        return dict(number=row['guest_number'],proof=row['pass_token'])
    first, peer = proof(register(client)), proof(register(client,'isolation-b'))
    path='/api/public/events/demo/guests/link-choice'
    base=dict(first=first,second=peer,purpose='self_history_v1',other_event='isolation-b')
    def status():
        result=client.post(path,json=dict(base,action='status'))
        assert result.is_success,result.text
        return result.json()
    grant=dict(base,action='grant',consent=True,revision=0)
    assert client.post(path,json=grant).json()['linked']
    c=resources.c
    with app.state.engine.begin() as tx:
        tx.execute(insert(resources).values(kind='event',resource_id=second,tenant_id=tenants[0]))
    state=status()
    assert not state['linked'] and state['revision']==0
    assert client.post(path,json=grant).status_code==409
    scoped=dict(grant,consent_scope=state['consent_scope'])
    assert client.post(path,json=scoped).json()['linked']
    with app.state.engine.begin() as tx:
        tx.execute(update(resources).where(c.resource_id==second).values(tenant_id=tenants[0]))
    assert status()['linked']
    with app.state.engine.begin() as tx:
        for tid in tenants[::-1]:
            tx.execute(update(resources).where(c.resource_id==second).values(tenant_id=tid))
    fresh=status()
    assert not fresh['linked'] and fresh['consent_scope']!=state['consent_scope']
    assert client.post(path,json=scoped).status_code==409
    assert client.post(path,json=dict(grant,consent_scope=fresh['consent_scope'])).json()['linked']
    withdrawal=dict(first,request_key=uuid.uuid4().hex,confirm_withdraw_all=True)
    assert client.post(path.replace('link-choice','withdraw-links'),json=withdrawal).is_success
    assert not status()['linked'] and status()['revision']==2
    with app.state.engine.begin() as tx:
        tx.execute(delete(resources).where(c.resource_id==second))
    assert not status()['linked'] and status()['revision']==0
    assert client.post(path,json=grant).status_code==409
    owner.close()
