"""Bounded public upload input; ownership is explicit and never inferred from URLs."""
import base64
import hashlib
import json
import re
from app.domain.errors import Conflict, InvalidInput
from app.domain.media import MEDIA_MAX_BYTES, media_extension


def fields(body):
    if not isinstance(body,dict) or set(body)!={'site_id','tenant_id','request_key','base64'}:
        raise InvalidInput('MEDIA_SCOPE_AND_KEY_REQUIRED')
    for name,maximum in (('site_id',64),('tenant_id',64),('request_key',96)):
        if not isinstance(body[name],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,'+str(maximum)+'}',body[name]):
            raise InvalidInput('MEDIA_SCOPE_AND_KEY_REQUIRED')
    encoded=body['base64']
    if not isinstance(encoded,str) or len(encoded)>4*((MEDIA_MAX_BYTES+2)//3):
        raise InvalidInput('MEDIA_MAX_4_MB')
    try:data=base64.b64decode(encoded,validate=True)
    except (ValueError,TypeError):raise InvalidInput('MEDIA_INVALID') from None
    if not data or len(data)>MEDIA_MAX_BYTES:raise InvalidInput('MEDIA_MAX_4_MB')
    extension=media_extension(data)
    digest=hashlib.sha256(data).hexdigest()
    value={'site_id':body['site_id'],'tenant_id':body['tenant_id'],'sha256':digest,
           'size_bytes':len(data),'media_type':'video' if extension=='mp4' else 'image',
           'asset_name':digest+'.'+extension}
    fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return body['request_key'],value,fingerprint,data


def same_receipt(previous,fingerprint):
    if previous and previous['fingerprint']!=fingerprint:raise Conflict('MEDIA_IDEMPOTENCY_CONFLICT')


def same_asset(previous,value):
    if previous and any(previous[key]!=value[key] for key in ('asset_name','size_bytes','media_type')):
        raise Conflict('MEDIA_REGISTRATION_CONFLICT')


def draft_names(draft):
    """Limit discovery to actual media fields of the selected saved draft."""
    names=set()
    def visit(node):
        if isinstance(node,list):
            for child in node:
                visit(child)
        elif isinstance(node,dict):
            for key,value in node.items():
                if key in ('media','logo','logo_dark','favicon','cover') and isinstance(value,str):
                    if re.fullmatch(r'/media/[0-9a-f]{64}\.(png|jpg|webp|mp4)',value):
                        names.add(value[7:])
                elif isinstance(value,(list,dict)):
                    visit(value)
    visit(draft)
    return sorted(names)


def adoption_fingerprint(body):
    encoded=json.dumps(['adopt-v1',body],sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(encoded).hexdigest()
