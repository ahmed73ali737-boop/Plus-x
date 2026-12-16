"""Manual local reference inbox. List by default. Accept exactly one inspected request."""
import argparse
from contextlib import closing
import hashlib
import heapq
import json
import os
import re
import stat

from app.domain.errors import DomainError
from app.infrastructure.analytics_relay import AnalyticsRelay, _matches, _unique_fields, publish_once
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts


def inspect_request(folder, digest):
    fd = os.open(digest+'.request', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder.fd)
    with os.fdopen(fd,'rb') as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid()
                or info.st_mode & 0o077 or not 1 <= info.st_size <= 512):
            raise ValueError('invalid file')
        raw = stream.read(513)
    if hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError('changed request')
    row = json.loads(raw, object_pairs_hook=_unique_fields)
    if (not isinstance(row,dict) or set(row)!={'kind','key'} or row['kind']!='rule_trigger_v1'
            or not isinstance(row['key'],str) or not re.fullmatch(r'metrics:[A-Za-z0-9_-]{1,64}',row['key'])
            or raw != json.dumps(dict(kind=row['kind'],key=row['key'])).encode()+b'\n'):
        raise ValueError('unknown receipt contract')
    try:
        if not _matches(folder,digest+'.ack',ack(digest)):
            raise ValueError('receipt conflict')
        return 'accepted'
    except FileNotFoundError:
        return 'pending'


def ack(digest):
    return b'ACCEPTED '+digest.encode()+b'\n'


def inbox(site, owner, *, after='', limit=25, accept=None):
    relay = AnalyticsRelay.configured()
    path = relay.routes.get((site,owner)) if relay else None
    if not path or not path.is_dir() or not 1<=limit<=100:
        raise ValueError('invalid scope')
    if ((after and not re.fullmatch('[a-f0-9]{64}',after)) or
            (accept is not None and (after or not re.fullmatch('[a-f0-9]{64}',accept)))):
        raise ValueError('invalid selector')
    with closing(PrivateAuditArtifacts(path)) as folder:
        if accept is not None:
            import fcntl
            fcntl.flock(folder.fd, fcntl.LOCK_EX)
            previous=inspect_request(folder,accept)
            if previous=='pending':
                publish_once(folder,accept+'.ack',ack(accept),accept)
            if inspect_request(folder,accept)!='accepted':
                raise ValueError('acceptance unavailable')
            return dict(digest=accept,state='accepted',already_present=previous=='accepted')
        with os.scandir(folder.fd) as files:
            page=heapq.nsmallest(limit+1,(entry.name[:64] for entry in files
                if re.fullmatch(r'[a-f0-9]{64}\.request',entry.name) and entry.name[:64]>after))
        rows=[]
        for digest in page[:limit]:
            try:
                status=inspect_request(folder,digest)
            except (OSError, ValueError):
                status='review_required'
            rows.append(dict(digest=digest,state=status))
        return dict(items=rows,next_after=page[limit-1] if len(page)>limit else None)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',required=True)
    parser.add_argument('--owner',required=True)
    parser.add_argument('--limit',type=int,default=25)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--after',default='')
    group.add_argument('--accept',help='SHA-256 of a single request after local review')
    args=parser.parse_args()
    if os.name != 'posix':
        parser.error('The private inbox requires a POSIX host. No receipt was written.')
    try:
        print(json.dumps(inbox(**vars(args))))
    except (DomainError, ValueError, RuntimeError, OSError):
        parser.error('Route, request or receipt unavailable. Review the private inbox locally.')


if __name__=='__main__':
    main()
