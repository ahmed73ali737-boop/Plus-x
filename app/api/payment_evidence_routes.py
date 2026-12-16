"""Independent owner and platform endpoints. Reject unknown fields and coercion."""
from typing import Literal
from fastapi import Query, Request, Path
from pydantic import BaseModel, ConfigDict, Field
from app.application import payment_evidence as service
from app.api.tenant_billing_routes import CSVProfile, SettlementPreview


class EvidenceFields(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    kind: Literal['payment', 'refund']
    invoice_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    reference: str = Field(pattern='^[A-Za-z0-9][A-Za-z0-9_./-]{0,139}$')
    amount_minor: int = Field(ge=1, le=9007199254740991)
    currency: str = Field(pattern='^[A-Z]{3}$')
    confirmed: bool = Field(strict=True)


class SubmitEvidence(EvidenceFields):
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')


class EvidenceStatement(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    profile: CSVProfile
    content: str = Field(min_length=1, max_length=262144)
    account: str = Field(pattern='^[a-zA-Z0-9_./-]{1,64}$')


class InvoiceStatement(EvidenceStatement):
    invoice_id: str = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    settlement: SettlementPreview | None = None


class PinnedStatement(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    source: EvidenceStatement
    digest: str = Field(pattern='^[a-f0-9]{64}$')


class AcceptEvidence(EvidenceFields):
    statement: PinnedStatement | None = None
    state: Literal['approved']
    reason: Literal['matched']


class DeclineEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    state: Literal['declined']
    reason: Literal['not_found', 'wrong_amount', 'wrong_invoice', 'duplicate', 'unverified']


class WithdrawEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


def install_evidence_routes(app, engine, identify):
    owner = '/api/account/tenants/{tenant_id}/billing/evidence'
    admin = '/api/admin/tenants/{tenant_id}/billing/evidence'

    def reader(platform):
        def load(tenant_id: str, request: Request, before: int | None = Query(None, ge=1, le=2147483647),
                 pending: bool = False, invoice: str | None = Query(None, pattern='^[A-Za-z0-9_-]{1,64}$')):
            with engine.begin() as tx:
                user, _ = identify(request, tx)
                return service.page(tx, user, tenant_id, before, pending, invoice, platform=platform)
        return load

    app.get(owner)(reader(False))
    app.get(admin)(reader(True))

    @app.post(owner)
    def submit_evidence(tenant_id: str, request: Request, body: SubmitEvidence):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return service.submit(tx, user, tenant_id, body.model_dump())

    @app.post(owner + '/{revision}/withdraw')
    def withdraw_evidence(tenant_id: str, request: Request, body: WithdrawEvidence,
                          revision: int = Path(ge=1, le=2147483647)):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return service.decide(tx, user, tenant_id, revision,
                                  dict(state='withdrawn', reason='owner'), platform=False)

    @app.post(admin + '/{revision}/compare')
    def compare_evidence(tenant_id: str, request: Request, body: EvidenceStatement,
                         revision: int = Path(ge=1, le=2147483647)):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return service.compare_evidence(tx, user, tenant_id, revision, body.model_dump())

    @app.post(admin + '/{revision}/review')
    def review_evidence(tenant_id: str, request: Request, body: AcceptEvidence | DeclineEvidence,
                        revision: int = Path(ge=1, le=2147483647)):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return service.decide(tx, user, tenant_id, revision, body.model_dump(), platform=True)

    def reconciliation(platform):
        def review_statement(tenant_id: str, request: Request, body: InvoiceStatement):
            with engine.begin() as tx:
                user, _ = identify(request, tx, True)
                return service.reconcile(tx, user, tenant_id, body.model_dump(), platform=platform)
        return review_statement

    app.post(owner + '/reconcile')(reconciliation(False))
    app.post(admin + '/reconcile')(reconciliation(True))
