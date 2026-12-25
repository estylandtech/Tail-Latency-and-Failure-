#!/usr/bin/env bash
# Equivalence campaign: 2 profiles x 50 links in parallel (root).
set -uo pipefail
T=(poor severe); L=100; mkdir -p runs/cfg runs/emu
for i in $(seq 0 $((L-1))); do bash scripts/lane_up.sh "$i" "$((9000+i))" || exit 1; done
P=(); for i in $(seq 0 $((L-1))); do t=equiv_${T[$((i%2))]}; k=$((i/2)); c="runs/cfg/$t.$k.toml"
  sed -e "s#/lane{lane}#/lane$k#" -e "s/{lane}/$i/g" -e "s/{seed}/$((20270101+i))/" "config/$t.toml.in" > "$c"
  ip netns exec "pqc$i" python3 python/run_campaign.py "$c" > "$c.log" 2>&1 & P+=($!); done
R=0; for p in "${P[@]}"; do wait "$p" || R=1; done
for i in $(seq 0 $((L-1))); do cp "/tmp/pqclane/$i/stats" "runs/emu/equiv_${T[$((i%2))]}.$((i/2)).csv"; bash scripts/lane_down.sh "$i"; done
echo "finished, status $R"
