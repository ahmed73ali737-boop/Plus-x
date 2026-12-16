"""Operator-only comparison of a frozen media root and matching database snapshot."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.domain.registered_media import draft_names
from app.infrastructure.persistence.registered_storage_tables import media
from app.infrastructure.persistence.tables import sites, versions
from app.infrastructure.registered_public_media import RegisteredPublicMedia
from app.infrastructure.storage_verifier import StorageVerifier
from app.infrastructure.tenant_ownership_audit import AuditInputError, read_snapshot


def inventory(tx, root, limit=100):
    if not 0 <= limit <= 1000 or not root.is_absolute() or '..' in root.parts:
        raise ValueError()
    for part in (root,*root.parents):
        if part.is_symlink() or RegisteredPublicMedia._redirected(part.lstat()) or not part.is_dir():
            raise ValueError()
    verifier=StorageVerifier(root,root,root)
    draft=set()
    published=set()
    for column, target in ((sites.c.draft,draft),(versions.c.config,published)):
        for value in tx.execute(select(column).execution_options(yield_per=100)).scalars():
            if not isinstance(value,dict):
                raise ValueError()
            target.update(draft_names(value))
    registry={}
    logical=0
    for name,digest,size in tx.execute(select(media.c.asset_name,media.c.sha256,media.c.size_bytes)):
        if (not re.fullmatch(r'[0-9a-f]{64}\.(png|jpg|webp|mp4)',name) or name[:64]!=digest
                or type(size) is not int or size<=0 or registry.setdefault(name,size)!=size):
            raise ValueError()
        logical+=size
    disk=set()
    excluded=0
    with os.scandir(root) as entries:
        for item in entries:
            if re.fullmatch(r'[0-9a-f]{64}\.(png|jpg|webp|mp4)',item.name):
                disk.add(item.name)
            else:
                excluded+=1
    counts=Counter()
    sizes=Counter()
    exceptions=[]
    names=disk|draft|published|registry.keys()
    for name in sorted(names):
        if name not in disk:
            status,size='missing',None
        else:
            status,size=verifier.public_candidate(name)
        if status!='verified':
            group='missing' if status=='missing' else 'unverified'
        elif name in registry:
            group='registered' if registry[name]==size else 'size_conflict'
        elif name in draft:
            group='draft_only' if name not in published else 'draft_and_version'
        elif name in published:
            group='version_only'
        else:
            group='no_known_reference'
        counts[group]+=1
        if status=='verified':
            sizes[group]+=size
        if group!='registered' and len(exceptions)<limit:
            exceptions.append(dict(sha256=name[:64],state=group,registered=name in registry,
                                   draft=name in draft,version=name in published))
    pending=len(names)-counts['registered']
    return dict(schema='plusx.media-inventory/1',unique_references=len(names),
                registered_logical_bytes=logical,verified_content_bytes=dict(sizes),
                counts=dict(counts),excluded_entries=excluded,review_items=exceptions,
                omitted=pending-len(exceptions),requires_review=bool(pending or excluded),
                deleted_files=0,registrations_added=0,financial_effect='none')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--sqlite',type=Path)
    source.add_argument('--postgres',action='store_true')
    parser.add_argument('--media',type=Path,required=True)
    parser.add_argument('--limit',type=int,default=100)
    args=parser.parse_args()
    try:
        with read_snapshot(args.sqlite,os.getenv('DATABASE_URL') if args.postgres else None) as tx:
            report=inventory(tx,args.media,args.limit)
    except (AuditInputError,ValueError,TypeError,SQLAlchemyError,OSError,RecursionError):
        parser.error('Cannot compare snapshots. Review database, media root and limits.')
    print(json.dumps(report,sort_keys=True))
    return int(report['requires_review'])


if __name__=='__main__':
    raise SystemExit(main())
