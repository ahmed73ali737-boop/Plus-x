"""Synthetic configurations only. No database, approval state or network writes."""
import json

import pytest

from tools import production_gate as gate


@pytest.fixture
def config(monkeypatch):
    values = {
        "PULSEX_ENV": "production", "WEB_WORKERS": "2", "SEED_DEMO": "false",
        "DATABASE_URL": "postgresql+psycopg://events:unique-password-012345@postgres:5432/events",
        "PUBLIC_ORIGIN": "https://events.test", "GUEST_ID_SECRET": "independent-guest-identity-secret-1234",
        "BOOTSTRAP_ADMIN_EMAIL": "admin@events.test", "PX_SELF_CERTIFICATES_ADMIN": "false",
        "PX_SELF_CERTIFICATES_ACCEPT_NEW": "false",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    for flag in ("NATIVE_POSTGRES", "SECURITY", "LOAD", "FIELD_OFFLINE"):
        monkeypatch.delenv(f"PX_{flag}_ACCEPTED", raising=False)
    return values


@pytest.mark.parametrize("origin", [
    "https://user:pass@events.test", "https://events.test/demo", "https://events.test?x",
    "https://events.test#section", "https://events.test:65536", "https://[::1", "https://bad host",
    "https://events.test\\demo", "https://.invalid", "https://events.test:0",
])
def test_origin_rejected_without_logging_its_value(config, origin):
    result = gate.evaluate_production_config(origin=origin)
    assert not result["checks"]["https_public_origin"]
    assert origin not in json.dumps(result)


@pytest.mark.parametrize("dsn", [
    "postgresql+psycopg://events@db/events", "postgresql+psycopg://events:@db/events",
    "postgresql+psycopg://events:short@db/events", "postgresql+psycopg://events:%52EPLACE_strong_pass@db/events",
    "postgresql+psycopg://events:private-password-012345@db/events?password=other",
    "postgresql+psycopg://events:private-password-012345@db:65536/events",
    "postgresql+psycopg://events:private-password-012345@db", "postgresql+psycopg://:private-password-012345@db/events",
])
def test_database_requires_unambiguous_target_and_password(config, dsn):
    result = gate.evaluate_production_config(database_url=dsn)
    checks = result["checks"]
    assert not (checks["postgresql_required"] and checks["database_password_not_placeholder"])
    assert "private-password" not in json.dumps(result)


def test_secret_reuse_detected_after_decoding(config):
    same = config["GUEST_ID_SECRET"].replace("-", "%2D")
    result = gate.evaluate_production_config(database_url=f"postgresql+psycopg://events:{same}@db/events")
    assert not result["checks"]["guest_identity_secret_configured"]
    assert config["GUEST_ID_SECRET"] not in json.dumps(result)


@pytest.mark.parametrize("name,value,failed", [
    ("SEED_DEMO", "yes", "demo_seed_disabled"), ("SEED_DEMO", "invalid", "application_settings"),
    ("WEB_WORKERS", "129", "multi_worker_configured"), ("FORWARDED_ALLOW_IPS", "*", "trusted_proxy_restricted"),
    ("BOOTSTRAP_ADMIN_EMAIL", "some@@events.test", "bootstrap_admin_email_configured"),
    ("PX_SELF_CERTIFICATE_WORKERS", "7", "certificate_settings"),
    ("PX_SELF_CERTIFICATE_RENDER_CONCURRENCY", "0", "certificate_settings"),
    ("PX_SELF_CERTIFICATE_MIN_FREE_BYTES", "-1", "certificate_settings"),
    ("PX_SELF_CERTIFICATE_RENDER_EXECUTOR", "unconfined", "certificate_settings"),
    ("PX_SELF_CERTIFICATES_ADMIN", "invalid", "certificate_settings"),
    ("PX_SELF_CERTIFICATE_PILOT_ACCOUNTS", "a,b,", "certificate_settings"),
])
def test_invalid_settings_fail_before_migrations(config, monkeypatch, name, value, failed):
    monkeypatch.setenv(name, value)
    monkeypatch.setattr(gate, "probe", lambda: {"status": "verified"})
    assert gate.evaluate_production_config()["checks"][failed] is False


@pytest.mark.parametrize("feature", ["PX_SELF_CERTIFICATES_ADMIN", "PX_SELF_CERTIFICATES_ACCEPT_NEW"])
def test_cannot_start_rendering_on_failed_probe(config, monkeypatch, feature):
    monkeypatch.setenv(feature, "on")
    monkeypatch.setattr(gate, "probe", lambda: {"status": "unavailable", "code": "ISOLATION_ENFORCEMENT_FAILED"})
    # Simulate every unrelated acknowledgement solely in this process.
    monkeypatch.setattr(gate, "enabled", lambda _: True)
    with pytest.raises(RuntimeError, match="^PRODUCTION_GATE_FAILED:certificate_isolation$"):
        gate.assert_production_ready()
    monkeypatch.setattr(gate, "probe", lambda: {"status": "verified"})
    assert gate.assert_production_ready()["isolation"]["required"]


def test_archive_only_skips_render_probe_and_preserves_all_approvals(config, monkeypatch):
    monkeypatch.setattr(gate, "probe", lambda: pytest.fail("render disabled"))
    result = gate.evaluate_production_config(origin="https://[::1]:444/")
    assert result["isolation"] == {"required": False, "status": "not_required"}
    assert {name for name, ok in result["checks"].items() if not ok} == {
        "security_accepted", "native_postgres_accepted", "load_accepted", "field_offline_accepted"}
    assert result["status"] == "fail"
