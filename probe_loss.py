#!/usr/bin/env python3
"""One-way loss pattern of an emulated path: client sends numbered UDP packets, the receiver writes which arrived.
usage: probe_loss.py recv PORT OUT | probe_loss.py send HOST PORT N INTERVAL_MS"""
import socket, struct, sys, time
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
if sys.argv[1] == "recv":
    s.bind(("0.0.0.0", int(sys.argv[2]))); got = set(); n = 0
    while True:
        k, n = struct.unpack("!II", s.recv(100)[:8])
        if k == 0xFFFFFFFF: break
        got.add(k)
    open(sys.argv[3], "w").write("".join("1" if i in got else "0" for i in range(n)))
else:
    a = (sys.argv[2], int(sys.argv[3])); n = int(sys.argv[4]); dt = float(sys.argv[5]) / 1000; t = time.perf_counter()
    for i in range(n):
        s.sendto(struct.pack("!II", i, n) + b"x" * 40, a); t += dt; w = t - time.perf_counter()
        if w > 0: time.sleep(w)
    time.sleep(1)
    for i in range(60): s.sendto(struct.pack("!II", 0xFFFFFFFF, n), a); time.sleep(0.02)
