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
