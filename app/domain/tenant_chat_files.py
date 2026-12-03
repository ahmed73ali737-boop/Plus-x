from app.domain.errors import InvalidInput, Conflict

MAX_SIZE=2*1024*1024

def metadata(filename, media_type):
    types={'text/plain':'.txt','image/png':'.png','image/jpeg':'.jpg'}
    if (not isinstance(filename,str) or not 1<=len(filename)<=160 or filename!=filename.strip()
        or any(ord(c)<32 or c in '/\\\x7f' for c in filename) or filename.startswith('.')
        or media_type not in types or not filename.lower().endswith(types[media_type])):
        raise InvalidInput('CHAT_FILE_TYPE_OR_NAME_INVALID')
    return filename,media_type

def capacity(usage,size):
    count,used,message_count=usage
    if count>=1000 or used+size>100*1024*1024 or message_count>=5:
        raise Conflict('CHAT_FILE_QUOTA')
