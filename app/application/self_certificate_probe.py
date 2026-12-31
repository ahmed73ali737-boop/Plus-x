"""Exercise the exact worker confinement in a disposable, credential-free interpreter."""
from __future__ import annotations

import errno
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    # The parent uses Python isolated mode. Never load application code from cwd.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.application import self_certificate_sandbox as sandbox


def _denied(operation, expected):
    try:
        operation()
    except PermissionError as error:
        return error.errno == expected
    return False


def _socket():
    with socket.socket():
        pass


def _exercise(public, private):
    # Both files belong to this user. Distinguish enforcement from broken fixtures.
    if private.read_bytes() != b"private":
        return False
    with public.open("r+b"):
        pass
    _socket()
    sandbox.confine([public])
    return (public.read_bytes() == b"allowed"
            and _denied(private.read_bytes, errno.EACCES)
            and _denied(lambda: public.write_bytes(b"changed"), errno.EACCES)
            and _denied(_socket, errno.EPERM))


def probe():
    """Return stable operator codes only. No child output, paths or secrets in errors."""
    details = sandbox.diagnosis()
    if details["code"] != "OK":
        return {"status": "unavailable", **details}
    try:
        # The parent owns cleanup since the confined process may no longer unlink.
        with TemporaryDirectory(prefix="certificate-probe-") as folder:
            public, private = Path(folder) / "allowed", Path(folder) / "private"
            public.write_bytes(b"allowed")
            private.write_bytes(b"private")
            env = sandbox.clean_environment()
            env.pop("PX_SELF_CERTIFICATE_RESOURCE_ROOT", None)
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(public), str(private)],
                env=env, cwd=folder, timeout=4, check=False, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if result.returncode == 0 and result.stdout == b"verified\n":
            return {"status": "verified", **details, "authorized_read": True,
                    "other_file_blocked": True, "write_blocked": True, "socket_blocked": True}
        code = "ISOLATION_ENFORCEMENT_FAILED"
    except subprocess.TimeoutExpired:
        code = "ISOLATION_PROBE_TIMEOUT"
    except OSError:
        code = "ISOLATION_PROBE_UNAVAILABLE"
    return {**details, "status": "unavailable", "code": code}


if __name__ == "__main__":
    if not _exercise(Path(sys.argv[1]), Path(sys.argv[2])):
        raise SystemExit(1)
    print("verified")
