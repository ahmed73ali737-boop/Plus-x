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
test "$(git rev-parse HEAD^{tree})" = 4780c08288b9e47a56b57338e649bea437714840
echo exact-candidate-tree-verified
ln -sfn /app/tests/offline-runtime/node_modules tests/offline-runtime/node_modules
export PYTHONPATH=.:tests
node --version
python -c "import json,subprocess; assert subprocess.check_output(['node','--version'],text=True).strip()=='v'+json.load(open('ops/build-toolchain.json'))['node']"
python -m pip install --user --require-hashes --no-deps -r requirements/locks/qa-postgres.txt
python tools/generate_openapi.py --check
python tests/browser_tenants.py
python tests/browser_tenant_ownership.py
python tests/browser_tenant_lifecycle.py
python tests/browser_tenant_operations.py
python tests/browser_tenant_setup_screens.py
python tests/browser_tenant_communications.py
python tests/browser_tenant_workflows.py
python tests/browser_tenant_overview.py
python tests/browser_tenant_support_automation.py
python tests/browser_organization_scope.py
python tests/browser_guest_profiles.py
python tests/browser_plan_catalog.py
python tests/browser_subscription_access.py
python tests/browser_proration_preview.py
python tests/browser_subscription_cancellation.py
python tests/browser_subscription_reactivation.py
python tests/browser_billing_party.py
python tests/browser_subscription_reminders.py
python tests/browser_tenant_usage.py
python tests/browser_scheduled_plan_change.py
python tests/browser_tenant_event_channels.py
python tests/browser_tenant_channel_costs.py
python tests/browser_tenant_support.py
python tests/browser_public_plans.py
python tests/browser_tenant_audit.py
python tests/browser_uhef_help.py
