import hashlib
from app.application.ports import persistence
from app.application import tenant_usage
from app.application.tenant_chat import view
from app.domain import tenant_chat as chat, tenant_chat_files as rules
from app.domain.errors import NotFound
from app.domain.values import new_id, now

FIELDS='id message_id author_id filename media_type size created_at'

def authorized(tx,tenant,uid,rid):
    return chat.found(persistence.tenant_chat.room(tx,tenant['id'],rid,uid))

def upload(tx,tenant,uid,rid,mid,filename,media_type,key,data,artifacts):
    room=authorized(tx,tenant,uid,rid)
    store=persistence.tenant_chat_files
    message=store.message(tx,tenant['id'],rid,mid)
    if not message or message['author_id']!=uid: raise NotFound('CHAT_MESSAGE_NOT_FOUND')
    rules.metadata(filename,media_type)
    chat.key({'request_key':key})
    digest=hashlib.sha256(data).hexdigest()
    existing=store.replay(tx,tenant['id'],rid,mid,uid,key)
    if existing:
        chat.same((existing['filename'],existing['media_type'],existing['sha256']),(filename,media_type,digest))
        return view(existing,FIELDS)
    chat.writable(room)
    rules.capacity(store.usage(tx,tenant['id'],mid),len(data))
    ident=new_id()
    tenant_usage.record(tx,tenant['id'],'storage_bytes',ident,len(data))
    row=dict(id=ident,tenant_id=tenant['id'],room_id=rid,message_id=mid,author_id=uid,filename=filename,
        media_type=media_type,size=len(data),sha256=digest,request_key=key,created_at=now(),storage_key=artifacts.write(data))
    store.add(tx,row)
    return view(row,FIELDS)

def listing(tx,tenant,uid,rid,after,limit):
    authorized(tx,tenant,uid,rid)
    rows=persistence.tenant_chat_files.list(tx,tenant['id'],rid,after,limit+1)
    page=rows[:limit]
    return {'files':[view(r,FIELDS) for r in page],'has_more':len(rows)>limit,'next_cursor':page[-1]['id'] if page else after}

def download(tx,tenant,uid,rid,ident):
    authorized(tx,tenant,uid,rid)
    row=persistence.tenant_chat_files.get(tx,tenant['id'],rid,ident)
    if not row: raise NotFound('CHAT_FILE_NOT_FOUND')
    return row

def search(tx,tenant,uid,rid,query,after,limit):
    room=authorized(tx,tenant,uid,rid)
    chat.sequence(after,room['sequence'])
    query=chat.text(query,200)
    rows=persistence.tenant_chat_files.search(tx,tenant['id'],rid,query,after,limit+1)
    page=rows[:limit]
    return {'messages':[view(r,'id author_id sequence body created_at') for r in page],
        'has_more':len(rows)>limit,'next_cursor':page[-1]['sequence'] if page else after}
