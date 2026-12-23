#!/usr/bin/env bash
# Like lane_up.sh, but the link is a router namespace with NetEm on both egress interfaces. usage: lane_up_netem.sh ID
set -euo pipefail
i="$1"; d="/tmp/pqclane/$i"; mkdir -p "$d"; : > "$d/stats"; echo netem > "$d/kind"
for s in c r s; do ip netns add "pq$s$i"; ip -n "pq$s$i" link set lo up; done
ip link add "a$i" type veth peer name "b$i"; ip link add "x$i" type veth peer name "y$i"
ip link set "a$i" netns "pqc$i"; ip link set "b$i" netns "pqr$i"; ip link set "x$i" netns "pqr$i"; ip link set "y$i" netns "pqs$i"
ip -n "pqc$i" addr add 10.9.0.1/30 dev "a$i"; ip -n "pqr$i" addr add 10.9.0.2/30 dev "b$i"; ip -n "pqr$i" addr add 10.9.1.1/30 dev "x$i"; ip -n "pqs$i" addr add 10.9.1.2/30 dev "y$i"
for p in "c a" "r b" "r x" "s y"; do set -- $p; ip netns exec "pq$1$i" ethtool -K "$2$i" tso off gso off gro off tx off >/dev/null 2>&1; ip -n "pq$1$i" link set "$2$i" up; done
ip netns exec "pqr$i" sysctl -qw net.ipv4.ip_forward=1
ip -n "pqc$i" route add default via 10.9.0.2; ip -n "pqs$i" route add default via 10.9.1.1
for s in c s; do ip netns exec "pq$s$i" sysctl -qw net.ipv4.tcp_no_metrics_save=1 net.ipv4.ip_local_port_range="1024 65535"; done
ip netns exec "pqs$i" bin/pqc_server --cert certs/server.pem --key certs/server.key --port 4433 >/dev/null 2>&1 & echo $! > "$d/srv.pid"
sleep 0.3
