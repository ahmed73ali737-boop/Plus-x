"""Versioned single-line simulations. No tax jurisdiction or rate is inferred."""
from datetime import date
import re

from app.domain.commercial_plans import CURRENCIES, MAX_SAFE_INTEGER
from app.domain.errors import Conflict, fail

FIELDS = {'jurisdiction', 'effective_on', 'currency', 'amount_minor', 'mode',
          'rate_bps', 'rounding', 'exemption_ref'}


def check(condition):
    if not condition:
        fail('TAX_DRAFT_INVALID')


def simulate(values):
    check(isinstance(values, dict) and set(values) == FIELDS)
    check(isinstance(values['jurisdiction'], str) and
          re.fullmatch('[A-Z]{2}(?:-[A-Z0-9]{1,8})?', values['jurisdiction']))
    try:
        effective = date.fromisoformat(values['effective_on'])
    except (TypeError, ValueError):
        fail('TAX_DRAFT_INVALID')
    check(effective.isoformat() == values['effective_on'])
    currency = values['currency']
    check(isinstance(currency, str) and currency in CURRENCIES)
    mode, ref = values['mode'], values['exemption_ref']
    check(mode in ('exclusive', 'inclusive', 'exempt'))
    rate, amount = values['rate_bps'], values['amount_minor']
    check(type(amount) is int and 0 <= amount <= MAX_SAFE_INTEGER)
    check(type(rate) is int and 0 <= rate <= 10000)
    if mode == 'exempt':
        check(rate == 0 and isinstance(ref, str) and re.fullmatch('[A-Za-z0-9_-]{1,48}', ref))
    else:
        check(ref is None)
    rounding = values['rounding']
    check(rounding in ('half_up', 'down'))
    denominator = 10000 + rate if mode == 'inclusive' else 10000
    tax, remainder = divmod(amount * rate, denominator)
    if rounding == 'half_up' and remainder * 2 >= denominator:
        tax += 1
    net = amount - tax if mode == 'inclusive' else amount
    check(net + tax <= MAX_SAFE_INTEGER)
    return dict(inputs=dict(values), net_minor=net, tax_minor=tax, gross_minor=net + tax,
                minor_unit_exponent=CURRENCIES[currency], algorithm='single-line-v1',
                financial_effect='none', preview_only=True)


def command(body):
    check(set(body) == {'request_key', 'revision', 'inputs', 'invoice_id'})
    ref = body['invoice_id']
    check(ref is None or isinstance(ref, str) and re.fullmatch('[a-zA-Z0-9_-]{1,64}', ref))
    check(type(body['revision']) is int and 0 <= body['revision'] < 2147483647)
    check(isinstance(body['request_key'], str) and re.fullmatch('[A-Za-z0-9_-]{1,140}', body['request_key']))
    return simulate(body['inputs'])


def source_invoice(invoice, inputs):
    require_current(invoice is not None and invoice['amount_minor'] == inputs['amount_minor']
                    and invoice['currency'] == inputs['currency'])
    return {k: invoice[k] for k in ('id', 'plan_code', 'plan_version', 'subscription_revision',
                                    'period_start', 'period_end', 'amount_minor', 'currency')}


def require_current(condition):
    if not condition:
        fail('TAX_DRAFT_CONFLICT', Conflict)
