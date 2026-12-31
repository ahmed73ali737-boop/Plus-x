"""Validate the effective release settings before any migration or account creation."""
from __future__ import annotations

from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.application.self_certificate_probe import probe
from app.core.certificate_features import certificate_features
from app.core.settings import bounded_int, env_bool, load_settings


def enabled(name: str) -> bool:
    return os.environ.get(name, "false").lower() == "true"


def _host_ok(name):
    if not name:
        return False
    try:
        ip_address(name)
        return True
    except ValueError:
        if re.fullmatch(r"[0-9.]+", name):
            return False
    ascii_name = name.encode("idna").decode("ascii").rstrip(".")
    return 0 < len(ascii_name) <= 253 and all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in ascii_name.split("."))


def _origin_ok(origin):
    try:
        url = urlsplit(origin)
        return (url.scheme == "https" and _host_ok(url.hostname) and url.port != 0
                and url.username is None and url.password is None
                and not url.netloc.endswith(":") and url.path in ("", "/")
                and not any(c.isspace() or c in '\\<>"\'?#%' or ord(c) < 32 for c in origin))
    except ValueError:
        return False


def _database(db):
    try:
        url = make_url(db)
        valid = (url.drivername == "postgresql+psycopg" and bool(url.host and url.database and url.username)
                 and (url.port is None or 1 <= url.port <= 65535)
                 and not {"user", "password", "host", "port", "dbname", "service"}.intersection(url.query)
                 and not any(c.isspace() or c in "\\#" for c in db))
        return valid, url.password or ""
    except (ValueError, ArgumentError):
        return False, ""


def _secret(value, minimum):
    return (len(value.strip()) >= minimum and "replace_" not in value.lower()
            and "example" not in value.lower() and "changeme" not in value.lower())


def _certificates():
    try:
        features = certificate_features()
        bounded_int("PX_SELF_CERTIFICATE_WORKERS", os.getenv("PX_SELF_CERTIFICATE_WORKERS", "6"), 1, 6)
        bounded_int("PX_SELF_CERTIFICATE_RENDER_CONCURRENCY",
                    os.getenv("PX_SELF_CERTIFICATE_RENDER_CONCURRENCY", "6"), 1, 6)
        bounded_int("PX_SELF_CERTIFICATE_MIN_FREE_BYTES",
                    os.getenv("PX_SELF_CERTIFICATE_MIN_FREE_BYTES", "268435456"), 0, 100 * 1024**4)
        executor = os.getenv("PX_SELF_CERTIFICATE_RENDER_EXECUTOR", "supervisor")
        return executor in ("supervisor", "subprocess"), features.admin_enabled or features.accept_new_requests
    except (ValueError, RuntimeError):
        return False, True


def evaluate_production_config(*, database_url=None, origin=None, seed_demo=None, workers=None,
                               inspect_isolation=False) -> dict:
    db = database_url if database_url is not None else os.environ.get("DATABASE_URL", "")
    origin = origin if origin is not None else os.environ.get("PUBLIC_ORIGIN", "")
    guest_secret = os.environ.get("GUEST_ID_SECRET", "")
    bootstrap_email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    if workers is None:
        try:
            workers = bounded_int("WEB_WORKERS", os.getenv("WEB_WORKERS", "1"), 1, 128)
        except ValueError:
            workers = 0
    demo_enabled = None
    try:
        demo_enabled = env_bool("SEED_DEMO") if seed_demo is None else seed_demo
        load_settings(database_url=db, origin=origin, seed_demo=demo_enabled)
        settings_ok = True
    except (ArgumentError, ValueError, TypeError, OSError, RuntimeError):
        settings_ok = False
    db_ok, password = _database(db)
    certificate_settings, required = _certificates()
    isolation = probe() if required or inspect_isolation else {"status": "not_required"}
    checks = {
        "application_settings": settings_ok,
        "trusted_proxy_restricted": "*" not in os.environ.get("FORWARDED_ALLOW_IPS", ""),
        "postgresql_required": db_ok,
        "https_public_origin": _origin_ok(origin),
        "demo_seed_disabled": demo_enabled is False,
        "multi_worker_configured": type(workers) is int and 2 <= workers <= 128,
        "database_password_not_placeholder": _secret(password, 16),
        "guest_identity_secret_configured": _secret(guest_secret, 32) and guest_secret != password,
        "bootstrap_admin_email_configured": bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", bootstrap_email))
        and "example" not in bootstrap_email,
        "certificate_settings": certificate_settings,
        "certificate_isolation": not required or isolation["status"] == "verified",
        "native_postgres_accepted": enabled("PX_NATIVE_POSTGRES_ACCEPTED"),
        "load_accepted": enabled("PX_LOAD_ACCEPTED"),
        "security_accepted": enabled("PX_SECURITY_ACCEPTED"),
        "field_offline_accepted": enabled("PX_FIELD_OFFLINE_ACCEPTED"),
    }
    return {
        "status": "pass" if all(checks.values()) else "fail",
        "checks": checks,
        "isolation": {**isolation, "required": required},
        "note": (
            "Release gate requires explicit evidence flags after native PostgreSQL, "
            "load, security and field/offline acceptance. Flags acknowledge independent reviews."
        ),
    }


def assert_production_ready(*, database_url=None, origin=None, seed_demo=None, workers=None) -> dict:
    result = evaluate_production_config(database_url=database_url, origin=origin,
                                        seed_demo=seed_demo, workers=workers)
    if result["status"] != "pass":
        failed = ",".join(name for name, ok in result["checks"].items() if not ok)
        raise RuntimeError("PRODUCTION_GATE_FAILED:" + failed)
    return result


def main():
    result = evaluate_production_config()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "pass" else 2)


if __name__ == "__main__":
    main()
