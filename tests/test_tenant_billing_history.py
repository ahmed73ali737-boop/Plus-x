from test_tenant_billing import system,setup


def test_history_retains_originals_and_current_invoice_is_separate(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system,4150)
    original=owner.post(path+'/enroll',json=body).json()
    assert other.get(path+'/history').status_code==404
    assert admin.get(path+'/history').status_code==404
    assert owner.post(path+'/enroll',json=body).json()==original
    cancel={'request_key':'cancel','revision':1}
    assert owner.post(path+'/cancel',json=cancel).is_success
    result=owner.get(path+'/history').json()['items']
    assert len(result)==2
    item=next(x for x in result if x['receipt_key']=='enrollment')
    assert item['snapshot']['response']==original
    assert item['snapshot']['response']['invoice']['status']=='open'
    assert item['current_invoice']['status']=='void'


def test_history_pagination_and_validation(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    owner.post(path+'/enroll',json=body)
    owner.post(path+'/cancel',json={'request_key':'cancel','revision':1})
    first=owner.get(path+'/history',params={'limit':1}).json()
    assert len(first['items'])==1 and first['next_after']
    second=owner.get(path+'/history',params={'limit':1,'after':first['next_after']}).json()
    assert len(second['items'])==1 and second['next_after'] is None
    assert first['items'][0]['receipt_key']!=second['items'][0]['receipt_key']
    for limit in (0,101,-1):assert owner.get(path+'/history',params={'limit':limit}).status_code==409
    assert owner.get(path+'/history',params={'after':'x'*161}).status_code==409
    assert owner.get(path+'/history',params={'after':'bad\x00'}).status_code==409


def test_history_handles_preview_receipts_without_financial_snapshot(system):
    app,admin,owner,other=system
    tenant,path,body=setup(system)
    from app.application.ports import persistence
    with app.state.engine.begin() as tx:
        persistence.tenant_billing.add_receipt(tx,tenant,'preview-only',{'request':{'action':'proration_preview'},'response':{'preview':True}})
    item=owner.get(path+'/history').json()['items'][0]
    assert item['snapshot']['response']=={'preview':True} and item['current_invoice'] is None
