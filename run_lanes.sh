#!/usr/bin/env bash
# Run a campaign on LANES isolated client/server pairs in parallel (root). usage: run_lanes.sh TEMPLATE LANES
# Every lane has its own network namespaces, emulator process and server; one lane = one or more whole rounds.
set -uo pipefail
T="$1"; L="$2"; mkdir -p runs/cfg
for i in $(seq 0 $((L-1))); do bash scripts/lane_up.sh "$i" "$((1000+i))" || exit 1; done
P=()
for i in $(seq 0 $((L-1))); do c="runs/cfg/$(basename "$T" .toml.in).$i.toml"; sed -e "s/{lane}/$i/g" -e "s/{seed}/$((${SEED:-20260101}+i))/" "$T" > "$c"
  ip netns exec "pqc$i" python3 python/run_campaign.py "$c" > "runs/cfg/$(basename "$c").log" 2>&1 & P+=($!); done
R=0; for p in "${P[@]}"; do wait "$p" || R=1; done
mkdir -p runs/emu; for i in $(seq 0 $((L-1))); do cp "/tmp/pqclane/$i/stats" "runs/emu/$(basename "$T" .toml.in).$i.csv"; bash scripts/lane_down.sh "$i"; done
echo "finished, status $R"; exit $R
