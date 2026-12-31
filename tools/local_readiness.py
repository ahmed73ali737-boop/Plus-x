"""Offline release preflight. Check installed records and a confined child; never issue approval."""
from __future__ import annotations

import argparse
import base64
from hashlib import file_digest
from importlib.metadata import PackageNotFoundError, distribution
import json
from pathlib import Path
import platform
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def dependencies(lock):
    try:
        from packaging.requirements import Requirement
    except ModuleNotFoundError:
        # The slim release image ships the hash-pinned pip bootstrap only.
        from pip._vendor.packaging.requirements import Requirement

    results = []
    for spec in (ROOT / 'requirements/locks' / (lock+'.txt')).read_text().splitlines():
        if not re.match('^[a-zA-Z0-9]', spec):
            continue
        requirement = Requirement(spec.split('\\')[0].strip())
        if requirement.marker and not requirement.marker.evaluate():
            continue
        item = {'name': requirement.name, 'expected': str(requirement.specifier), 'checked': 0, 'mismatches': 0}
        results.append(item)
        try:
            installed = distribution(requirement.name)
        except PackageNotFoundError:
            item['status'] = 'absent'
            continue
        item['installed'] = installed.version
        for file in installed.files or ():
            if not file.hash or file.hash.mode != 'sha256' or '..' in file.parts or file.is_absolute():
                continue
            item['checked'] += 1
            try:
                with file.locate().open('rb') as f:
                    actual = base64.urlsafe_b64encode(file_digest(f, 'sha256').digest()).decode().rstrip('=')
                item['mismatches'] += actual != file.hash.value
            except OSError:
                item['mismatches'] += 1
        item['status'] = 'verified' if (item['checked'] and installed.version in requirement.specifier
                                        and not item['mismatches']) else 'review'
    return results


def assess():
    from tools.production_gate import evaluate_production_config
    result = evaluate_production_config(inspect_isolation=True)
    return result['isolation'], result['checks']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--isolation-only', action='store_true',
                        help='Test only worker isolation without inspecting packages or deployment settings.')
    parser.add_argument('--lock', choices=['runtime', 'postgres'], default='runtime')
    args = parser.parse_args()
    if args.isolation_only:
        from app.application.self_certificate_probe import probe
        result = probe()
        print(json.dumps(result))
        return 0 if result['status'] == 'verified' else 1
    packages = dependencies(args.lock)
    isolation, checks = assess()
    verified = bool(packages) and all(row['status'] == 'verified' for row in packages)
    ready = verified and isolation['status'] == 'verified' and all(checks.values())
    print(json.dumps({'os': platform.system(), 'python': platform.python_version(), 'lock': args.lock,
                      'packages': packages, 'sandbox': isolation, 'configuration': checks,
                      'status': 'preflight_passed' if ready else 'blocked',
                      'limitations': 'Local RECORD consistency only. No CVE lookup, provenance proof, deployment or approval.'},
                     indent=2))
    return 0 if ready else 1


if __name__ == '__main__':
    raise SystemExit(main())
