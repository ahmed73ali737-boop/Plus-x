"""Read-only physical inventory. No tenant allocation from paths or filenames."""
import argparse
import json
import os
from pathlib import Path
import stat
import re

CATEGORIES = ('media', 'legacy', 'backups', 'database', 'temporary', 'exports', 'chat')


def _windows_allocation(handle):
    """FILE_STANDARD_INFO reports allocated bytes, including sparse file semantics."""
    import ctypes
    from ctypes import wintypes

    class StandardInfo(ctypes.Structure):
        _fields_ = [('allocation', ctypes.c_int64), ('eof', ctypes.c_int64),
                    ('links', wintypes.DWORD), ('deleting', ctypes.c_ubyte),
                    ('directory', ctypes.c_ubyte)]

    read = ctypes.WinDLL('kernel32', use_last_error=True).GetFileInformationByHandleEx
    read.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    read.restype = wintypes.BOOL
    info = StandardInfo()
    if not read(handle, 1, ctypes.byref(info), ctypes.sizeof(info)):  # FileStandardInfo
        raise ctypes.WinError(ctypes.get_last_error())
    if info.directory or info.deleting or info.allocation < 0:
        raise OSError('allocation unavailable')
    return info.allocation


def allocated_bytes(path, item):
    if hasattr(item, 'st_blocks'):
        return item.st_blocks * 512
    if os.name != 'nt':
        raise OSError('allocation unsupported')
    import msvcrt
    with path.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(item, opened) or item.st_nlink != opened.st_nlink:
            raise OSError('inventory changed')
        return _windows_allocation(msvcrt.get_osfhandle(stream.fileno()))


def redirected(item):
    return stat.S_ISLNK(item.st_mode) or bool(getattr(item, 'st_file_attributes', 0) &
                                             stat.FILE_ATTRIBUTE_REPARSE_POINT)


def inventory(roots):
    return _scan([(None, category, root) for category, root in roots.items()])


def reconcile(entries, *, inspect_file=None, inspect_link=None):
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
    return _scan(scopes, manifest=True, inspect_file=inspect_file, inspect_link=inspect_link)


def _scan(scopes, manifest=False, inspect_file=None, inspect_link=None):
    paths = []
    for _tid, category, root in scopes:
        if category not in CATEGORIES or not root.is_dir() or redirected(root.lstat()):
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
        def error(_, current=info):
            current['read_errors'] += 1
        for folder, dirs, files in os.walk(root, followlinks=False, onerror=error):
            for name in dirs + files:
                try:
                    entry = Path(folder) / name
                    item = entry.lstat()
                except OSError as exc:
                    if name in dirs:
                        dirs.remove(name)
                    error(exc)
                    continue
                if redirected(item):
                    if name in dirs:
                        dirs.remove(name)
                    info['excluded'] += 1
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
                    if inspect_link is not None:
                        try:
                            inspect_link(entry, item, tid, category, size)
                        except OSError as exc:
                            error(exc)
                    if prior is not None and prior != tid:
                        assigned[prior] -= size
                        unassigned += size
                        seen[key] = (None, size)
                else:
                    try:
                        size = allocated_bytes(entry, item)
                        if inspect_link is not None and item.st_nlink != 1:
                            inspect_link(entry, item, tid, category, size)
                        if inspect_file is not None:
                            inspect_file(entry, item, tid, category, size)
                    except OSError as exc:
                        error(exc)
                        continue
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
