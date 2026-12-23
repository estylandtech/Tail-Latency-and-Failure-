#!/usr/bin/env bash
# One isolated client/server pair joined by the user-space emulator. usage: lane_up.sh ID SEED   (root)
set -euo pipefail
i="$1"; d="/tmp/pqclane/$i"; mkdir -p "$d"; echo "limit 1000" > "$d/ctl"; : > "$d/stats"
for s in c s; do ip netns add "pq$s$i"; done
bin/uemu "tc$i" "ts$i" "$d/ctl" "$d/stats" "$2" & echo $! > "$d/emu.pid"
for _ in $(seq 100); do ip link show "ts$i" >/dev/null 2>&1 && break; sleep 0.05; done
for s in c s; do
  n="pq$s$i"; dev="t$s$i"; [ $s = c ] && a=1 || a=2
  ip link set "$dev" netns "$n"
  ip netns exec "$n" sysctl -qw net.ipv4.tcp_no_metrics_save=1 net.ipv4.ip_local_port_range="1024 65535"
  ip netns exec "$n" ip addr add "10.9.0.$a/24" dev "$dev"; ip netns exec "$n" ip link set "$dev" mtu 1500 txqueuelen 1000 up; ip netns exec "$n" ip link set lo up
done
ip netns exec "pqs$i" bin/pqc_server --cert certs/server.pem --key certs/server.key --port 4433 >/dev/null 2>&1 & echo $! > "$d/srv.pid"
sleep 0.3
