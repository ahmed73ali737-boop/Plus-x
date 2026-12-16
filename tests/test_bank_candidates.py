"""Owner-only advisory CSV alternatives never bypass register validation."""
import pytest
from test_tenant_billing import system, sandbox_case
from test_bank_trial import CSV
from app.domain.errors import DomainError
from app.domain.statement_suggestions import suggest
from app.domain.statement_profile import normalize

HEADER = CSV.splitlines()[0]+'\n'
AR = 'التاريخ;الحساب;العملة;المرجع;المبلغ;الرصيد;الحالة\n٠٢/١٢/٢٠٢٦;DEMO;KWD;REF1;٠٫٤٨٠;٠٫٤٨٠;BOOK'
PROFILE = dict(headers='ar',delimiter=';',decimal='٫',date_format='dmy')


def target(n=1):
    return dict(revision=n, fee_minor=20, booked_on='2026-12-02')


def request(content=CSV, count=1):
    return dict(content=content, items=[target(i+1) for i in range(count)], account='DEMO', days=0, max_group=2)


def trial(n, amount):
    return dict(net_minor=amount+20, minor_unit_exponent=3,
                inputs=dict(invoice_id=str(n),currency='KWD'), review_required=False)


def test_owner_csv_profiles_trial_scope_no_claim_and_replay(system):
    app,_,owner,other=system
    path,url,command=sandbox_case(system)
    assert owner.post(url,json=command).is_success
    before=owner.get(path).json()
    endpoint=url+'/bank-candidates'
    body=dict(request(AR),profile=PROFILE)
    assert other.post(endpoint,json=body).status_code in (403,404)
    result=owner.post(endpoint,json=body).json()
    assert result['total']==1 and result['review_required'] and not result['provider_verified']
    assert result['items'][0]['entries']==[dict(reference='REF1',ordinal=1)]
    assert not result['items'][0]['ambiguous']
    assert owner.get(url+'/bank-register').json()['items']==[]
    assert owner.post(endpoint,json=dict(body, days=32)).status_code==422
    assert owner.post(endpoint,json=dict(body, items=[target(2)])).status_code==409
    assert owner.post(endpoint,json=dict(body, profile=dict(PROFILE,delimiter=','))).status_code==422
    data=dict(account='DEMO',format='csv',items=[dict(reference='REF1', revision=1, fee_minor=20)],
              content=AR,profile=PROFILE)
    assert owner.post(url+'/bank-preview',json=data).json()['complete']
    saved=dict(statement=data,request_key='localized',revision=0)
    assert owner.post(url+'/bank-register',json=saved).is_success
    assert owner.post(url+'/bank-register',json=saved).json()['replayed']
    assert owner.post(url+'/bank-register',json=dict(saved,statement=dict(data,profile=None))).status_code==409
    assert owner.get(path).json()==before


def test_split_combined_and_overlapping_alternatives():
    split=HEADER+'2026-12-02,DEMO,KWD,A,0.200,0.200,BOOK\n2026-12-02,DEMO,KWD,B,0.280,0.480,BOOK\n'
    single={1:trial(1,480)}
    item=suggest(single,request(split))['items'][0]
    assert len(item['entries'])==2 and not item['ambiguous']
    assert suggest(single,dict(request(split),max_group=1))['unmatched']==[1]
    combined=suggest({1:trial(1,200),2:trial(2,280)},request(CSV,2))
    assert combined['items'][0]['revisions']==[1,2]
    extra=split+'2026-12-02,DEMO,KWD,C,0.480,0.960,BOOK\n'
    overlap=suggest(single,request(extra))
    assert overlap['total']==2 and all(i['ambiguous'] for i in overlap['items'])
    assert not suggest(single,request(split.replace(',B,',',a,')))['items']
    assert not suggest(single,request(CSV.replace('0.480,0.480,BOOK','0.480,0.000,PDNG')))['items']


def test_strict_amount_date_and_currency_boundaries():
    snapshots={1:trial(1,480)}
    late=request(CSV.replace('12-02','12-03'))
    assert suggest(snapshots,late)['total']==0 and suggest(snapshots,dict(late,days=1))['total']==1
    foreign=HEADER+'2026-12-02,DEMO,USD,REF1,0.48,0.48,BOOK'
    assert not suggest(snapshots,request(foreign))['items']
    excess=HEADER+''.join(f'2026-12-02,DEMO,KWD,R{i},1,{i},BOOK\n' for i in range(1,22))
    for bad in [dict(request(),account='OTHER'),request(excess),request(CSV.replace('0.480,BOOK','0.400,BOOK')),
                dict(request(),items=[dict(target(),booked_on='2026-02-29')])]:
        with pytest.raises(DomainError):
            suggest(snapshots,bad)
    for content in [AR.replace('٠٫٤٨٠','٠.٤٨٠'),AR.replace('٠٢/١٢','٣١/٠٢'),AR.replace('الحالة','الرقم')]:
        with pytest.raises(ValueError):
            normalize(content,PROFILE)
