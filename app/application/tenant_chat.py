import hashlib
import json
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application import tenant_usage
from app.application.tenants import require_tenant_member
from app.domain import tenant_chat as rules
from app.domain.tenant_chat_moderation import participant_message
from app.domain.tenants import require_owner
from app.domain.values import new_id, now


def view(row, fields):
    return {k:row[k] for k in fields.split()}


def list_events(tx, tenant, after, limit):
    require_owner(tenant)
    rows = persistence.tenant_chat.events(tx, tenant['id'], after, limit + 1)
    return {'events':[dict(row) for row in rows[:limit]], 'has_more':len(rows)>limit}


def list_orphans(tx, tenant, after, limit):
    require_owner(tenant)
    rows = persistence.tenant_chat.orphans(tx, tenant['id'], after, limit + 1)
    return {'rooms': [dict(row) for row in rows[:limit]], 'has_more': len(rows) > limit}


def continue_event(tx, tenant, uid, rid, body):
    """The tenant write lock serializes this with archive, membership and ownership changes."""
    require_owner(tenant)
    revision = rules.continuation_revision(body)
    store, tid = persistence.tenant_chat, tenant['id']
    source = rules.found(store.orphan(tx, tid, rid))
    rules.same(source['archive_revision'], revision)
    link = store.successor(tx, tid, rid)
    if link:
        rules.same(link['archive_revision'], revision)
        target = rules.found(store.room(tx, tid, link['target_room_id'], uid))
        return {'id': target['id']}
    target = create(tx, tenant, uid, dict(name='متابعة الفعالية', event_id=source['event_id'],
                                       participant_ids=[uid], request_key=new_id()))
    # Binding locks the event. Recheck the archive in case a transfer invalidated it.
    rules.same(rules.found(store.orphan(tx, tid, rid))['archive_revision'], revision)
    evidence = dict(tenant_id=tid, source_room_id=rid, target_room_id=target['id'],
                    archive_revision=revision)
    store.record_successor(tx, dict(**evidence, created_at=now()))
    write_audit(tx, {'id': uid}, None, 'tenant_chat_event_continued', evidence)
    return target


def room_view(row):
    value = view(row, 'id name sequence created_at event_id')
    if row['event_id']:
        value.update(archived=bool(row['archived']), archive_revision=row['archive_revision'] or 0,
                     archive_changed_at=row['archive_changed_at'])
    return value


def _may_reopen(tx, tid, uid, row):
    """Caller already passed current room participation and event ownership checks."""
    store = persistence.tenant_chat
    if store.successor(tx, tid, row['id']):
        return False
    grant = store.reopen_delegate(tx, tid, row['id'])
    # After a delegated reopen keep the receipt through its immediate retry only.
    revision = row['archive_revision'] if row['archived'] else (row['archive_revision'] or 0) - 1
    if not grant or grant['user_id'] != uid or grant['archive_revision'] != revision:
        return False
    owner = persistence.tenants.lock_owner(tx, tid)
    return (owner['revision'] == grant['owner_revision'] + 1
            and grant['joined_at'] == persistence.tenants.membership_stamp(tx, tid, uid)
            and store.room(tx, tid, row['id'], owner['user_id']) is None)


def archive(tx, tenant, uid, rid, body):
    tid = tenant['id']
    store = persistence.tenant_chat
    row = rules.found(store.room(tx, tid, rid, uid))
    delegated = tenant['role'] != 'owner'
    if delegated and (body.get('archived') is not False or not _may_reopen(tx, tid, uid, row)):
        require_owner(tenant)
    target = body.get('reopen_delegate_id')
    if rules.archive_change(row, body):
        rules.require_unlinked(store.successor(tx, tid, rid))
        grant = None
        if target:
            rules.found(store.room(tx, tid, rid, target) if target != uid else None)
            grant = dict(archive_revision=body['revision'] + 1, user_id=target,
                         owner_revision=persistence.tenants.lock_owner(tx, tid)['revision'],
                         joined_at=persistence.tenants.membership_stamp(tx, tid, target))
        edit = body['archived'] and row['archived']
        at = row['archive_changed_at'] if edit else now()
        store.set_archive(tx, tid, rid, body['archived'], body['revision'], at)
        if not delegated:
            store.replace_delegate(tx, tid, rid, grant)
        action = 'tenant_chat_event_archived' if body['archived'] else 'tenant_chat_event_reopened'
        if edit:
            action = 'tenant_chat_event_delegate_changed'
        write_audit(tx, {'id':uid}, None, action, {'tenant_id':tid, 'room_id':rid,
                   'event_id':row['event_id'], 'revision':body['revision']+1,
                   'delegated':delegated, 'delegate_set':bool(grant)})
        row = rules.found(store.room(tx, tid, rid, uid))
    elif body['archived']:
        previous = store.reopen_delegate(tx, tid, rid)
        if target:
            rules.same(previous["archive_revision"] if previous else None, row["archive_revision"])
        rules.same(previous['user_id'] if previous else None, target)
    return {'room':room_view(row)}


