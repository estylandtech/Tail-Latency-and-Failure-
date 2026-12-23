#!/usr/bin/env bash
# Time-clocked campaign: 3 profiles x 50 links in parallel (root).
set -uo pipefail
T=(typical poor severe); L=150; mkdir -p runs/cfg runs/emu
for i in $(seq 0 $((L-1))); do bash scripts/lane_up.sh "$i" "$((5000+i))" || exit 1; done
P=(); for i in $(seq 0 $((L-1))); do t=time_${T[$((i%3))]}; k=$((i/3)); c="runs/cfg/$t.$k.toml"
  sed -e "s#/lane{lane}#/lane$k#" -e "s/{lane}/$i/g" -e "s/{seed}/$((20261223+i))/" "config/$t.toml.in" > "$c"
  ip netns exec "pqc$i" python3 python/run_campaign.py "$c" > "$c.log" 2>&1 & P+=($!); done
R=0; for p in "${P[@]}"; do wait "$p" || R=1; done
for i in $(seq 0 $((L-1))); do cp "/tmp/pqclane/$i/stats" "runs/emu/time_${T[$((i%3))]}.$((i/3)).csv"; bash scripts/lane_down.sh "$i"; done
echo "finished, status $R"
