"""Prepare an offline hardlink worksheet and validate its draft on a frozen copy."""
import argparse
import hashlib
import json
from pathlib import Path

from tools.backup_planner import digest, number, write_new
from tools.physical_inventory import reconcile, redirected
from tools.storage_links import LinkPools
from tools.storage_review import apportion, review, unique_pairs

VERSION = 'plusx.link-plan/1'


def snapshot(entries):
    if not isinstance(entries, list) or not entries:
        raise ValueError('missing roots')
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get('root'), str) or not row.get('tenant_id'):
            raise ValueError('dedicated owned roots required')
        root = Path(row['root'])
        if not root.is_absolute() or '..' in root.parts or any(redirected(p.lstat()) for p in root.parents):
            raise ValueError('invalid root')

    # Bind a draft to physical files and directory entries, not just summed bytes.
    links = LinkPools()
    inventory = reconcile(entries, inspect_link=links.observe)
    report, _ = links.plan([], apportion)
    groups = report['pools']
    if (inventory['incomplete_scan'] or report['unresolved_files']
            or not 1 <= len(groups) <= 1000 or sum(len(g['owners']) for g in groups) > 5000
            or any(len(g['owners']) > 1000 for g in groups)
            or sum(g['allocated_bytes'] for g in groups) != inventory['unassigned_bytes']):
        raise ValueError('incomplete or oversized link scope')
    stamps = [(key, item.stamp, sorted(item.names), sorted(item.owners), sorted(item.categories))
              for key, item in sorted(links.files.items())]
    pools = [{**g, 'allocated_bytes': str(g['allocated_bytes'])} for g in groups]
    base = {k: str(n) for k, n in inventory['assigned_bytes'].items()}
    return dict(schema=VERSION, snapshot=digest([VERSION, entries, inventory, stamps]),
                pools=pools, base=base, total=str(inventory['allocated_unique_bytes']))


def compile_plan(entries, draft):
    state = snapshot(entries)
    if (not isinstance(draft, dict) or set(draft) != {'schema', 'snapshot', 'weights'}
            or draft['schema'] != VERSION or draft['snapshot'] != state['snapshot']
            or not isinstance(draft['weights'], list) or len(draft['weights']) != len(state['pools'])):
        raise ValueError('invalid or stale draft')
    policies = []
    for group, values in zip(state['pools'], draft['weights'], strict=True):
        if not isinstance(values, dict) or sorted(values) != group['owners']:
            raise ValueError('unexpected owner')
        policies.append(dict(category=group['category'], expected_files=group['files'],
                             expected_aliases=group['aliases'], expected_bytes=int(group['allocated_bytes']),
                             weights={k: number(v, 1, 10**9) for k, v in values.items()}))
    result = review(entries, hardlinks=policies)
    if (result['requires_review'] or sum(result['proposed_bytes'].values()) != int(state['total'])
            or snapshot(entries) != state):
        raise ValueError('scope changed during compilation')
    return dict(entries=entries, hardlinks=policies), result['proposed_bytes']


def load(path):
    with path.open('rb') as stream:
        raw = stream.read(1048577)
    if len(raw) > 1048576:
        raise ValueError('input too large')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--draft', type=Path)
    args = parser.parse_args()
    try:
        spec = load(args.manifest)
        if (not isinstance(spec, dict) or set(spec) - {'entries', 'hardlinks'}
                or 'entries' not in spec or spec.get('hardlinks', []) != []):
            raise ValueError('start from an unallocated scope')
        entries = spec['entries']
        summary = dict(activated=False, financial_effect='none', deleted_files=0)
        if args.draft:
            plan, totals = compile_plan(entries, load(args.draft))
            data = json.dumps(plan, sort_keys=True).encode()
            summary.update(kind='proposal', proposed_bytes=totals)
        else:
            state = snapshot(entries)
            page = Path(__file__).with_suffix('.html').read_text(encoding='utf-8')
            data = page.replace('__LINK_STATE__', json.dumps(state).replace('<', r'\u003c')).encode()
            summary.update(kind='worksheet', pools=len(state['pools']))
        roots = [Path(row['root']) for row in entries]
        if any(args.output.resolve().is_relative_to(root.resolve()) for root in roots):
            raise ValueError('output inside inventory')
        write_new(args.output, data, roots[0])
    except (ValueError, OSError, TypeError, RuntimeError, RecursionError):
        parser.error('Use a complete frozen scope, a matching draft and a new absolute output outside all roots.')
    print(json.dumps(dict(summary, sha256=hashlib.sha256(data).hexdigest()), sort_keys=True))


if __name__ == '__main__':
    main()
