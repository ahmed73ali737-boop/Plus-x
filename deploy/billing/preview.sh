#!/bin/sh
# Bound each queue independently so a slow renewal cannot starve cancellation.
set -u
budget=${PX_QUEUE_SECONDS:-100}
case "$budget" in
    ''|0*|*[!0-9]*|????*) echo '{"error":"INVALID_QUEUE_TIMEOUT"}'; exit 2 ;;
esac
if [ "$budget" -gt 105 ]; then
    echo '{"error":"INVALID_QUEUE_TIMEOUT"}'
    exit 2
fi
preview() {
    queue=$1
    shift
    timeout --kill-after=5s "${budget}s" "${PX_PYTHON:-/usr/bin/python3}" \
        tools/tenant_renewal_worker.py --resume --minimum-interval "${PX_MIN_SECONDS:-240}" \
        --limit "${PX_LIMIT:-25}" --pages "${PX_PAGES:-2}" "$@" && return 0
    code=$?
    printf '{"queue":"%s","error":"PREVIEW_FAILED","exit":%s}\n' "$queue" "$code"
    return "$code"
}
status=0
preview renewals || status=$?
preview cancellations --cancellations || status=$?
exit "$status"
