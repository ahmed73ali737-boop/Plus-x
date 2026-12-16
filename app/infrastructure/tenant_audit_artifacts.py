"""Private POSIX directory, exclusive files, no path or symlink following."""
import os
import re
import stat
from pathlib import Path
from app.domain.errors import Unavailable

_NAME = re.compile(r'[a-f0-9]{32}\.[a-f0-9]{32}\.(?:part|json)\Z')


class PrivateAuditArtifacts:
    def __init__(self, root, *, create=True):
        if os.name != 'posix': raise Unavailable('AUDIT_EXPORT_POSIX_REQUIRED')
        root = Path(root).absolute()
        # Walk by pinned descriptors, forbidding symlinks in every path component.
        fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in root.parts[1:]:
                if part in ('.','..'): raise ValueError('UNSAFE_EXPORT_DIRECTORY')
                if create:
                    try: os.mkdir(part, 0o700, dir_fd=fd)
                    except FileExistsError: pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd); fd = child
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError('EXPORT_DIRECTORY_MUST_BE_PRIVATE')
            self.fd = fd
        except BaseException:
            os.close(fd); raise

    def check_capacity(self, incoming=2 * 1024 * 1024):
        info = os.fstatvfs(self.fd)
        if info.f_bavail * info.f_frsize < 256 * 1024 * 1024 + incoming:
            raise Unavailable('AUDIT_EXPORT_STORAGE_LOW')

    def close(self):
        os.close(self.fd)

    def _name(self, name):
        if not isinstance(name,str) or not _NAME.fullmatch(name): raise ValueError('UNSAFE_EXPORT_ARTIFACT')
        return name

    def create(self, job):
        name = self._name(job['id']+'.'+job['lease_token']+'.part')
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        return name, os.fdopen(fd,'wb')

    def publish(self, name):
        final = self._name(name[:-5]+'.json')
        # Link is atomic and refuses overwrite; final pointer remains private until DB commit.
        os.link(name, final, src_dir_fd=self.fd, dst_dir_fd=self.fd, follow_symlinks=False)
        os.unlink(name, dir_fd=self.fd)
        os.fsync(self.fd)
        return final

    def open(self, name, expected_size):
        fd = os.open(self._name(name), os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self.fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != expected_size or info.st_nlink != 1:
            os.close(fd); raise ValueError('AUDIT_EXPORT_ARTIFACT_INVALID')
        return os.fdopen(fd,'rb')

    def cleanup(self, job):
        # Only after job TTL; preserves completed evidence and orphan attempts until then.
        prefix = job['id']+'.'
        for name in os.listdir(self.fd):
            if name.startswith(prefix) and _NAME.fullmatch(name): os.unlink(name,dir_fd=self.fd)
        os.fsync(self.fd)
