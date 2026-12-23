#!/usr/bin/env python3
"""UDP echo server for verify_emulation.py (run on the TLS server host, through the emulated path).
--sim-loss lets you test the verifier itself without netem:  uniform:0.02  or  ge:p,r,lG,lB  (server-side drops)."""
import argparse, random, socket
ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=9000); ap.add_argument("--bind", default="0.0.0.0")
ap.add_argument("--sim-loss", default=""); a = ap.parse_args()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind((a.bind, a.port)); rnd = random.Random(1); bad = False
kind, _, par = a.sim_loss.partition(":"); par = [float(x) for x in par.split(",")] if par else []
while True:
    data, addr = s.recvfrom(2048)
    if kind == "uniform" and rnd.random() < par[0]: continue
    if kind == "ge":
        p, r, lG, lB = par
        bad = (rnd.random() >= r) if bad else (rnd.random() < p)
        if rnd.random() < (lB if bad else lG): continue
    s.sendto(data, addr)
