#!/usr/bin/env bash
# Run ON THE LINK EMULATOR (needs root / CAP_NET_ADMIN).
# usage: netem_apply.sh "<iface1,iface2>" "<netem arguments>"
# Installs the same netem qdisc on the egress of both interfaces so that each direction is impaired.
set -euo pipefail
IFACES="${1:?interfaces, comma separated}"; ARGS="${2:?netem arguments}"
IFS=',' read -ra L <<< "$IFACES"
for i in "${L[@]}"; do tc qdisc replace dev "$i" root netem $ARGS; done
for i in "${L[@]}"; do tc qdisc show dev "$i" | head -1; done
