"""Integer-only, preview-only proration. Never creates a credit or charge."""
from datetime import datetime, timezone
from app.domain.tenant_billing import check
from app.domain.commercial_plans import CURRENCIES, MAX_SAFE_INTEGER


def policy(value):
    check(isinstance(value,dict) and set(value)=={'enabled','basis','rounding'},'PRORATION_POLICY_INVALID')
    check(type(value['enabled']) is bool and value['basis'] in ('seconds','days') and value['rounding'] in ('half_up','down'),'PRORATION_POLICY_INVALID')
    return dict(value)


def instant(value):
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        check(d.tzinfo is not None,'PRORATION_TIME_INVALID')
        return d.astimezone(timezone.utc)
    except (TypeError,ValueError,AttributeError,OverflowError):
        check(False,'PRORATION_TIME_INVALID')


def calculate(settings,old_price,new_price,start,end,at):
    settings=policy(settings)
    check(settings['enabled'],'PRORATION_PREVIEW_DISABLED')
    check(old_price['interval']==new_price['interval'],'PRORATION_INTERVAL_MISMATCH')
    currency=old_price['currency']
    check(currency==new_price['currency'] and currency in CURRENCIES,'PRORATION_CURRENCY_MISMATCH')
    for price in (old_price,new_price):
        check(type(price['amount_minor']) is int and 0<=price['amount_minor']<=MAX_SAFE_INTEGER,'PRORATION_AMOUNT_INVALID')
    begin,finish,point=map(instant,(start,end,at))
    check(begin<finish and begin<=point<=finish,'PRORATION_TIME_OUTSIDE_PERIOD')
    def micros(delta):return (delta.days*86400+delta.seconds)*1000000+delta.microseconds
    total,remaining=micros(finish-begin),micros(finish-point)
    if settings['basis']=='days':
        check(all(d.hour==d.minute==d.second==d.microsecond==0 for d in (begin,finish,point)),'PRORATION_DAYS_REQUIRE_UTC_MIDNIGHT')
        total//=86400000000;remaining//=86400000000
    def rounded(amount):
        n=amount*remaining
        return n//total if settings['rounding']=='down' else (2*n+total)//(2*total)
    credit,charge=rounded(old_price['amount_minor']),rounded(new_price['amount_minor'])
    return {'preview_only':True,'currency':currency,'minor_unit_exponent':CURRENCIES[currency],
            'rounding_scope':'each_component_before_difference','policy':settings,'period_start':begin.isoformat(),'period_end':finish.isoformat(),'effective_at':point.isoformat(),
            'remaining_units':remaining,'total_units':total,'unit':'days' if settings['basis']=='days' else 'microseconds',
            'old_price':dict(old_price),'new_price':dict(new_price),'unused_value_minor':credit,'replacement_value_minor':charge,
            'difference_minor':charge-credit,'proposed_charge_minor':max(charge-credit,0),'proposed_credit_minor':max(credit-charge,0),
            'discount_minor':0,'financial_effect':'none'}


def compare_saved(saved, current, invoice, published):
    """Compare published terms at the original instant, never reprice the receipt."""
    from app.domain.errors import DomainError

    result = {'published_version': published['version'] if published else None,
              'state': 'unavailable', 'reason': None, 'simulation': None, 'financial_effect': 'none'}
    original = saved.get('simulation') or {}
    if (not current or current.get('status') != 'active'
            or current.get('revision') != saved.get('source_subscription_revision')
            or not invoice or invoice.get('status') != 'settled'
            or invoice.get('id') != saved.get('source_invoice_id')):
        return {**result, 'state': 'source_changed'}
    if not published:
        return {**result, 'reason': 'PLAN_VERSION_NOT_FOUND'}
    try:
        if (any(instant(current[k]) != instant(original[k]) for k in ('period_start', 'period_end'))
                or any(invoice[k] != original['old_price'][k]
                       for k in ('amount_minor', 'currency', 'interval', 'minor_unit_exponent'))):
            return {**result, 'state': 'source_changed'}
        if published['version'] == saved.get('target_plan_version'):
            return {**result, 'state': 'same_inputs'}
        definition = published['definition']
        settings = definition.get('proration_preview')
        if not settings or not settings['enabled']:
            return {**result, 'reason': 'PRORATION_PREVIEW_DISABLED'}
        simulation = calculate(settings, original['old_price'], definition['price'],
                               original['period_start'], original['period_end'], original['effective_at'])
        return {**result, 'state': 'target_changed', 'simulation': simulation}
    except DomainError as error:
        return {**result, 'reason': error.code}
    except (KeyError, TypeError):
        # Incomplete legacy evidence cannot be reconstructed from today's data.
        return {**result, 'reason': 'PRORATION_EVIDENCE_INCOMPLETE'}


def settlement(delta, payments):
    """Signed trial ledger. Never combine alternatives or currencies."""
    check(type(delta) is int and abs(delta) <= MAX_SAFE_INTEGER and isinstance(payments, list)
          and len(payments) <= 24, 'PRORATION_TRIAL_INVALID')
    balance = delta
    entries = [dict(kind='difference', movement_minor=delta, remaining_minor=delta)]
    for value in payments:
        check(type(value) is int and 0 < value <= abs(balance), 'PRORATION_TRIAL_INVALID')
        move = -value if balance > 0 else value
        balance += move
        entries.append(dict(kind='settlement' if move < 0 else 'credit_used',
                            movement_minor=move, remaining_minor=balance))
    return dict(entries=entries, remaining_minor=balance, financial_effect='none')


def compensate(ledger):
    balance = ledger['remaining_minor']
    entries = []
    for entry in reversed(ledger['entries']):
        balance -= entry['movement_minor']
        entries.append(dict(kind='reverse_' + entry['kind'],
                            movement_minor=-entry['movement_minor'], remaining_minor=balance))
    check(balance == 0, 'PRORATION_TRIAL_INVALID')
    return dict(entries=entries, remaining_minor=0, financial_effect='none')


def verify_receipt(simulation, published):
    """A saved delta must still follow from its exact prices and policy before allocation."""
    from app.domain.price_validation import validate_price
    from app.domain.errors import DomainError
    import json
    try:
        old, new = simulation['old_price'], simulation['new_price']
        validate_price(old)
        validate_price(new)
        definition = published['definition']
        expected = calculate(definition['proration_preview'], old, definition['price'],
                             simulation['period_start'], simulation['period_end'], simulation['effective_at'])
        valid = json.dumps(expected, sort_keys=True) == json.dumps(simulation, sort_keys=True)
    except (KeyError, TypeError, ValueError, DomainError):
        valid = False
    check(valid, 'PRORATION_EVIDENCE_INCOMPLETE')
