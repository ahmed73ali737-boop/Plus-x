from collections import Counter
from sqlalchemy import select,insert,update,func,literal,union_all,and_
from app.domain import tenant_channel_costs as rules
from app.domain.commercial_plans import CURRENCIES
from app.domain.errors import Conflict,NotFound
from app.domain.values import new_id,now
from app.infrastructure.persistence.tenant_channel_cost_tables import rates,usage,history,invoices,lines,mappings
from app.infrastructure.persistence.tenant_tables import tenant_ownerships


class SqlTenantChannelCosts:
    @staticmethod
    def _row(tx,table,tid,ident):
        row=tx.execute(select(table).where(table.c.tenant_id==tid,table.c.id==ident)).mappings().first()
        if row is None:raise NotFound('CHANNEL_COST_RECORD_NOT_FOUND')
        return dict(row)

    @staticmethod
    def _sources():
        from app.infrastructure.persistence import tenant_channel_tables as chat,tenant_event_channel_tables as event
        parts=[]
        for kind,tables in (('chat',chat),('event',event)):
            a,i=tables.attempts,tables.intents
            parts.append(select(literal(kind).label('kind'),a.c.id.label('attempt_id'),i.c.tenant_id,
                i.c.provider_ref,i.c.channel,a.c.finished_at.label('created_at'),
                (a.c.receipt_ref if kind=='event' else literal(None)).label('receipt_ref')).join(i,i.c.id==a.c.intent_id).where(a.c.outcome=='accepted'))
        return union_all(*parts).subquery()

    def listing(self,tx,tid,section,offset,limit):
        if section=='sources':
            source=self._sources()
            recorded=select(usage.c.id).where(usage.c.tenant_id==tid,usage.c.kind==source.c.kind,usage.c.attempt_id==source.c.attempt_id).exists()
            query=select(source).where(source.c.tenant_id==tid,~recorded).order_by(source.c.created_at.desc(),source.c.attempt_id,source.c.kind)
        else:
            table={'rates':rates,'usage':usage,'invoices':invoices}[section]
            query=select(table).where(table.c.tenant_id==tid).order_by(table.c.created_at.desc(),table.c.id)
        rows=[dict(x) for x in tx.execute(query.offset(offset).limit(limit+1)).mappings()]
        result=rows[:limit]
        claims=self._claim_counts(tx,tid,[r['id'] for r in result]) if section=='usage' else {}
        for row in result:
            row.pop('initial_fingerprint',None);row.pop('fingerprint',None)
            if section=='usage':row['invoice_claims']=claims.get(row['id'],0)
        return {'items':result,'has_more':len(rows)>limit,'currencies':CURRENCIES,'comparison_mode':'current_operator_evidence'}

    def publish(self,tx,tid,uid,body):
        scope=[rates.c.tenant_id==tid]+[rates.c[k]==body[k] for k in ('provider_ref','channel','currency')]
        current=tx.execute(select(func.max(rates.c.version)).where(*scope)).scalar_one() or 0
        if current!=body['expected_version']:raise Conflict('CHANNEL_COST_REVISION_CONFLICT')
        row=dict(body);row.pop('expected_version')
        row.update(id=new_id(),tenant_id=tid,version=current+1,minor_unit_exponent=CURRENCIES[body['currency']],created_at=now(),created_by=uid)
        tx.execute(insert(rates).values(**row));return row

    def _priced(self,tx,tid,source,rate_id,units):
        rate=self._row(tx,rates,tid,rate_id)
        if any(rate[k]!=source[k] for k in ('provider_ref','channel')):raise Conflict('CHANNEL_COST_RATE_SOURCE_MISMATCH')
        return dict(rate_id=rate_id,units=units,currency=rate['currency'],minor_unit_exponent=rate['minor_unit_exponent'],
            expected_minor=rules.estimate(units,rate['price_minor'],rate['per_units']))

    @staticmethod
    def _history(tx,row,uid,reason):
        tx.execute(insert(history).values(usage_id=row['id'],revision=row['revision'],
            **{k:row[k] for k in ('rate_id','units','currency','minor_unit_exponent','expected_minor','external_ref')},reason=reason,recorded_by=uid,recorded_at=now()))

    def record(self,tx,tid,uid,body):
        existing=tx.execute(select(usage).where(usage.c.tenant_id==tid,usage.c.kind==body['kind'],usage.c.attempt_id==body['attempt_id'])).mappings().first()
        fingerprint=rules.fingerprint(body)
        if existing:
            if existing['initial_fingerprint']!=fingerprint:raise Conflict('CHANNEL_COST_REPLAY_CONFLICT')
            return {k:v for k,v in existing.items() if k!='initial_fingerprint'},False
        source=self._sources()
        row=tx.execute(select(source).where(source.c.tenant_id==tid,source.c.kind==body['kind'],source.c.attempt_id==body['attempt_id'])).mappings().first()
        if not row:raise NotFound('CHANNEL_COST_SOURCE_NOT_FOUND')
        result=dict(id=new_id(),tenant_id=tid,kind=body['kind'],attempt_id=body['attempt_id'],provider_ref=row['provider_ref'],channel=row['channel'],
            external_ref=body['external_ref'],transport_receipt_ref=row['receipt_ref'],revision=1,created_at=now(),created_by=uid,initial_fingerprint=fingerprint,
            **self._priced(tx,tid,row,body['rate_id'],body['units']))
        tx.execute(insert(usage).values(**result));self._history(tx,result,uid,'initial operator evidence')
        result.pop('initial_fingerprint');return result,True

    def correct(self,tx,tid,uid,ident,body):
        row=self._row(tx,usage,tid,ident)
        if row['revision']!=body['revision']:raise Conflict('CHANNEL_COST_REVISION_CONFLICT')
        ref=body.get('external_ref',row['external_ref'])
        values=self._priced(tx,tid,row,body.get('rate_id',row['rate_id']),body['units']);values.update(revision=row['revision']+1,external_ref=ref)
        tx.execute(update(usage).where(usage.c.id==ident,usage.c.tenant_id==tid).values(**values));row.update(values)
        self._history(tx,row,uid,body['reason']);row.pop('initial_fingerprint');return row

    def history(self,tx,tid,ident,offset=0,limit=30):
        self._row(tx,usage,tid,ident)
        rows=[dict(r) for r in tx.execute(select(history,rates.c.version.label('rate_version'),rates.c.price_minor,rates.c.per_units).join(rates,rates.c.id==history.c.rate_id).where(history.c.usage_id==ident).order_by(history.c.revision).offset(offset).limit(limit+1)).mappings()]
        return {'history':rows[:limit],'has_more':len(rows)>limit}

    @staticmethod
    def _latest(tid,ident=None,exclude=None):
        query=select(mappings.c.invoice_id,mappings.c.line_ref,func.max(mappings.c.revision).label('revision')).join(invoices,invoices.c.id==mappings.c.invoice_id).where(invoices.c.tenant_id==tid)
        if ident:query=query.where(invoices.c.id==ident)
        if exclude:query=query.where(invoices.c.id!=exclude)
        return query.group_by(mappings.c.invoice_id,mappings.c.line_ref).subquery()

    @staticmethod
    def _join_latest(latest):
        return mappings.join(latest,and_(mappings.c.invoice_id==latest.c.invoice_id,mappings.c.line_ref==latest.c.line_ref,mappings.c.revision==latest.c.revision))

    def _current_mappings(self,tx,tid,ident):
        return {r['line_ref']:dict(r) for r in tx.execute(select(mappings).select_from(self._join_latest(self._latest(tid,ident)))).mappings()}

    def _claim_counts(self,tx,tid,ids,exclude=None):
        if not ids:return {}
        query=select(mappings.c.usage_id,func.count()).select_from(self._join_latest(self._latest(tid,exclude=exclude))).where(mappings.c.usage_id.in_(ids)).group_by(mappings.c.usage_id)
        return dict(tx.execute(query).all())

    @staticmethod
    def _existing(tx,tid,body):
        row=tx.execute(select(invoices).where(invoices.c.tenant_id==tid,invoices.c.provider_ref==body['provider_ref'],invoices.c.invoice_ref==body['invoice_ref'])).mappings().first()
        return dict(row) if row else None

    def _compare(self,tx,tid,body,exclude=None,current=None):
        current=current or {}
        effective=[{**line,'usage_id':current.get(line['line_ref'],{}).get('usage_id',line['usage_id']),
                    'mapping_revision':current.get(line['line_ref'],{}).get('revision',1)} for line in body['lines']]
        ids={line['usage_id'] for line in effective if line['usage_id'] is not None}
        records={r['id']:dict(r) for r in tx.execute(select(usage).where(usage.c.tenant_id==tid,usage.c.id.in_(ids))).mappings()} if ids else {}
        if set(records)!=ids:raise NotFound('CHANNEL_COST_RECORD_NOT_FOUND')
        counts=Counter(line['usage_id'] for line in effective if line['usage_id'] is not None)
        billed=self._claim_counts(tx,tid,ids,exclude);result=[]
        for line in effective:
            row=records.get(line['usage_id']);issues=[];difference=None
            claims=billed.get(line['usage_id'],0)+counts.get(line['usage_id'],0)
            if claims>1:issues.append('duplicate_claim')
            if row is None:issues.append('usage_missing')
            else:
                if row['provider_ref']!=body['provider_ref']:issues.append('provider_mismatch')
                if row['channel']!=line['channel']:issues.append('channel_mismatch')
                if row['external_ref']!=line['external_ref']:issues.append('reference_mismatch')
                if row['currency']!=body['currency']:issues.append('currency_mismatch')
                else:
                    difference=line['amount_minor']-row['expected_minor']
                    if difference:issues.append('amount_mismatch')
                if row['units']!=line['units']:issues.append('units_mismatch')
            result.append({**line,'issues':issues,'claims':claims,'difference_minor':difference,
                'usage_revision':row['revision'] if row else None,'expected_minor':row['expected_minor'] if row else None,
                'expected_currency':row['currency'] if row else None,'expected_units':row['units'] if row else None,
                'expected_channel':row['channel'] if row else None,'expected_external_ref':row['external_ref'] if row else None,
                'source_kind':row['kind'] if row else None,'source_attempt_id':row['attempt_id'] if row else None,
                'transport_receipt_ref':row['transport_receipt_ref'] if row else None})
        return dict(mode='current_operator_evidence',lines=result,issue_lines=sum(bool(x['issues']) for x in result),matched_lines=sum(not x['issues'] for x in result))

    def preview(self,tx,tid,body):
        existing=self._existing(tx,tid,body);replay=bool(existing and existing['fingerprint']==rules.fingerprint(body))
        current=self._current_mappings(tx,tid,existing['id']) if replay else None
        comparison=self._compare(tx,tid,body,existing['id'] if existing else None,current)
        owner=dict(tx.execute(select(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tid)).mappings().one())
        token=rules.fingerprint(dict(tenant_id=tid,owner=owner,invoice=body,comparison=comparison))
        return dict(preview_token=token,comparison=comparison,minor_unit_exponent=CURRENCIES[body['currency']],replay=replay)

    def commit(self,tx,tid,uid,body,token):
        existing=self._existing(tx,tid,body);fingerprint=rules.fingerprint(body)
        if existing:
            if existing['fingerprint']!=fingerprint:raise Conflict('CHANNEL_COST_REPLAY_CONFLICT')
            existing.pop('fingerprint');return existing,False
        if self.preview(tx,tid,body)['preview_token']!=token:raise Conflict('CHANNEL_COST_PREVIEW_STALE')
        row={k:body[k] for k in ('provider_ref','invoice_ref','currency','total_minor')}
        row.update(id=new_id(),tenant_id=tid,minor_unit_exponent=CURRENCIES[body['currency']],fingerprint=fingerprint,created_at=now(),created_by=uid)
        tx.execute(insert(invoices).values(**row))
        tx.execute(insert(lines),[dict(invoice_id=row['id'],**line) for line in body['lines']])
        tx.execute(insert(mappings),[dict(invoice_id=row['id'],line_ref=line['line_ref'],revision=1,usage_id=line['usage_id'],reason='initial operator mapping',recorded_at=row['created_at'],recorded_by=uid) for line in body['lines']])
        row.pop('fingerprint');return row,True

    def report(self,tx,tid,ident):
        row=self._row(tx,invoices,tid,ident);row.pop('fingerprint')
        body={k:row[k] for k in ('provider_ref','invoice_ref','currency','total_minor')}
        body['lines']=[{k:r[k] for k in ('line_ref','external_ref','channel','usage_id','units','amount_minor')} for r in tx.execute(select(lines).where(lines.c.invoice_id==ident).order_by(lines.c.line_ref)).mappings()]
        return {'invoice':row,'lines':body['lines'],'comparison':self._compare(tx,tid,body,ident,self._current_mappings(tx,tid,ident))}

    def map_line(self,tx,tid,uid,ident,body):
        self._row(tx,invoices,tid,ident)
        current=self._current_mappings(tx,tid,ident).get(body['line_ref'])
        if current is None:raise NotFound('CHANNEL_COST_RECORD_NOT_FOUND')
        if current['revision']!=body['revision']:raise Conflict('CHANNEL_COST_REVISION_CONFLICT')
        if body['usage_id'] is not None:self._row(tx,usage,tid,body['usage_id'])
        result=dict(invoice_id=ident,line_ref=body['line_ref'],revision=current['revision']+1,usage_id=body['usage_id'],reason=body['reason'],recorded_at=now(),recorded_by=uid)
        tx.execute(insert(mappings).values(**result));return {'mapping':result}

    def mapping_history(self,tx,tid,ident,line_ref,offset,limit):
        self._row(tx,invoices,tid,ident)
        records=[dict(r) for r in tx.execute(select(mappings).where(mappings.c.invoice_id==ident,mappings.c.line_ref==line_ref).order_by(mappings.c.revision).offset(offset).limit(limit+1)).mappings()]
        return {'history':records[:limit],'has_more':len(records)>limit}
