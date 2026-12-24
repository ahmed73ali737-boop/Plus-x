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


def test_no_literal_null_dom_arguments():
    import subprocess
    script = r"""
import {readdirSync, readFileSync} from 'node:fs';
const bad = [];
for (const name of readdirSync('web').filter(f => f.endsWith('.mjs')).sort()) {
  const src = readFileSync('web/' + name, 'utf8');
  const re = /\.(?:append|prepend|replaceChildren)\(/g;
  let m;
  while ((m = re.exec(src))) {
    let depth = 1, i = m.index + m[0].length, arg = '', args = [], quote = null;
    while (i < src.length && depth > 0) {
      const ch = src[i];
      if (quote) { arg += ch; if (ch === '\\') { arg += src[++i] || ''; } else if (ch === quote) quote = null; }
      else if (ch === "'" || ch === '"' || ch === '`') { quote = ch; arg += ch; }
      else if (ch === '(' || ch === '[' || ch === '{') { depth++; arg += ch; }
      else if (ch === ')' || ch === ']' || ch === '}') { depth--; if (depth === 0) { if (arg.trim()) args.push(arg.trim()); } else arg += ch; }
      else if (ch === ',' && depth === 1) { args.push(arg.trim()); arg = ''; }
      else arg += ch;
      i++;
    }
    for (const a of args) {
      if (/^(?:null|undefined|false)$/.test(a) || /\?\s*[^:]+:\s*(?:null|undefined|false)$/.test(a)) {
        bad.push(`${name}:${src.slice(0, m.index).split('\n').length} -> ${a.slice(0, 80)}`);
      }
    }
  }
}
if (bad.length) { console.error(bad.join('\n')); process.exit(1); }
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_web_modules_static_safety_and_a11y_basics():
    from pathlib import Path
    import re

    findings = []
    for path in sorted(Path("web").glob("*.mjs")):
        src = path.read_text(encoding="utf-8")
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML"):
            if sink in src:
                findings.append(f"{path.name}: forbidden {sink}")
        for match in re.finditer(r"h\(\s*['\"]button['\"]\s*,\s*\{([^}]*)\}", src):
            if "type" not in match.group(1):
                findings.append(f"{path.name}: button missing type -> {match.group(0)[:50]}")
        for match in re.finditer(r"h\(\s*['\"]img['\"]\s*,\s*\{([^}]*)\}", src):
            if "alt" not in match.group(1):
                findings.append(f"{path.name}: img missing alt -> {match.group(0)[:50]}")
        for match in re.finditer(r"target\s*:\s*['\"]_blank['\"]", src):
            window = src[max(0, match.start() - 40):match.end() + 80]
            if "noopener" not in window:
                findings.append(f"{path.name}: target=_blank missing noopener")
    assert not findings, findings


def test_service_worker_and_html_assets_complete():
    from pathlib import Path
    import re

    web = Path("web")
    sw = (web / "sw.js").read_text(encoding="utf-8")
    html = (web / "index.html").read_text(encoding="utf-8")

    missing_html = [a for a in re.findall(r'(?:href|src)="/assets/([^"]+)"', html) if not (web / a).is_file()]
    missing_sw = [a for a in re.findall(r"'/assets/([^']+)'", sw) if not (web / a).is_file()]
    uncached_css = [p.name for p in sorted(web.glob("*.css")) if p.name not in sw]

    assert not missing_html, f"Missing HTML assets: {missing_html}"
    assert not missing_sw, f"Missing SW assets: {missing_sw}"
    assert not uncached_css, f"Uncached CSS files in sw.js: {uncached_css}"


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _relative_luminance(fg), _relative_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_wcag_aa_light_surface_tokens():
    from pathlib import Path
    import re

    design = Path("web/design.css").read_text(encoding="utf-8")
    inv = Path("web/invitations.css").read_text(encoding="utf-8")
    cert = Path("web/self-certificates.css").read_text(encoding="utf-8")

    checks = [
        (design, r"\.float-card small\{[^}]*color:(#[0-9a-fA-F]{6})", "#fcfefd"),
        (design, r"\.breadcrumb\{[^}]*color:(#[0-9a-fA-F]{6})", "#f6f9f8"),
        (design, r"\.role-badge\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (design, r"\.section-edit code\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (inv, r"--inv-muted:(#[0-9a-fA-F]{6})", "#ffffff"),
        (inv, r"\.inv-table th\{[^}]*color:(#[0-9a-fA-F]{6})", "#f4f8f9"),
        (inv, r"\.inv-phone\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (inv, r"\.inv-privacy-note\{[^}]*color:(#[0-9a-fA-F]{6})", "#f2f6f7"),
        (inv, r"\.inv-table td:before\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (inv, r"\.inv-event-meta dt\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (inv, r"\.inv-event-timezone\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (cert, r"\.selfcert-tab\{[^}]*color:(#[0-9a-fA-F]{6})", "#f3f6f7"),
        (cert, r"\.selfcert-stat small\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (cert, r"\.selfcert-link-label\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (cert, r"\.selfcert-privacy\{[^}]*color:(#[0-9a-fA-F]{6})", "#f3f6f7"),
        (Path("web/style.css").read_text(encoding="utf-8"), r"--muted:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/style.css").read_text(encoding="utf-8"), r"\.pilot-note\{[^}]*color:(#[0-9a-fA-F]{6})", "#eef6e0"),
        (Path("web/exhibition-easy.css").read_text(encoding="utf-8"), r"\.expo-easy-feature p\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/exhibition-easy.css").read_text(encoding="utf-8"), r"\.expo-easy-open\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/exhibition-easy.css").read_text(encoding="utf-8"), r"\.expo-easy-feature-num\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/exhibition-rts.css").read_text(encoding="utf-8"), r"\.expo-rts-cap small\{[^}]*color:(#[0-9a-fA-F]{6})", "#eef3f8"),
        (Path("web/exhibition-rts.css").read_text(encoding="utf-8"), r"\.expo-rts-cap>span\{[^}]*color:(#[0-9a-fA-F]{6})", "#eef3f8"),
        (design, r"\.star-choice\.selected\{[^}]*color:(#[0-9a-fA-F]{6})", "#fff7df"),
        (design, r"\.scan-result\.empty::before\{[^}]*color:(#[0-9a-fA-F]{6})", "#eef3f1"),
        (design, r"\.scan-result\.success::before\{[^}]*color:(#[0-9a-fA-F]{6})", "#dff5e9"),
        (inv, r"\.inv-public \.eyebrow\{[^}]*color:(#[0-9a-fA-F]{6})", "#f2f6f7"),
        (inv, r"\.inv-symbol\{[^}]*color:(#[0-9a-fA-F]{6})", "#f7ede6"),
        (Path("web/exhibition-easy.css").read_text(encoding="utf-8"), r"\.expo-easy-quick-icon\{[^}]*background:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/exhibition-easy.css").read_text(encoding="utf-8"), r"easy_finance\] \.brand-exhibition-topbar \.brandmark\{[^}]*background:(#[0-9a-fA-F]{6})", "#ffffff"),
        (Path("web/exhibition-tharawat.css").read_text(encoding="utf-8"), r"\.expo-tharawat-index\{[^}]*color:(#[0-9a-fA-F]{6})", "#fcfbf8"),
        (Path("web/exhibition-tharawat.css").read_text(encoding="utf-8"), r"\.expo-tharawat-salon-head small\{[^}]*color:(#[0-9a-fA-F]{6})", "#fbf9f4"),
        (Path("web/exhibition-tharawat.css").read_text(encoding="utf-8"), r"\.expo-tharawat-service p\{[^}]*color:(#[0-9a-fA-F]{6})", "#ffffff"),
    ]
    for css_src, pattern, bg in checks:
        m = re.search(pattern, css_src)
        assert m, f"Selector pattern not found: {pattern}"
        ratio = _contrast_ratio(m.group(1), bg)
        assert ratio >= 4.5, f"{pattern} color {m.group(1)} on {bg} contrast {ratio:.2f} < 4.5"


def test_android_java_modern_apis_and_zero_lint_warnings():
    from pathlib import Path
    import os
    import shutil
    import subprocess
    import tempfile

    main_java = Path("android/app/src/main/java/com/pulsex/app/MainActivity.java").read_text(encoding="utf-8")
    qr_java = Path("android/app/src/main/java/com/pulsex/app/QrScanActivity.java").read_text(encoding="utf-8")

    assert "new URL(" not in main_java
    assert "URI.create(" in main_java
    assert "OnBackInvokedDispatcher" in main_java
    assert "WindowInsets.Type.displayCutout()" in main_java
    assert "WindowInsets.Type.displayCutout()" in qr_java

    android_home = Path(os.environ.get("ANDROID_HOME", "/opt/android-sdk"))
    platform_jar = android_home / "platforms" / "android-35" / "android.jar"
    lambda_jar = android_home / "build-tools" / "35.0.0" / "core-lambda-stubs.jar"
    zxing_jar = Path("android/app/build/manual/zxing-core-3.5.3.jar")
    generated_dir = Path("android/app/build/manual/generated")
    if shutil.which("javac") and platform_jar.is_file() and lambda_jar.is_file() and zxing_jar.is_file() and generated_dir.is_dir():
        java_files = sorted(str(p) for p in Path("android/app/src/main/java").rglob("*.java"))
        java_files += sorted(str(p) for p in generated_dir.rglob("*.java"))
        with tempfile.TemporaryDirectory(prefix="px-javac-") as td:
            subprocess.run(
                [
                    "javac", "-Xlint:all,-options", "-Werror", "-encoding", "UTF-8",
                    "-source", "8", "-target", "8",
                    "-bootclasspath", f"{platform_jar}{os.pathsep}{lambda_jar}",
                    "-cp", str(zxing_jar), "-d", td, *java_files,
                ],
                check=True,
            )


def test_all_browser_qa_scripts_honor_px_chromium_executable():
    import ast
    from pathlib import Path

    scripts = sorted(Path("tests").glob("browser_*.py"))
    assert len(scripts) >= 59
    for script in scripts:
        src = script.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(script))
        if "chromium.launch" not in src:
            continue
        assert "PX_CHROMIUM_EXECUTABLE" in src, f"{script} missing PX_CHROMIUM_EXECUTABLE"
        has_top_os = any(
            isinstance(node, ast.Import) and any(alias.name == "os" for alias in node.names)
            for node in tree.body
        ) or any(
            isinstance(node, ast.Try) and "import os" in (ast.get_source_segment(src, node) or "")
            for node in tree.body
        )
        assert has_top_os, f"{script} missing top-level import os"
        doc = ast.get_docstring(tree) or ""
        assert "import os" not in doc, f"{script} docstring polluted with import os"


def test_admin_forms_guard_against_double_submit():
    from pathlib import Path

    admin = Path("web/admin.mjs").read_text(encoding="utf-8")
    campaigns = Path("web/admin-campaigns.mjs").read_text(encoding="utf-8")

    for guard in (
        "savingTheme=true;saveThemeBtn.disabled=true",
        "savingSurvey=true;saveSurveyBtn.disabled=true",
        "savingQuestion=true;saveQuestionBtn.disabled=true",
        "savingPoll=true;savePollBtn.disabled=true",
        "savingRecord=true;saveRecordBtn.disabled=true",
    ):
        assert guard in admin, f"Missing double-submit guard in web/admin.mjs: {guard}"

    for guard in (
        "creating=true;createBtn.disabled=true",
        "saving=true;saveBtn.disabled=true",
        "acting=true;actBtn.disabled=true",
    ):
        assert guard in campaigns, f"Missing double-submit guard in web/admin-campaigns.mjs: {guard}"


def test_pillow_cve_2026_137940_mitigated_and_tiff_rejected():
    """Verify CVE-2026-137940 (Pillow ImageMath mode-I TIFF DIV_I/MOD_I) is unreachable."""
    import ast
    import base64
    from io import BytesIO
    from pathlib import Path
    import pytest
    from PIL import Image
    from app.application.certificate_rendering import image_data
    from app.application.self_certificate_asset_worker import AssetError, raster
    from app.domain.errors import InvalidInput
    from app.infrastructure.tenant_chat_artifacts import validate_payload

    for root in (Path("app"), Path("tools")):
        for path in sorted(root.rglob("*.py")):
            src = path.read_text(encoding="utf-8")
            assert "ImageMath" not in src, f"Forbidden PIL.ImageMath reference in {path}"

    open_calls = 0
    for path in sorted(Path("app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "open"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "Image"
            ):
                open_calls += 1
                fmt_kw = next((kw for kw in node.keywords if kw.arg == "formats"), None)
                assert fmt_kw is not None, f"{path}:{node.lineno} Image.open missing formats allowlist"
                formats = ast.literal_eval(fmt_kw.value)
                assert set(formats) <= {"PNG", "JPEG"}, f"{path}:{node.lineno} disallowed formats {formats}"
    assert open_calls >= 9

    # Build a mode-I TIFF carrying INT32_MIN (the CVE-2026-137940 trigger input)
    # and prove all image entry points reject it.
    buf = BytesIO()
    img = Image.new("I", (2, 2))
    img.putpixel((0, 0), -2147483648)
    img.save(buf, format="TIFF")
    tiff_bytes = buf.getvalue()

    with pytest.raises(AssetError):
        raster(tiff_bytes, "background")
    with pytest.raises(AssetError):
        raster(tiff_bytes, "stamp")
    with pytest.raises(InvalidInput):
        validate_payload(tiff_bytes, "image/png")
    with pytest.raises(InvalidInput):
        image_data("data:image/png;base64," + base64.b64encode(tiff_bytes).decode())


def test_browser_scripts_write_generated_evidence_under_qa_not_tracked_artifacts():
    """Browser QA scripts must not overwrite tracked artifacts/ bytes (breaks CI provenance)."""
    from pathlib import Path

    for path in sorted(Path("tests").glob("browser_*.py")):
        src = path.read_text(encoding="utf-8")
        assert "artifacts/" not in src, f"{path} writes to tracked artifacts/ instead of qa/"

    workflow = Path(".github/workflows/guest-qr-ci.yml").read_text(encoding="utf-8")
    assert "qa/account-settings/" in workflow
    assert "artifacts/account-settings/" not in workflow






