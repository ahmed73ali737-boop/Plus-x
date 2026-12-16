"""Read-only review of a frozen restore or a proposed shared-storage allocation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from tools.restore_archives import ArchiveReview
from tools.storage_links import LinkPools
from tools.physical_inventory import CATEGORIES, reconcile, redirected


def apportion(size, weights):
    """Conserve integer bytes. Break equal fractional remainders by stable tenant ID."""
    if (type(size) is not int or size < 0 or not isinstance(weights, dict) or not 1 <= len(weights) <= 1000
            or any(not isinstance(tid, str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}', tid)
                   or type(weight) is not int or not 1 <= weight <= 10**9 for tid, weight in weights.items())):
        raise ValueError('invalid allocation')
    denominator = sum(weights.values())
    parts = {tid: divmod(size * weight, denominator) for tid, weight in weights.items()}
    allocation = {tid: amount for tid, (amount, _) in parts.items()}
    for tid in sorted(parts, key=lambda key: (-parts[key][1], key))[:size - sum(allocation.values())]:
        allocation[tid] += 1
    return allocation


def digest_file(path, expected, archives=None):
    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_nlink, info.st_mtime_ns, info.st_ctime_ns)
    with path.open('rb') as stream:
        # On Windows path and descriptor stat calls can expose different
        # timestamp precision. Compare times within each source, never across
        # APIs, and bind the open file to the scanned identity and link count.
        opened = os.fstat(stream.fileno())
        if (not os.path.samestat(opened, expected) or opened.st_size != expected.st_size
                or opened.st_nlink != expected.st_nlink or stamp(path.lstat()) != stamp(expected)):
            raise OSError('file changed before review')
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if archives is not None:
            archives.inspect(stream, opened.st_size, path.name)
        if stamp(os.fstat(stream.fileno())) != stamp(opened) or stamp(path.lstat()) != stamp(expected):
            raise OSError('file changed during review')
    return digest


def review(entries, *, excluded_sha256=None, shared=None, archive_limits=None, backup_budgets=None,
           hardlinks=None):
    if excluded_sha256 is None and shared is None and backup_budgets is None and hardlinks is None:
        raise ValueError('missing review criteria')
    if excluded_sha256 is not None and (
            not isinstance(excluded_sha256, list) or not 1 <= len(excluded_sha256) <= 100000
            or any(not isinstance(s, str) or not re.fullmatch('[0-9a-f]{64}', s) for s in excluded_sha256)
            or len(set(excluded_sha256)) != len(excluded_sha256)):
        raise ValueError('invalid exclusion set')
    excluded = set(excluded_sha256 or [])
    if shared is not None and (not isinstance(shared, dict) or not shared or set(shared) - set(CATEGORIES)):
        raise ValueError('invalid shared pool categories')
    if archive_limits is not None and not excluded:
        raise ValueError('archive limits require exclusions')
    archives = ArchiveReview(excluded, archive_limits)
    pools = {}
    checked = matches = 0

    def inspect_file(path, item, tid, category, size):
        nonlocal checked, matches
        if excluded:
            matches += int(digest_file(path, item, archives) in excluded)
            checked += 1
        if tid is None and item.st_nlink == 1:
            pools[category] = pools.get(category, 0) + size

    if not isinstance(entries, list):
        raise ValueError('invalid roots')
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get('root'), str):
            raise ValueError('invalid roots')
        root = Path(row['root'])
        if '..' in root.parts or not root.is_absolute() or any(redirected(p.lstat()) for p in root.parents):
            raise ValueError('expected dedicated physical roots')
    links = LinkPools() if hardlinks is not None else None
    scan = reconcile(entries, inspect_file=inspect_file,
                     inspect_link=links.observe if links else None)
    report = dict(inventory=scan, financial_effect='none', deleted_files=0)
    blocked = scan['incomplete_scan']
    if excluded:
        blocked |= checked == 0 or matches > 0 or archives.matches > 0 or bool(archives.reasons)
        report['archives'] = archives.report()
        report['databases'] = archives.databases.report()
        blocked |= archives.databases.matches > 0 or bool(archives.databases.reasons)
        report.update(checked_files=checked, reappeared_files=matches)
    if shared is not None or links is not None:
        assigned = dict(scan['assigned_bytes'])
        residual = scan['unassigned_bytes']
        for category, policy in (shared or {}).items():
            if (not isinstance(policy, dict) or set(policy) != {'expected_bytes', 'weights'}
                    or type(policy['expected_bytes']) is not int
                    or policy['expected_bytes'] != pools.get(category)):
                raise ValueError('missing or changed shared pool')
            size = pools[category]
            for tid, amount in apportion(size, policy['weights']).items():
                assigned[tid] = assigned.get(tid, 0) + amount
            residual -= size
        if links is not None:
            link_report, allocations = links.plan(hardlinks, apportion)
            report['hardlinks'] = link_report
            blocked |= bool(link_report['unresolved_files'] or link_report['unapproved_pools'])
            for tid, amount in allocations.items():
                assigned[tid] = assigned.get(tid, 0) + amount
                residual -= amount
        blocked |= residual != 0
        if not blocked:
            report.update(proposed_bytes=assigned)
        report.update(unallocated_bytes=residual)
    if backup_budgets is not None:
        if not isinstance(backup_budgets,dict) or not backup_budgets or any(
                row['category']!='backups' for row in entries):
            raise ValueError('dedicated backup manifest required')
        owners = {row['tenant_id'] for row in entries if row['tenant_id'] is not None}
        if any(row['tenant_id'] is None for row in entries):
            if not shared or set(shared) != {'backups'}:
                raise ValueError('missing allocation of shared backup storage')
            owners.update(shared['backups']['weights'])
        if owners != set(backup_budgets):
            raise ValueError('incomplete backup scope')
        plans = {}
        for tid, budget in backup_budgets.items():
            if (not isinstance(budget,dict) or set(budget)!={'limit','additional'}
                    or not all(type(n) is int and 0 <= n < 2**63 for n in budget.values())):
                raise ValueError('invalid backup capacity')
            used = report.get('proposed_bytes',scan['assigned_bytes']).get(tid,0)
            plans[tid] = dict(allocated=used,remaining=max(0,budget['limit']-used),
                              excess=max(0,used+budget['additional']-budget['limit']),**budget)
        blocked |= scan['unassigned_bytes'] != 0 and 'proposed_bytes' not in report
        if not blocked:
            report['backup_capacity'] = plans
            blocked = any(row['excess'] for row in plans.values())
        report['within_backup_limits'] = not blocked
    report['requires_review'] = blocked
    return report


def unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate field')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    try:
        spec = json.loads(args.manifest.read_text(encoding='utf-8'), object_pairs_hook=unique_pairs)
        result = review(**spec)
    except (ValueError, TypeError, OSError):
        parser.error('invalid review manifest, unreadable root or changed pool')
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(int(result['requires_review']))
