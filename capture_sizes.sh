#!/usr/bin/env bash
# Message sizes and packets per flight for every group (manuscript table "Handshake flights on the wire").
# Run as root on any Linux host with iproute2, ethtool, tcpdump and python3-dpkt, from the harness folder, after
# building bin/ and certs/. Uses a virtual Ethernet pair with offload disabled, so segments appear as sent. No loss.
set -euo pipefail
OUT="${1:-wire}"; N="${2:-200}"; mkdir -p "$OUT"; rm -f "$OUT"/trials.csv
cleanup() { [ -n "${S:-}" ] && kill "$S" 2>/dev/null; ip netns del pqcsrv 2>/dev/null; ip link del pqc0 2>/dev/null; true; }
trap cleanup EXIT
ip netns add pqcsrv; ip link add pqc0 type veth peer name pqc1; ip link set pqc1 netns pqcsrv
ip addr add 10.9.0.1/24 dev pqc0; ip link set pqc0 up
ip netns exec pqcsrv ip addr add 10.9.0.2/24 dev pqc1; ip netns exec pqcsrv ip link set pqc1 up
ethtool -K pqc0 tso off gso off gro off tx off >/dev/null; ip netns exec pqcsrv ethtool -K pqc1 tso off gso off gro off tx off >/dev/null
ip netns exec pqcsrv bin/pqc_server --cert certs/server.pem --key certs/server.key --port 4433 >/dev/null 2>&1 & S=$!
sleep 1; id=0
for mss in 0 1200 900; do for g in X25519 MLKEM512 MLKEM768 X25519MLKEM768 MLKEM1024 SecP384r1MLKEM1024; do
  id=$((id+1)); tcpdump -U --immediate-mode -B 8192 -i pqc0 -w "$OUT/$g.$mss.pcap" tcp port 4433 2>/dev/null & T=$!; sleep 1
  opt=(); [ "$mss" != 0 ] && opt=(--mss "$mss")
  bin/pqc_client --host 10.9.0.2 --port 4433 --group "$g" --ca certs/ca.pem --n "$N" --timeout-ms 5000 --pace-ms 3 --block-id "$id" --label size --out "$OUT/trials.csv" "${opt[@]}" 2>/dev/null
  sleep 1; kill "$T"; wait "$T" 2>/dev/null || true
  python3 python/parse_pcap.py "$OUT/$g.$mss.pcap" --out "$OUT/$g.$mss.flows.csv"
done; done
python3 - "$OUT" <<'PY'
import csv, glob, os, statistics as st, sys
w = csv.writer(open(os.path.join(sys.argv[1], "wire_sizes.csv"), "w", newline=""))
w.writerow(["group", "mss_set", "handshakes", "ch_bytes_median", "ch_packets", "server_flight_bytes_median", "server_flight_bytes_min", "server_flight_bytes_max", "server_flight_packets"])
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.flows.csv"))):
    g, m = os.path.basename(f).split(".")[:2]; r = list(csv.DictReader(open(f))); c = lambda k: [int(x[k]) for x in r]
    s = c("server_flight_bytes")
    w.writerow([g, m, len(r), st.median(c("ch_bytes")), "/".join(map(str, sorted(set(c("ch_segments"))))), st.median(s), min(s), max(s), "/".join(map(str, sorted(set(c("server_flight_segments")))))])
PY
echo "wrote $OUT/wire_sizes.csv"
