"""Read-only comparison of independent local copies and upstream revisions."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def fingerprint(path):
    if not path.is_file():
        raise ValueError('regular file required')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve(root, name):
    if not isinstance(name, str) or not name or '\\' in name or any(
            part in ('', '.', '..', '.git') for part in name.split('/')):
        raise ValueError('invalid relative path')
    root = root.resolve(strict=True)
    path = root
    for part in name.split('/'):
        path /= part
        if path.is_symlink():
            raise ValueError('symlink not supported')
    if not path.resolve().is_relative_to(root):
        raise ValueError('outside root')
    return path


def review(lock, local, incoming=None):
    if not re.fullmatch('[0-9a-f]{40}', lock['commit']) or not lock['files']:
        raise ValueError('missing provenance')
    results = []
    seen = set()
    for entry in lock['files']:
        name, source = entry['path'], entry['source']
        if name in seen or not all(re.fullmatch('[0-9a-f]{64}', entry[k])
                                   for k in ('local_sha256', 'source_sha256')):
            raise ValueError('invalid lock entry')
        seen.add(name)
        file = resolve(local, name)
        current = fingerprint(file) if file.exists() else None
        edited = current != entry['local_sha256']
        changed = None
        state = 'local-edit' if edited else 'unchanged'
        if incoming is not None:
            upstream = resolve(incoming, source)
            if not upstream.exists():
                state = 'upstream-missing'
            else:
                new = fingerprint(upstream)
                changed = new != entry['source_sha256']
                adapted = entry['source_sha256'] != entry['local_sha256']
                if changed:
                    if current == new:
                        state = 'converged-review-lock'
                    elif edited or adapted:
                        state = 'manual-merge'
                    else:
                        state = 'update-review'
        if current is None:
            state = 'local-missing'
        results.append(dict(path=name, state=state, local_edit=edited, upstream_changed=changed))
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lock', type=Path)
    parser.add_argument('local', type=Path)
    parser.add_argument('--incoming', type=Path)
    args = parser.parse_args()
    rows = review(json.loads(args.lock.read_text()), args.local, args.incoming)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    raise SystemExit(int(any(r['state'] != 'unchanged' for r in rows)))
