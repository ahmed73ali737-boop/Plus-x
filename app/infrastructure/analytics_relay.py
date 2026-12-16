"""Optional offline exchange of opaque references and exact acceptance receipts."""
import hashlib
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts


def _matches(folder, name, expected):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder.fd)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == len(expected)
                and info.st_uid == os.getuid() and not info.st_mode & 0o077
                and stream.read(len(expected)+1) == expected)


class AnalyticsRelay:
    def __init__(self, routes):
        self.routes = routes

    @classmethod
    def configured(cls):
        raw = os.getenv('PX_ANALYTICS_LOCAL_ROUTES')
        if not raw:
            return None
        try:
            rows = json.loads(raw)
            if not isinstance(rows, list) or not 1 <= len(rows) <= 1000 or os.name != 'posix':
                raise ValueError()
            routes = {}
            for row in rows:
                if (not isinstance(row, dict) or set(row) != {'site_id','owner_id','directory'}
                        or not all(isinstance(v,str) and v for v in row.values())):
                    raise ValueError()
                key = row['site_id'], row['owner_id']
                path = Path(row['directory'])
                if (key in routes or path in routes.values() or not path.is_absolute()
                        or '..' in path.parts or '\x00' in str(path) or path == path.parent):
                    raise ValueError()
                routes[key] = path
            return cls(routes)
        except (TypeError, ValueError):
            raise RuntimeError('INVALID_ANALYTICS_LOCAL_ROUTES') from None

    def deliver(self, payload, *, idempotency_key):
        path = self.routes.get((payload['site_id'], payload['owner_id']))
        if (not path or not path.is_dir() or payload['kind'] != 'rule_trigger_v1'
                or idempotency_key != 'metrics:' + payload['event_id']):
            return False
        request = json.dumps(dict(kind=payload['kind'],key=idempotency_key)).encode() + b'\n'
        digest = hashlib.sha256(request).hexdigest()
        name = digest + '.request'
        folder = PrivateAuditArtifacts(path)
        try:
            try:
                if not _matches(folder, name, request):
                    return False
            except FileNotFoundError:
                # A receipt without its original request cannot prove a new publication.
                try:
                    os.stat(digest+'.ack', dir_fd=folder.fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    return False
                folder.check_capacity(len(request))
                temp, stream = folder.create(dict(id=digest[:32], lease_token=uuid4().hex))
                try:
                    with stream:
                        stream.write(request)
                        stream.flush()
                        os.fsync(stream.fileno())
                    try:
                        os.link(temp, name, src_dir_fd=folder.fd, dst_dir_fd=folder.fd, follow_symlinks=False)
                    except FileExistsError:
                        pass
                finally:
                    os.unlink(temp, dir_fd=folder.fd)
                    os.fsync(folder.fd)
                if not _matches(folder, name, request):
                    return False
                return False
            return _matches(folder, digest+'.ack', b'ACCEPTED '+digest.encode()+b'\n')
        except FileNotFoundError:
            return False
        finally:
            folder.close()
