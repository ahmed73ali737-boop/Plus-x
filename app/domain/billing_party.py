"""Declared subscriber data and least-privilege billing-view grants; no legal verification."""
import re
from app.domain.errors import Forbidden
from app.domain.tenant_billing import check

FIELDS = {'kind','legal_name','registration_number','tax_number','country','billing_address','contact_name','billing_email','phone'}


def value(body):
    check(isinstance(body,dict) and set(body)==FIELDS,'BILLING_PARTY_INVALID')
    check(body['kind'] in ('person','organization'),'BILLING_PARTY_KIND_INVALID')
    result={'kind':body['kind']}
    lengths={'legal_name':160,'registration_number':80,'tax_number':80,'country':2,'billing_address':500,'contact_name':160,'billing_email':254,'phone':40}
    for name,maximum in lengths.items():
        item=body[name]
        check(isinstance(item,str) and len(item)<=maximum and not any(ord(c)<32 or ord(c)==127 or 0xD800<=ord(c)<=0xDFFF for c in item),'BILLING_PARTY_FIELD_INVALID')
        result[name]=item.strip()
    check(bool(result['legal_name']),'BILLING_PARTY_NAME_REQUIRED')
    check(not result['country'] or re.fullmatch('[A-Z]{2}',result['country']) is not None,'BILLING_PARTY_COUNTRY_INVALID')
    check(not result['billing_email'] or re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',result['billing_email']) is not None,'BILLING_PARTY_EMAIL_INVALID')
    return result


def user_id(value):
    check(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',value) is not None,'BILLING_DELEGATE_INVALID')
    return value


def grant_effective(grant,ownership,member_stamp):
    return bool(grant and not grant.get('revoked_at') and member_stamp is not None
                and grant['member_stamp']==member_stamp
                and grant['owner_id']==ownership['user_id'] and grant['owner_revision']==ownership['revision'])


def require_viewer(allowed):
    check(allowed,'BILLING_VIEW_PERMISSION_REQUIRED',Forbidden)
