"""Bounded plain-text FAQ drafts and explicit published snapshots."""
import re
from app.domain.errors import Conflict, fail


def request(body, operation, platform=False):
    expected={'revision','request_key'} | ({'items'} if operation=='save' else set())
    if set(body)!=expected or type(body.get('revision')) is not int or not 0<=body['revision']<2147483647:
        fail('FAQ_INVALID')
    if not isinstance(body['request_key'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,96}',body['request_key']):
        fail('FAQ_INVALID')
    if operation!='save': return None
    items=body['items']
    if not isinstance(items,list) or len(items)>100: fail('FAQ_LIMIT')
    result=[]; ids=set()
    for row in items:
        if not isinstance(row,dict) or set(row)!={'id','question','answer','category','audience'}: fail('FAQ_INVALID')
        ident=row['id']
        if not isinstance(ident,str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,47}',ident) or ident in ids: fail('FAQ_ID_INVALID')
        ids.add(ident)
        value={'id':ident}
        for field,maximum,required in [('question',300,True),('answer',5000,True),('category',80,False)]:
            text=row[field]
            if not isinstance(text,str) or len(text)>maximum or (required and not text.strip()) or '\x00' in text: fail('FAQ_TEXT_INVALID')
            value[field]=text.strip()
        if row['audience'] not in (('public',) if platform else ('members','public')): fail('FAQ_AUDIENCE_INVALID')
        value['audience']=row['audience'];result.append(value)
    return result


def same(actual,expected):
    if actual!=expected: fail('FAQ_CONFLICT',Conflict)


def query(q):
    if not isinstance(q,str) or len(q)>120: fail('FAQ_QUERY_INVALID')
    return q.strip().casefold()


def view(row):
    return dict(revision=row['revision'],draft=row['draft'],published=row['published'],
        published_revision=row['published_revision'],published_at=row['published_at']) if row else dict(
        revision=0,draft=[],published=[],published_revision=0,published_at=None)
