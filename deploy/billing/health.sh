#!/bin/sh
set -eu
set --
if [ -n "${STATE_DIRECTORY:-}" ]; then
    set -- --report-dir "$STATE_DIRECTORY"
fi
exec "${PX_PYTHON:-/usr/bin/python3}" tools/tenant_renewal_worker.py --health preview "$@" \
    --stale-minutes "${PX_STALE_MINUTES:-30}" --sweep-minutes "${PX_SWEEP_MINUTES:-120}"
