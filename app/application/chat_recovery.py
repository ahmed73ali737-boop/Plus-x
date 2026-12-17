"""Participants request writing access together. The outside owner never joins."""
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenant_chat import _continuation_state
from app.domain import chat_recovery as rules
from app.domain.tenant_chat import found, same, require_unlinked
from app.domain.tenants import require_owner
from app.domain.values import new_id, now


def _context(tx, tid, room):
    owner = persistence.tenants.lock_owner(tx, tid)
    members = persistence.tenant_chat.recovery_members(tx, tid, room['id'])
    return owner, members, rules.scope(room, owner, members)


def _view(row, uid, members, stamp, snapshot):
    votes, deadlines = snapshot
    personal = {}
    if uid in deadlines:
        personal = dict(valid_days=deadlines[uid]['days'], expires_at=deadlines[uid]['until'])
    elif (row and row['scope_hash'] == stamp and row['state'] in ('collecting', 'ready')
          and uid in row['approvals'] and uid not in votes):
        personal = dict(expired=True)
    objections = rules.active_objections(row, stamp)
    available = all(m['active'] for m in members)
    pending = bool(row and row['scope_hash'] == stamp and row['state'] == 'ready'
                   and available and not objections and len(votes) == len(members))
    return dict(objected=uid in objections, blocked=bool(objections), available=available,
                waiting_owner=pending, scope=stamp, revision=row['revision'] if row else 0, agreed=uid in votes,
                count=len(votes), total=len(members), **personal,
                declined=bool(row and row['scope_hash'] == stamp and row['state'] == 'declined'))


def status(tx, tid, room, uid):
    _, members, stamp = _context(tx, tid, room)
    record = persistence.tenant_chat.recovery(tx, tid, room=room['id'])
    return _view(record, uid, members, stamp, rules.active_votes(record, stamp, now()))


def vote(tx, tenant, uid, rid, body, *, objection=False):
    tid, store = tenant['id'], persistence.tenant_chat
    room = found(store.room(tx, tid, rid, uid))
    found(_continuation_state(tx, tid, uid, room))
    owner, members, stamp = _context(tx, tid, room)
    record = store.recovery(tx, tid, room=rid)
    at = now()
    snapshot = rules.active_votes(record, stamp, at)
    state = _view(record, uid, members, stamp, snapshot)
    votes, deadlines = set(snapshot[0]), snapshot[1]
    deadlines.pop(uid, None)
    objections = set(rules.active_objections(record, stamp))
    if objection:
        if not rules.object_change(state, body):
            return state
        if body['objected']:
            votes.discard(uid)
            objections.add(uid)
            action = 'chat_private_recovery_objection'
        else:
            objections.remove(uid)
            action = 'chat_private_recovery_objection_withdrawn'
    else:
        if body.get('agree') is True:
            same(state['blocked'], False)
            same(state['available'], True)
        if not rules.change(state, body):
            return state
        if body['agree']:
            votes.add(uid)
            if 'valid_days' in body:
                days = body['valid_days']
                deadlines[uid] = dict(days=days, until=rules.deadline(at, days))
            action = 'chat_private_recovery_vote'
        else:
            votes.remove(uid)
            action = 'chat_private_recovery_withdrawal'
    record = dict(tenant_id=tid, room_id=rid, id=new_id(), revision=rules.next_revision(state['revision']),
                  owner_revision=owner['revision'], archive_revision=room['archive_revision'],
                  scope_hash=stamp, approvals=sorted(votes), objections=sorted(objections), changed_at=at,
                  approval_deadlines=deadlines,
                  state='ready' if not objections and rules.ready(members, votes, owner) else 'collecting')
    store.save_recovery(tx, record)
    # Participant decisions stay out of the outside owner's activity projection.
    write_audit(tx, {'id':uid}, None, action, dict(tenant_id=tid, revision=record['revision'], request_id=record['id']))
    return _view(record, uid, members, stamp, rules.active_votes(record, stamp, now()))


def _eligible(tx, tid, record, at=None):
    store = persistence.tenant_chat
    room = store.room(tx, tid, record['room_id'])
    if not room or not room['archived'] or room['archive_revision'] != record['archive_revision']:
        return None
    owner, members, stamp = _context(tx, tid, room)
    votes, _ = rules.active_votes(record, stamp, at or now())
    if (stamp != record['scope_hash'] or record.get('objections') or not rules.ready(members, votes, owner)
            or not _continuation_state(tx, tid, members[0]['user_id'], room)):
        return None
    return room


def queue(tx, tenant, after, limit):
    require_owner(tenant)
    tid = tenant['id']
    generation = persistence.tenants.lock_owner(tx,tid)['revision']
    records = persistence.tenant_chat.recovery_page(tx, tid, generation, after, limit+1)
    items = []
    for record in records[:limit]:
        room = _eligible(tx, tid, record)
        if room:
            items.append(dict(id=record['id'], event_id=room['event_id'], changed_at=record['changed_at']))
    # Advance past stale candidates even when a page has no displayable results.
    return dict(items=items, next_after=records[limit-1]['id'] if len(records)>limit else None)


def decide(tx, tenant, uid, ident, body):
    require_owner(tenant)
    action = rules.decision(body)
    tid, store = tenant['id'], persistence.tenant_chat
    record = found(store.recovery(tx, tid, ident=ident))
    same(record['owner_revision'], persistence.tenants.lock_owner(tx,tid)['revision'])
    result = dict(decision=action)
    if record['state'] == action:
        return result
    same(record['state'], 'ready')
    at = now()
    room = found(_eligible(tx, tid, record, at))
    if action == 'approved':
        rev = room['archive_revision']
        same(store.recover_archive(tx, tid, room['id'], rev, False, at), rules.next_revision(rev))
        store.replace_delegate(tx, tid, room['id'], None)
    revision = rules.next_revision(record['revision'])
    store.save_recovery(tx, dict(record, state=action, changed_at=at, revision=revision))
    write_audit(tx, {'id':uid}, None, 'tenant_chat_recovery_'+action, dict(tenant_id=tid, revision=revision))
    return result


def pause_revision(tx, tid, uid, room):
    record = persistence.tenant_chat.recovery(tx,tid,room=room['id'])
    if (record and record['state']=='approved' and uid in record['approvals']
            and room['archive_revision']==record['archive_revision']+1):
        return record['revision']
    return None


def pause(tx, tenant, uid, rid, body):
    tid, store = tenant['id'], persistence.tenant_chat
    revision = rules.pause(body)
    room = found(store.room(tx,tid,rid,uid))
    record = found(store.recovery(tx,tid,room=rid))
    found(record if uid in record['approvals'] else None)
    require_unlinked(store.successor(tx,tid,rid))
    if record['state']=='paused':
        same(record['revision'], revision+1)
        same(room['archive_revision'], record['archive_revision']+2)
        return dict(archived=True)
    same(pause_revision(tx,tid,uid,room),revision)
    at = now()
    rev = room['archive_revision']
    same(store.recover_archive(tx,tid,rid,rev,True,at),rules.next_revision(rev))
    store.save_recovery(tx,dict(record,state='paused',revision=rules.next_revision(revision),changed_at=at))
    write_audit(tx,{'id':uid},None,'chat_private_recovery_paused',dict(tenant_id=tid,revision=revision+1))
    return dict(archived=True)
