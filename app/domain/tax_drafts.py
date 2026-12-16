"""Versioned tax simulations. No tax jurisdiction or rate is inferred."""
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


def credit_schedule(snapshot, parts):
    # Allocate the original rounded tax cumulatively. Repeated partial returns
    # must consume exactly the full line tax when they exhaust the line.
    check(isinstance(parts, list) and 1 <= len(parts) <= 100)
    lines = snapshot.get('lines', [snapshot])
    used = [0] * len(lines)
    taxes = [0] * len(lines)
    items = []
    for part in parts:
        check(isinstance(part, dict) and set(part) == {'line','gross_minor'})
        number, amount = part['line'], part['gross_minor']
        check(type(number) is int and 1 <= number <= len(lines) and type(amount) is int and amount > 0)
        i = number - 1
        original = lines[i]['gross_minor']
        used[i] += amount
        check(used[i] <= original)
        tax, remainder = divmod(used[i] * lines[i]['tax_minor'], original)
        if snapshot['inputs']['rounding'] == 'half_up' and 2 * remainder >= original:
            tax += 1
        delta = tax - taxes[i]
        taxes[i] = tax
        items.append(dict(part, net_minor=amount-delta, tax_minor=delta,
                          line_remaining_minor=original-used[i]))
    remaining = []
    for i, line in enumerate(lines):
        gross = line['gross_minor'] - used[i]
        tax = line['tax_minor'] - taxes[i]
        remaining.append(dict(line=i+1, net_minor=gross-tax, tax_minor=tax, gross_minor=gross))
    return dict(items=items, remaining_lines=remaining,
                credited=dict(net_minor=sum(used)-sum(taxes), tax_minor=sum(taxes), gross_minor=sum(used)),
                remaining_gross_minor=snapshot['gross_minor']-sum(used),
                remaining_tax_minor=snapshot['tax_minor']-sum(taxes), financial_effect='none')


def command(body):
    check(set(body) - {'correction'} == {'request_key', 'revision', 'inputs', 'invoice_id'})
    ref = body['invoice_id']
    check(ref is None or isinstance(ref, str) and re.fullmatch('[a-zA-Z0-9_-]{1,64}', ref))
    check(type(body['revision']) is int and 0 <= body['revision'] < 2147483647)
    check(isinstance(body['request_key'], str) and re.fullmatch('[A-Za-z0-9_-]{1,140}', body['request_key']))
    link = body.get('correction')
    if link is not None:
        check(isinstance(link, dict) and set(link) == {'source_revision', 'reason_code'})
        check(type(link['source_revision']) is int and 1 <= link['source_revision'] < 2147483647)
        require_current(link['source_revision'] <= body['revision'])
        check(link['reason_code'] in ('input_error', 'rate_review', 'exemption_review', 'rounding_review'))
    values = dict(body['inputs'])
    credits = values.pop('credit_parts', None)
    amounts = values.pop('line_amounts', None)
    treatments = values.pop('treatments', None)
    if treatments is not None:
        check(isinstance(amounts, list) and isinstance(treatments, list) and len(treatments)==len(amounts)
              and values.get('mode') in ('inclusive','exclusive') and values.get('rate_bps') == 0)
    result = simulate(values)
    if amounts is not None:
        check(isinstance(amounts, list) and 2 <= len(amounts) <= 100 and
              all(type(v) is int and v > 0 for v in amounts) and sum(amounts) == values['amount_minor'])
        keys = ('net_minor', 'tax_minor', 'gross_minor')
        lines = []
        groups = {}
        for i, amount in enumerate(amounts):
            inputs = dict(values, amount_minor=amount)
            if treatments is not None:
                rule = treatments[i]
                check(isinstance(rule, dict) and set(rule)=={'rate_bps','exemption_ref'})
                inputs.update(rule)
                if rule['exemption_ref'] is not None:
                    inputs['mode'] = 'exempt'
            line = simulate(inputs)
            key = (inputs['mode'], inputs['rate_bps'], inputs['exemption_ref'])
            group = groups.setdefault(key, dict(mode=inputs['mode'], rate_bps=inputs['rate_bps'],
                                               exemption_ref=inputs['exemption_ref'], line_count=0,
                                               amount_minor=0, net_minor=0, tax_minor=0, gross_minor=0))
            group['line_count'] += 1
            group['amount_minor'] += amount
            for field in keys:
                group[field] += line[field]
            lines.append({k: line[k] for k in keys})
        totals = {k: sum(row[k] for row in lines) for k in keys}
        check(totals['gross_minor'] <= MAX_SAFE_INTEGER)
        for (mode, rate, ref), group in groups.items():
            grouped_tax = simulate(dict(values, amount_minor=group['amount_minor'], mode=mode,
                                        rate_bps=rate, exemption_ref=ref))['tax_minor']
            group['rounding_delta_minor'] = group['tax_minor'] - grouped_tax
        result.update(**totals, lines=lines, algorithm='line-rounding-v1',
                      treatment_totals=list(groups.values()),
                      rounding_delta_minor=sum(g['rounding_delta_minor'] for g in groups.values()))
        if treatments is not None:
            result['algorithm'] = 'mixed-lines-v1'
            result['inputs']['treatments'] = treatments
        result['inputs']['line_amounts'] = amounts
    if credits is not None:
        result['credit_schedule'] = credit_schedule(result, credits)
        result['inputs']['credit_parts'] = credits
    return result


def comparison(link, source, proposed):
    # Keep corrections flat. Never copy earlier corrections or settlement metadata.
    require_current(source is not None and source['revision'] == link['source_revision'])
    require_current(source.get('invoice') == proposed.get('invoice'))
    require_current(source['inputs']['currency'] == proposed['inputs']['currency']
                    and source['minor_unit_exponent'] == proposed['minor_unit_exponent'])
    changed = sorted(k for k in FIELDS | {'line_amounts','treatments','credit_parts'} if source['inputs'].get(k) != proposed['inputs'].get(k))
    check(bool(changed))
    keys = ('net_minor', 'tax_minor', 'gross_minor')
    return dict(source_revision=source['revision'], reason_code=link['reason_code'],
                changed_fields=changed, original={k: source[k] for k in keys},
                delta={k: proposed[k] - source[k] for k in keys})


def require_same_link(saved, link):
    prior = saved.get('correction')
    require_current(link == (None if prior is None else {
        'source_revision': prior['source_revision'], 'reason_code': prior['reason_code']}))


def source_invoice(invoice, inputs):
    require_current(invoice is not None and invoice['amount_minor'] == inputs['amount_minor']
                    and invoice['currency'] == inputs['currency'])
    return {k: invoice[k] for k in ('id', 'plan_code', 'plan_version', 'subscription_revision',
                                    'period_start', 'period_end', 'amount_minor', 'currency')}


def require_current(condition):
    if not condition:
        fail('TAX_DRAFT_CONFLICT', Conflict)
