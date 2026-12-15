"""Read-only physical inventory. No tenant allocation from paths or filenames."""
import argparse
import json
import os
from pathlib import Path
import stat

CATEGORIES = ('media', 'legacy', 'backups', 'database', 'temporary', 'exports', 'chat')


def inventory(roots):
    paths = []
    for category, root in roots.items():
        if category not in CATEGORIES or root.is_symlink() or not root.is_dir():
            raise ValueError('invalid inventory scope')
        path = root.resolve()
        if any(path == old or old in path.parents or path in old.parents for old in paths):
            raise ValueError('overlapping inventory scopes')
        paths.append(path)
    seen = set()
    totals = {}
    for category, root in sorted(roots.items()):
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
                else:
                    seen.add(key)
                    info['allocated_unique_bytes'] += item.st_blocks * 512
        totals[category] = info
    return dict(categories=totals, unmeasured=sorted(set(CATEGORIES)-set(roots)),
                allocated_unique_bytes=sum(r['allocated_unique_bytes'] for r in totals.values()),
                incomplete_scan=any(r['read_errors'] or r['excluded'] for r in totals.values()),
                financial_effect='none', tenant_allocated=False)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for category in CATEGORIES:
        parser.add_argument('--'+category,type=Path)
    scopes={k:v for k,v in vars(parser.parse_args()).items() if v}
    if not scopes:
        parser.error('specify one or more dedicated directories')
    result=inventory(scopes)
    print(json.dumps(result))
    raise SystemExit(int(result['incomplete_scan']))
