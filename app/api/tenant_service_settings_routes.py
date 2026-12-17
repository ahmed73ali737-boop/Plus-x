from typing import Literal
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from app.application import tenant_service_settings, tax_drafts, tenant_decisions


Area = Literal['payment', 'proration', 'tax', 'retention', 'download', 'storage', 'retention_classes']


class DecisionCommand(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    revision: int = Field(ge=0, lt=2147483647)
    values: dict[str, str | int] | None


class LineTreatment(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    rate_bps: int = Field(ge=0, le=10000)
    exemption_ref: str | None = Field(default=None, max_length=48)


class CreditPart(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    line: int = Field(ge=1, le=100)
    gross_minor: int = Field(ge=1, le=9007199254740991)


class TaxInputs(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    jurisdiction: str = Field(pattern='^[A-Z]{2}(-[A-Z0-9]{1,8})?$')
    effective_on: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    currency: str
    amount_minor: int = Field(ge=0, le=9007199254740991)
    mode: Literal['exclusive', 'inclusive', 'exempt']
    rate_bps: int = Field(ge=0, le=10000)
    rounding: Literal['half_up', 'down']
    exemption_ref: str | None
    credit_parts: list[CreditPart] | None = Field(default=None, min_length=1, max_length=100)
    treatments: list[LineTreatment] | None = Field(default=None, min_length=2, max_length=100)
    line_amounts: list[int] | None = Field(default=None, min_length=2, max_length=100)


class TaxCorrection(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    source_revision: int = Field(ge=1, lt=2147483647)
    reason_code: Literal['input_error', 'rate_review', 'exemption_review', 'rounding_review']


class TaxDraftCommand(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    revision: int = Field(ge=0, lt=2147483647)
    inputs: TaxInputs
    correction: TaxCorrection | None = None
    invoice_id: str | None = Field(default=None, pattern='^[a-zA-Z0-9_-]{1,64}$')


class TaxSaveCommand(TaxDraftCommand):
    preview_digest: str | None = Field(default=None, pattern='^[a-f0-9]{64}$')


class TaxReviewCommand(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    opening_sequence: int | None = Field(default=None, ge=0, le=200)
    through_sequence: int | None = Field(default=None, ge=0, le=200)


class TaxCreditCommand(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,140}$')
    action: Literal['issue','reverse']
    sequence: int = Field(ge=0, le=200)
    reason: Literal['return','price_adjustment','correction']
    line: int | None = Field(default=None, ge=1, le=100)
    gross_minor: int | None = Field(default=None, ge=1, le=9007199254740991)
    source_sequence: int | None = Field(default=None, ge=1, le=200)


def install_tenant_service_settings_routes(app, engine, identify):
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}/service-settings')
    @router.get('')
    def detail(tenant_id: str, request: Request):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            return tenant_service_settings.detail(tx, user, tenant_id)
    @router.put('')
    def update(tenant_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tenant_service_settings.update(tx, user, tenant_id, body)

    @router.get('/tax-drafts')
    def tax_history(tenant_id: str, request: Request, before: int | None = Query(None, ge=1, le=2147483647)):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            return tax_drafts.history(tx, user, tenant_id, before)

    @router.post('/tax-drafts/preview')
    def preview_tax(tenant_id: str, body: TaxDraftCommand, request: Request):
        """Calculate without saving. Reuse the same command and digest to pin the preview."""
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tax_drafts.preview(tx, user, tenant_id, body.model_dump())

    @router.post('/tax-drafts')
    def simulate_tax(tenant_id: str, body: TaxSaveCommand, request: Request):
        """Save a simulation or a linked correction to an earlier tenant revision.

        Corrections preserve the currency and invoice reference. The response
        includes original amounts and signed deltas in minor units. No posting.
        """
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tax_drafts.save(tx, user, tenant_id, body.model_dump(exclude={'preview_digest'}),
                                   preview_digest=body.preview_digest)

    @router.post('/tax-drafts/{revision}/review')
    def review_tax(tenant_id: str, revision: int, body: TaxReviewCommand, request: Request):
        """Prepare an owner-only simulation snapshot and its UTF-8 SHA-256.
        Omit through_sequence for latest, use zero for the original before credits.
        Supply opening_sequence for a standalone movement window (opening, through] with decimal-string minor units.
        Embedded schedules and corrections preserve their independent draft branch.
        """
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tax_drafts.review(tx, user, tenant_id, revision, body.through_sequence, body.opening_sequence)

    @router.get('/tax-drafts/{revision}/credits')
    def credit_history(tenant_id: str, revision: int, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return tax_drafts.credit_history(tx, user, tenant_id, revision)

    @router.post('/tax-drafts/{revision}/credits')
    def credit_entry(tenant_id: str, revision: int, body: TaxCreditCommand, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tax_drafts.record_credit(tx, user, tenant_id, revision, body.model_dump())

    @router.get('/policies/{area}')
    def decision_history(tenant_id: str, area: Area, request: Request,
                         before: int | None = Query(None, ge=1, le=2147483647)):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return tenant_decisions.history(tx, user, tenant_id, area, before)

    @router.put('/policies/{area}')
    def decide(tenant_id: str, area: Area, body: DecisionCommand, request: Request):
        """Append an owner policy revision or disable it with null values.

        Tax accepts prefix and rounding, optionally with jurisdiction, currency,
        starts_on, ends_on (inclusive ISO dates) and treatments (one to 100 distinct
        comma-separated basis points or #exemption codes). Scoped drafts require
        a fresh preview digest. These simulations never issue legal documents.
        """
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tenant_decisions.save(tx, user, tenant_id, area, body.model_dump())
    app.include_router(router)
