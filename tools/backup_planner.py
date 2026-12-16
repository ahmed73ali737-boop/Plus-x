"""Offline capacity worksheet for the existing Plus-x backup producers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from tools.backup_capacity import admitted, read_policy
from tools.physical_inventory import redirected
from tools.storage_review import apportion, unique_pairs


MAX = 2**63-1
VERSION = 'plusx.backup-plan/1'


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def snapshot(root, tenants, current=None):
    """Freeze only the quantities used in admission, never disclose filenames to the page."""
    if (not root.is_absolute() or '..' in root.parts or not root.is_dir()
            or any(redirected(p.lstat()) for p in (root, *root.parents))
            or (root/'.px-reserved').exists()):
        raise ValueError('invalid or busy backup scope')
    if not isinstance(tenants, list) or not 1 <= len(tenants) <= 1000:
        raise ValueError('missing tenants')
    weights = {tid:1 for tid in tenants}
    apportion(0, weights)
    if len(weights) != len(tenants):
        raise ValueError('duplicate tenant')
    # Scan with the producer's exact physical file and single-link requirements.
    used = admitted(dict(root=str(root), weights=weights,
                         limits=dict.fromkeys(weights, MAX)), 0)
    info = root.stat()
    fields = dict(schema=VERSION, tenants=sorted(tenants), used=str(used))
    if current is not None:
        policy = read_policy(root, current)
        if policy['limits'].keys() != weights.keys():
            raise ValueError('unexpected policy owners')
        fields['current'] = dict(reserve=str(policy['reserve_bytes']),
                                 limits={k:str(n) for k,n in policy['limits'].items()},
                                 weights={k:str(n) for k,n in policy['weights'].items()})
    return dict(fields, snapshot=digest([str(root), info.st_dev, info.st_ino, fields]))


def number(text, minimum, maximum):
    if not isinstance(text, str) or not re.fullmatch(r'0|[1-9][0-9]{0,18}', text):
        raise ValueError('invalid integer')
    value = int(text)
    if not minimum <= value <= maximum:
        raise ValueError('integer out of range')
    return value


def compile_plan(root, tenants, draft, current=None):
    if not isinstance(draft, dict) or set(draft) != {'schema','snapshot','reserve','weights','limits'}:
        raise ValueError('invalid plan')
    state = snapshot(root, tenants, current)
    if draft['schema'] != VERSION or state['snapshot'] != draft['snapshot']:
        raise ValueError('stale plan')
    for key in ('weights','limits'):
        if not isinstance(draft[key], dict) or sorted(draft[key]) != state['tenants']:
            raise ValueError('inconsistent tenants')
    weights = {k:number(v,1,10**9) for k,v in draft['weights'].items()}
    limits = {k:number(v,0,MAX) for k,v in draft['limits'].items()}
    reserve = number(draft['reserve'],1,MAX)
    spec = dict(root=str(root), weights=weights, limits=limits, reserve_bytes=reserve)
    if admitted(spec, reserve) != int(state['used']):
        raise ValueError('scope changed')
    content = json.dumps(spec, sort_keys=True, separators=(',',':')).encode()
    if len(content) > 65536:
        raise ValueError('policy too large')
    return content


def write_new(output, data, root):
    if not output.is_absolute() or output.resolve().is_relative_to(root.resolve()):
        raise ValueError('use a separate directory')
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                            getattr(os, 'O_BINARY', 0), 0o600), 'wb') as stream:
        stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tenant', action='append', required=True)
    parser.add_argument('--draft', type=Path)
    parser.add_argument('--current', type=Path)
    args = parser.parse_args()
    try:
        if args.draft:
            with args.draft.open('rb') as stream:
                raw = stream.read(262145)
            if len(raw)>262144:
                raise ValueError('draft too large')
            plan = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs)
            data = compile_plan(args.root, args.tenant, plan, args.current)
        else:
            state = snapshot(args.root, args.tenant, args.current)
            template = Path(__file__).with_name('backup_planner.html').read_text(encoding='utf-8')
            data = template.replace('__BACKUP_STATE__', json.dumps(state)).encode()
        write_new(args.output, data, args.root)
    except (OSError, ValueError, TypeError, RuntimeError, RecursionError):
        parser.error('Review scope, draft, limits and output location. Use a fresh snapshot and a new file.')
    print(json.dumps(dict(kind='policy' if args.draft else 'worksheet', activated=False,
                          sha256=hashlib.sha256(data).hexdigest(), tenants=len(args.tenant))))


if __name__ == '__main__':
    main()
