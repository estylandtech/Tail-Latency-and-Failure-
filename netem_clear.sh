#!/usr/bin/env bash
# usage: netem_clear.sh "<iface1,iface2>"
set -uo pipefail
IFS=',' read -ra L <<< "${1:?interfaces}"
for i in "${L[@]}"; do tc qdisc del dev "$i" root 2>/dev/null || true; done
