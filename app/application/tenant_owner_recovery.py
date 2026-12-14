"""Local owner recovery with independent operators, explicit notice, and objection.

Password recovery is a separate account operation. This service never resets an
account, fetches evidence, sends an external message, creates a membership, or
changes a financial record. It records human attestations, not verified identity.
"""
from datetime import datetime, timedelta

from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member
from app.application.tenant_owner_recovery_port import TenantOwnerRecoveryRepository
from app.domain import tenant_owner_recovery as rules
from app.domain.accounts import require_platform
from app.domain.errors import Conflict, Forbidden, NotFound, Unauthenticated
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.values import new_id, now


class TenantOwnerRecovery:
    def __init__(self, repository: TenantOwnerRecoveryRepository):
        self.store = repository

    def _actor(self, actor, users):
        current = users.get(actor['id'])
        identified = {**actor, 'authority_epoch': current['authority_epoch']} if current else actor
        if not current or not current['active'] or rules.identity_stamp(current) != rules.identity_stamp(identified):
            raise Unauthenticated('LOGIN_REQUIRED')
        return current

    def _staff(self, tx, actor, row):
        require_platform(actor)
        if actor['id'] in (row['requester_id'], row['successor_id'], row['owner_id']) or self.store.staff_conflict(tx, row['tenant_id'], actor['id']):
            raise Forbidden('OWNER_RECOVERY_REVIEWER_CONFLICT')

    def _party(self, tx, actor, row, ownership):
        require_tenant_member(tx, actor, row['tenant_id'])
        stamp = self.store.member_stamp(tx, row['tenant_id'], actor['id'])
        if ownership['user_id'] == actor['id']:
            return
        if not any(row[role + '_id'] == actor['id'] and row[role + '_stamp'] == stamp for role in ('requester', 'successor', 'owner')):
            raise NotFound('OWNER_RECOVERY_NOT_FOUND')

    def _prepare(self, tx, actor, ident, *, tenant_id=None, platform=False, owner_protection=False):
        hint = self.store.get(tx, ident)
        if not hint or (tenant_id is not None and hint['tenant_id'] != tenant_id):
            raise NotFound('OWNER_RECOVERY_NOT_FOUND')
        tid = hint['tenant_id']
        owner_hint = self.store.ownership_hint(tx, tid)
        if not owner_hint:
            raise NotFound('OWNER_RECOVERY_NOT_FOUND')
        prior_ids = self.store.participant_actor_ids(tx, tid, ident)
        lock_ids = {actor['id'], owner_hint['user_id'], hint['requester_id'], hint['successor_id'], hint['owner_id'], *prior_ids}
        # Match existing billing/identity lock ordering. Hints only select locks;
        # no authorization or approval relies on their unlocked values.
        users = self.store.lock_users(tx, lock_ids)
        current_actor = self._actor(actor, users)
        ownership = persistence.tenants.lock_owner(tx, tid)
        row = self.store.get(tx, ident)
        if not row or row['tenant_id'] != tid:
            raise NotFound('OWNER_RECOVERY_NOT_FOUND')
        current_ids = self.store.participant_actor_ids(tx, tid, ident)
        needed = {row['requester_id'], row['successor_id'], row['owner_id'], ownership['user_id'], *current_ids}
        if owner_protection:
            # A protective objection must still be recorded if a final executor
            # was added while this owner waited. It grants no new authority and
            # does not depend on an operator's approval. The affected identities
            # and actual ownership row remain locked for current/late ownership.
            needed = {row['requester_id'], row['successor_id'], row['owner_id']}
        if not needed.issubset(lock_ids):
            raise Conflict('OWNER_RECOVERY_RELOAD_REQUIRED')
        if platform:
            self._staff(tx, current_actor, row)
        else:
            self._party(tx, current_actor, row, ownership)
        context = {'actor': current_actor, 'users': users, 'ownership': ownership, 'at': now(), 'platform': platform,
                   'closure': persistence.tenant_closure.get(tx, tid), 'prior_actor_ids': current_ids,
                   'actor_stamp': self.store.member_stamp(tx, tid, actor['id'])}
        return dict(row), context

    def _bundle(self, tx, row):
        return self.store.attestation(tx, row['tenant_id'], row['id'], row['evidence_id'])

    def _approval(self, tx, row):
        return self.store.action(tx, row['tenant_id'], row['id'], row['approval_id'])

    def _notice(self, tx, row):
        return self.store.attestation(tx, row['tenant_id'], row['id'], row['notice_id'])

    def _window(self, tx, row):
        return self.store.action(tx, row['tenant_id'], row['id'], row['window_id'])

    def _operator_current(self, tx, row, record, context):
        if not record:
            return False
        actor = context['users'].get(record['actor_id'])
        return bool(actor and actor['active'] and actor['role'] == 'platform' and
                    rules.identity_stamp(actor) == record['actor_identity'] and
                    actor['id'] not in (row['requester_id'], row['successor_id'], row['owner_id']) and
                    not self.store.staff_conflict(tx, row['tenant_id'], actor['id']))

    def _fence_blocks(self, tx, row, context):
        ownership, tid, blocks = context['ownership'], row['tenant_id'], []
        if (ownership['user_id'], ownership['revision']) != (row['owner_id'], row['owner_revision']):
            blocks.append('OWNER_RECOVERY_OWNER_CHANGED')
        if ownership['state'] != 'active' or ownership['state_revision'] != row['state_revision']:
            blocks.append('OWNER_RECOVERY_TENANT_STATE_CHANGED')
        closure = context['closure']
        if (closure and closure['closed_at']) or (closure['revision'] if closure else 0) != row['closure_revision']:
            blocks.append('OWNER_RECOVERY_CLOSURE_CHANGED')
        for role in ('requester', 'successor', 'owner'):
            uid = row[role + '_id']
            if self.store.member_stamp(tx, tid, uid) != row[role + '_stamp']:
                blocks.append('OWNER_RECOVERY_MEMBERSHIP_CHANGED')
            person = context['users'].get(uid)
            if not person or not person['active'] or rules.identity_stamp(person) != row[role + '_identity']:
                blocks.append('OWNER_RECOVERY_IDENTITY_CHANGED')
        if self.store.later_transfer_exists(tx, tid, row['created_at']):
            blocks.append('OWNER_RECOVERY_NORMAL_TRANSFER_STARTED')
        for record in (self._bundle(tx, row), self._approval(tx, row), self._notice(tx, row), self._window(tx, row)):
            if record and not self._operator_current(tx, row, record, context):
                blocks.append('OWNER_RECOVERY_REVIEW_AUTHORITY_CHANGED')
        if self.store.objection_hold(tx, tid, row['owner_id'], row['owner_revision']):
            blocks.append('OWNER_RECOVERY_OBJECTION_HOLD')
        return list(dict.fromkeys(blocks))

    def _effective_state(self, row, context, blocks):
        if row['state'] not in rules.ACTIVE_STATES:
            return row['state']
        if row['objected_at'] or 'OWNER_RECOVERY_OBJECTION_HOLD' in blocks:
            return 'objected'
        if row['expires_at'] <= context['at']:
            return 'expired'
        if blocks:
            return 'invalidated'
        return row['state']

    def _require_open_case(self, tx, row, context):
        if row['state'] not in rules.ACTIVE_STATES:
            raise Conflict('OWNER_RECOVERY_STATE_CONFLICT')
        blocks = self._fence_blocks(tx, row, context)
        if blocks:
            raise Conflict(blocks[0])
        if row['expires_at'] <= context['at']:
            raise Conflict('OWNER_RECOVERY_EXPIRED')

    def _require_stage(self, row, stage):
        if row['state'] != stage:
            raise Conflict('OWNER_RECOVERY_STATE_CONFLICT')

    def _can_object(self, row, context):
        uid, ownership = context['actor']['id'], context['ownership']
        current = uid == row['owner_id'] == ownership['user_id'] and ownership['revision'] == row['owner_revision']
        affected = (row['applied_at'] and uid == row['owner_id'] and context['actor_stamp'] == row['owner_stamp'])
        return bool(current or affected)

    def _public_receipt(self, entry):
        return {key: entry[key] for key in ('id', 'action', 'created_at', 'result_revision', 'result_state')}

    def _view(self, tx, row, context, *, detail=True):
        blocks = self._fence_blocks(tx, row, context) if row['state'] in rules.ACTIVE_STATES else []
        state = self._effective_state(row, context, blocks)
        evidence, approval, notice, window = self._bundle(tx, row), self._approval(tx, row), self._notice(tx, row), self._window(tx, row)
        active = state in rules.ACTIVE_STATES
        actor, at = context['actor'], context['at']
        staff = context['platform']
        parties = {role: actor['id'] == row[role + '_id'] and context['actor_stamp'] == row[role + '_stamp']
                   for role in ('requester', 'successor', 'owner')}
        acknowledged = bool(approval and row['owner_ack_approval_id'] == approval['id'] and row['owner_ack_at'])
        notice_ready = acknowledged or bool(notice and approval and notice['value']['approval_id'] == approval['id'])
        remaining = list(blocks)
        if active:
            if not row['accepted_at']:
                remaining.append('OWNER_RECOVERY_SUCCESSOR_ACCEPTANCE_REQUIRED')
            if not evidence:
                remaining.append('OWNER_RECOVERY_EVIDENCE_REQUIRED')
            if not approval:
                remaining.append('OWNER_RECOVERY_APPROVAL_REQUIRED')
            elif row['state'] == 'notice_pending':
                remaining.append('OWNER_RECOVERY_WINDOW_CONFIRMATION_REQUIRED' if notice_ready else 'OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
            elif row['state'] == 'objection_window':
                remaining.append('OWNER_RECOVERY_WINDOW_OPEN' if row['objection_until'] > at else 'OWNER_RECOVERY_INDEPENDENT_EXECUTION_REQUIRED')
        if state == 'expired':
            remaining.append('OWNER_RECOVERY_EXPIRED')
        result = {key: row[key] for key in ('id', 'tenant_id', 'requester_id', 'successor_id', 'owner_id',
            'owner_revision', 'reason_code', 'revision', 'created_at', 'expires_at', 'accepted_at',
            'objection_started_at', 'objection_until', 'objected_at', 'objection_code', 'applied_at', 'applied_owner_revision')}
        result.update(state=state, stored_state=row['state'], claim_reference=row['claim_reference'],
            remaining=list(dict.fromkeys(remaining)), evidence_status='approved_operator_attestation' if approval else
                'operator_attested_unverified' if evidence else 'not_submitted',
            identity_status='not_independently_verified', objection_hours=evidence['value']['objection_hours'] if evidence else None,
            policy_status='approved_by_independent_operator' if approval else 'operator_proposed' if evidence else 'explicit_input_required',
            evidence_id=evidence['id'] if evidence else None, evidence_digest=evidence['digest'] if evidence else None,
            approval_id=approval['id'] if approval else None,
            owner_notice={'request_recorded': self.store.notification_exists(tx, row['owner_request_notice_id'], row['owner_id']),
                          'approved_terms_recorded': self.store.notification_exists(tx, row['owner_approved_notice_id'], row['owner_id']),
                          'window_recorded': self.store.notification_exists(tx, row['owner_window_notice_id'], row['owner_id']),
                          'owner_acknowledged': acknowledged, 'operator_attestation_recorded': bool(notice),
                          'window_basis_approved': bool(window), 'external_delivery_verified': False},
            permissions={
                'staff_review': staff,
                'accept': active and row['state'] == 'collecting' and parties['successor'] and not row['accepted_at'],
                'cancel': row['state'] in rules.ACTIVE_STATES and (parties['requester'] or parties['successor']),
                'object': self._can_object(row, context) and not row['objected_at'],
                'acknowledge': active and row['state'] == 'notice_pending' and parties['owner'] and not acknowledged,
                'evidence': staff and active and row['state'] == 'collecting',
                'approve': bool(staff and active and row['state'] == 'collecting' and row['accepted_at'] and evidence and evidence['actor_id'] != actor['id']),
                'notice': bool(staff and active and row['state'] == 'notice_pending' and approval and approval['actor_id'] != actor['id']),
                'open_window': bool(staff and active and row['state'] == 'notice_pending' and notice_ready and evidence and
                                    evidence['actor_id'] != actor['id'] and (acknowledged or notice['actor_id'] != actor['id'])),
                'reject': staff and active,
                'expire': row['state'] in rules.ACTIVE_STATES and row['expires_at'] <= at,
                'invalidate': row['state'] in rules.ACTIVE_STATES and bool(blocks),
                'apply_preview': staff and row['state'] == 'objection_window',
            })
        if detail:
            result['history'] = [self._public_receipt(entry) for entry in self.store.history(tx, row['tenant_id'], row['id'])]
            result['history_limit'] = 100
        if staff:
            result['protected_evidence'] = {'evidence': dict(evidence) if evidence else None,
                                            'notice': dict(notice) if notice else None,
                                            'approval_actor_id': approval['actor_id'] if approval else None,
                                            'window_actor_id': window['actor_id'] if window else None}
            # Never disclose password-derived identity fence values to the UI.
            for name in ('evidence', 'notice'):
                if result['protected_evidence'][name]:
                    result['protected_evidence'][name].pop('actor_identity', None)
        return result

    def _response(self, tx, row, context, receipt=None):
        return {'case': self._view(tx, row, context), 'receipt': self._public_receipt(receipt) if receipt else None,
                'policy': dict(rules.POLICY)}

    def _fingerprint(self, ident, action, body):
        return rules.digest([ident, action, {key: value for key, value in body.items() if key != 'request_key'}])

    def _replay(self, tx, row, context, key, action, fingerprint):
        receipt = self.store.receipt(tx, row['tenant_id'], context['actor']['id'], key)
        if not receipt:
            return None
        if receipt['case_id'] != row['id'] or receipt['action'] != action or receipt['request_hash'] != fingerprint:
            raise Conflict('OWNER_RECOVERY_IDEMPOTENCY_CONFLICT')
        if receipt['actor_identity'] != rules.identity_stamp(context['actor']) or receipt['actor_member_stamp'] != context['actor_stamp']:
            raise Conflict('OWNER_RECOVERY_REVIEW_AUTHORITY_CHANGED')
        # Current case state is returned beside the immutable historical receipt.
        # A later objection is never replaced by an old approved/applied response.
        return self._response(tx, row, context, receipt)

    def _record(self, tx, row, context, key, fingerprint, action, details=None, ident=None):
        receipt = dict(id=ident or new_id(), tenant_id=row['tenant_id'], case_id=row['id'], actor_id=context['actor']['id'],
            actor_identity=rules.identity_stamp(context['actor']), actor_member_stamp=context['actor_stamp'], action=action,
            created_at=context['at'], request_key=key, request_hash=fingerprint, result_revision=row['revision'],
            result_state=row['state'], details=details or {})
        self.store.add_action(tx, receipt)
        write_audit(tx, context['actor'], None, 'tenant_owner_recovery_' + action, {
            'tenant_id': row['tenant_id'], 'recovery_id': row['id'], 'revision': row['revision'],
            'state': row['state'], 'owner_revision': row['owner_revision'],
        })
        context['prior_actor_ids'].add(context['actor']['id'])
        return receipt

    def _commit(self, tx, row, context, key, fingerprint, action, changes, details=None, receipt_id=None):
        changes = {**changes, 'updated_at': context['at']}
        if changes.get('state', row['state']) not in rules.ACTIVE_STATES:
            changes.update(active_slot=None, closed_at=row['closed_at'] or context['at'])
        if not self.store.update_case(tx, row['id'], row['revision'], changes):
            raise Conflict('OWNER_RECOVERY_CONFLICT')
        current = {**row, **changes, 'revision': row['revision'] + 1}
        receipt = self._record(tx, current, context, key, fingerprint, action, details, receipt_id)
        return self._response(tx, current, context, receipt)

    def _notify(self, tx, actor, uid, title, body, ident=None):
        ident = ident or new_id()
        persistence.identity.add_notification(tx, {'id': ident, 'user_id': uid, 'sender_id': actor['id'],
            'title': title, 'body': body, 'created_at': now()})
        return ident

    def _link(self, row):
        return '/account/tenants/' + row['tenant_id'] + '/owner-recovery?case=' + row['id']

    def _notify_parties(self, tx, row, context, title, body):
        seen = set()
        for role in ('owner', 'requester', 'successor'):
            uid = row[role + '_id']
            if uid in seen:
                continue
            seen.add(uid)
            person = context['users'].get(uid)
            if person and person['active'] and self.store.member_stamp(tx, row['tenant_id'], uid) == row[role + '_stamp']:
                self._notify(tx, context['actor'], uid, title, body + ' ' + self._link(row))

    def listing(self, tx, actor, *, tenant_id=None, platform=False, offset=0, limit=30, status=None):
        users = self.store.lock_users(tx, [actor['id']])
        current = self._actor(actor, users)
        if platform:
            require_platform(current)
        else:
            persistence.tenants.lock_owner(tx, tenant_id)
            require_tenant_member(tx, current, tenant_id)
        if status and status not in rules.STATES:
            raise Conflict('OWNER_RECOVERY_STATE_CONFLICT')
        rows = self.store.listing(tx, actor['id'], offset, limit + 1, tenant_id=tenant_id, platform=platform, status=status)
        at = now()
        fields = ('id', 'tenant_id', 'tenant_name', 'requester_id', 'successor_id', 'owner_id', 'state', 'revision',
                  'reason_code', 'created_at', 'expires_at', 'objection_until', 'objected_at', 'applied_at')
        summaries = []
        for row in rows[:limit]:
            summary = {name: row[name] for name in fields}
            if row['state'] in rules.ACTIVE_STATES and row['expires_at'] <= at:
                summary['state'] = 'expired'
            summary['current_authority_requires_detail'] = row['state'] in rules.ACTIVE_STATES
            summaries.append(summary)
        return {'cases': summaries, 'has_more': len(rows) > limit, 'policy': dict(rules.POLICY),
                'viewer_id': actor['id'], 'platform_review': platform}

    def detail(self, tx, actor, ident, *, tenant_id=None, platform=False):
        row, context = self._prepare(tx, actor, ident, tenant_id=tenant_id, platform=platform)
        if platform:
            write_audit(tx, context['actor'], None, 'tenant_owner_recovery_review_viewed',
                        {'tenant_id': row['tenant_id'], 'recovery_id': row['id']})
        return self._response(tx, row, context)

    def _start(self, tx, actor, ident, body, key, expected, action, *, tenant_id=None, platform=False, owner_protection=False):
        row, context = self._prepare(tx, actor, ident, tenant_id=tenant_id, platform=platform, owner_protection=owner_protection)
        fingerprint = self._fingerprint(ident, action, body)
        replay = self._replay(tx, row, context, key, action, fingerprint)
        if replay is None and expected is not None:
            rules.require_revision(row, expected)
        return row, context, fingerprint, replay

    def create(self, tx, actor, tenant_id, body):
        data = rules.create_fields(body)
        fingerprint = self._fingerprint(tenant_id, 'create', body)
        existing = self.store.by_key(tx, tenant_id, actor['id'], data['request_key'])
        if existing:
            row, context = self._prepare(tx, actor, existing['id'], tenant_id=tenant_id)
            if row['request_hash'] != fingerprint:
                raise Conflict('OWNER_RECOVERY_IDEMPOTENCY_CONFLICT')
            replay = self._replay(tx, row, context, data['request_key'], 'create', fingerprint)
            if replay is None:
                raise Conflict('OWNER_RECOVERY_RELOAD_REQUIRED')
            return replay
        require_tenant_member(tx, actor, tenant_id)
        hint = self.store.ownership_hint(tx, tenant_id)
        if not hint:
            raise NotFound('TENANT_NOT_FOUND')
        users = self.store.lock_users(tx, {actor['id'], data['successor_id'], hint['user_id']})
        current_actor = self._actor(actor, users)
        ownership = persistence.tenants.lock_owner(tx, tenant_id)
        if ownership['user_id'] != hint['user_id']:
            raise Conflict('OWNER_RECOVERY_RELOAD_REQUIRED')
        require_tenant_member(tx, current_actor, tenant_id)
        require_tenant_member(tx, {'id': data['successor_id']}, tenant_id)
        require_active(ownership)
        closure = persistence.tenant_closure.get(tx, tenant_id)
        require_open(closure)
        if ownership['user_id'] in (actor['id'], data['successor_id']):
            raise Conflict('OWNER_RECOVERY_USE_NORMAL_TRANSFER')
        owner = users.get(ownership['user_id'])
        owner_stamp = self.store.member_stamp(tx, tenant_id, ownership['user_id'])
        if not owner or not owner['active'] or not owner_stamp:
            raise Conflict('OWNER_RECOVERY_CURRENT_OWNER_ACCOUNT_UNAVAILABLE')
        at = now()
        # Reconcile a concurrent identical creation after waiting for locks.
        existing = self.store.by_key(tx, tenant_id, actor['id'], data['request_key'])
        if existing:
            if existing['request_hash'] != fingerprint:
                raise Conflict('OWNER_RECOVERY_IDEMPOTENCY_CONFLICT')
            prior_ids = self.store.participant_actor_ids(tx, tenant_id, existing['id'])
            needed = {existing['requester_id'], existing['successor_id'], existing['owner_id'], *prior_ids}
            if not needed.issubset(users):
                raise Conflict('OWNER_RECOVERY_RELOAD_REQUIRED')
            self._party(tx, current_actor, existing, ownership)
            context = {'actor': current_actor, 'users': users, 'ownership': ownership, 'closure': closure,
                       'actor_stamp': self.store.member_stamp(tx, tenant_id, actor['id']), 'at': at,
                       'platform': False, 'prior_actor_ids': prior_ids}
            replay = self._replay(tx, existing, context, data['request_key'], 'create', fingerprint)
            if replay is None:
                raise Conflict('OWNER_RECOVERY_RELOAD_REQUIRED')
            return replay
        if self.store.receipt(tx, tenant_id, actor['id'], data['request_key']):
            raise Conflict('OWNER_RECOVERY_IDEMPOTENCY_CONFLICT')
        if self.store.active_case(tx, tenant_id):
            raise Conflict('OWNER_RECOVERY_CASE_ALREADY_OPEN')
        if self.store.objection_hold(tx, tenant_id, ownership['user_id'], ownership['revision']):
            raise Conflict('OWNER_RECOVERY_OBJECTION_HOLD')
        if persistence.tenants.pending_transfer(tx, tenant_id, at):
            raise Conflict('OWNER_RECOVERY_NORMAL_TRANSFER_STARTED')
        row = dict(id=new_id(), tenant_id=tenant_id, requester_id=actor['id'], successor_id=data['successor_id'],
            owner_id=ownership['user_id'], requester_stamp=self.store.member_stamp(tx, tenant_id, actor['id']),
            successor_stamp=self.store.member_stamp(tx, tenant_id, data['successor_id']), owner_stamp=owner_stamp,
            requester_identity=rules.identity_stamp(current_actor), successor_identity=rules.identity_stamp(users[data['successor_id']]),
            owner_identity=rules.identity_stamp(owner), owner_revision=ownership['revision'], state_revision=ownership['state_revision'],
            closure_revision=closure['revision'] if closure else 0, reason_code=data['reason_code'], claim_reference=data['claim_reference'],
            state='collecting', revision=1, active_slot='active', request_key=data['request_key'], request_hash=fingerprint,
            created_at=at, updated_at=at, expires_at=(datetime.fromisoformat(at) + timedelta(days=rules.CASE_LIFETIME_DAYS)).isoformat(),
            accepted_at=None, evidence_id=None, approval_id=None, notice_id=None, window_id=None,
            owner_ack_at=None, owner_ack_approval_id=None, objection_started_at=None, objection_until=None,
            objected_at=None, objection_code=None, closed_at=None, applied_at=None, applied_by=None, applied_owner_revision=None,
            owner_request_notice_id=new_id(), owner_approved_notice_id=None, owner_window_notice_id=None)
        self.store.add_case(tx, row)
        context = {'actor': current_actor, 'users': users, 'ownership': ownership, 'closure': closure,
                   'actor_stamp': row['requester_stamp'], 'at': at, 'platform': False, 'prior_actor_ids': set()}
        self._notify(tx, current_actor, row['owner_id'], 'طلب مراجعة لاستعادة ملكية مساحة',
            'سُجل طلب يقترح تغيير مالك المساحة إلى عضو قائم. لم تُنقل الملكية. يمكنك الاطلاع والاعتراض؛ اعتراضك يوقف الاستعادة. '
            'تسجيل هذا الإشعار لا يثبت استلامه. ' + self._link(row), row['owner_request_notice_id'])
        if row['successor_id'] != row['requester_id']:
            self._notify(tx, current_actor, row['successor_id'], 'ترشيح ضمن طلب استعادة ملكية',
                'يلزم قبولك الصريح للترشيح قبل المراجعة المستقلة. لا يمنحك الطلب الملكية أو صلاحيات الغرف والملفات. ' + self._link(row))
        receipt = self._record(tx, row, context, data['request_key'], fingerprint, 'create', {'policy_version': rules.POLICY_VERSION})
        return self._response(tx, row, context, receipt)

    def accept(self, tx, actor, tenant_id, ident, body):
        key, expected = rules.acceptance_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'accept', tenant_id=tenant_id)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'collecting')
        if actor['id'] != row['successor_id'] or context['actor_stamp'] != row['successor_stamp']:
            raise Forbidden('OWNER_RECOVERY_SUCCESSOR_REQUIRED')
        if row['accepted_at']:
            raise Conflict('OWNER_RECOVERY_ALREADY_ACCEPTED')
        return self._commit(tx, row, context, key, fingerprint, 'accept', {'accepted_at': context['at']},
                            {'policy_version': rules.POLICY_VERSION})

    def evidence(self, tx, actor, ident, body):
        key, expected, value = rules.evidence_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'evidence', platform=True)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'collecting')
        attestation = dict(id=new_id(), tenant_id=row['tenant_id'], case_id=ident, kind='evidence', actor_id=actor['id'],
            actor_identity=rules.identity_stamp(context['actor']), created_at=context['at'], result_revision=row['revision'] + 1,
            value=value, digest=rules.digest(value))
        self.store.add_attestation(tx, attestation)
        return self._commit(tx, row, context, key, fingerprint, 'evidence', {'evidence_id': attestation['id']},
                            {'attestation_id': attestation['id'], 'digest': attestation['digest']})

    def approve(self, tx, actor, ident, body):
        key, expected, evidence_id, digest = rules.approval_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'approve', platform=True)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'collecting')
        evidence = self._bundle(tx, row)
        if not row['accepted_at']:
            raise Conflict('OWNER_RECOVERY_SUCCESSOR_ACCEPTANCE_REQUIRED')
        if not evidence or evidence['kind'] != 'evidence':
            raise Conflict('OWNER_RECOVERY_EVIDENCE_REQUIRED')
        if evidence['actor_id'] == actor['id']:
            raise Forbidden('OWNER_RECOVERY_INDEPENDENT_APPROVAL_REQUIRED')
        if (evidence['id'], evidence['digest']) != (evidence_id, digest):
            raise Conflict('OWNER_RECOVERY_EVIDENCE_CHANGED')
        receipt_id = new_id()
        notice_id = self._notify(tx, context['actor'], row['owner_id'], 'مراجعة مستقلة لطلب استعادة الملكية',
            'أقر مسؤول مستقل مراجع الأدلة والسياسة البشرية لطلب الاستعادة؛ لا يمثل ذلك تحققًا آليًا من الهوية. '
            'مهلة الاعتراض المقترحة ' + str(evidence['value']['objection_hours']) + ' ساعة، ولم تبدأ بعد. '
            'يمكنك تأكيد استلام الإخطار دون الموافقة على النقل أو تقديم اعتراض يوقف الطلب. ' + self._link(row))
        return self._commit(tx, row, context, key, fingerprint, 'approve',
            {'state': 'notice_pending', 'approval_id': receipt_id, 'owner_approved_notice_id': notice_id},
            {'evidence_id': evidence_id, 'evidence_digest': digest, 'objection_hours': evidence['value']['objection_hours'],
             'policy_status': 'approved_operator_attestation'}, receipt_id)

    def notice(self, tx, actor, ident, body):
        # Parse time against the same locked context used for acceptance.
        row, context = self._prepare(tx, actor, ident, platform=True)
        key, expected, value = rules.notice_fields(body, context['at'])
        fingerprint = self._fingerprint(ident, 'notice', body)
        replay = self._replay(tx, row, context, key, 'notice', fingerprint)
        if replay is not None:
            return replay
        rules.require_revision(row, expected)
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'notice_pending')
        approval = self._approval(tx, row)
        if not approval or value['approval_id'] != approval['id']:
            raise Conflict('OWNER_RECOVERY_APPROVAL_REQUIRED')
        if approval['actor_id'] == actor['id']:
            raise Forbidden('OWNER_RECOVERY_INDEPENDENT_NOTICE_REQUIRED')
        if datetime.fromisoformat(value['notified_at']) < datetime.fromisoformat(approval['created_at']):
            raise Conflict('OWNER_RECOVERY_NOTICE_PREDATES_APPROVAL')
        attestation = dict(id=new_id(), tenant_id=row['tenant_id'], case_id=ident, kind='notice', actor_id=actor['id'],
            actor_identity=rules.identity_stamp(context['actor']), created_at=context['at'], result_revision=row['revision'] + 1,
            value=value, digest=rules.digest(value))
        self.store.add_attestation(tx, attestation)
        return self._commit(tx, row, context, key, fingerprint, 'notice', {'notice_id': attestation['id']},
                            {'attestation_id': attestation['id'], 'digest': attestation['digest']})

    def acknowledge(self, tx, actor, tenant_id, ident, body):
        key, owner_revision, approval_id = rules.objection_fields(body, acknowledge=True)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, None, 'acknowledge', tenant_id=tenant_id)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'notice_pending')
        ownership = context['ownership']
        if actor['id'] != row['owner_id'] or actor['id'] != ownership['user_id'] or owner_revision != ownership['revision']:
            raise Forbidden('OWNER_RECOVERY_CURRENT_OWNER_REQUIRED')
        if approval_id != row['approval_id'] or not self.store.notification_exists(tx, row['owner_approved_notice_id'], actor['id']):
            raise Conflict('OWNER_RECOVERY_APPROVAL_REQUIRED')
        return self._commit(tx, row, context, key, fingerprint, 'acknowledge',
            {'owner_ack_at': row['owner_ack_at'] or context['at'], 'owner_ack_approval_id': approval_id},
            {'acknowledgement_is_not_transfer_consent': True, 'approval_id': approval_id})

    def open_window(self, tx, actor, ident, body):
        key, expected, value = rules.window_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'open_window', platform=True)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._require_stage(row, 'notice_pending')
        evidence, approval = self._bundle(tx, row), self._approval(tx, row)
        if not approval or value['approval_id'] != approval['id']:
            raise Conflict('OWNER_RECOVERY_APPROVAL_REQUIRED')
        if not evidence or evidence['actor_id'] == actor['id']:
            raise Forbidden('OWNER_RECOVERY_INDEPENDENT_APPROVAL_REQUIRED')
        if value['notice_source'] == 'owner_acknowledged':
            if row['owner_ack_approval_id'] != approval['id'] or not row['owner_ack_at']:
                raise Conflict('OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
        else:
            notice = self._notice(tx, row)
            if not notice or (notice['id'], notice['digest']) != (value['notice_id'], value['notice_digest']):
                raise Conflict('OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
            if notice['actor_id'] == actor['id']:
                raise Forbidden('OWNER_RECOVERY_INDEPENDENT_NOTICE_REQUIRED')
            if notice['value']['approval_id'] != approval['id']:
                raise Conflict('OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
        if not self.store.notification_exists(tx, row['owner_approved_notice_id'], row['owner_id']):
            raise Conflict('OWNER_RECOVERY_NOTICE_NOT_RECORDED')
        until = (datetime.fromisoformat(context['at']) + timedelta(hours=evidence['value']['objection_hours'])).isoformat()
        if until >= row['expires_at']:
            raise Conflict('OWNER_RECOVERY_WINDOW_OUTLASTS_CASE')
        receipt_id = new_id()
        notice_id = self._notify(tx, context['actor'], row['owner_id'], 'بدء مهلة الاعتراض على استعادة الملكية',
            'تبدأ مهلة الاعتراض المعتمدة لهذا الطلب الآن وتنتهي في ' + until + '. لم تُنقل الملكية. '
            'يبقى بإمكانك الاعتراض حتى التنفيذ، ويوقف اعتراضك الطلب. تسجيل الإشعار لا يثبت قراءته. ' + self._link(row))
        return self._commit(tx, row, context, key, fingerprint, 'open_window',
            {'state': 'objection_window', 'window_id': receipt_id, 'objection_started_at': context['at'],
             'objection_until': until, 'owner_window_notice_id': notice_id}, value, receipt_id)

    def object(self, tx, actor, tenant_id, ident, body):
        key, owner_revision, code = rules.objection_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, None, 'object', tenant_id=tenant_id,
                                                       owner_protection=True)
        if replay is not None:
            return replay
        if not self._can_object(row, context) or owner_revision != row['owner_revision']:
            raise Forbidden('OWNER_RECOVERY_CURRENT_OWNER_REQUIRED')
        state = 'applied_disputed' if row['applied_at'] else 'objected'
        if not row['objected_at']:
            self._notify_parties(tx, row, context, 'اعتراض على طلب استعادة ملكية',
                'سُجل اعتراض من المالك المتأثر. يتوقف الطلب قبل التنفيذ؛ الاعتراض اللاحق للتنفيذ يحتاج مراجعة مستقلة ولا يعكس الملكية تلقائيًا.')
        return self._commit(tx, row, context, key, fingerprint, 'object',
            {'state': state, 'objected_at': row['objected_at'] or context['at'], 'objection_code': row['objection_code'] or code},
            {'reason_code': code, 'late_objection': bool(row['applied_at'])})

    def cancel(self, tx, actor, tenant_id, ident, body):
        key, expected = rules.command_fields(body, ('reason_code',))
        code = body.get('reason_code')
        if code not in ('withdrawn', 'successor_declined', 'account_access_restored'):
            raise Conflict('OWNER_RECOVERY_INPUT_INVALID')
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'cancel', tenant_id=tenant_id)
        if replay is not None:
            return replay
        if row['state'] not in rules.ACTIVE_STATES:
            raise Conflict('OWNER_RECOVERY_STATE_CONFLICT')
        if not any(actor['id'] == row[role + '_id'] and context['actor_stamp'] == row[role + '_stamp'] for role in ('requester', 'successor')):
            raise Forbidden('OWNER_RECOVERY_CLAIMANT_REQUIRED')
        self._notify_parties(tx, row, context, 'سحب طلب استعادة الملكية', 'سُحب الطلب دون تغيير الملكية أو حذف سجل الطلب.')
        return self._commit(tx, row, context, key, fingerprint, 'cancel', {'state': 'cancelled'}, {'reason_code': code})

    def reject(self, tx, actor, ident, body):
        key, expected = rules.command_fields(body, ('reason_code', 'no_conflict_attested'))
        rules.acknowledged(body, 'no_conflict_attested')
        if body.get('reason_code') not in rules.REJECTIONS:
            raise Conflict('OWNER_RECOVERY_INPUT_INVALID')
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'reject', platform=True)
        if replay is not None:
            return replay
        self._require_open_case(tx, row, context)
        self._notify_parties(tx, row, context, 'عدم اعتماد طلب استعادة الملكية', 'لم يُعتمد الطلب. لم تتغير الملكية وتبقى المراجع والسجلات محفوظة.')
        return self._commit(tx, row, context, key, fingerprint, 'reject', {'state': 'rejected'}, {'reason_code': body['reason_code']})

    def retire(self, tx, actor, ident, body, *, tenant_id=None, platform=False, action='expire'):
        key, expected = rules.command_fields(body)
        if action not in ('expire', 'invalidate'):
            raise Conflict('OWNER_RECOVERY_INPUT_INVALID')
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, action,
                                                       tenant_id=tenant_id, platform=platform)
        if replay is not None:
            return replay
        if row['state'] not in rules.ACTIVE_STATES:
            raise Conflict('OWNER_RECOVERY_STATE_CONFLICT')
        blocks = self._fence_blocks(tx, row, context)
        if action == 'expire' and row['expires_at'] > context['at']:
            raise Conflict('OWNER_RECOVERY_NOT_EXPIRED')
        if action == 'invalidate' and not blocks:
            raise Conflict('OWNER_RECOVERY_AUTHORITY_STILL_CURRENT')
        state = 'objected' if 'OWNER_RECOVERY_OBJECTION_HOLD' in blocks else 'expired' if action == 'expire' else 'invalidated'
        return self._commit(tx, row, context, key, fingerprint, action, {'state': state}, {'blocking_codes': blocks})

    def _application_blocks(self, tx, row, context):
        blocks = self._fence_blocks(tx, row, context)
        if row['state'] != 'objection_window':
            blocks.append('OWNER_RECOVERY_STATE_CONFLICT')
        if row['expires_at'] <= context['at']:
            blocks.append('OWNER_RECOVERY_EXPIRED')
        if not row['accepted_at']:
            blocks.append('OWNER_RECOVERY_SUCCESSOR_ACCEPTANCE_REQUIRED')
        evidence, approval, notice, window = self._bundle(tx, row), self._approval(tx, row), self._notice(tx, row), self._window(tx, row)
        if not evidence:
            blocks.append('OWNER_RECOVERY_EVIDENCE_REQUIRED')
        if not approval or not evidence or approval['details'].get('evidence_id') != evidence['id'] or approval['details'].get('evidence_digest') != evidence['digest']:
            blocks.append('OWNER_RECOVERY_APPROVAL_REQUIRED')
        if evidence and approval and evidence['actor_id'] == approval['actor_id']:
            blocks.append('OWNER_RECOVERY_INDEPENDENT_APPROVAL_REQUIRED')
        if not window or not approval or window['details'].get('approval_id') != approval['id']:
            blocks.append('OWNER_RECOVERY_WINDOW_CONFIRMATION_REQUIRED')
        if not row['objection_until'] or row['objection_until'] > context['at']:
            blocks.append('OWNER_RECOVERY_WINDOW_OPEN')
        if window:
            source = window['details'].get('notice_source')
            if source == 'owner_acknowledged':
                if not approval or row['owner_ack_approval_id'] != approval['id'] or not row['owner_ack_at']:
                    blocks.append('OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
            elif source == 'operator_attested':
                if (not notice or window['details'].get('notice_id') != notice['id'] or
                        window['details'].get('notice_digest') != notice['digest'] or window['actor_id'] == notice['actor_id']):
                    blocks.append('OWNER_RECOVERY_INDEPENDENT_NOTICE_REQUIRED')
            else:
                blocks.append('OWNER_RECOVERY_NOTICE_BASIS_REQUIRED')
        if not all(self.store.notification_exists(tx, row[field], row['owner_id']) for field in
                   ('owner_request_notice_id', 'owner_approved_notice_id', 'owner_window_notice_id')):
            blocks.append('OWNER_RECOVERY_NOTICE_NOT_RECORDED')
        if context['actor']['id'] in context['prior_actor_ids']:
            blocks.append('OWNER_RECOVERY_INDEPENDENT_EXECUTOR_REQUIRED')
        return list(dict.fromkeys(blocks))

    def _preview_token(self, row, context):
        return rules.digest([row['id'], row['revision'], context['actor']['id'], rules.identity_stamp(context['actor']),
            row['requester_identity'], row['successor_identity'], row['owner_identity'], row['owner_revision'],
            row['state_revision'], row['closure_revision'], row['evidence_id'], row['approval_id'], row['notice_id'],
            row['window_id'], row['owner_ack_approval_id'], row['objection_until']])

    def apply_preview(self, tx, actor, ident):
        row, context = self._prepare(tx, actor, ident, platform=True)
        blocks = self._application_blocks(tx, row, context)
        return {'case_id': ident, 'revision': row['revision'], 'can_apply': not blocks, 'blocking_codes': blocks,
                'current_owner_id': context['ownership']['user_id'], 'proposed_owner_id': row['successor_id'],
                'expected_owner_revision': row['owner_revision'], 'next_owner_revision': row['owner_revision'] + 1,
                'objection_until': row['objection_until'], 'case_expires_at': row['expires_at'],
                'preserve_current_owner_membership': True, 'new_memberships': False,
                'financial_changes': False, 'history_deletion': False, 'private_room_access_added': False,
                'identity_status': 'operator_attested_not_independently_verified',
                'preview_token': self._preview_token(row, context) if not blocks else None}

    def apply(self, tx, actor, ident, body):
        key, expected, token = rules.application_fields(body)
        row, context, fingerprint, replay = self._start(tx, actor, ident, body, key, expected, 'apply', platform=True)
        if replay is not None:
            return replay
        blocks = self._application_blocks(tx, row, context)
        if blocks:
            raise Conflict(blocks[0])
        if token != self._preview_token(row, context):
            raise Conflict('OWNER_RECOVERY_PREVIEW_CHANGED')
        if not self.store.apply_owner(tx, row):
            raise Conflict('OWNER_RECOVERY_OWNER_CHANGED')
        self._notify_parties(tx, row, context, 'تسجيل نقل ملكية بعد مراجعة استعادة مستقلة',
            'نُقلت ملكية المساحة إلى العضو المرشح بعد اكتمال الخطوات المسجلة. بقيت عضوية المالك السابق والسجلات والالتزامات المالية محفوظة. '
            'يمكن للمالك المتأثر تسجيل اعتراض لاحق يحتاج مراجعة؛ لا يعكس ذلك الملكية آليًا.')
        return self._commit(tx, row, context, key, fingerprint, 'apply',
            {'state': 'applied', 'applied_at': context['at'], 'applied_by': actor['id'],
             'applied_owner_revision': row['owner_revision'] + 1},
            {'from_owner_id': row['owner_id'], 'to_owner_id': row['successor_id'],
             'owner_revision': row['owner_revision'] + 1, 'memberships_preserved': True})
