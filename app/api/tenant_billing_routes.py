from typing import Literal
from fastapi import Request, Query
from pydantic import BaseModel, ConfigDict, Field
from app.application import payment_trials
from app.application import tenant_billing
from app.application.ports import persistence
from app.domain.accounts import require_platform


class PaymentTrial(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    invoice_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    currency: str = Field(pattern='^[A-Z]{3}$')
    amount_minor: int = Field(ge=1, le=9007199254740991)
    scenario: Literal['paid', 'failed', 'retry', 'reordered', 'refund', 'mismatch',
             'split_refund', 'excess_refund', 'early_refund', 'double_capture', 'statement_short', 'statement_duplicate', 'refund_retry', 'currency_mismatch',
             'dispute', 'dispute_won']
    refund_minor: int = Field(default=0, ge=0, le=9007199254740991)


class TrialRow(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    reference: str = Field(pattern='^[A-Za-z0-9_.-]{1,80}$')
    event_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    invoice_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    checkout_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    currency: str = Field(pattern='^[A-Z]{3}$')
    amount_minor: int = Field(ge=-9007199254740991, le=9007199254740991)


class SettlementPreview(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    fee_minor: int = Field(ge=0, le=9007199254740991)
    payout_minor: int = Field(ge=-9007199254740991, le=9007199254740991)
    currency: str = Field(pattern='^[A-Z]{3}$')


class TrialStatement(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    revision: int = Field(ge=1, le=2147483646)
    settlement: SettlementPreview | None = None
    rows: list[TrialRow] = Field(min_length=1, max_length=100)


class BankTarget(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    revision: int = Field(ge=1, le=2147483647)
    reference: str = Field(pattern='^[a-zA-Z0-9_.-]{1,64}$')
    fee_minor: int = Field(ge=0, le=9007199254740991)


class CSVProfile(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    delimiter: Literal[',',';','\t','،']
    decimal: Literal['.',',','٫']
    date_format: Literal['iso','dmy','mdy']
    headers: Literal['en','ar']


class BankTrial(BaseModel):
    profile: CSVProfile | None = None
    model_config = ConfigDict(extra='forbid', strict=True)
    account: str = Field(pattern='^[a-zA-Z0-9_./-]{1,64}$')
    format: Literal['camt053','mt940','csv']
    content: str = Field(min_length=1, max_length=262144)
    items: list[BankTarget] = Field(min_length=1, max_length=50)


class CandidateTarget(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    revision: int = Field(ge=1, le=2147483647)
    booked_on: str = Field(pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    fee_minor: int = Field(ge=0, le=9007199254740991)


class CandidateRequest(BaseModel):
    profile: CSVProfile | None = None
    model_config = ConfigDict(extra='forbid', strict=True)
    account: str = Field(pattern='^[a-zA-Z0-9_./-]{1,64}$')
    content: str = Field(min_length=1, max_length=262144)
    items: list[CandidateTarget] = Field(min_length=1, max_length=8)
    days: int = Field(ge=0, le=31)
    max_group: int = Field(ge=1, le=2)


class BankRegisterCommand(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    revision: int = Field(ge=0, lt=2147483647)


class RegisterMatch(BankRegisterCommand):
    statement: BankTrial


class ReverseMatch(BankRegisterCommand):
    reversed_revision: int = Field(ge=1, lt=2147483647)
    reason: Literal['wrong_statement', 'fee_correction', 'duplicate_review']


class ProrationTrialPreview(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    preview_key: str = Field(min_length=1, max_length=122)
    action: Literal['simulate', 'reverse']
    settlements: list[int] = Field(default_factory=list, max_length=24)
    original_revision: int | None = Field(default=None, ge=1, le=2147483647)
    reason: Literal['wrong_choice', 'new_terms', 'test_complete'] | None = None


class ProrationReview(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    preview_key: str = Field(min_length=1, max_length=122)
    revision: int = Field(ge=1, le=2147483647)
    reversal_revision: int | None = Field(default=None, ge=1, le=2147483647)
    include_allocation: bool = False
    accounts: dict[str,str] = Field(default_factory=dict, max_length=7)
    content: str | None = Field(default=None, min_length=1, max_length=65536)


class ProrationTrial(ProrationTrialPreview):
    preview_digest: str | None = Field(default=None, pattern='^[a-f0-9]{64}$')


def install_tenant_billing_routes(app,engine,identify):
    from app.api.payment_evidence_routes import install_evidence_routes
    install_evidence_routes(app, engine, identify)
    @app.get('/api/account/tenants/{tenant_id}/billing')
    def status(tenant_id:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_billing.status(tx,user,tenant_id)

    @app.get('/api/account/tenants/{tenant_id}/billing/history')
    def history(tenant_id:str,request:Request,after:str='',limit:int=25):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_billing.history(tx,user,tenant_id,after,limit)

    @app.post('/api/account/tenants/{tenant_id}/billing/preview/proration')
    def preview_proration(tenant_id:str,body:dict,request:Request):
        from app.application.proration_preview import preview
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return preview(tx,user,tenant_id,body)

    @app.get('/api/account/tenants/{tenant_id}/billing/proration-trials')
    def proration_history(tenant_id: str, request: Request, before: int | None = Query(None, ge=1, le=2147483647)):
        from app.application import proration_trials
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return proration_trials.history(tx, user, tenant_id, before)

    @app.post('/api/account/tenants/{tenant_id}/billing/proration-trials/review')
    def proration_review(tenant_id: str, request: Request, body: ProrationReview):
        from app.application import proration_trials
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return proration_trials.review(tx,user,tenant_id,body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/proration-trials/preview')
    def preview_trial(tenant_id: str, body: ProrationTrialPreview, request: Request):
        """Quote settlement or compensation. Pass digest as preview_digest when recording."""
        from app.application import proration_trials
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return proration_trials.record(tx, user, tenant_id, body.model_dump(), preview_only=True)

    @app.post('/api/account/tenants/{tenant_id}/billing/proration-trials')
    def proration_trial(tenant_id: str, body: ProrationTrial, request: Request):
        """Simulate or reverse a saved difference. No settlement or contract mutation."""
        from app.application import proration_trials
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return proration_trials.record(tx, user, tenant_id, body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/preview/change')
    def preview_change(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_billing.preview_change(tx,user,tenant_id,body)

    @app.get('/api/account/tenants/{tenant_id}/billing/payment-trials')
    def trial_history(tenant_id: str, request: Request, before: int | None = Query(None, ge=1, le=2147483647),
                      invoice_id: str | None = Query(None, pattern='^[A-Za-z0-9_-]{1,64}$'),
                      review_only: bool = False):
        """Owner-only history of synthetic trials, newest first."""
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return payment_trials.history(tx, user, tenant_id, before, invoice_id, review_only)

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials')
    def payment_trial(tenant_id: str, body: PaymentTrial, request: Request):
        """Run an isolated scenario against an open invoice. Never posts a payment or refund."""
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.run(tx, user, tenant_id, body.model_dump())

    @app.get('/api/account/tenants/{tenant_id}/billing/payment-trials/bank-register')
    def bank_register(tenant_id: str, request: Request, before: int | None = Query(None, ge=1, le=2147483647)):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return payment_trials.bank_history(tx, user, tenant_id, before)

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials/bank-register')
    def register_match(tenant_id: str, body: RegisterMatch, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.record_bank(tx, user, tenant_id, body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials/bank-register/reverse')
    def reverse_match(tenant_id: str, body: ReverseMatch, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.record_bank(tx, user, tenant_id, body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials/bank-candidates')
    def bank_candidates(tenant_id: str, body: CandidateRequest, request: Request):
        # Suggestions never change the register.
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.suggest_bank(tx, user, tenant_id, body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials/bank-preview')
    def bank_preview(tenant_id: str, body: BankTrial, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.compare_bank(tx, user, tenant_id, body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/payment-trials/compare')
    def compare_statement(tenant_id: str, body: TrialStatement, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return payment_trials.compare_statement(tx, user, tenant_id, **body.model_dump())

    @app.post('/api/account/tenants/{tenant_id}/billing/{action}')
    def mutate(tenant_id:str,action:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_billing.mutate(tx,user,tenant_id,action,body)

    @app.get('/api/admin/tenants/{tenant_id}/billing')
    def admin_status(tenant_id:str,request:Request):
        with engine.connect() as tx:
            actor,_=identify(request,tx)
            require_platform(actor)
            from app.domain.errors import NotFound
            tenant=persistence.tenants.lock_owner(tx,tenant_id)
            tenant_billing.rules.check(tenant is not None,'TENANT_NOT_FOUND',NotFound)
            return tenant_billing.summary(tx,tenant_id,tenant)

    @app.post('/api/admin/tenants/{tenant_id}/billing/invoices/{invoice_id}/reconcile')
    def reconcile(tenant_id:str,invoice_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            actor,_=identify(request,tx,True)
            return tenant_billing.reconcile(tx,actor,tenant_id,invoice_id,body)