def list_rooms(tx, tenant, uid, offset, limit, archived=None):
    rows=persistence.tenant_chat.rooms(tx,tenant['id'],uid,offset,limit+1,archived)
    return {'rooms':[room_view(r) for r in rows[:limit]],'has_more':len(rows)>limit}


def create(tx, tenant, uid, body):
    require_owner(tenant)
    name,ids,key=rules.text(body.get('name'),160),rules.participants(body),rules.key(body)
    stamps={}
    for target in ids:
        require_tenant_member(tx,{'id':target},tenant['id'])
        stamps[target]=persistence.tenants.membership_stamp(tx,tenant['id'],target)
    # Keep pre-existing request hashes valid for every ordinary room.
    event_id = rules.text(body['event_id'],64) if 'event_id' in body else None
    command = [name,ids,event_id] if event_id else [name,ids]
    fingerprint=hashlib.sha256(json.dumps(command).encode()).hexdigest()
    row,added=persistence.tenant_chat.create(tx,dict(id=new_id(),tenant_id=tenant['id'],creator_id=uid,name=name,
        request_key=key,request_hash=fingerprint,created_at=now(),sequence=0))
    rules.same(row['request_hash'],fingerprint)
    if event_id:
        store = persistence.tenant_chat
        if added:
            rules.found(store.bind_event(tx,tenant['id'],row['id'],event_id))
            write_audit(tx, {'id':uid}, None, 'tenant_chat_event_room_created',
                        {'tenant_id':tenant['id'],'room_id':row['id'],'event_id':event_id})
        else:
            rules.found(store.room(tx,tenant['id'],row['id']))
    if added:
        for target,stamp in stamps.items():
            persistence.tenant_chat.add_participant(tx,tenant['id'],row['id'],target,stamp)
    return {'id':row['id']}


def detail(tx, tenant, uid, rid, after, limit, after_moderation=0):
    store=persistence.tenant_chat
    row=rules.found(store.room(tx,tenant['id'],rid,uid))
    rules.sequence(after,row['sequence'])
    rows=store.messages(tx,tenant['id'],rid,after,limit+1)
    page=rows[:limit]
    moderation_revision=store.moderation_revision(tx,tenant['id'],rid)
    rules.sequence(after_moderation,moderation_revision)
    changes=store.moderation_changes(tx,tenant['id'],rid,after_moderation,limit+1)
    changes_page=changes[:limit]
    may_reopen = bool(row['archived'] and tenant['role'] != 'owner'
                      and _may_reopen(tx, tenant['id'], uid, row))
    settings = {}
    from app.application import chat_recovery
    if row['event_id'] and not row['archived'] and row['archive_revision']:
        pause = chat_recovery.pause_revision(tx, tenant['id'], uid, row)
        if pause is not None:
            settings['pause_recovery'] = pause
    if row['archived'] and tenant['role'] != 'owner':
        settings['continuation'] = _continuation_state(tx, tenant['id'], uid, row)
        if settings['continuation']:
            settings['recovery'] = chat_recovery.status(tx, tenant['id'], row, uid)
    if row['archived']:
        link = store.successor(tx, tenant['id'], rid)
        settings['continued'] = link is not None
        # Archive membership alone never discloses the successor's identifier.
        if link and store.room(tx, tenant['id'], link['target_room_id'], uid):
            settings['continuation_room_id'] = link['target_room_id']
    if row['archived'] and tenant['role'] == 'owner':
        grant = store.reopen_delegate(tx, tenant['id'], rid)
        current = (grant and grant['archive_revision'] == row['archive_revision']
                   and grant['owner_revision'] == persistence.tenants.lock_owner(tx, tenant['id'])['revision']
                   and store.room(tx, tenant['id'], rid, grant['user_id']) is not None
                   and grant['joined_at'] == persistence.tenants.membership_stamp(tx, tenant['id'], grant['user_id']))
        settings['reopen_delegate_id'] = grant['user_id'] if current else None
    return {**settings, 'delegated_reopen':may_reopen, 'room':room_view(row),'participants':[dict(x) for x in store.participants(tx,tenant['id'],rid)],
        'messages':[participant_message(x) for x in page],
        'next_cursor':page[-1]['sequence'] if page else after,'has_more':len(rows)>limit,'transport':'polling',
        'moderation_changes':[participant_message(x) for x in changes_page],
        'next_moderation_cursor':changes_page[-1]['moderation_cursor'] if changes_page else after_moderation,
        'moderation_has_more':len(changes)>limit,'moderation_revision':moderation_revision}


