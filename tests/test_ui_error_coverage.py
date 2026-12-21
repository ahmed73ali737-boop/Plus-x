"""Regression guards for Service Worker cache completeness, Arabic error coverage, and simulator health."""
from tools.portfolio import dev_diagnostics


def test_service_worker_caches_all_web_modules():
    result = dev_diagnostics.check_sw_cache()
    assert result["ok"] is True, f"Uncached web modules in sw.js: {result['uncached']}"
    assert result["mjs_total"] >= 90


def test_all_backend_error_codes_have_ui_translations():
    result = dev_diagnostics.check_error_messages()
    assert result["covered"] == result["total"], (
        f"Only {result['covered']}/{result['total']} ({result['coverage_pct']}%) backend error codes "
        "are mapped in web/*.mjs"
    )
    assert result["coverage_pct"] == 100.0


def test_local_renewal_simulator_passes_self_check():
    result = dev_diagnostics.check_simulator()
    assert result["ok"] is True, result["output"]
