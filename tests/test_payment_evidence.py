from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from app.domain.payment_evidence import statement
from test_tenant_billing import system, sandbox_case, setup


def case(system):
    base, _, command = sandbox_case(system)
    proof = {k:command[k] for k in ('invoice_id','amount_minor','currency','request_key')}
    return base+'/evidence', base.replace('/account/', '/admin/')+'/evidence', dict(
        proof, reference='manual-pay.01', kind='payment', confirmed=True)


def approval(body):
    return dict({k:v for k,v in body.items() if k != 'request_key'}, state='approved', reason='matched')


def test_submit_review_fences_and_replay(system):
    app, admin, owner, other = system
    path, platform, proof = case(system)
    review = platform+'/1/review'
    assert other.post(path,json=proof).status_code == other.get(path).status_code == 404
    assert owner.get(platform).status_code == 403
    assert owner.post(path,json=proof,headers={'X-CSRF':'bad'}).status_code == 403
    for invalid in (dict(amount_minor=True),dict(amount_minor=-1),dict(currency='kwd'),
                    dict(confirmed=1),dict(reference=' '),dict(state='approved')):
        assert owner.post(path,json=dict(proof,**invalid)).status_code == 422
    for invalid in (dict(confirmed=False),dict(kind='refund'),dict(currency='USD'),dict(amount_minor=100)):
        assert owner.post(path,json=dict(proof,**invalid)).status_code == 409
    assert owner.post(path,json=dict(proof,invoice_id='missing')).status_code == 404
    first = owner.post(path,json=proof)
    assert first.is_success,first.text
    assert first.json()['state']=='pending' and 'actor_id' not in first.text
    assert owner.post(path,json=proof).json()==first.json()
    assert owner.post(path,json=dict(proof,reference='another')).status_code==409
    assert owner.post(path,json=dict(proof,request_key='another')).status_code==409
    assert admin.get(platform+'?pending=true').json()['items']==[first.json()]
    assert owner.post(review,json=approval(proof)).status_code==403
    assert admin.post(review,json=dict(approval(proof),reference='wrong')).status_code==409
    direct=platform.removesuffix('/evidence')+'/invoices/'+proof['invoice_id']+'/reconcile'
    assert admin.post(direct,json=proof).json()['detail']=='EVIDENCE_PENDING'
    assert owner.get(path.removesuffix('/evidence')).json()['subscription']['status']=='pending'
    with ThreadPoolExecutor(3) as pool:
        results=list(pool.map(lambda _:admin.post(review,json=approval(proof)),range(3)))
    assert all(r.is_success and r.json()==results[0].json() for r in results),[r.text for r in results]
    app.state.engine.dispose()
    assert owner.post(path,json=proof).json()==results[0].json()
    assert owner.post(path+'/1/withdraw',json={}).status_code==409
    assert admin.get(platform+'?pending=true').json()['items']==[]
    assert owner.get(path.removesuffix('/evidence')).json()['subscription']['status']=='active'
    tenant=path.removesuffix('/billing/evidence')
    audit=owner.get(tenant+'/audit?action=tenant_evidence_approved')
    assert audit.is_success and 'tenant_evidence_approved' in audit.text and proof['reference'] not in audit.text
    notices=owner.get(tenant+'/notifications').json()['notifications']
    assert [r['kind'] for r in notices].count('billing_evidence_approved')==1


def test_partial_refunds_reserved_reference_and_rollback(system):
    _,admin,owner,_=system
    path,platform,proof=case(system)
    assert owner.post(path,json=proof).is_success
    assert admin.post(platform+'/1/review',json=approval(proof)).is_success
    snapshot=owner.get(path.removesuffix('/evidence')).json()
    bad=dict(proof,kind='refund',amount_minor=150,request_key='r0')
    assert owner.post(path,json=bad).is_success
    assert admin.post(platform+'/2/review',json=approval(bad)).json()['detail']=='PAYMENT_REFERENCE_ALREADY_USED'
    assert owner.get(path).json()['items'][0]['state']=='pending'
    reject=dict(state='declined',reason='duplicate')
    decline=admin.post(platform+'/2/review',json=reject)
    assert decline.json()['state']=='declined'
    assert admin.post(platform+'/2/review',json=reject).json()==decline.json()
    assert admin.post(platform+'/2/review',json=dict(reject,reason='unverified')).status_code==409
    for revision,amount in ((3,150),(4,900)):
        refund=dict(bad,amount_minor=amount,request_key=str(revision),reference='refund-'+str(revision))
        if revision==4:
            assert owner.post(path,json=dict(refund,amount_minor=901)).status_code==409
        assert owner.post(path,json=refund).is_success
        result=admin.post(platform+f'/{revision}/review',json=approval(refund))
        assert result.is_success,result.text
        assert result.json()['state']=='approved'
    assert owner.post(path,json=dict(bad,request_key='r4')).status_code==409
    view=owner.get(path).json()
    assert view['statement']==[dict(currency='KWD',invoices=1,gross_minor='1050',refunded_minor='1050',net_minor='0')]
    assert view['refunded_minor']=={proof['invoice_id']:1050}
    assert not view['provider_executed']
    assert owner.get(path.removesuffix('/evidence')).json()==snapshot