def send(tx, tenant, uid, rid, body):
    store=persistence.tenant_chat
    row=rules.found(store.room(tx,tenant['id'],rid,uid))
    key,content=rules.key(body),rules.text(body.get('body'),5000)
    existing=store.replay(tx,tenant['id'],rid,uid,key)
    if existing:
        rules.same(existing['body'],content)
        return view(existing,'id sequence')
    rules.writable(row)
    rules.message_capacity(row)
    ident,at=new_id(),now()
    tenant_usage.record(tx,tenant['id'],'chat_messages',ident)
    seq=store.send(tx,dict(id=ident,tenant_id=tenant['id'],room_id=rid,author_id=uid,body=content,request_key=key,created_at=at))
    # A queued delivery could outlive current event ownership. Until an
    # event-aware delivery policy exists these rooms are in-app only.
    if row['event_id']:
        return {'id':ident,'sequence':seq}
    for ch in store.channels(tx,tenant['id']):
        if ch['enabled']:
            store.enqueue(tx,dict(id=new_id(),tenant_id=tenant['id'],message_id=ident,channel=ch['channel'],
                provider_ref=ch['provider_ref'],created_at=at,available_at=at))
    return {'id':ident,'sequence':seq}


def participant(tx, tenant, rid, target, remove=False):
    require_owner(tenant)
    store=persistence.tenant_chat
    row=rules.found(store.room(tx,tenant['id'],rid))
    if remove:
        store.remove_participant(tx,tenant['id'],rid,target)
    else:
        rules.writable(row)
        if row['event_id']:
            # An outside successor must not invite themselves, even before first archive.
            owner = persistence.tenants.lock_owner(tx, tenant['id'])
            if row['archive_revision'] or owner['user_id'] != row['creator_id']:
                rules.found(store.room(tx, tenant['id'], rid, owner['user_id']))
        rules.participant_capacity(store.participants(tx,tenant['id'],rid),target)
        require_tenant_member(tx,{'id':target},tenant['id'])
        store.add_participant(tx,tenant['id'],rid,target,persistence.tenants.membership_stamp(tx,tenant['id'],target))
    return {'ok':True}


def read(tx, tenant, uid, rid, body):
    row=rules.found(persistence.tenant_chat.room(tx,tenant['id'],rid,uid))
    seq=rules.sequence(body.get('sequence'),row['sequence'])
    return {'last_read_sequence':persistence.tenant_chat.read(tx,tenant['id'],rid,uid,seq)}


def list_channels(tx, tenant):
    require_owner(tenant)
    return {'channels':[view(x,'channel enabled provider_ref') for x in persistence.tenant_chat.channels(tx,tenant['id'])],
            'delivery':'unconfigured_adapter'}


def configure(tx, tenant, name, body):
    require_owner(tenant)
    enabled,ref=rules.channel(name,body)
    persistence.tenant_chat.configure(tx,tenant['id'],name,enabled,ref)
    return list_channels(tx,tenant)


def _continuation_state(tx, tid, uid, room):
    """Current participant consent never survives turnover or a new archive."""
    repo = persistence.tenant_chat
    rid = room['id']
    if not room['archived'] or repo.successor(tx, tid, rid):
        return None
    owner = persistence.tenants.lock_owner(tx, tid)
    if repo.room(tx, tid, rid, owner['user_id']):
        return None
    grant = repo.reopen_delegate(tx, tid, rid)
    if (grant and repo.room(tx, tid, rid, grant['user_id'])
            and _may_reopen(tx, tid, grant['user_id'], room)):
        return None
    prior = repo.continuation_request(tx, tid, rid, uid)
    valid = (prior and prior['owner_revision'] == owner['revision']
             and prior['archive_revision'] == room['archive_revision']
             and prior['joined_at'] == persistence.tenants.membership_stamp(tx, tid, uid))
    return dict(owner_revision=owner['revision'], archive_revision=room['archive_revision'],
                revision=prior['revision'] if prior else 0, requested=bool(valid and prior['requested']))


