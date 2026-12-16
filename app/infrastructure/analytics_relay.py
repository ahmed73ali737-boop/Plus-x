"""Optional offline exchange of opaque references and exact acceptance receipts."""
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from app.domain.analytics_evidence import local_request
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('ambiguous route')
    return fields


def _routes(raw):
    """Validate the entire mapping without opening a directory or creating a receipt."""
    rows = json.loads(raw, object_pairs_hook=_unique_fields)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError()
    routes = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'site_id','owner_id','directory'}
                or not all(isinstance(v,str) and v.strip() and v == v.strip() and
                           not any(ord(c) < 32 for c in v) for v in row.values())):
            raise ValueError()
        key = row['site_id'], row['owner_id']
        path = Path(row['directory'])
        if (key in routes or not path.is_absolute() or '..' in path.parts or path == path.parent
                or path.anchor == '//' or any(path == other or path in other.parents or
                                             other in path.parents for other in routes.values())):
            raise ValueError()
        routes[key] = path
    return routes


def _matches(folder, name, expected):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder.fd)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == len(expected)
                and info.st_uid == os.getuid() and not info.st_mode & 0o077
                and stream.read(len(expected)+1) == expected)


def publish_once(folder, name, content, digest):
    """Publish a request or receipt without overwriting a concurrent publication."""
    folder.check_capacity(len(content))
    temp, stream = folder.create(dict(id=digest[:32], lease_token=uuid4().hex))
    try:
        with stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, name, src_dir_fd=folder.fd, dst_dir_fd=folder.fd, follow_symlinks=False)
        except FileExistsError:
            pass
    finally:
        os.unlink(temp, dir_fd=folder.fd)
        os.fsync(folder.fd)


class AnalyticsRelay:
    def __init__(self, routes):
        self.routes = routes

    @classmethod
    def configured(cls):
        raw = os.getenv('PX_ANALYTICS_LOCAL_ROUTES')
        if not raw:
            return None
        try:
            if os.name != 'posix':
                raise ValueError()
            return cls(_routes(raw))
        except (TypeError, ValueError):
            raise RuntimeError('INVALID_ANALYTICS_LOCAL_ROUTES') from None

    def configured_for(self, site_id, owner_id):
        """Configuration only. Do not inspect or open the inbox during a history read."""
        return (site_id, owner_id) in self.routes

    def deliver(self, payload, *, idempotency_key):
        path = self.routes.get((payload['site_id'], payload['owner_id']))
        if (not path or not path.is_dir() or payload['kind'] != 'rule_trigger_v1'
                or idempotency_key != 'metrics:' + payload['event_id']):
            return False
        request, digest = local_request(payload['event_id'])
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
                publish_once(folder, name, request, digest)
                if not _matches(folder, name, request):
                    return False
                return False
            return _matches(folder, digest+'.ack', b'ACCEPTED '+digest.encode()+b'\n')
        except FileNotFoundError:
            return False
        finally:
            folder.close()

    def confirmed(self, site_id, owner_id, event_id):
        """Read both artifacts. Never manufacture a missing request, folder or ACK."""
        path = self.routes.get((site_id, owner_id))
        if not path:
            return False
        request, digest = local_request(event_id)
        from contextlib import closing
        try:
            with closing(PrivateAuditArtifacts(path, create=False)) as folder:
                return (_matches(folder, digest+'.request', request)
                        and _matches(folder, digest+'.ack', b'ACCEPTED '+digest.encode()+b'\n'))
        except FileNotFoundError:
            return False
