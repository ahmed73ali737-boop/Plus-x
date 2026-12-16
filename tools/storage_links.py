"""Offline hardlink pool proposals. A dedicated manifest must cover every alias."""
from collections import Counter
from dataclasses import dataclass, field
import os


@dataclass
class _File:
    stamp: tuple
    names: set = field(default_factory=set)
    owners: set = field(default_factory=set)
    categories: set = field(default_factory=set)
    changed: bool = False


class LinkPools:
    def __init__(self):
        self.files = {}

    def observe(self, path, info, owner, category, size):
        # Count directory entries, not observed paths. Repeated mounts of the
        # same directory cannot stand in for an alias outside the manifest.
        parent = path.parent.stat()
        stamp = (info.st_nlink, size, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        item = self.files.setdefault((info.st_dev, info.st_ino), _File(stamp))
        name = (parent.st_dev, parent.st_ino, os.path.normcase(path.name))
        item.changed |= stamp != item.stamp or name in item.names
        item.names.add(name)
        item.owners.add(owner)
        item.categories.add(category)

    def plan(self, policies, apportion):
        if not isinstance(policies, list) or len(policies) > 1000:
            raise ValueError('invalid link policies')
        groups = {}
        unresolved = 0
        for item in self.files.values():
            count, size, *_ = item.stamp
            if (item.changed or count < 2 or count != len(item.names)
                    or None in item.owners or len(item.categories) != 1):
                unresolved += 1
                continue
            category, = item.categories
            key = category, tuple(sorted(item.owners))
            group = groups.setdefault(key, dict(category=category, owners=list(key[1]),
                                                files=0, aliases=0, allocated_bytes=0))
            group['files'] += 1
            group['aliases'] += count
            group['allocated_bytes'] += size

        approved = set()
        totals = Counter()
        for policy in policies:
            if (not isinstance(policy, dict) or set(policy) !=
                    {'category', 'weights', 'expected_bytes', 'expected_files', 'expected_aliases'}
                    or not isinstance(policy['category'], str)
                    or any(type(policy[k]) is not int for k in
                           ('expected_bytes', 'expected_files', 'expected_aliases'))):
                raise ValueError('invalid link policy')
            allocation = apportion(policy['expected_bytes'], policy['weights'])
            key = policy['category'], tuple(sorted(allocation))
            group = groups.get(key)
            if (not group or key in approved or policy['expected_bytes'] != group['allocated_bytes']
                    or policy['expected_files'] != group['files']
                    or policy['expected_aliases'] != group['aliases']):
                raise ValueError('missing, duplicate or changed link pool')
            approved.add(key)
            totals.update(allocation)
        return dict(pools=[groups[k] for k in sorted(groups)], unresolved_files=unresolved,
                    unapproved_pools=len(groups)-len(approved)), totals
