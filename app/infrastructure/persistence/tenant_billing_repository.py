from app.infrastructure.persistence.tenant_billing_tables import evidence, manual_refs, settlement_events
from sqlalchemy import select, insert, update, delete, func, inspect, table, column
from app.infrastructure.persistence.tenant_billing_tables import subscriptions, billing_receipts, invoices, quota_reservations, settlement_references, payment_trials
from app.infrastructure.persistence.tenant_billing_tables import bank_claims, bank_register, proration_trials as scenarios
from app.infrastructure.persistence.tenant_tables import tenant_memberships
from app.infrastructure.persistence.tenant_repository import insert_once


class SqlTenantBilling:
    def bank_page(self, tx, tid, before):
        c = bank_register.c
        active = select(bank_claims.c.revision).where(
            bank_claims.c.tenant_id == tid, bank_claims.c.revision == c.revision).exists()
        query = select(c.revision, c.snapshot, active.label('active')).where(c.tenant_id == tid)
        if before is not None:
            query = query.where(c.revision < before)
        return tx.execute(query.order_by(c.revision.desc()).limit(11)).mappings().all()

    def bank_entry(self, tx, tid, *, key=None, revision=None):
        c = bank_register.c
        condition = c.request_key == key if key else c.revision == revision
        return tx.execute(select(bank_register).where(c.tenant_id == tid, condition)).mappings().first()

    def bank_conflict(self, tx, tid, keys):
        c = bank_claims.c
        return tx.execute(select(c.digest).where(c.tenant_id == tid, c.digest.in_(keys)).limit(1)).first() is not None

    def append_bank(self, tx, values, keys):
        tid = values['tenant_id']
        revision = values['revision']
        source = values['reversed_revision']
        # The caller holds the tenant lock. Any failed claim aborts the whole unit of work.
        if source is not None:
            removed = tx.execute(delete(bank_claims).where(bank_claims.c.tenant_id == tid,
                bank_claims.c.revision == source).returning(bank_claims.c.digest)).all()
            if len(removed) != 2 * len(values['snapshot']['items']):
                return False
        if not insert_once(tx, bank_register, values, ['tenant_id', 'revision']):
            return False
        return all(insert_once(tx, bank_claims, dict(tenant_id=tid, digest=key, revision=revision),
                               ['tenant_id','digest']) for key in sorted(keys))

    def trial_batch(self, tx, tenant_id, revisions):
        query = select(payment_trials.c.revision, payment_trials.c.snapshot).where(
            payment_trials.c.tenant_id==tenant_id, payment_trials.c.revision.in_(revisions))
        return dict(tx.execute(query).all())

    def trials(self, tx, tenant_id, before, invoice_id=None, review_only=False):
        query = select(payment_trials.c.snapshot, payment_trials.c.revision).where(
            payment_trials.c.tenant_id==tenant_id)
        if invoice_id is not None:
            query = query.where(payment_trials.c.snapshot['inputs']['invoice_id'].as_string() == invoice_id)
        if review_only:
            query = query.where(payment_trials.c.snapshot['review_required'].as_boolean().is_(True))
        if before is not None:
            query = query.where(payment_trials.c.revision < before)
        return tx.execute(query.order_by(payment_trials.c.revision.desc()).limit(11)).mappings().all()

    def trial_invoice_states(self, tx, tenant_id, ids):
        if not ids:
            return {}
        rows = tx.execute(select(invoices.c.id, invoices.c.value['status'].as_string()).where(
            invoices.c.tenant_id == tenant_id, invoices.c.id.in_(ids)))
        return {ident: status for ident, status in rows}

    def trial_receipt(self, tx, tenant_id, key):
        return tx.execute(select(payment_trials).where(payment_trials.c.tenant_id==tenant_id,
            payment_trials.c.request_key==key)).mappings().first()

    def append_trial(self, tx, values):
        return insert_once(tx, payment_trials, values, ['tenant_id','revision'])

    def get(self,tx,tenant_id):
        return tx.execute(select(subscriptions.c.value).where(subscriptions.c.tenant_id==tenant_id)).scalar_one_or_none()

    def proration_entry(self, tx, tenant_id, *, request_key=None, receipt=None, action=None):
        query = select(scenarios).where(scenarios.c.tenant_id == tenant_id)
        if request_key is not None:
            query = query.where(scenarios.c.request_key == request_key)
        else:
            query = query.where(scenarios.c.preview_receipt == receipt, scenarios.c.action == action)
        return tx.execute(query).mappings().one_or_none()

    def proration_page(self, tx, tenant_id, before):
        reversal = scenarios.alias('reversal')
        query = select(scenarios.c.snapshot, reversal.c.revision.label('reversed_by')).outerjoin(
            reversal, (reversal.c.tenant_id == scenarios.c.tenant_id) &
            (reversal.c.preview_receipt == scenarios.c.preview_receipt) &
            (reversal.c.action == 'reverse') & (scenarios.c.action == 'simulate')
        ).where(scenarios.c.tenant_id == tenant_id)
        if before is not None:
            query = query.where(scenarios.c.revision < before)
        return tx.execute(query.order_by(scenarios.c.revision.desc()).limit(11)).mappings().all()

    def append_proration(self, tx, values):
        return insert_once(tx, scenarios, values, ['tenant_id','revision'])

    def cancellation_candidates(self,tx,after,limit):
        return list(tx.execute(select(subscriptions.c.tenant_id).where(subscriptions.c.tenant_id>after,subscriptions.c.value['cancellation']['status'].as_string()=='scheduled').order_by(subscriptions.c.tenant_id).limit(limit)).scalars())

    def save(self,tx,tenant_id,value):
        if not insert_once(tx,subscriptions,dict(tenant_id=tenant_id,value=value),['tenant_id']):
            tx.execute(update(subscriptions).where(subscriptions.c.tenant_id==tenant_id).values(value=value))

    def receipt(self,tx,tenant_id,key):
        return tx.execute(select(billing_receipts.c.value).where(billing_receipts.c.tenant_id==tenant_id,billing_receipts.c.request_key==key)).scalar_one_or_none()

    def add_receipt(self,tx,tenant_id,key,value):
        tx.execute(insert(billing_receipts).values(tenant_id=tenant_id,request_key=key,value=value))

    def history(self,tx,tenant_id,after,limit):
        rows=tx.execute(select(billing_receipts.c.request_key,billing_receipts.c.value)
            .where(billing_receipts.c.tenant_id==tenant_id,billing_receipts.c.request_key>after)
            .order_by(billing_receipts.c.request_key).limit(limit+1)).all()
        page=rows[:limit]
        ids={r.value.get('response',{}).get('invoice',{}).get('id') for r in page if isinstance(r.value.get('response',{}).get('invoice'),dict)}
        current={}
        if ids:
            current={r.id:r.value for r in tx.execute(select(invoices.c.id,invoices.c.value).where(invoices.c.tenant_id==tenant_id,invoices.c.id.in_(ids)))}
        return {'items':[{'receipt_key':r.request_key,'snapshot':r.value,
                         'current_invoice':current.get((r.value.get('response',{}).get('invoice') or {}).get('id'))} for r in page],
                'next_after':page[-1].request_key if len(rows)>limit else None}

    def invoices(self,tx,tenant_id):
        return tx.execute(select(invoices.c.value).where(invoices.c.tenant_id==tenant_id).order_by(invoices.c.id)).scalars().all()

    def invoice(self,tx,tenant_id,invoice_id):
        return tx.execute(select(invoices.c.value).where(invoices.c.tenant_id==tenant_id,invoices.c.id==invoice_id)).scalar_one_or_none()

    def save_invoice(self,tx,value):
        if not insert_once(tx,invoices,dict(id=value['id'],tenant_id=value['tenant_id'],value=value),['id']):
            tx.execute(update(invoices).where(invoices.c.id==value['id'],invoices.c.tenant_id==value['tenant_id']).values(value=value))

    def usage(self,tx,tenant_id,resource):
        return tx.execute(select(func.count()).select_from(quota_reservations).where(quota_reservations.c.tenant_id==tenant_id,quota_reservations.c.resource==resource)).scalar_one()

    def reserved(self,tx,tenant_id,resource,key):
        return tx.execute(select(quota_reservations.c.resource_key).where(quota_reservations.c.tenant_id==tenant_id,quota_reservations.c.resource==resource,quota_reservations.c.resource_key==key)).first() is not None

    def reserve(self,tx,tenant_id,resource,key):
        insert_once(tx,quota_reservations,dict(tenant_id=tenant_id,resource=resource,resource_key=key),['tenant_id','resource','resource_key'])

    def release(self,tx,tenant_id,resource,key):
        tx.execute(delete(quota_reservations).where(quota_reservations.c.tenant_id==tenant_id,quota_reservations.c.resource==resource,quota_reservations.c.resource_key==key))

    def claim_settlement(self,tx,reference,invoice_id):
        return insert_once(tx,settlement_references,dict(reference=reference,invoice_id=invoice_id),['reference'])

    def seed_usage(self,tx,tenant_id):
        for uid in tx.execute(select(tenant_memberships.c.user_id).where(tenant_memberships.c.tenant_id==tenant_id)).scalars():
            self.reserve(tx,tenant_id,'users',uid)

        # These companion ownership tables are installed by the explicit tenant
        # cutover. Reflection-free clauses keep this adapter independently usable.
        for name, resource, ident in (('px_resource_ownerships','sites','resource_id'),
                                      ('px_device_tenant_bindings','devices','device_id')):
            if inspect(tx).has_table(name):
                inventory=table(name,column('tenant_id'),column(ident),column('kind'))
                query=select(inventory.c[ident]).where(inventory.c.tenant_id==tenant_id)
                if resource=='sites':
                    query=query.where(inventory.c.kind.in_(('event','agency')))
                else:
                    from app.infrastructure.persistence.tables import devices
                    query=query.join(devices,devices.c.id==inventory.c[ident]).where(devices.c.status=='active')
                for key in tx.execute(query).scalars():
                    self.reserve(tx,tenant_id,resource,key)

    def approved_refunds(self, tx, tid, invoice_id):
        c = evidence.c
        query = select(evidence).where(c.tenant_id == tid, c.invoice_id == invoice_id,
            c.kind == "refund", c.state == "approved").order_by(c.revision).limit(200)
        return tx.execute(query).mappings().all()

    def evidence_page(self, tx, tid, before=None, pending=False, invoice=None):
        c = evidence.c
        query = select(evidence).where(c.tenant_id == tid)
        if before is not None:
            query = query.where(c.revision < before)
        if pending:
            query = query.where(c.state == 'pending')
        if invoice is not None:
            query = query.where(c.invoice_id == invoice)
        return tx.execute(query.order_by(c.revision.desc()).limit(21)).mappings().all()

    def evidence_entry(self, tx, tid, *, key=None, revision=None):
        c = evidence.c
        match = c.request_key == key if key else c.revision == revision
        return tx.execute(select(evidence).where(c.tenant_id == tid, match)).mappings().first()

    def refund_totals(self, tx, tid):
        c = evidence.c
        rows = tx.execute(select(c.invoice_id, func.sum(c.amount_minor)).where(
            c.tenant_id == tid, c.state == 'approved', c.kind == 'refund').group_by(c.invoice_id))
        return {invoice: int(amount) for invoice, amount in rows}

    def add_evidence(self, tx, values):
        tx.execute(insert(evidence).values(**values))

    def decide_evidence(self, tx, tid, revision, state, decision):
        c = evidence.c
        return tx.execute(update(evidence).where(c.tenant_id == tid, c.revision == revision,
            c.state == 'pending').values(state=state, decision=decision).returning(c.revision)).first() is not None

    def claim_manual_ref(self, tx, tid, invoice, reference):
        # Existing settlements predate the shared payment/refund register.
        if tx.execute(select(settlement_references.c.invoice_id).where(
                settlement_references.c.reference == reference)).first():
            return False
        return insert_once(tx, manual_refs, dict(reference=reference, tenant_id=tid,
                           invoice_id=invoice), ['reference'])

    def settlement_page(self, tx, tid, invoice_id, before=None):
        c = settlement_events.c
        q = select(settlement_events).where(c.tenant_id == tid, c.invoice_id == invoice_id)
        if before is not None:
            q = q.where(c.revision < before)
        return tx.execute(q.order_by(c.revision.desc()).limit(11)).mappings().all()

    def settlement_event(self, tx, tid, *, key=None, invoice_id=None, revision=None):
        c = settlement_events.c
        q = select(settlement_events).where(c.tenant_id == tid)
        if key is not None:
            q = q.where(c.request_key == key)
        else:
            q = q.where(c.invoice_id == invoice_id, c.revision == revision)
        return tx.execute(q).mappings().first()

    def append_settlement(self, tx, values):
        tx.execute(insert(settlement_events).values(**values))

    def settlement_heads(self, tx, tid, after, pending):
        c = settlement_events.c
        latest = select(c.invoice_id, func.max(c.revision).label('revision')).where(
            c.tenant_id == tid, c.invoice_id > after).group_by(c.invoice_id).subquery()
        q = select(settlement_events).join(latest, (latest.c.invoice_id == c.invoice_id) &
            (latest.c.revision == c.revision)).where(c.tenant_id == tid)
        if pending:
            q = q.where(c.action.in_(('submit', 'reverse')))
        return tx.execute(q.order_by(c.invoice_id).limit(21)).mappings().all()
