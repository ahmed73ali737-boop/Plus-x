"""Zero-dependency local diagnostics snapshot for Plus-x development checks.

Usage:
    python3 tools/portfolio/dev_diagnostics.py
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def check_sw_cache():
    web_dir = ROOT / "web"
    sw_text = (web_dir / "sw.js").read_text(encoding="utf-8")
    mjs_files = sorted(p.name for p in web_dir.glob("*.mjs"))
    uncached = [name for name in mjs_files if name not in sw_text]
    cache_match = re.search(r"CACHE='([^']+)'", sw_text)
    return {
        "cache_version": cache_match.group(1) if cache_match else None,
        "mjs_total": len(mjs_files),
        "uncached": uncached,
        "ok": len(uncached) == 0,
    }


def check_error_messages():
    web_text = "\n".join(
        p.read_text(encoding="utf-8") for p in (ROOT / "web").glob("*.mjs")
    )
    raised = set()
    keywords = (
        "INVALID", "EXCEEDED", "REQUIRED", "NOT_FOUND", "CONFLICT", "STALE",
        "CLOSED", "DENIED", "FORBIDDEN", "EXPIRED", "UNAVAILABLE", "MISMATCH",
        "LIMIT", "BUSY", "PENDING", "REVOKED", "DISABLED", "LOCKED", "SUSPENDED",
        "DUPLICATE",
    )
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"['\"]([A-Z][A-Z0-9_]{5,45})['\"]", text):
            code = match.group(1)
            if any(k in code for k in keywords):
                raised.add(code)
    covered = sum(1 for code in raised if code in web_text)
    total = len(raised)
    return {
        "covered": covered,
        "total": total,
        "coverage_pct": round((covered * 100.0 / total), 1) if total else 100.0,
    }


def check_readiness():
    data = json.loads((ROOT / "ops/plusx-readiness.json").read_text(encoding="utf-8"))
    counts = {}
    for item in data.get("criteria", []):
        key = f"{item.get('scope')}:{item.get('status')}"
        counts[key] = counts.get(key, 0) + 1
    return {"as_of": data.get("as_of"), "counts": dict(sorted(counts.items()))}


def check_openapi():
    data = json.loads((ROOT / "ops/openapi.generated.json").read_text(encoding="utf-8"))
    return {"paths": len(data.get("paths", {})), "version": data.get("info", {}).get("version")}


def check_simulator():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools/portfolio/simulate.py"), "--check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        cwd=ROOT,
    )
    return {
        "ok": proc.returncode == 0,
        "output": (proc.stdout or proc.stderr).strip(),
    }


def main():
    report = {
        "sw_cache": check_sw_cache(),
        "error_messages": check_error_messages(),
        "readiness": check_readiness(),
        "openapi": check_openapi(),
        "simulator": check_simulator(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["sw_cache"]["ok"] and report["simulator"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
