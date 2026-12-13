#!/bin/sh
set -eu
rm -rf /tmp/pytest-of-pulsex
rm -rf /tmp/plusx-setup-clean
mkdir -p /tmp/plusx-setup-clean
tar -xf /tmp/candidate.tar -C /tmp/plusx-setup-clean
cd /tmp/plusx-setup-clean
git init -q
git config user.email qa@example.invalid
git config user.name 'Local QA'
git add -f .
git commit -qm 'Clean setup screens acceptance candidate'
test "$(git rev-parse HEAD^{tree})" = e47ab33c5a69c2a1f97619d32fdb3a095d3df8bd
echo exact-candidate-tree-verified
ln -sfn /app/tests/offline-runtime/node_modules tests/offline-runtime/node_modules
export PYTHONPATH=.:tests
node --version
python -c "import json,subprocess; assert subprocess.check_output(['node','--version'],text=True).strip()=='v'+json.load(open('ops/build-toolchain.json'))['node']"
python -m pip install --user --require-hashes --no-deps -r requirements/locks/qa-postgres.txt
python -m pytest -q --junitxml=/tmp/full-junit.xml
python tools/generate_openapi.py --check
python - <<'CHECK'
from pathlib import Path
from tools.build_provenance import report_verdict
v = report_verdict(Path('/tmp/full-junit.xml'), 'Linux')
print(v)
assert v['verified'], v
CHECK

python tests/browser_tenant_workflows.py
python tests/browser_tenant_support.py
python tests/browser_public_plans.py
python tests/browser_uhef_help.py

python tests/browser_tenant_overview.py
python tests/browser_plan_catalog.py
python tests/browser_tenant_operations.py

python tests/browser_tenant_support_automation.py

python tests/browser_subscription_access.py
python tests/browser_proration_preview.py
python tests/browser_subscription_cancellation.py
python tools/readiness_report.py

python tests/browser_tenant_communications.py

python tests/browser_tenant_event_channels.py

python tests/browser_tenant_channel_costs.py

python tests/browser_subscription_reactivation.py
python tests/browser_billing_party.py
python tests/browser_subscription_reminders.py
python tests/browser_tenant_usage.py
python tests/browser_scheduled_plan_change.py
