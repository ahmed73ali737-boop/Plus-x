set -eu
export LD_LIBRARY_PATH=/tmp/plusx-postgres18/lib
export PATH=/tmp/plusx-qa/bin:/tmp/plusx-postgres18/bin:/tmp/plusx-pg18-client/usr/lib/postgresql/18/bin:$PATH
platform_pgdir=$(mktemp -d /tmp/plusx-completion-pg.XXXXXX)
initdb -D "$platform_pgdir/data" -L /tmp/plusx-postgres18/share/postgresql -U testuser -A trust --no-locale -E UTF8 > "$platform_pgdir/init.log"
pg_ctl -D "$platform_pgdir/data" -o "-k $platform_pgdir -h 127.0.0.1 -p 55561" -l "$platform_pgdir/server.log" -w start
trap 'pg_ctl -D "$platform_pgdir/data" -m fast -w stop' EXIT
createdb -h127.0.0.1 -p55561 -Utestuser plusx_test
export PX_POSTGRES_TEST_URL=postgresql+psycopg://testuser@127.0.0.1:55561/plusx_test
export PX_ALLOW_POSTGRES_TEST_RESET=YES
export PYTHONPATH=.:tests
export PX_TENANT_TEST_DATABASE_URL=$PX_POSTGRES_TEST_URL
export PX_SUPPORT_TEST_DATABASE_URL=$PX_POSTGRES_TEST_URL
export PX_CATALOG_TEST_URL=$PX_POSTGRES_TEST_URL
export PX_ALLOW_CATALOG_TEST_DATABASE=YES
export PX_ACCOUNT_REQUEST_TEST_DATABASE_URL=$PX_POSTGRES_TEST_URL
python -m pytest -q tests/test_subscription_reactivation.py tests/test_billing_party.py tests/test_subscription_reminders.py tests/test_tenant_usage.py tests/test_scheduled_plan_change.py tests/test_subscription_cancellation.py tests/test_tenant_audit_exports_async.py tests/test_tenant_chat_files.py tests/test_tenant_notifications.py tests/test_tenant_support_policy.py tests/test_tenant_renewal.py tests/test_tenant_support.py tests/test_tenant_billing.py tests/test_tenant_billing_preview.py tests/test_tenant_billing_history.py tests/test_proration_preview.py tests/test_recurring_renewal.py tests/test_tenant_overview.py tests/test_tenant_support_automation.py tests/test_subscription_access_policy.py tests/test_commercial_plan_catalog.py tests/test_tenant_features.py tests/test_tenant_event_channels.py tests/test_tenant_channel_operations.py tests/test_tenant_audit.py tests/test_tenant_channel_costs.py --junitxml=/workspace/Plus-x-s0-completion-evidence/native-integrated.xml
python -m pytest -q tests/test_recurring_integration.py --junitxml=/workspace/Plus-x-s0-completion-evidence/native-cross-feature.xml
python tests/postgres_native_acceptance.py
python tests/postgres_invitations_acceptance.py
python tests/postgres_upgrade_rehearsal.py
