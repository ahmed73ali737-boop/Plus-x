"""No operational accounts, bank files or payment provider."""
from test_tenant_billing import system, sandbox_case
from app.domain import bank_trial
from app.infrastructure.persistence.tables import audit
from sqlalchemy import select

MT=':20:T\n:25:DEMO\n:28C:1\n:60F:C261201KWD0,000\n:61:261202C0,480NTRFTEST//REF1\n:62F:C261202KWD0,480'
ENTRY='<Ntry><Sts>BOOK</Sts><CdtDbtInd>CRDT</CdtDbtInd><AcctSvcrRef>REF1</AcctSvcrRef><Amt Ccy="KWD">0.480</Amt></Ntry>'
XML='<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt><Stmt><Acct><Id><IBAN>DEMO</IBAN></Id></Acct>'+ENTRY+'</Stmt></BkToCstmrStmt></Document>'


def test_bank_match_bound_to_tenant_amount_and_distinct_references(system):
    app,_,owner,other=system
    path,url,command=sandbox_case(system)
    before=owner.get(path).json()
    item=owner.post(url,json=command).json()['item']
    row=dict(reference='REF1',revision=item['revision'],fee_minor=20)
    data=dict(items=[row],account='DEMO',format='mt940',content=MT)
    endpoint=url+'/bank-preview'
    assert other.post(endpoint,json=data).status_code in (403,404)
    assert owner.post(endpoint,json=dict(data,items=[row,row])).status_code==409
    for kind,content in [('mt940',MT),('camt053',XML)]:
        body=dict(data,format=kind,content=content)
        match=owner.post(endpoint,json=body).json()
        assert match['complete'] and match['financial_effect']=='none' and not match['provider_verified']
        assert not owner.post(endpoint,json=dict(body,account='OTHER')).json()['complete']
        assert not owner.post(endpoint,json=dict(body,items=[dict(row,fee_minor=19)])).json()['complete']
    for xml,reason in [(XML.replace(ENTRY,ENTRY*2),'duplicate_reference'),(XML.replace('BOOK','PDNG'),'noncredit_or_pending'),
                       (XML.replace('KWD','SAR'),'currency_mismatch'),(XML.replace('</Ntry>','<RvslInd>true</RvslInd></Ntry>'),'reversal_or_batch')]:
        answer=owner.post(endpoint,json=dict(data,format='camt053',content=xml)).json()
        assert answer['items'][0]['reason']==reason and not answer['complete']
    for kind,broken in [('mt940',MT[:-1]+'1'),('camt053','<invalid>'),('camt053','<!DOCTYPE x>'+XML)]:
        assert owner.post(endpoint,json=dict(data,format=kind,content=broken)).status_code==422
    second=owner.post(url,json=dict(command,request_key='alternative')).json()['item']
    assert owner.post(endpoint,json=dict(data,items=[row,dict(row,revision=second['revision'])])).status_code==422
    with app.state.engine.connect() as tx:
        records=tx.execute(select(audit.c.details).where(audit.c.action=='tenant_payment_statement_compared')).scalars().all()
        assert records and all('REF1' not in str(x) and 'DEMO' not in str(x) for x in records)
    assert owner.get(path).json()==before


def test_decimal_rendering_and_cross_invoice_collision():
    assert [bank_trial.amount_text(123,e) for e in (0,2,3)]==['123','1.23','0.123']
    def trial(i):
        return dict(inputs=dict(invoice_id=str(i),currency='KWD'),net_minor=500,minor_unit_exponent=3,review_required=False)
    result=bank_trial.compare({1:trial(1),2:trial(2)},dict(format='mt940',account='DEMO',content=MT,
        items=[dict(revision=n,reference='REF1',fee_minor=20) for n in (1,2)]))
    assert not result['complete'] and all(r['status']=='ambiguous' for r in result['items'])

CSV = ('date,account,currency,reference,amount,balance,status\n'
       '2026-12-01,DEMO,KWD,BEFORE,-1.000,0.000,BOOK\n'
       '2026-12-02,DEMO,KWD,REF1,0.480,0.480,BOOK\n')


