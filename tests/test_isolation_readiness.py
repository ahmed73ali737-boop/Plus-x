"""Failure paths for the Linux readiness check, independent of the host kernel."""
from contextlib import nullcontext
import errno
import io
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from app.application import self_certificate_asset_worker as worker
from app.application import self_certificate_health as health
from app.application import self_certificate_probe as isolation
from app.application import self_certificate_sandbox as sandbox


@pytest.mark.parametrize("abi,error,library,code", [
    (-1, errno.ENOSYS, True, "LANDLOCK_ABSENT_OR_FILTERED"),
    (-1, errno.EOPNOTSUPP, True, "LANDLOCK_DISABLED"),
    (-1, errno.EPERM, True, "LANDLOCK_DENIED"),
    (-1, errno.EACCES, True, "LANDLOCK_DENIED"),
    (-1, errno.EINVAL, True, "LANDLOCK_QUERY_FAILED"),
    (2, 0, True, "LANDLOCK_ABI_TOO_OLD"),
    (3, 0, False, "LIBSECCOMP_MISSING"),
    (6, 0, True, "OK"),
])
def test_diagnose_kernel_and_library(monkeypatch, abi, error, library, code):
    def load(name, **kwargs):
        if name and not library:
            raise OSError("private path")
        return SimpleNamespace(syscall=lambda *args: abi)
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Linux")
    monkeypatch.setattr(sandbox.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(sandbox.ctypes, "CDLL", load)
    monkeypatch.setattr(sandbox.ctypes, "get_errno", lambda: error)
    assert sandbox.diagnosis() == {"code": code, "libseccomp": library,
                                   "landlock_abi": None if abi < 0 else abi}
    assert sandbox.availability() is (code == "OK")


def test_no_linux_syscall_on_other_systems(monkeypatch):
    monkeypatch.setattr(sandbox.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(sandbox.ctypes, "CDLL", lambda *a, **kw: pytest.fail("unexpected syscall"))
    assert isolation.probe()["code"] == "ISOLATION_PLATFORM_UNSUPPORTED"


@pytest.mark.parametrize("mode,code", [
    ("timeout", "ISOLATION_PROBE_TIMEOUT"),
    ("oserror", "ISOLATION_PROBE_UNAVAILABLE"),
    ("crash", "ISOLATION_ENFORCEMENT_FAILED"),
    ("unexpected", "ISOLATION_ENFORCEMENT_FAILED"),
    ("success", "OK"),
])
def test_disposable_probe_protocol(monkeypatch, mode, code):
    monkeypatch.setenv("GUEST_ID_SECRET", "very-private-value")
    monkeypatch.setenv("PX_SELF_CERTIFICATE_RESOURCE_ROOT", "very-private-value")
    monkeypatch.setattr(sandbox, "diagnosis", lambda: {"code": "OK", "landlock_abi": 4, "libseccomp": True})
    files = []

    def run(args, **kwargs):
        assert args[1:3] == ["-I", "-B"]
        assert "very-private-value" not in str(kwargs["env"])
        assert kwargs["stderr"] == subprocess.DEVNULL
        files.extend(Path(p) for p in args[-2:])
        assert [p.read_bytes() for p in files] == [b"allowed", b"private"]
        if mode == "timeout":
            raise subprocess.TimeoutExpired("very-private-value", 4)
        if mode == "oserror":
            raise OSError("very-private-value")
        return SimpleNamespace(returncode=int(mode == "crash"),
                               stdout=b"very-private-value" if mode == "unexpected" else b"verified\n")
    monkeypatch.setattr(isolation.subprocess, "run", run)
    result = isolation.probe()
    assert result["code"] == code
    assert (result["status"] == "verified") is (mode == "success")
    assert "very-private-value" not in json.dumps(result)
    assert files and all(not p.exists() for p in files)


def test_advertised_kernel_without_enforcement_fails(tmp_path, monkeypatch):
    public, private = tmp_path / "public", tmp_path / "private"
    public.write_bytes(b"allowed")
    private.write_bytes(b"private")
    monkeypatch.setattr(sandbox, "confine", lambda paths: None)
    assert not isolation._exercise(public, private)


def test_decoder_reports_missing_confinement_as_unavailability(monkeypatch):
    def refuse():
        raise sandbox.IsolationUnavailable("private-path")
    output = io.BytesIO()
    monkeypatch.setattr(worker, "confine", refuse)
    monkeypatch.setattr(worker, "sys", SimpleNamespace(stdout=SimpleNamespace(buffer=output)))
    # Never lower the test runner's resource limits.
    resource = pytest.importorskip("resource")
    monkeypatch.setattr(resource, "setrlimit", lambda *args: None)
    worker.main()
    assert json.loads(output.getvalue()) == {"error": "ASSET_PROCESS_ISOLATION_UNAVAILABLE"}


@pytest.mark.parametrize("queued", ["pending", "leased", "retry_wait", None])
def test_paused_rendering_still_protects_pending_jobs_and_history(monkeypatch, tmp_path, queued):
    facts = dict(has_history=True, key_versions=[], queue={queued: 1} if queued else {},
                 oldest_job_created_at=None, export_pending=0)
    repo = SimpleNamespace(readiness_facts=lambda tx: facts)
    monkeypatch.setattr(health, "persistence", SimpleNamespace(self_certificates=repo,
                        transactions=SimpleNamespace(read=lambda engine: nullcontext())))
    monkeypatch.setattr(health, "certificate_features",
                        lambda: SimpleNamespace(admin_enabled=False, accept_new_requests=False))
    monkeypatch.setattr(sandbox, "availability", lambda: True)
    calls = []
    monkeypatch.setattr(isolation, "probe", lambda: calls.append(1) or {"status": "unavailable"})
    monkeypatch.setenv("PX_SELF_CERTIFICATE_MIN_FREE_BYTES", "0")
    readiness = health.CertificateReadiness(None, SimpleNamespace(root=tmp_path), lambda: None,
                                            SimpleNamespace(keypath=tmp_path / "keys"))
    value = readiness()
    assert readiness() == value and len(calls) == int(bool(queued))
    assert value["ready"] is (queued is None)
    assert value["capabilities"]["delivery"]["ready"]
    assert value["capabilities"]["render"]["required"] is bool(queued)
    if queued:
        assert value["capabilities"]["render"]["code"] == "CERTIFICATE_ISOLATION_UNAVAILABLE"
