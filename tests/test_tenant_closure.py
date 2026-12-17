from uuid import uuid4
from test_tenant_ownership import app, setup_space


def test_closure_blocks_resume_and_writes_preserves_recovery(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    payload={'revision':0,'retention_days':30}
    assert member.post(path+'/closure',json=payload).status_code==403
    first=owner.post(path+'/closure',json=payload)
    assert first.is_success,first.text
    closure=first.json()['closure']
    assert closure['closed_at'] and closure['retain_until'] and closure['revision']==1
    assert owner.post(path+'/closure',json=payload).json()==first.json()
    state=owner.get(path).json()['tenant']
    assert state['state']=='suspended'
    assert owner.post(path+'/lifecycle',json={'state':'active','revision':state['state_revision']}).status_code==409
    assert owner.post(path+'/invitations').status_code==403
    assert owner.get(path+'/audit').is_success
    assert owner.post(path+'/closure/reopen',json={'revision':1}).is_success
    assert owner.get(path).json()['closure']['closed_at'] is None
    state=owner.get(path).json()['tenant']
    assert state['state']=='suspended'
    assert owner.post(path+'/lifecycle',json={'state':'active','revision':state['state_revision']}).is_success
    assert owner.post(path+'/invitations').is_success


def test_retention_explicit_validated_and_hold_revision(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    for days in (None,True,0,-1,36501,'30'):
        assert owner.post(path+'/closure',json={'revision':0,'retention_days':days}).status_code==422
    result=owner.post(path+'/closure',json={'revision':0,'retention_days':1}).json()['closure']
    assert owner.put(path+'/closure/hold',json={'revision':1,'enabled':True}).is_success
    assert owner.put(path+'/closure/hold',json={'revision':1,'enabled':False}).status_code==409
    summary=owner.get(path+'/closure').json()['closure']
    assert summary['legal_hold'] is True and summary['revision']==2
    assert not summary['destruction_authorized']
    assert member.put(path+'/closure/hold',json={'revision':2,'enabled':False}).status_code==403


def test_retention_timeline_hash_and_legal_hold(app, monkeypatch):
    from app.application import tenant_closure
    owner,_,member,_,_,_,path,_=setup_space(app)
    endpoint = path+'/closure/retention-preview'
    assert member.get(endpoint).status_code == 403
    open_view = owner.get(endpoint).json()
    assert open_view['review']['remaining_days_ceiling'] is None
    assert 'TENANT_NOT_CLOSED' in open_view['blockers']
    clock = ['2028-02-28T12:00:00+00:00']
    monkeypatch.setattr(tenant_closure,'now',lambda:clock[0])
    assert owner.post(path+'/closure',json={'revision':0,'retention_days':2}).is_success
    start = owner.get(endpoint).json()
    assert start['review']['remaining_days_ceiling'] == 2
    clock[0]='2028-03-01T11:59:59.999999+00:00'
    near = owner.get(endpoint).json()
    assert near['review']['remaining_days_ceiling'] == 1
    assert near['preview_hash'] == start['preview_hash']
    assert 'RETENTION_PERIOD_NOT_ELAPSED' in near['blockers']
    clock[0]='2028-03-01T15:00:00+03:00'
    due = owner.get(endpoint).json()
    assert due['review']['remaining_days_ceiling'] == 0
    assert 'RETENTION_PERIOD_NOT_ELAPSED' not in due['blockers']
    assert due['preview_hash'] != near['preview_hash']
    assert owner.put(path+'/closure/hold',json={'revision':1,'enabled':True}).is_success
    held = owner.get(endpoint).json()
    assert held['preview_hash'] != due['preview_hash']
    assert 'LEGAL_HOLD_ACTIVE' in held['blockers']
    assert not held['destruction_authorized'] and not held['deletion_performed']
    assert held['inventory'] == due['inventory']
    assert set(held['review']['dispositions'].values()) == {'legal_hold'}
    assert due['review']['dispositions']['invoices'] == 'preserve_financial'
    assert due['review']['dispositions']['download_totals'] == 'awaiting_policy'
    assert near['review']['dispositions']['download_totals'] == 'retained'


def test_retention_inventory_counts_documents_without_cross_tenant_data(app):
    from sqlalchemy import insert
    from app.infrastructure.persistence.tenant_billing_tables import invoices, settlement_references
    from app.infrastructure.persistence.tenant_channel_cost_tables import invoices as costs, lines
    owner,oid,other,_,_,_,path,_=setup_space(app)
    tid = path.rsplit('/',1)[1]
    foreign = other.post('/api/account/tenants',json={'name':'Other','request_key':uuid4().hex}).json()['id']
    for tenant in [tid,foreign]:
        with app.state.engine.begin() as tx:
            for _ in range(1 if tenant==tid else 3):
                ident=uuid4().hex
                tx.execute(insert(invoices).values(id=ident,tenant_id=tenant,value={'private':'TEST_PRIVATE'}))
                tx.execute(insert(settlement_references).values(invoice_id=ident,reference='TEST_PRIVATE'+ident))
                tx.execute(insert(costs).values(id=ident,tenant_id=tenant,provider_ref='TEST_PRIVATE',invoice_ref=ident,
                    currency='USD',minor_unit_exponent=2,total_minor=1,fingerprint=ident,created_at='2028',created_by=oid))
                tx.execute(insert(lines).values(invoice_id=ident,line_ref='TEST_PRIVATE',external_ref=ident,channel='email',
                    units=1,amount_minor=1))
    response = owner.get(path+'/closure/retention-preview')
    assert response.is_success,response.text
    assert 'TEST_PRIVATE' not in response.text and foreign not in response.text
    data = response.json()
    rows = data['inventory']['categories']
    counts = {r['category']:r['records'] for r in rows}
    assert all(counts[k]==1 for k in ('invoices','settlement_references','channel_invoices','channel_lines'))
    assert counts['tax_drafts']==0
    assert len(counts) == len(rows)
    assert sum(counts.values()) == sum(data['review']['treatment_counts'].values())
    assert data['review']['nonempty_categories'] == sum(n>0 for n in counts.values())


def test_closed_extension_anchor_expiry_hold_and_replay(app,monkeypatch):
    from app.application import tenant_closure
    owner,_,member,_,other,_,path,_=setup_space(app)
    endpoint=path+'/closure'
    clock='2028-02-28T23:00:00+00:00'
    monkeypatch.setattr(tenant_closure,'now',lambda:clock)
    def forecast(days):
        return owner.get(endpoint,params={'retention_days':days}).json()['plan']
    for who in (member,other):
        assert who.get(endpoint+'?retention_days=10').status_code in (403,404)
    for invalid in ('0','-1','36501','x','1.5'):
        assert owner.get(endpoint+'?retention_days='+invalid).status_code==422
    preview=forecast(2)
    assert preview['estimated'] and preview['eligible'] and not preview['destruction_authorized']
    clock='2028-02-29T00:00:00+00:00'
    first=owner.post(endpoint,json=dict(revision=0,retention_days=2,plan_hash=preview['plan_hash'])).json()['closure']
    assert first['retain_until']=='2028-03-02T00:00:00+00:00'
    clock='2028-03-05T00:00:00+00:00'
    assert not forecast(5)['eligible'] and forecast(5)['minimum_days']==6
    assert owner.post(endpoint,json=dict(revision=1,retention_days=5)).status_code==409
    stale=forecast(8)
    assert owner.put(endpoint+'/hold',json=dict(revision=1,enabled=True)).is_success
    assert owner.post(endpoint,json=dict(revision=2,retention_days=8,plan_hash=stale['plan_hash'])).status_code==409
    live=forecast(8)
    assert not live['estimated'] and live['legal_hold'] and live['anchor_at']==first['closed_at']
    body=dict(revision=2,retention_days=8,plan_hash=live['plan_hash'])
    result=owner.post(endpoint,json=body).json()
    assert owner.post(endpoint,json=body).json()==result
    row=result['closure']
    assert row['closed_at']==first['closed_at'] and row['legal_hold'] and row['revision']==3
    assert row['retain_until']==live['proposed_until']=='2028-03-08T00:00:00+00:00'
    assert owner.get(path).json()['tenant']['state']=='suspended'
    extensions=[e for e in owner.get(path+'/audit').json()['events'] if e['action']=='tenant_closure_extend']
    assert len(extensions)==1
    assert extensions[0]['details']['previous_days']==2 and extensions[0]['details']['retention_days']==8
    assert not owner.get(endpoint+'/retention-preview').json()['destruction_authorized']
