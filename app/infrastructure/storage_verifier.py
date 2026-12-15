"""No mkdir, cleanup, naming guesses or scans. Inspect only a registered regular file."""
import hashlib
import os
from pathlib import Path
import re
import stat
from app.domain.media import MEDIA_MAX_BYTES
from app.infrastructure.registered_public_media import RegisteredPublicMedia


class StorageVerifier:
    def __init__(self, media, chat, exports):
        self.roots = {'public_media': Path(media).absolute(), 'chat_files': Path(chat).absolute(),
                      'audit_exports': Path(exports).absolute()}

    def check(self, category, row):
        key, size, digest = row['key'], row['size_bytes'], row['sha256']
        if not isinstance(size, int) or size <= 0 or not re.fullmatch('[a-f0-9]{64}', digest or ''):
            return 'invalid_record', None
        patterns = {'public_media': digest + r'\.(?:png|jpg|webp|mp4)',
                    'chat_files': r'[a-f0-9]{32}\.blob',
                    'audit_exports': re.escape(row['reference']) + r'\.[a-f0-9]{32}\.json'}
        if not re.fullmatch(patterns[category], key or '') or '/' in key or '\\' in key:
            return 'invalid_record', None
        root = self.roots[category]
        private = category != 'public_media'
        try:
            if os.name == 'nt':
                if private:
                    return 'unavailable', None
                for part in (*reversed(root.parents), root):
                    info = part.lstat()
                    if not stat.S_ISDIR(info.st_mode) or RegisteredPublicMedia._redirected(info):
                        return 'unavailable', None
                info = (root / key).lstat()
                if not stat.S_ISREG(info.st_mode) or RegisteredPublicMedia._redirected(info):
                    return 'unavailable', None
                with (root / key).open('rb') as stream:
                    if not os.path.samestat(info, os.fstat(stream.fileno())):
                        return 'unavailable', None
                    return self._compare(stream, size, digest, private)
            directory = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
            try:
                for part in root.parts[1:]:
                    if part in ('.', '..'):
                        return 'unavailable', None
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    os.close(directory)
                    directory = child
                info = os.fstat(directory)
                if private and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
                    return 'unavailable', None
                fd = os.open(key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                with os.fdopen(fd, 'rb') as stream:
                    return self._compare(stream, size, digest, private)
            finally:
                os.close(directory)
        except FileNotFoundError:
            return 'missing', None
        except (OSError, ValueError):
            return 'unavailable', None

    @staticmethod
    def _compare(stream, expected, digest, private):
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or (private and info.st_nlink != 1):
            return 'unavailable', None
        if info.st_size != expected:
            return 'size_mismatch', info.st_size
        # Bound I/O while the tenant lock protects against competing cleanup.
        if expected > MEDIA_MAX_BYTES:
            return 'size_only', expected
        data = stream.read(expected + 1)
        if len(data) != expected:
            return 'unavailable', None
        return ('verified' if hashlib.sha256(data).hexdigest() == digest else 'digest_mismatch'), expected
