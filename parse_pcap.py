#!/usr/bin/env python3
"""Per-handshake packet counts from a tcpdump capture taken on the client (or any point on the path).
usage: parse_pcap.py capture.pcap --port 4433 [--out flows.csv]
For each TCP flow to the server port: ClientHello bytes/segments (client payload before the first server
payload), server flight bytes/segments (server payload before the client's next payload), retransmitted
segments per direction (repeated sequence numbers), and time from SYN to the client's second flight."""
import argparse, csv, sys
import dpkt
ap = argparse.ArgumentParser(); ap.add_argument("pcap"); ap.add_argument("--port", type=int, default=4433); ap.add_argument("--out")
a = ap.parse_args()
f = open(a.pcap, "rb"); rd = dpkt.pcap.Reader(f); dl = rd.datalink()
flows = {}
for ts, buf in rd:
    try:
        pkt = dpkt.sll.SLL(buf).data if dl == 113 else (dpkt.ethernet.Ethernet(buf).data if dl == 1 else dpkt.ip.IP(buf))
        if not isinstance(pkt, dpkt.ip.IP) or not isinstance(pkt.data, dpkt.tcp.TCP): continue
        tcp = pkt.data
    except Exception:
        continue
    c2s = tcp.dport == a.port
    if not c2s and tcp.sport != a.port: continue
    key = (pkt.src, tcp.sport) if c2s else (pkt.dst, tcp.dport)
    fl = flows.setdefault(key, dict(t0=None, ev=[], seen_c=set(), seen_s=set(), rc=0, rs=0))
    if tcp.flags & dpkt.tcp.TH_SYN and c2s and not tcp.flags & dpkt.tcp.TH_ACK and fl["t0"] is None: fl["t0"] = ts
    n = len(tcp.data)
    if n:
        seen = fl["seen_c"] if c2s else fl["seen_s"]
        if tcp.seq in seen: fl["rc" if c2s else "rs"] += 1
        else: seen.add(tcp.seq); fl["ev"].append((ts, "c" if c2s else "s", n))
rows = []
for key, fl in flows.items():
    ev = fl["ev"]; ch = [e for e in ev]; i = 0
    cb = cs = sb = ss = 0
    while i < len(ev) and ev[i][1] == "c": cb += ev[i][2]; cs += 1; i += 1
    while i < len(ev) and ev[i][1] == "s": sb += ev[i][2]; ss += 1; i += 1
    t_end = ev[i][0] if i < len(ev) else None
    rows.append(dict(client=f"{key[0]!r}:{key[1]}", ch_bytes=cb, ch_segments=cs, server_flight_bytes=sb, server_flight_segments=ss,
                     retrans_c2s=fl["rc"], retrans_s2c=fl["rs"], syn_to_client_finished_ms=(t_end - fl["t0"]) * 1000 if (t_end and fl["t0"]) else ""))
w = csv.DictWriter(open(a.out, "w", newline="") if a.out else sys.stdout, fieldnames=list(rows[0]) if rows else ["client"]); w.writeheader(); w.writerows(rows)
