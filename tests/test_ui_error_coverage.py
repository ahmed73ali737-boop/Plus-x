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
    proc = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True)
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


