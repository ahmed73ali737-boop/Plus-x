"""Local accounting and separated review. Only disposable test tenants and manual receipts."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from test_payment_evidence import case, approval, invoice_extract
from test_tenant_billing import system
from test_tenant_service_settings import tax_case


def fixture(system):
    _, admin, owner, _ = system
    path, platform, proof = case(system)
    assert owner.post(path, json=proof).is_success
    assert admin.post(platform+'/1/review', json=approval(proof)).is_success
    statement = invoice_extract(proof)
    statement['settlement'] = dict(currency='KWD', fee_minor=50, payout_minor=1000)
    return path+'/settlements', platform+'/settlements', proof, statement


def request(action, data, revision, **fields):
    return dict(action=action, invoice_id=data['invoice_id'], request_key=uuid4().hex,
                confirmed=True, revision=revision, **fields)


def submit(owner, path, statement, **options):
    source = dict(statement=statement, **options)
    result = owner.post(path+'/preview', json=source)
    assert result.is_success, result.text
    preview = result.json()
    return request('submit', statement, preview['revision'], digest=preview['digest'], **source)


def test_separate_review_concurrent_replay_reversal_and_history(system):
    app, admin, owner, other = system
    path, platform, proof, data = fixture(system)
    url = path+'?invoice_id='+proof['invoice_id']
    assert other.get(url).status_code == 404
    assert owner.get(platform+'/inbox').status_code == 403
    assert not owner.get(url).json()['items']
    assert owner.post(path+'/preview',json={'statement':invoice_extract(proof)}).status_code==409
    command = submit(owner, path, data)
    for bad in [dict(revision=True), dict(confirmed=1), dict(unexpected='x')]:
        assert owner.post(path, json=dict(command, **bad)).status_code == 422
    assert owner.post(path,json=dict(command,confirmed=False)).status_code==409
    assert owner.post(path,json=dict(command,digest='0'*64)).status_code==409
    assert owner.post(path,json=command,headers={'X-CSRF':'bad'}).status_code == 403
    response = owner.post(path, json=command)
    assert response.is_success, response.text
    first=response.json()
    assert proof['reference'] not in response.text and 'alias' not in response.text
    assert owner.post(path, json=command).json() == first
    assert owner.post(path+'/preview',json={'statement':data}).status_code==409
    assert owner.post(path,json=dict(command,request_key='stale')).status_code==409
    assert owner.post(path,json=dict(command,digest='1'*64)).status_code==409
    pending = admin.get(platform+'/inbox')
    assert 'no-store' in pending.headers['cache-control'].split(', ')
    assert pending.json()['items'][0]['invoice_id']==data['invoice_id']
    accept = request('approve', data, 1, statement=data, statement_digest=first['receipt']['statement_digest'])
    assert owner.post(platform,json=accept).status_code==403
    assert admin.post(platform,json=dict(accept,statement=None)).status_code==409
    different = dict(data, content=data['content'].replace('1.050,3','1.050,5'))
    assert admin.post(platform,json=dict(accept,statement=different)).status_code==409
    with ThreadPoolExecutor(3) as pool:
        decisions = list(pool.map(lambda _:admin.post(platform,json=accept),range(3)))
    assert all(d.is_success and d.json()==decisions[0].json() for d in decisions), [d.text for d in decisions]
    assert admin.get(platform+'/inbox').json()['items']==[]
    assert len(owner.get(path+'/inbox?pending=false').json()['items'])==1
    app.state.engine.dispose()
    approved = owner.get(url).json()['active']
    assert approved['revision']==2 and approved['receipt']['payout_minor']==1000
    assert owner.post(path+'/preview',json={'statement':data}).status_code==409
    reverse = request('reverse',data,2,source_revision=2,reason='correction')
    assert owner.post(path,json=dict(reverse,source_revision=1)).status_code==409
    assert owner.post(path,json=reverse).is_success
    assert admin.post(platform,json=request('decline',data,3,reason='unverified')).is_success
    assert owner.get(url).json()['active']==approved
    again = request('reverse',data,4,source_revision=2,reason='refund')
    assert owner.post(path,json=again).is_success
    undo=request('approve',data,5,statement_digest=accept['statement_digest'])
    assert admin.post(platform,json=dict(undo,statement=data)).status_code==409
    undone=admin.post(platform,json=undo).json()
    assert undone['active_revision'] is None
    totals={}
    for event in (approved,undone):
        for journal in event['receipt']['journals']:
            assert sum(row['debit_minor'] for row in journal['lines'])==journal['total_minor']
            for row in journal['lines']:
                totals[row['account']]=totals.get(row['account'],0)+row['debit_minor']-row['credit_minor']
    assert totals and not any(totals.values())
    assert owner.post(path,json=command).json()==first
    for rev in [6,8,10]:
        assert owner.post(path,json=submit(owner,path,data)).is_success
        assert owner.post(path,json=request('withdraw',data,rev+1,reason='cancelled')).is_success
    page=owner.get(url).json()
    assert not page['active'] and not page['pending'] and page['next_before']==3
    assert [e['revision'] for e in owner.get(url+'&before=3').json()['items']]==[2,1]
    audit=owner.get(path.split('/billing/')[0]+'/audit?action=tenant_settlement_approve')
    assert 'tenant_settlement_approve' in audit.text and proof['reference'] not in audit.text


def test_tax_allocation_and_stale_credit_or_refund(system):
    _, admin, owner, _=system
    path, platform, proof, data=fixture(system)
    drafts=path.split('/billing/')[0]+'/service-settings/tax-drafts'
    draft=tax_case()
    draft['invoice_id']=proof['invoice_id']
    saved=owner.post(drafts,json=draft)
    assert saved.is_success,saved.text
    assert owner.post(drafts,json=dict(tax_case(),revision=1)).is_success
    assert owner.post(path+'/preview',json=dict(statement=data,draft_revision=2)).status_code==409
    initial=submit(owner,path,data,draft_revision=1)
    for n in [2,3]:
        refund=dict(proof,kind='refund',amount_minor=150,request_key=str(n),reference='refund-'+str(n))
        assert owner.post(path.removesuffix('/settlements'),json=refund).is_success
        assert owner.post(path,json=initial).status_code==409
        assert admin.post(platform.removesuffix('/settlements')+f'/{n}/review',json=approval(refund)).is_success
        data['content']+=f'2026-12-16,alias,KWD,refund-{n},-0.150,2.{850-150*(n-2)},BOOK\n'
    data['settlement']['payout_minor']=700
    assert owner.post(path+'/preview',json=dict(statement=data,draft_revision=1)).json()['detail']=='SETTLEMENT_CREDIT_GAP'
    url=drafts+'/1/credits'
    for i,amount in enumerate([200,100]):
        cmd=dict(request_key='credit'+str(i),action='issue',sequence=i,reason='return',line=1,gross_minor=amount)
        assert owner.post(url,json=cmd).is_success
    proposal=owner.post(path,json=submit(owner,path,data,draft_revision=1)).json()
    receipt=proposal['receipt']
    assert [(x['refund_revision'],x['credit_sequence'],x['amount_minor']) for x in receipt['tax']['allocations']]==[
        (2,1,150),(3,1,50),(3,2,100)]
    assert not receipt['tax']['issued_document']
    assert [j['kind'] for j in receipt['journals']]==['collection','refund','refund','transfer']
    reverse=dict(request_key='void',action='reverse',sequence=2,source_sequence=2,reason='correction')
    assert owner.post(url,json=reverse).is_success
    assert 'credits_changed' in owner.get(path+'?invoice_id='+data['invoice_id']).json()['alerts']
    approve=request('approve',data,1,statement=data,statement_digest=receipt['statement_digest'])
    assert admin.post(platform,json=approve).status_code==409
    assert owner.post(url,json=dict(cmd,sequence=3,request_key='replace')).is_success
    assert admin.post(platform,json=approve).status_code==409
    assert owner.post(path,json=request('withdraw',data,1,reason='cancelled')).is_success
    fresh=submit(owner,path,data,draft_revision=1)
    assert owner.post(path,json=fresh).is_success
    assert admin.post(platform,json=dict(approve,revision=3)).is_success
    assert not owner.get(path+'?invoice_id='+data['invoice_id']).json()['alerts']