def test_withdraw_stable_pages_and_void(system):
    _,admin,owner,_=system
    path,platform,proof=case(system)
    for revision in range(1,22):
        body=dict(proof,request_key=str(revision))
        assert owner.post(path,json=body).is_success
        if revision<21:
            target=path+f'/{revision}/withdraw'
            withdrawn=owner.post(target,json={})
            assert withdrawn.json()['state']=='withdrawn'
            assert owner.post(target,json={}).json()==withdrawn.json()
    first=owner.get(path).json()
    assert len(first['items'])==20 and first['next_before']==2
    assert [r['revision'] for r in owner.get(path+'?before=2').json()['items']]==[1]
    assert not owner.get(path+'?invoice=unknown').json()['items']
    assert admin.get(platform+'?pending=true').json()['items'][0]['revision']==21
    assert owner.post(path.removesuffix('/evidence')+'/cancel',json=dict(request_key='cancel',revision=1)).is_success
    assert owner.get(path).json()['items'][0]['state']=='void'
    assert admin.post(platform+'/21/review',json=approval(proof)).status_code==409


def test_independent_reviewer_and_cross_tenant_reference(system):
    _,admin,owner,other=system
    tid,base,enroll=setup(system,700)
    direct='/api/admin/tenants/'
    tenants='/api/account/tenants'
    own=admin.post(tenants,json=dict(name='Independent',request_key=uuid4().hex)).json()['id']
    second=other.post(tenants,json=dict(name='Other',request_key=uuid4().hex)).json()['id']
    def enroll_at(client, key):
        return client.post(tenants+'/'+key+'/billing/enroll',json=enroll).json()['invoice']['id']
    one,two,self_id=enroll_at(owner,tid),enroll_at(other,second),enroll_at(admin,own)
    proof=dict(invoice_id=one,kind='payment',reference='manual-cross',request_key='test',
               currency='KWD',amount_minor=700,confirmed=True)
    self_proof=dict(proof,invoice_id=self_id)
    assert admin.post(tenants+'/'+own+'/billing/evidence',json=self_proof).is_success
    assert admin.post(direct+own+'/billing/evidence/1/review',json=approval(self_proof)).status_code==403
    assert owner.post(base+'/evidence',json=dict(proof,invoice_id=two)).status_code==404
    assert owner.post(base+'/evidence',json=proof).is_success
    assert admin.post(direct+tid+'/billing/evidence/1/review',json=approval(proof)).is_success
    refund=dict(proof,kind='refund',amount_minor=700,reference='refund-or-payment',request_key='second')
    assert owner.post(base+'/evidence',json=refund).is_success
    with ThreadPoolExecutor(2) as pool:
        a=pool.submit(admin.post,direct+tid+'/billing/evidence/2/review',json=approval(refund))
        b=pool.submit(admin.post,direct+second+'/billing/invoices/'+two+'/reconcile',json=refund)
    assert sorted([a.result().status_code,b.result().status_code])==[200,409]
    assert bool(owner.get(base+'/evidence').json()['refunded_minor'])==a.result().is_success


def test_currency_totals_are_exact_above_browser_safe_integer():
    invoices=[dict(id=str(i),status='settled',settlement='manual_platform_attestation',
                   currency=c,amount_minor=9007199254740991) for i,c in enumerate(['USD','KWD','USD'])]
    assert statement(invoices,{'0':2})==[
        dict(currency='KWD',invoices=1,gross_minor='9007199254740991',refunded_minor='0',net_minor='9007199254740991'),
        dict(currency='USD',invoices=2,gross_minor='18014398509481982',refunded_minor='2',net_minor='18014398509481980')]