def request_continuation(tx, tenant, uid, rid, body):
    repo, tid = persistence.tenant_chat, tenant['id']
    room = rules.found(repo.room(tx, tid, rid, uid))
    state = rules.found(_continuation_state(tx, tid, uid, room))
    if rules.request_change(state, body):
        state.update(requested=body['requested'], revision=state['revision']+1)
        repo.set_continuation(tx, dict(state, tenant_id=tid, room_id=rid, user_id=uid,
            joined_at=persistence.tenants.membership_stamp(tx, tid, uid), id=new_id(), changed_at=now(), accepted=False))
        action = 'tenant_continuation_requested' if state['requested'] else 'tenant_continuation_withdrawn'
        write_audit(tx, {'id':uid}, None, action, dict(tenant_id=tid, revision=state['revision']))
    return state


def requested_rooms(tx, tenant, after, limit, event_id=None, requester=None):
    require_owner(tenant)
    tid = tenant['id']
    owner = persistence.tenants.lock_owner(tx, tid)
    rows = persistence.tenant_chat.continuation_page(tx, tid, owner, after, limit+1, event_id=event_id, requester=requester)
    return dict(items=[dict(row) for row in rows[:limit]], has_more=len(rows)>limit)


def own_requested_rooms(tx, tenant, uid, after, limit, event_id=None):
    tid = tenant['id']
    owner = persistence.tenants.lock_owner(tx, tid)
    rows = persistence.tenant_chat.continuation_page(tx, tid, owner, after, limit+1,
        event_id=event_id, requester=uid, mine=True)
    items = [dict(view(row, 'room_id event_id name changed_at'),
                  withdrawal=dict(view(row, 'owner_revision archive_revision revision'), requested=False))
             for row in rows[:limit]]
    return dict(items=items, next_after=rows[limit-1]['id'] if len(rows)>limit else None)


def decline_continuation(tx, tenant, uid, ident, body):
    # Serialized by the same tenant lock as acceptance and participant withdrawal.
    require_owner(tenant)
    rules.confirm_decline(body)
    repo, tid = persistence.tenant_chat, tenant['id']
    proposal = rules.found(repo.continuation_by_id(tx, tid, ident))
    rid, member = proposal['room_id'], proposal['user_id']
    rules.same(persistence.tenants.lock_owner(tx, tid)['revision'], proposal['owner_revision'])
    source = rules.found(repo.room(tx, tid, rid, member))
    rules.same(source['archive_revision'], proposal['archive_revision'])
    rules.same(persistence.tenants.membership_stamp(tx, tid, member), proposal['joined_at'])
    rules.require_unlinked(repo.successor(tx, tid, rid))
    if proposal['requested']:
        state = rules.found(_continuation_state(tx, tid, member, source))
        rules.same(state['requested'], True)
        revision = proposal['revision'] + 1
        # Retain this opaque ID for immediate retries. Participant writes always rotate it.
        repo.set_continuation(tx, dict(proposal, requested=False, accepted=False,
                                       revision=revision, changed_at=now()))
        write_audit(tx, {'id':uid}, None, 'tenant_continuation_declined',
                    dict(tenant_id=tid, revision=revision))
    return {'declined': True}


def accept_continuation(tx, tenant, uid, ident, body):
    require_owner(tenant)
    rules.confirm_continuation(body)
    repo, tid = persistence.tenant_chat, tenant['id']
    proposal = rules.found(repo.continuation_by_id(tx, tid, ident))
    rid, member = proposal['room_id'], proposal['user_id']
    rules.same(persistence.tenants.lock_owner(tx, tid)['revision'], proposal['owner_revision'])
    rules.same(proposal['requested'], True)
    source = rules.found(repo.room(tx, tid, rid, member))
    rules.same(source['archive_revision'], proposal['archive_revision'])
    link = repo.successor(tx, tid, rid)
    if link:
        rules.same(proposal['accepted'], True)
        rules.same(link['archive_revision'], proposal['archive_revision'])
        target = rules.found(repo.room(tx, tid, link['target_room_id'], uid))
        rules.found(repo.room(tx, tid, target['id'], member))
        return {'id':target['id']}
    state = rules.found(_continuation_state(tx, tid, member, source))
    rules.same(state['requested'], True)
    target = create(tx, tenant, uid, dict(name='فريق متابعة الفعالية', event_id=source['event_id'],
                                        participant_ids=[uid, member], request_key=new_id()))
    current = rules.found(repo.room(tx, tid, rid, member))
    rules.same(_continuation_state(tx, tid, member, current), state)
    evidence = dict(tenant_id=tid, source_room_id=rid, target_room_id=target['id'],
                    archive_revision=source['archive_revision'])
    repo.record_successor(tx, dict(**evidence, created_at=now()))
    repo.set_continuation(tx, dict(proposal, accepted=True))
    write_audit(tx, {'id':uid}, None, 'tenant_chat_event_continued', dict(evidence, request_id=ident))
    return target
