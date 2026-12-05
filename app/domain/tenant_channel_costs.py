"""Integer-only operator cost evidence; never a payment or a provider assertion."""
import hashlib,json,re
from app.domain.commercial_plans import CURRENCIES
from app.domain.errors import InvalidInput

MAX_AMOUNT=10**12

def invalid():raise InvalidInput('CHANNEL_COST_INPUT_INVALID')

def fields(body,required,optional=()):
    if not isinstance(body,dict) or not set(required)<=set(body) or set(body)-set(required)-set(optional):invalid()

def integer(value,minimum,maximum):
    if type(value) is not int or not minimum<=value<=maximum:invalid()
    return value

def reference(value,maximum=160):
    if not isinstance(value,str) or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,'+str(maximum-1)+'}',value) is None:invalid()
    return value

def currency(value):
    if not isinstance(value,str) or value not in CURRENCIES:invalid()
    return value

def rate(body):
    fields(body,('provider_ref','channel','currency','price_minor','per_units','expected_version'))
    reference(body['provider_ref'],64);currency(body['currency'])
    if body['channel'] not in ('email','sms','whatsapp'):invalid()
    integer(body['price_minor'],0,10**9);integer(body['per_units'],1,10**6);integer(body['expected_version'],0,2147483646)
    return dict(body)

def usage(body):
    fields(body,('kind','attempt_id','rate_id','units','external_ref'))
    if body['kind'] not in ('chat','event'):invalid()
    for key in ('attempt_id','rate_id'):reference(body[key],64)
    reference(body['external_ref']);integer(body['units'],1,10**6)
    return dict(body)

def correction(body):
    fields(body,('revision','units','reason'),('rate_id','external_ref'))
    integer(body['revision'],1,2147483646);integer(body['units'],1,10**6)
    if 'rate_id' in body:reference(body['rate_id'],64)
    if 'external_ref' in body:reference(body['external_ref'])
    reason(body['reason'])
    return {**body,'reason':body['reason'].strip()}

def reason(value):
    if not isinstance(value,str) or not 3<=len(value.strip())<=240 or any(ord(c)<32 or ord(c)==127 for c in value):invalid()
    try:value.encode('utf-8')
    except UnicodeError:invalid()

def mapping(body):
    fields(body,('line_ref','revision','usage_id','reason'))
    reference(body['line_ref']);integer(body['revision'],1,2147483646);reason(body['reason'])
    if body['usage_id'] is not None:reference(body['usage_id'],64)
    return {**body,'reason':body['reason'].strip()}

def estimate(units,price,bundle):
    value=(2*units*price+bundle)//(2*bundle)
    integer(value,0,MAX_AMOUNT)
    return value

def invoice(body):
    fields(body,('provider_ref','currency','invoice_ref','total_minor','lines'))
    reference(body['provider_ref'],64);reference(body['invoice_ref']);currency(body['currency'])
    integer(body['total_minor'],0,MAX_AMOUNT)
    lines=body['lines']
    if not isinstance(lines,list) or not 1<=len(lines)<=200:invalid()
    seen=set()
    for line in lines:
        fields(line,('line_ref','external_ref','channel','usage_id','units','amount_minor'))
        reference(line['line_ref']);reference(line['external_ref'])
        if line['channel'] not in ('email','sms','whatsapp'):invalid()
        if line['usage_id'] is not None:reference(line['usage_id'],64)
        integer(line['units'],1,10**6);integer(line['amount_minor'],0,MAX_AMOUNT)
        if line['line_ref'] in seen:invalid()
        seen.add(line['line_ref'])
    if sum(line['amount_minor'] for line in lines)!=body['total_minor']:invalid()
    return {**body,'lines':sorted(lines,key=lambda x:x['line_ref'])}

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