def test_owner_transfer_blocks_stale_approval_and_delegate_read(system):
    from test_billing_party import member, grant
    _,admin,owner,other=system
    tid,base,body=setup(system,1050)
    tenant=base.removesuffix('/billing')
    target=member(owner,other,tid)
    assert grant(owner,tenant+'/billing-party',target).is_success
    invoice=owner.post(base+'/enroll',json=body).json()['invoice']
    proof=dict(invoice_id=invoice['id'],kind='payment',reference='transfer-01',confirmed=True,
               amount_minor=1050,currency='KWD',request_key='payment')
    path=base+'/evidence'
    assert owner.post(path,json=proof).is_success
    assert other.get(base).is_success
    assert other.get(path).status_code==403 and other.post(path+'/1/withdraw',json={}).status_code==403
    offer=owner.post(tenant+'/ownership-transfers',json=dict(target_user_id=target,request_key=uuid4().hex))
    assert offer.is_success,offer.text
    assert other.post(tenant+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept').is_success
    review=path.replace('/account/','/admin/')+'/1/review'
    assert admin.post(review,json=approval(proof)).json()['detail']=='EVIDENCE_OWNER_CHANGED'
    assert owner.get(path).status_code==403
    assert other.post(path+'/1/withdraw',json={}).is_success
    assert other.post(path,json=dict(proof,request_key='replaced')).is_success
    assert admin.post(review.replace('/1/','/2/'),json=approval(proof)).is_success


def test_suspended_tenant_rejects_both_payment_paths(system):
    _,admin,owner,_=system
    path,platform,proof=case(system)
    assert owner.post(path,json=proof).is_success
    tenant=path.removesuffix('/billing/evidence')
    state=owner.get(tenant).json()['tenant']
    assert owner.post(tenant+'/lifecycle',json=dict(state='suspended',revision=state['state_revision'])).is_success
    assert owner.post(path,json=proof).status_code==403
    assert admin.post(platform+'/1/review',json=approval(proof)).status_code==403
    direct=platform.removesuffix('/evidence')+'/invoices/'+proof['invoice_id']+'/reconcile'
    assert admin.post(direct,json=proof).status_code==403
    assert admin.get(platform).json()['items'][0]['state']=='pending'


def test_independent_statement_compare_pin_and_replay(system):
    _,admin,owner,other=system
    path,platform,proof=case(system)
    url=platform+'/1/compare'
    review=platform+'/1/review'
    owner.post(path,json=proof).raise_for_status()
    profile=dict(delimiter=';',decimal='٫',headers='ar',date_format='dmy')
    header='التاريخ;الحساب;العملة;المرجع;المبلغ;الرصيد;الحالة\n'
    credit='١٦/١٢/٢٠٢٦;alias;KWD;manual-pay.01;١٫٠٥٠;٤;BOOK\n'
    source=dict(profile=profile,account='alias',content=header+credit)
    for actor in (owner,other):
        assert actor.post(url,json=source).status_code==403
    assert admin.post(url,json=source,headers={'X-CSRF':'bad'}).status_code==403
    for broken in [header,header+credit*2,header+credit.replace('alias','wrong'),
                   header+credit.replace('١٫٠٥٠','١٫٠٥٠٠'),header+credit.replace('BOOK','bad'),
                   header+credit.replace(';١٫٠٥٠;', ';٠;')*201]:
        assert admin.post(url,json=dict(source,content=broken)).json()['detail']=='EVIDENCE_STATEMENT_INVALID'
    for text,reason in [(credit.replace('BOOK','PDNG'),'pending'),(credit.replace('BOOK','RVSL'),'reversed'),
                        (credit.replace('١٫٠٥٠','-١٫٠٥٠'),'wrong_amount'),
                        (credit.replace('manual-pay','other'),'not_found'),
                        (credit+credit.replace('BOOK','PDNG'),'duplicate')]:
        data=admin.post(url,json=dict(source,content=header+text)).json()
        assert data['outcome']==reason and 'digest' not in data
    result=admin.post(url,json=source).json()
    assert result['outcome']=='matched' and 'alias' not in str(result)
    assert owner.get(path).json()['items'][0]['state']=='pending'
    pin=dict(source=source,digest=result['digest'])
    request=dict(approval(proof),statement=pin)
    changed=dict(source,content=source['content'].replace('٤','٥'))
    assert admin.post(review,json=dict(request,statement=dict(pin,source=changed))).status_code==409
    first=admin.post(review,json=request)
    assert first.is_success and first.json()['decision']['booking']=='2026-12-16'
    assert first.json()==admin.post(review,json=request).json()
    assert admin.post(review,json=approval(proof)).status_code==409
    assert admin.post(url,json=source).status_code==409
    assert 'alias' not in owner.get(path).text
    audit=owner.get(path.removesuffix('/billing/evidence')+'/audit?action=tenant_evidence_compared')
    assert audit.is_success and 'tenant_evidence_compared' in audit.text and 'alias' not in audit.text


def invoice_extract(proof):
    return dict(invoice_id=proof['invoice_id'], account='alias',
                profile=dict(headers='en', delimiter=',', decimal='.', date_format='iso'),
                content='date,account,currency,reference,amount,balance,status\n'
                        '2026-12-16,alias,KWD,manual-pay.01,1.050,3,BOOK\n')


def test_invoice_review_is_scoped_read_only_and_resumable(system):
    app,admin,owner,other=system
    path,platform,proof=case(system)
    data=invoice_extract(proof)
    url=path+'/reconcile'
    assert owner.post(url,json=data).status_code==409
    assert owner.post(path,json=proof).is_success
    assert admin.post(platform+'/1/review',json=approval(proof)).is_success
    assert owner.post(url,json=data,headers={'X-CSRF':'bad'}).status_code==403
    assert other.post(url,json=data).status_code==404
    assert owner.post(platform+'/reconcile',json=data).status_code==403
    assert owner.post(url,json=dict(data,invoice_id='missing')).status_code==404
    for n in (2,3):
        refund=dict(proof,kind='refund',amount_minor=150,request_key=str(n),reference='refund-'+str(n))
        assert owner.post(path,json=refund).is_success
        result=owner.post(url,json=data).json()
        assert result['pending_evidence'] and not result['complete'] and len(result['lines'])==n-1
        assert admin.post(platform+f'/{n}/review',json=approval(refund)).is_success
        data['content']+=f'2026-12-16,alias,KWD,refund-{n},-0.150,2.{850-150*(n-2)},BOOK\n'
    before=owner.get(path).json()
    settlement=dict(currency='KWD',fee_minor=50,payout_minor=700)
    data.update(settlement=settlement)
    response=owner.post(url,json=data)
    assert response.is_success,response.text
    result=response.json()
    assert result['complete'] and result['net_minor']==750 and result['refunded_minor']==300
    assert result['settlement']['variance_minor']=='0'
    assert not result['provider_verified'] and result['financial_effect']=='none'
    assert 'refund-' not in response.text and proof['reference'] not in response.text
    app.state.engine.dispose()
    assert admin.post(platform+'/reconcile',json=data).json()==result
    for bad in [dict(fee_minor=-1),dict(payout_minor=True)]:
        assert owner.post(url,json=dict(data,settlement=dict(settlement,**bad))).status_code==422
    assert owner.post(url,json=dict(data,settlement=dict(settlement,currency='USD'))).status_code==422
    mismatch=owner.post(url,json=dict(data,settlement=dict(settlement,payout_minor=690))).json()
    assert mismatch['settlement']['variance_minor']=='-10' and not mismatch['complete']
    assert mismatch['digest']!=result['digest']
    assert owner.get(path).json()==before
    activity=owner.get(path.removesuffix('/billing/evidence')+'/audit?action=tenant_invoice_statement_reviewed')
    assert 'tenant_invoice_statement_reviewed' in activity.text and proof['reference'] not in activity.text


def test_invoice_review_distinguishes_exceptions(system):
    _,admin,owner,_=system
    path,platform,proof=case(system)
    assert owner.post(path,json=proof).is_success
    assert admin.post(platform+'/1/review',json=approval(proof)).is_success
    data=invoice_extract(proof)
    url=path+'/reconcile'
    for old,new,expected in [('BOOK','PDNG','pending'),('BOOK','RVSL','reversed'),
                             ('1.050','-1.050','wrong_amount'),('manual-pay.01','other','not_found'),
                             ('KWD,manual-pay.01,1.050','USD,manual-pay.01,1.05','wrong_currency')]:
        result=owner.post(url,json=dict(data,content=data['content'].replace(old,new))).json()
        assert not result['complete'] and result['lines'][0]['outcome']==expected
    for ref in ['manual-pay.01','other']:
        text=data['content']+f'2026-12-16,alias,KWD,{ref},-1.050,1.950,BOOK\n'
        result=owner.post(url,json=dict(data,content=text)).json()
        assert not result['complete'] and result['extra_rows']==int(ref=='other')
        assert result['lines'][0]['outcome']==('matched' if ref=='other' else 'duplicate')
        assert owner.post(url,json=dict(data,content=text.replace('1.950','1.951'))).status_code==422
