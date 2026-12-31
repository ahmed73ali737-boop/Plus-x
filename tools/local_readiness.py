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
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def dependencies(lock):
    from packaging.requirements import Requirement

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


def sandbox_child(folder):
    from app.application.self_certificate_sandbox import availability, confine
    public, private = folder/'allowed', folder/'private'
    if not availability():
        return {'status': 'unavailable'}
    confine([public])
    read_ok = public.read_bytes() == b'allowed'
    try:
        private.read_bytes()
        denied_file = False
    except PermissionError:
        denied_file = True
    try:
        with socket.socket():
            denied_socket = False
    except PermissionError:
        denied_socket = True
    return {'status': 'verified' if read_ok and denied_file and denied_socket else 'review',
            'authorized_read': read_ok, 'other_file_blocked': denied_file, 'socket_blocked': denied_socket}


def assess():
    from app.application.self_certificate_sandbox import clean_environment
    from tools.production_gate import evaluate_production_config
    with TemporaryDirectory(prefix='eventna-sandbox-') as directory:
        folder = Path(directory)
        for name in ('allowed', 'private'):
            (folder/name).write_text(name)
        probe = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--child', directory],
                               capture_output=True, text=True, env=clean_environment(), timeout=30)
        return (json.loads(probe.stdout) if not probe.returncode else {'status': 'unavailable'},
                evaluate_production_config()['checks'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--lock', choices=['runtime', 'postgres'], default='runtime')
    args = parser.parse_args()
    if args.child:
        print(json.dumps(sandbox_child(args.child)))
        return 0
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
