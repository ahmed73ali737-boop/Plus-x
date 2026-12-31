#!/bin/sh
# From the repository root. No host mounts, network, capabilities or KVM at runtime.
set -eu
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
local_docker() { docker --host=unix:///var/run/docker.sock "$@"; }
set --
if [ -n "${EVENTNA_CA_BUNDLE:-}" ]; then
    set -- --secret "id=proxy_ca,src=$EVENTNA_CA_BUNDLE"
fi
local_docker build "$@" -t eventna-isolation-app -f ops/Dockerfile .
local_docker build "$@" -t eventna-isolation-guest -f ops/Dockerfile.isolation .
# QEMU can exit successfully on a kernel panic. Require a guest-side success marker.
output=$(local_docker run --rm --network none --read-only --cap-drop=ALL \
    --security-opt=no-new-privileges --user 10001:10001 --pids-limit 64 --memory=1536m \
    eventna-isolation-guest)
printf '%s\n' "$output" | tr -d '\r'
printf '%s\n' "$output" | tr -d '\r' | grep -qx EVENTNA_ISOLATION_PASS
