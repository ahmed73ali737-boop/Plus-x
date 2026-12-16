from sqlalchemy import select,insert,update,func,and_,or_,union_all
from app.infrastructure.persistence.tenant_usage_tables import usage
from app.infrastructure.persistence.tenant_chat_file_tables import files
from app.infrastructure.persistence.tenant_audit_export_tables import jobs
from app.infrastructure.persistence.registered_storage_tables import (
    export_bytes, media, media_sites, media_receipts, storage_reservations)


def _ledger(metric):
    return export_bytes if metric=='export_bytes' else usage


def _one(tx,query):
    row=tx.execute(query).mappings().first()
    return dict(row) if row else None


def _sum(tx,table,column,tid,*conditions):
    return int(tx.execute(select(func.coalesce(func.sum(column),0)).where(
        table.c.tenant_id==tid,*conditions)).scalar_one())


class SqlTenantUsage:
    def active(self,tx,tid,metric,operation_key):
        table=_ledger(metric)
        return _one(tx,select(table).where(table.c.tenant_id==tid,table.c.metric==metric,
            table.c.operation_key==operation_key,table.c.state.in_(('reserved','consumed'))))

    def get(self,tx,tid,metric,operation_key,period_key):
        table=_ledger(metric)
        return _one(tx,select(table).where(table.c.tenant_id==tid,table.c.metric==metric,
            table.c.operation_key==operation_key,table.c.period_key==period_key))

    def add(self,tx,row):
        tx.execute(insert(_ledger(row['metric'])).values(**row))

    def state(self,tx,row,state,at,*,snapshot=None,amount=None):
        table=_ledger(row['metric'])
        values={'state':state,'updated_at':at}
        if snapshot is not None:values['snapshot']=snapshot
        if amount is not None:values['amount']=amount
        tx.execute(update(table).where(table.c.tenant_id==row['tenant_id'],table.c.metric==row['metric'],
            table.c.operation_key==row['operation_key'],table.c.period_key==row['period_key']).values(**values))

    def total(self,tx,tid,metric,period_key):
        table=_ledger(metric)
        return _sum(tx,table,table.c.amount,tid,table.c.metric==metric,table.c.period_key==period_key,
                    table.c.state.in_(('reserved','consumed')))

    def period_totals(self,tx,tid,period_key):
        # A single statement for both immutable ledgers, independent of history pagination.
        def totals(table):
            return select(table.c.metric,table.c.state,func.sum(table.c.amount)).where(
                table.c.tenant_id==tid,table.c.period_key==period_key,
                table.c.state.in_(('consumed','reserved'))).group_by(table.c.metric,table.c.state)
        return {(metric,state):int(value) for metric,state,value in
                tx.execute(union_all(totals(usage),totals(export_bytes)))}

    def retained_bytes(self,tx,tid):
        # Exact original denominator; do not widen historical plan versions.
        return _sum(tx,files,files.c.size,tid)

    def storage_inventory(self,tx,tid,*,as_of=None):
        from app.infrastructure.persistence.analytics_history_tables import snapshots
        # All components share one SQL snapshot. An export moving from reserved
        # to retained in another transaction cannot disappear or count twice.
        def component(table,column,*conditions):
            return select(func.coalesce(func.sum(column),0)).where(
                table.c.tenant_id==tid,*conditions).scalar_subquery()
        retained=jobs.c.artifact.is_not(None)
        fields={
            'chat_files':component(files,files.c.size),
            'public_media':component(media,media.c.size_bytes),
            'audit_exports':component(jobs,jobs.c.size_bytes,retained),
            'analytics_snapshots':component(snapshots,snapshots.c.size_bytes),
            'export_reservations':component(storage_reservations,storage_reservations.c.size_bytes,
                                            storage_reservations.c.state=='reserved')}
        if as_of is not None:
            from app.infrastructure.persistence.tenant_closure_tables import closures
            fields['legal_hold']=select(closures.c.tenant_id).where(
                closures.c.tenant_id==tid,closures.c.legal_hold==1).exists()
            # These are subsets, never additional capacity or guaranteed reclaimable space.
            fields['expired_export_bytes']=component(jobs,jobs.c.size_bytes,retained,jobs.c.expires_at<=as_of)
            fields['expired_snapshot_bytes']=component(snapshots,snapshots.c.size_bytes,snapshots.c.expires_at<=as_of)
        statement=select(*(expr.label(key) for key,expr in fields.items()))
        values={key:int(value) for key,value in tx.execute(statement).mappings().one().items()}
        if as_of is not None:
            values['legal_hold']=bool(values['legal_hold'])
        values['retained_bytes']=sum(values[key] for key in ('chat_files','public_media','audit_exports','analytics_snapshots'))
        values['capacity_bytes']=values['retained_bytes']+values['export_reservations']
        return values

    def storage_reservation(self,tx,tid,ident):
        return _one(tx,select(storage_reservations).where(storage_reservations.c.tenant_id==tid,
                                                         storage_reservations.c.export_id==ident))

    def export_reservations(self,tx,tid,ids):
        if not ids:return {}
        rows=tx.execute(select(storage_reservations).where(storage_reservations.c.tenant_id==tid,
                                                          storage_reservations.c.export_id.in_(ids))).mappings()
        return {row['export_id']:dict(row) for row in rows}

    def save_storage_reservation(self,tx,row):
        previous=self.storage_reservation(tx,row['tenant_id'],row['export_id'])
        if previous:
            tx.execute(update(storage_reservations).where(storage_reservations.c.tenant_id==row['tenant_id'],
                storage_reservations.c.export_id==row['export_id']).values(**{k:v for k,v in row.items() if k!='created_at'}))
        else:tx.execute(insert(storage_reservations).values(**row))

    def finish_storage_reservation(self,tx,tid,ident,state,at):
        tx.execute(update(storage_reservations).where(storage_reservations.c.tenant_id==tid,
            storage_reservations.c.export_id==ident,storage_reservations.c.state=='reserved').values(state=state,updated_at=at))

    def expire_storage_reservation(self,tx,tid,ident,at):
        tx.execute(update(storage_reservations).where(storage_reservations.c.tenant_id==tid,
            storage_reservations.c.export_id==ident,storage_reservations.c.state=='published').values(state='released',updated_at=at))

    def verification_page(self, tx, tid, uid, category, after, limit, at):
        if category == 'public_media':
            ref = media.c.sha256
            query = select(ref.label('reference'), media.c.asset_name.label('key'),
                           media.c.size_bytes, media.c.sha256).where(media.c.tenant_id == tid)
        elif category == 'chat_files':
            from app.infrastructure.persistence.tenant_chat_repository import SqlTenantChat
            from app.infrastructure.persistence.tenant_chat_moderation_repository import message_is_visible
            chat = SqlTenantChat()
            allowed = chat._scoped_rooms(tid).where(chat._participant(tid, uid)).subquery()
            ref = files.c.id
            query = select(ref.label('reference'), files.c.storage_key.label('key'),
                           files.c.size.label('size_bytes'), files.c.sha256).where(
                files.c.tenant_id == tid, files.c.room_id.in_(select(allowed.c.id)),
                message_is_visible(files.c.tenant_id, files.c.message_id))
        elif category == 'audit_exports':
            ref = jobs.c.id
            query = select(ref.label('reference'), jobs.c.artifact.label('key'),
                           jobs.c.size_bytes, jobs.c.sha256).where(
                jobs.c.tenant_id == tid, jobs.c.requester_id == uid, jobs.c.artifact.is_not(None),
                jobs.c.state == 'complete', jobs.c.expires_at > at)
        else:
            raise ValueError('USAGE_STORAGE_CATEGORY_INVALID')
        return tx.execute(query.where(ref > after).order_by(ref).limit(limit)).mappings().all()

    def media_asset(self,tx,tid,digest):
        return _one(tx,select(media).where(media.c.tenant_id==tid,media.c.sha256==digest))

    def add_media_asset(self,tx,row):
        tx.execute(insert(media).values(**row))

    def media_site(self,tx,tid,digest,site_id):
        return _one(tx,select(media_sites).where(media_sites.c.tenant_id==tid,media_sites.c.sha256==digest,
                                                media_sites.c.site_id==site_id))

    def add_media_site(self,tx,row):
        tx.execute(insert(media_sites).values(**row))

    def media_receipt(self,tx,tid,site_id,uid,stamp,key):
        return _one(tx,select(media_receipts).where(media_receipts.c.tenant_id==tid,media_receipts.c.site_id==site_id,
            media_receipts.c.user_id==uid,media_receipts.c.membership_stamp==stamp,media_receipts.c.request_key==key))

    def add_media_receipt(self,tx,row):
        tx.execute(insert(media_receipts).values(**row))

    def history(self,tx,tid,after,limit):
        combined=union_all(select(usage).where(usage.c.tenant_id==tid),
                           select(export_bytes).where(export_bytes.c.tenant_id==tid)).subquery()
        query=select(combined)
        if after:
            at,metric,operation_key,period_key=after
            query=query.where(or_(combined.c.created_at>at,
                and_(combined.c.created_at==at,combined.c.metric>metric),
                and_(combined.c.created_at==at,combined.c.metric==metric,combined.c.operation_key>operation_key),
                and_(combined.c.created_at==at,combined.c.metric==metric,combined.c.operation_key==operation_key,combined.c.period_key>period_key)))
        return [dict(row) for row in tx.execute(query.order_by(combined.c.created_at,combined.c.metric,
            combined.c.operation_key,combined.c.period_key).limit(limit)).mappings()]

    def admit_download(self, tx, tid, source, day, size):
        from app.infrastructure.persistence.registered_storage_tables import download_totals as table
        from sqlalchemy.dialects.postgresql import insert as pg
        from sqlalchemy.dialects.sqlite import insert as lite
        stmt = (pg if tx.dialect.name == 'postgresql' else lite)(table).values(
            tenant_id=tid, source=source, day_utc=day, bytes_admitted=size, requests=1)
        tx.execute(stmt.on_conflict_do_update(index_elements=['tenant_id', 'source', 'day_utc'],
            set_={'bytes_admitted': table.c.bytes_admitted + size, 'requests': table.c.requests + 1}))

    def save_download_receipt(self, tx, values):
        from app.infrastructure.persistence.registered_storage_tables import download_receipts
        tx.execute(insert(download_receipts).values(**values))

    def download_receipt(self, tx, tid, ident):
        from app.infrastructure.persistence.registered_storage_tables import download_receipts as r
        return _one(tx,select(r).where(r.c.tenant_id==tid,r.c.id==ident).with_for_update())

    def confirm_download(self, tx, tid, ident, at):
        from app.infrastructure.persistence.registered_storage_tables import download_receipts as r
        tx.execute(update(r).where(r.c.tenant_id==tid,r.c.id==ident,r.c.acknowledged_at.is_(None))
                   .values(acknowledged_at=at))

    def download_summary(self, tx, tid, day):
        from app.infrastructure.persistence.registered_storage_tables import download_totals as t
        from app.infrastructure.persistence.registered_storage_tables import transfers as f
        from app.infrastructure.persistence.registered_storage_tables import download_receipts as r
        receipts = select(r.c.source, func.count().label('confirmed'), func.sum(r.c.size_bytes).label('received')).where(
            r.c.tenant_id==tid, r.c.day_utc==day, r.c.acknowledged_at.is_not(None)).group_by(r.c.source).subquery()
        source = t.outerjoin(f, (f.c.tenant_id == t.c.tenant_id) & (f.c.source == t.c.source)
                             & (f.c.day_utc == t.c.day_utc))
        source = source.outerjoin(receipts, receipts.c.source==t.c.source)
        query = select(t.c.source, t.c.bytes_admitted, t.c.requests, f.c.sent_bytes,
                       func.coalesce(receipts.c.confirmed,0).label('confirmed'),
                       func.coalesce(receipts.c.received,0).label('confirmed_bytes'),
                       f.c.completed, f.c.interrupted).select_from(source).where(
                       t.c.tenant_id == tid, t.c.day_utc == day).order_by(t.c.source)
        return [dict(row) for row in tx.execute(query).mappings()]

    def record_transfer(self, tx, tid, source, day, size, complete):
        from app.infrastructure.persistence.registered_storage_tables import transfers as t
        from sqlalchemy.dialects.postgresql import insert as pg
        from sqlalchemy.dialects.sqlite import insert as lite
        counts = dict(sent_bytes=size, completed=int(complete), interrupted=int(not complete))
        stmt = (pg if tx.dialect.name == 'postgresql' else lite)(t).values(
            tenant_id=tid, source=source, day_utc=day, **counts)
        tx.execute(stmt.on_conflict_do_update(index_elements=['tenant_id','source','day_utc'],
            set_={k:t.c[k]+n for k,n in counts.items()}))