def test_csv_scope_and_running_balance():
    import pytest
    from app.domain.errors import DomainError
    def compare(text):
        trial=dict(inputs=dict(invoice_id='one',currency='KWD'),net_minor=500,minor_unit_exponent=3,
                   review_required=False)
        return bank_trial.compare({1:trial},dict(format='csv',account='DEMO',content=text,
             items=[dict(revision=1,reference='REF1',fee_minor=20)]))
    assert compare(CSV)['complete']
    for invalid in [CSV.replace('0.480,BOOK','0.470,BOOK'), CSV.replace('0.480,0.480','0.4800,0.480'),
                    CSV.replace('DEMO','OTHER',1), CSV.replace('12-01','12-31'),
                    CSV.replace('balance','amount'), CSV.replace('-1.000','-1e0')]:
        with pytest.raises(DomainError):
            compare(invalid)
    assert not compare(CSV.replace('0.480,BOOK','0.000,PDNG'))['complete']
    assert not compare(CSV.replace('0.480,BOOK','0.480,RVSL'))['complete']


def test_register_replay_compensation_and_cross_format_collision(system):
    from concurrent.futures import ThreadPoolExecutor
    from app.infrastructure.persistence.tenant_billing_tables import bank_register, bank_claims
    app,_,owner,other=system
    path,url,command=sandbox_case(system)
    before=owner.get(path).json()
    item=owner.post(url,json=command).json()['item']
    row=dict(reference='REF1',revision=item['revision'],fee_minor=20)
    data=dict(items=[row],account='DEMO',format='csv',content=CSV)
    body=dict(request_key='save',revision=0,statement=data)
    register=url+'/bank-register'
    assert other.get(register).status_code in (403,404)
    assert other.post(register,json=body).status_code in (403,404)
    assert owner.post(register,json=dict(body,statement=dict(data,items=[dict(row,fee_minor=19)]))).status_code==409
    with ThreadPoolExecutor(2) as pool:
        responses=list(pool.map(lambda _:owner.post(register,json=body),range(2)))
    for r in responses:
        r.raise_for_status()
    assert sorted(r.json()['replayed'] for r in responses)==[False,True]
    assert responses[0].json()['item']==responses[1].json()['item']
    assert owner.post(register,json=dict(body,statement=dict(data,content=CSV+'\n'))).status_code==409
    assert owner.post(register,json=dict(body,revision=1,request_key='new',
        statement=dict(data,format='mt940',content=MT))).status_code==409
    assert owner.post(register,json=dict(body,revision=1,request_key='alt',
        statement=dict(data,content=CSV.replace('REF1','ALT'),items=[dict(row,reference='ALT')]))).status_code==409
    reversal=dict(request_key='reverse',revision=1,reversed_revision=1,reason='wrong_statement')
    reverse=register+'/reverse'
    assert owner.post(reverse,json=dict(reversal,revision=0)).status_code==409
    saved=owner.post(reverse,json=reversal).json()['item']
    forward=responses[0].json()['item']['journals'][0]
    assert forward['total_minor']==500 and forward['currency']=='KWD'
    assert saved['journals'][0]['lines']==[dict(account=r['account'],debit_minor=r['credit_minor'],
        credit_minor=r['debit_minor']) for r in forward['lines']]
    assert saved['items'][0]['payout_minor']==-480 and saved['items'][0]['fee_minor']==-20
    assert owner.post(reverse,json=reversal).json()['replayed']
    assert owner.post(reverse,json=dict(reversal,revision=2,request_key='again')).status_code==409
    assert owner.post(reverse,json=dict(reversal,revision=2,request_key='invalid',reversed_revision=2)).status_code==409
    assert owner.post(register,json=body).json()['replayed']
    assert not owner.get(register).json()['items'][1]['active']
    owner.post(register,json=dict(body,revision=2,request_key='new')).raise_for_status()
    assert owner.get(register).json()['items'][0]['active']
    assert [r['revision'] for r in owner.get(register+'?before=3').json()['items']]==[2,1]
    assert owner.get(path).json()==before
    with app.state.engine.connect() as tx:
        evidence=tx.execute(select(bank_register)).all()
        assert len(evidence)==3 and all(s not in str(evidence) for s in ('REF1','DEMO','BEFORE'))
        assert len(tx.execute(select(bank_claims)).all())==2
