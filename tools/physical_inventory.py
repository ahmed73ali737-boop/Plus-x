"""Read-only physical inventory. No tenant allocation from paths or filenames."""
import argparse
import json
import os
from pathlib import Path
import stat
import re

CATEGORIES = ('media', 'legacy', 'backups', 'database', 'temporary', 'exports', 'chat')


def inventory(roots):
    return _scan([(None, category, root) for category, root in roots.items()])


def reconcile(entries):
    """Operator-supplied dedicated roots. Shared blocks never get assigned by scan order."""
    if not isinstance(entries, list) or not 1 <= len(entries) <= 1000:
        raise ValueError('invalid scope list')
    scopes = []
    for row in entries:
        if not isinstance(row, dict) or set(row) != {'tenant_id','category','root'}:
            raise ValueError('invalid scope entry')
        tid = row['tenant_id']
        if tid is not None and (not isinstance(tid, str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}', tid)):
            raise ValueError('invalid tenant identifier')
        if not isinstance(row['root'], str) or not Path(row['root']).is_absolute():
            raise ValueError('expected absolute root')
        scopes.append((tid, row['category'], Path(row['root'])))
    return _scan(scopes, manifest=True)


def _scan(scopes, manifest=False):
    paths = []
    for tid, category, root in scopes:
        if category not in CATEGORIES or root.is_symlink() or not root.is_dir():
            raise ValueError('invalid inventory scope')
        path = root.resolve()
        if any(path == old or old in path.parents or path in old.parents for old in paths):
            raise ValueError('overlapping inventory scopes')
        paths.append(path)
    seen = {}
    assigned = {}
    unassigned = 0
    categories = set()
    totals = {}
    for tid, category, root in sorted(scopes, key=lambda scope:scope[1]):
        categories.add(category)
        info = dict(files=0, logical_bytes=0, allocated_unique_bytes=0, hardlink_aliases=0,
                    excluded=0, read_errors=0)
        def error(_):
            info['read_errors'] += 1
        for folder, dirs, files in os.walk(root, followlinks=False, onerror=error):
            for name in dirs + files:
                try:
                    item = (Path(folder) / name).lstat()
                except OSError as exc:
                    error(exc)
                    continue
                if stat.S_ISDIR(item.st_mode):
                    continue
                if not stat.S_ISREG(item.st_mode):
                    info['excluded'] += 1
                    continue
                info['files'] += 1
                info['logical_bytes'] += item.st_size
                key = (item.st_dev, item.st_ino)
                if key in seen:
                    info['hardlink_aliases'] += 1
                    prior, size = seen[key]
                    if prior is not None and prior != tid:
                        assigned[prior] -= size
                        unassigned += size
                        seen[key] = (None, size)
                else:
                    size = item.st_blocks * 512
                    # A link outside the manifest could belong to a different tenant.
                    owner = tid if item.st_nlink == 1 else None
                    seen[key] = (owner, size)
                    info['allocated_unique_bytes'] += size
                    if owner is not None:
                        assigned[owner] = assigned.get(owner, 0) + size
                    else:
                        unassigned += size
        previous = totals.get(category, {})
        totals[category] = {k:v+previous.get(k,0) for k,v in info.items()}
    return dict(categories=totals, unmeasured=sorted(set(CATEGORIES)-categories),
                assigned_bytes=assigned, unassigned_bytes=unassigned,
                allocated_unique_bytes=sum(r['allocated_unique_bytes'] for r in totals.values()),
                incomplete_scan=any(r['read_errors'] or r['excluded'] for r in totals.values()),
                financial_effect='none', tenant_allocated=bool(manifest and assigned))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for category in CATEGORIES:
        parser.add_argument('--'+category,type=Path)
    parser.add_argument('--manifest',type=Path,help='Local JSON array of dedicated tenant roots or shared roots')
    options=vars(parser.parse_args())
    manifest=options.pop('manifest')
    scopes={k:v for k,v in options.items() if v}
    if manifest:
        if scopes:
            parser.error('choose either a manifest or category directories')
        result=reconcile(json.loads(manifest.read_text(encoding='utf-8')))
        print(json.dumps(result))
        raise SystemExit(int(result['incomplete_scan'] or bool(result['unassigned_bytes'])))
    if not scopes:
        parser.error('specify one or more dedicated directories')
    result=inventory(scopes)
    print(json.dumps(result))
    raise SystemExit(int(result['incomplete_scan']))
