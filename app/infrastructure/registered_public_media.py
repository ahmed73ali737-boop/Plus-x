"""Atomic immutable public media writes; existing content is never overwritten."""
import hashlib
import os
from pathlib import Path
import re
import stat
from uuid import uuid4
from app.domain.errors import Unavailable


class RegisteredPublicMedia:
    def __init__(self,root):
        self.root=Path(root).absolute()

    def write(self,name,data):
        if not isinstance(name,str) or not re.fullmatch(r'[a-f0-9]{64}\.(png|jpg|webp|mp4)',name):
            raise ValueError('MEDIA_NAME_INVALID')
        if hashlib.sha256(data).hexdigest()!=name.split('.')[0]:raise ValueError('MEDIA_CONTENT_MISMATCH')
        directory=None;temporary=None
        try:
            if os.name == "nt":
                return self._write_windows(name, data)
            # Pin each directory component. Final paths and any pre-existing
            # shared assets cannot redirect writes through symbolic links.
            directory=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
            for part in self.root.parts[1:]:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
                os.close(directory);directory=child
            try:
                self._existing(directory,name,data)
                return
            except FileNotFoundError:pass
            temporary='.upload-'+uuid4().hex
            fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=directory)
            with os.fdopen(fd,'wb') as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
            try:os.link(temporary,name,src_dir_fd=directory,dst_dir_fd=directory,follow_symlinks=False)
            except FileExistsError:self._existing(directory,name,data)
            os.unlink(temporary,dir_fd=directory);temporary=None
            os.fsync(directory)
        except (OSError,ValueError):
            raise Unavailable('MEDIA_STORAGE_UNAVAILABLE') from None
        finally:
            if directory is not None:
                if temporary:
                    try:os.unlink(temporary,dir_fd=directory)
                    except OSError:pass
                os.close(directory)

    @staticmethod
    def _existing(directory,name,data):
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=directory)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size!=len(data):raise ValueError('MEDIA_CONTENT_MISMATCH')
            if stream.read(len(data)+1)!=data:raise ValueError('MEDIA_CONTENT_MISMATCH')


    def _write_windows(self, name, data):
        # Only public, content-addressed files in an operator-owned media root.
        # Windows has no dir_fd support. Reject junctions as well as symlinks.
        for component in (*reversed(self.root.parents), self.root):
            info = component.lstat()
            if not stat.S_ISDIR(info.st_mode) or self._redirected(info):
                raise ValueError('MEDIA_DIRECTORY_INVALID')
        destination = self.root / name
        stage = self.root / ('.upload-' + uuid4().hex)
        with stage.open('xb') as stream:
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                stage.unlink()
                raise
        try:
            # Same-volume link publishes the complete file without overwrite.
            os.link(stage, destination)
        except FileExistsError:
            info = destination.lstat()
            if self._redirected(info) or not stat.S_ISREG(info.st_mode) or info.st_size != len(data):
                raise ValueError('MEDIA_CONTENT_MISMATCH')
            with destination.open('rb') as existing:
                if not os.path.samestat(info, os.fstat(existing.fileno())) or existing.read(len(data)+1) != data:
                    raise ValueError('MEDIA_CONTENT_MISMATCH')
        finally:
            stage.unlink()

    @staticmethod
    def _redirected(info):
        return bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
