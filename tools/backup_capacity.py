"""Opt-in physical storage admission shared by the two local ZIP producers."""
from contextlib import contextmanager
import json
import os
from pathlib import Path

from tools.physical_inventory import allocated_bytes, reconcile, redirected
from tools.storage_review import apportion, unique_pairs


class CapacityWriter:
    """Cap logical extent during ZIP creation, including central directory writes."""
    def __init__(self, stream, limit):
        self.stream = stream
        self.limit = limit

    def write(self, data):
        if self.stream.tell() + len(data) > self.limit:
            raise RuntimeError('BACKUP_RESERVATION_EXCEEDED')
        return self.stream.write(data)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def policy(destination):
    path = os.environ.get('PX_BACKUP_BUDGET_FILE')
    if path is None:
        return None
    return read_policy(destination.parent, path)


def read_policy(root, path):
    if (not path or not Path(path).is_absolute() or not root.is_absolute()
            or '..' in root.parts or any(redirected(p.lstat()) for p in (root, *root.parents))
            or Path(path).resolve().is_relative_to(root)):
        raise ValueError('BACKUP_BUDGET_SCOPE_INVALID')
    with open(path, 'rb') as source:
        content = source.read(65537)
    if len(content) > 65536:
        raise ValueError('BACKUP_BUDGET_INVALID')
    spec = json.loads(content.decode('utf-8'), object_pairs_hook=unique_pairs)
    if (not isinstance(spec, dict) or set(spec) != {'root', 'reserve_bytes', 'limits', 'weights'}
            or spec['root'] != str(root) or type(spec['reserve_bytes']) is not int
            or not 1 <= spec['reserve_bytes'] < 2**63 or not isinstance(spec['limits'], dict)
            or not isinstance(spec['weights'], dict) or spec['weights'].keys() != spec['limits'].keys()
            or any(type(n) is not int or not 0 <= n < 2**63 for n in spec['limits'].values())):
        raise ValueError('BACKUP_BUDGET_INVALID')
    apportion(0, spec['weights'])
    return spec


def admitted(spec, extra):
    def only_single_link(path, item, tid, category, size):
        if item.st_nlink != 1:
            raise ValueError('BACKUP_STORAGE_AMBIGUOUS')

    inventory = reconcile([dict(tenant_id=None, category='backups', root=spec['root'])],
                          inspect_file=only_single_link)
    if inventory['incomplete_scan']:
        raise RuntimeError('BACKUP_STORAGE_INCOMPLETE')
    used = inventory['allocated_unique_bytes']
    for size in {used, used + extra}:
        shares = apportion(size, spec['weights'])
        if any(n > spec['limits'][tid] for tid, n in shares.items()):
            raise RuntimeError('BACKUP_CAPACITY_EXCEEDED')
    return used


@contextmanager
def reserved_archive(destination):
    """Serialize writers on a dedicated shared root. A stale lock blocks publication."""
    spec = policy(destination)
    if spec is None:
        yield destination, None
        return
    lock = destination.parent / '.px-reserved'
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise RuntimeError('BACKUP_CAPACITY_BUSY') from exc
    staged = lock / 'archive.partial'
    try:
        reserve = spec['reserve_bytes']
        before = admitted(spec, reserve)
        yield staged, reserve
        with staged.open('r+b') as stream:
            os.fsync(stream.fileno())
        stat = staged.lstat()
        size = allocated_bytes(staged, stat)
        if size > reserve or stat.st_size > reserve:
            raise RuntimeError('BACKUP_RESERVATION_EXCEEDED')
        if spec != policy(destination) or admitted(spec, 0) != before + size:
            raise RuntimeError('BACKUP_SCOPE_CHANGED')
        # Atomic, same filesystem, no replacement. No partially written ZIP is exposed.
        os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)
        lock.rmdir()
