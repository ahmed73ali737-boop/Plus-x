"""Private bounded POSIX storage. Abandoned writes count toward capacity, never auto-delete."""
import hashlib
import io
import os
import re
from uuid import uuid4
from PIL import Image
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts
from app.domain.tenant_chat_files import MAX_SIZE
from app.domain.errors import InvalidInput, Unavailable


def validate_payload(data, media_type):
    if not 0<len(data)<=MAX_SIZE:
        raise InvalidInput('CHAT_FILE_SIZE_INVALID')
    try:
        if media_type=='text/plain':
            text=data.decode('utf-8')
            if any(ord(c)<32 and c not in '\n\r\t' for c in text): raise ValueError()
        else:
            signature=b'\x89PNG\r\n\x1a\n' if media_type=='image/png' else b'\xff\xd8\xff'
            if not data.startswith(signature): raise ValueError()
            with Image.open(io.BytesIO(data), formats=('PNG', 'JPEG')) as im:
                if im.format != {'image/png':'PNG','image/jpeg':'JPEG'}[media_type] or im.width*im.height>16_000_000:
                    raise ValueError()
                im.verify()
    except (ValueError, OSError, KeyError, Image.DecompressionBombError) as exc:
        raise InvalidInput('CHAT_FILE_PAYLOAD_INVALID') from exc


class PrivateChatArtifacts(PrivateAuditArtifacts):
    def __init__(self,root):
        if os.name!='posix': raise Unavailable('CHAT_FILES_POSIX_REQUIRED')
        super().__init__(root)

    def _name(self,name):
        if not isinstance(name,str) or not re.fullmatch(r'[a-f0-9]{32}\.blob',name): raise ValueError('CHAT_STORAGE_KEY_INVALID')
        return name

    def write(self,data):
        import fcntl
        # Cross-process quota serialization includes orphan files from rolled-back requests.
        fcntl.flock(self.fd,fcntl.LOCK_EX)
        try:
            names=os.listdir(self.fd)
            if len(names)>=10000: raise Unavailable('CHAT_STORAGE_QUOTA')
            used=sum(os.stat(n,dir_fd=self.fd,follow_symlinks=False).st_size for n in names)
            if used+len(data)>1024*1024*1024: raise Unavailable('CHAT_STORAGE_QUOTA')
            self.check_capacity(len(data))
            name=uuid4().hex+'.blob'
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
            with os.fdopen(fd,'wb') as out:
                out.write(data);out.flush();os.fsync(out.fileno())
            os.fsync(self.fd)
            return name
        finally:
            fcntl.flock(self.fd,fcntl.LOCK_UN)

    def read(self,row):
        try:
            with self.open(row['storage_key'],row['size']) as source:
                data=source.read(MAX_SIZE+1)
            if len(data)!=row['size'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
                raise ValueError()
            return data
        except (OSError,ValueError) as exc:
            raise Unavailable('CHAT_FILE_UNAVAILABLE') from exc
