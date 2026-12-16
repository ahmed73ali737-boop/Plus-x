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
