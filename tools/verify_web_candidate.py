"""Focused local web checks. Run with .venv/bin/python tools/verify_web_candidate.py.

Requires the QA runtime, Node, and Playwright Chromium or PX_CHROMIUM_EXECUTABLE.
Runs against the working tree, including uncommitted changes. No GitHub access,
deployment, or release attestation. Hosted matrices and native gates remain separate.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
NODE_TESTS = (
    'sdk_js_test', 'livewall_smoke', 'storyboard_core_smoke', 'storyboard_ui_contract',
    'session_ui_contract', 'uhef_help_contract', 'event_calendar', 'agenda_state', 'agenda_transfer',
)
PYTHON_TESTS = (
    'tests/test_architecture.py', 'tests/test_domain.py', 'tests/test_use_cases.py',
    'tests/test_api_contract.py', 'tests/test_access_ui_contract.py',
    'tests/test_phone_account_ui_contract.py', 'tests/test_public_site_integration.py',
    'tests/test_uhef_help.py', 'tests/test_pwa_install_contract.py', 'test_public_journey.py',
    'tests/test_invitations_ui_contract.py', 'tests/test_certificate_spreadsheet.py',
    'tests/test_certificates.py::test_server_exports_and_private_image_snapshot',
    'tests/test_metrics_reporting_privacy.py', 'tests/test_guest_frontend_security.py',
    'tests/test_workspace_schedule.py', 'tests/test_postgres_pitr_rehearsal.py', 'tests/test_readiness_boundaries.py',
    'tests/test_session_resources.py', 'tests/test_shared_auth_runtime.py',
    'tests/test_shared_organizer_authorization.py', 'tests/test_pilot.py::test_each_csv_template_valid',
    'tests/test_pilot.py::test_xlsx_template_is_valid', 'tests/test_pilot.py::test_import_stale_preview_blocked',
    'tests/test_guest_pass_isolation.py', 'tests/test_invitation_delta_regressions.py',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='New directory for local results and screenshots')
    args = parser.parse_args()
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=False)
    else:
        output = Path(tempfile.mkdtemp(prefix='eventna-web-'))
    print(f'Local results in {output}', flush=True)
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join((str(ROOT), str(ROOT / 'tests')))
    env['PULSEX_CONTRACT_ARTIFACT_DIR'] = str(output / 'contracts')
    env['PX_QA_OUTPUT'] = str(output / 'screens')
    if not env.get('PX_CHROMIUM_EXECUTABLE') and shutil.which('chromium'):
        env['PX_CHROMIUM_EXECUTABLE'] = shutil.which('chromium')
    python = sys.executable
    results = {}

    def check(label, *cmd):
        print(f'Checking {label}', flush=True)
        try:
            result = subprocess.run(cmd, cwd=ROOT, env=env, check=False)
        except OSError as exc:
            print(exc, file=sys.stderr)
            results[label] = 'unavailable'
        else:
            results[label] = 'passed' if result.returncode == 0 else 'failed'

    check('observability', python, 'tools/verify_shared_observability.py')
    check('source locks', python, 'tools/verify_consolidation_assets.py')
    check('Python syntax', python, '-m', 'compileall', '-q', 'app', 'tests', 'tools', 'run.py')
    for pattern in ('web/*.mjs', 'sdk/javascript/*.mjs', 'tests/*.mjs', 'web/sw.js', 'web/public-site/experience.js'):
        paths = sorted(ROOT.glob(pattern))
        if not paths:
            results[pattern] = 'missing'
        for path in paths:
            check(path.relative_to(ROOT).as_posix(), 'node', '--check', str(path))
    for name in NODE_TESTS:
        check(name, 'node', f'tests/{name}.mjs')
    junit = output / 'pytest.xml'
    check('pytest', python, '-m', 'pytest', '-q', '-rs', '-p', 'no:cacheprovider',
          '--tb=short', f'--junitxml={junit}', *PYTHON_TESTS)
    if results['pytest'] == 'passed':
        cases = ElementTree.parse(junit).findall('.//testcase')
        if not cases or any(case.find('skipped') is not None for case in cases):
            results['pytest'] = 'incomplete'
    check('responsive browser', python, 'tests/browser_interface.py')
    check('event agenda', python, 'tests/browser_event_agenda.py')
    check('schedule review', python, 'tests/browser_schedule_review.py')
    check('session resources', python, 'tests/browser_session_resources.py')
    check('invitation responses', python, 'tests/browser_invitation_responses.py')
    check('gate selection', python, 'tests/browser_gate_selection.py')
    check('gate reconciliation', python, 'tests/browser_gate_reconciliation.py')
    check('agenda transfer', python, 'tests/browser_agenda_transfer.py')
    check('workspace schedule', python, 'tests/browser_workspace_schedule.py')
    report = {'scope': 'local web working tree only', 'checks': results}
    (output / 'checks.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    failures = [name for name, state in results.items() if state != 'passed']
    if failures:
        print('Incomplete or failed checks:', ', '.join(failures), file=sys.stderr)
        return 1
    print('Local web checks passed. Hosted checks and release approval are separate.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
