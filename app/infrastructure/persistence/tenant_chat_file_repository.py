from sqlalchemy import select, insert, func
from app.infrastructure.persistence.tenant_chat_file_tables import files
from app.infrastructure.persistence.tenant_chat_tables import messages
from app.infrastructure.persistence.tenant_chat_moderation_repository import message_is_visible

class SqlTenantChatFiles:
    def message(self,tx,tid,rid,mid):
        return tx.execute(select(messages).where(messages.c.tenant_id==tid,messages.c.room_id==rid,
            messages.c.id==mid,message_is_visible())).mappings().first()

    def replay(self,tx,tid,rid,mid,uid,key):
        return tx.execute(select(files).where(files.c.tenant_id==tid,files.c.room_id==rid,files.c.message_id==mid,
            files.c.author_id==uid,files.c.request_key==key)).mappings().first()

    def usage(self,tx,tid,mid):
        total=tx.execute(select(func.count(),func.coalesce(func.sum(files.c.size),0)).where(files.c.tenant_id==tid)).one()
        count=tx.execute(select(func.count()).select_from(files).where(files.c.tenant_id==tid,files.c.message_id==mid)).scalar_one()
        return total[0],total[1],count

    def add(self,tx,row):
        tx.execute(insert(files).values(**row))

    def get(self,tx,tid,rid,ident):
        return tx.execute(select(files).where(files.c.tenant_id==tid,files.c.room_id==rid,files.c.id==ident,
            message_is_visible(files.c.tenant_id,files.c.message_id))).mappings().first()

    def list(self,tx,tid,rid,after,limit):
        return tx.execute(select(files).where(files.c.tenant_id==tid,files.c.room_id==rid,files.c.id>after,
            message_is_visible(files.c.tenant_id,files.c.message_id)).order_by(files.c.id).limit(limit)).mappings().all()

    def search(self,tx,tid,rid,query,after,limit):
        escaped=query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        return tx.execute(select(messages).where(messages.c.tenant_id==tid,messages.c.room_id==rid,messages.c.sequence>after,
            message_is_visible(),messages.c.body.contains(escaped,escape='\\')).order_by(messages.c.sequence).limit(limit)).mappings().all()
