"""Business-Transformer price validation adapted to local currency and error contracts."""
from app.domain.commercial_plans import CURRENCIES
from app.domain.tenant_billing import check


def validate_price(price):
    check(isinstance(price, dict) and {'amount_minor','currency','interval'} <= price.keys()
          and not price.keys() - {'amount_minor','currency','interval','minor_unit_exponent'},
          'PRICE_SHAPE')
    check(price['interval'] in ('month','year'), 'PRICE_INTERVAL')
    currency = price['currency']
    check(isinstance(currency, str) and currency in CURRENCIES, 'PRICE_CURRENCY')
    exponent = price.get('minor_unit_exponent', CURRENCIES[currency])
    check(type(exponent) is int and exponent == CURRENCIES[currency], 'PRICE_EXPONENT')
