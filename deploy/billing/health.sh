#!/bin/sh
set -eu
set --
if [ -n "${STATE_DIRECTORY:-}" ]; then
    set -- --report-dir "$STATE_DIRECTORY"
fi
if [ -n "${PX_CADENCE_RUNS:-}" ]; then
    set -- "$@" --cadence-runs "$PX_CADENCE_RUNS" --max-gap-seconds "${PX_MAX_GAP_SECONDS:-420}"
fi
exec "${PX_PYTHON:-/usr/bin/python3}" tools/tenant_renewal_worker.py --health preview "$@" \
    --stale-minutes "${PX_STALE_MINUTES:-30}" --sweep-minutes "${PX_SWEEP_MINUTES:-120}"
