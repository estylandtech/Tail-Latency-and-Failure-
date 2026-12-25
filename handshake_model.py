#!/usr/bin/env python3
"""Handshake loss model of the paper: closed forms, the recovery model (bin/hsmodel) and the calibration of time-clocked bursts.
usage: handshake_model.py calibrate OUT.csv      nominal loss for which the packets of a handshake see the profile's mean loss, with predictions
"""
import subprocess, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; LB, LG = 0.5, 0.0005
PROFILES = {"typical": dict(rtt=60, rate=5000, loss=.005, pace=500), "poor": dict(rtt=120, rate=2000, loss=.02, pace=400), "severe": dict(rtt=250, rate=500, loss=.06, pace=200)}
GROUPS = {"X25519": (1, 1, 230, 816), "MLKEM768": (1, 2, 1374, 1892), "X25519MLKEM768": (1, 2, 1406, 1924)}   # ClientHello and server-flight packets, bytes
COLS = ["delayed", "gt1s", "fail", "p50", "p95", "p99", "mean_delay", "loss", "q_retx", "rep_syn", "rep_data"]
def share(mean): return (mean - LG) / (LB - LG)
def p_delay(kind, mean, x, m, k, gap):
    """Closed form: probability that at least one critical packet (SYN, SYN-ACK, m + k flight packets) is lost.
    kind: "uniform" | "packets" (x = r) | "time" (x = mean bad period, ms). gap = ms between SYN and ClientHello (about one RTT)."""
    if kind == "uniform": return 1 - (1 - mean) ** (2 + m + k)
    b = share(mean); pi = np.array([1 - b, b]); L = np.diag([1 - LG, 1 - LB]); I = np.eye(2); Pi = np.vstack([pi, pi])
    if kind == "packets": e = 1 - x - x * b / (1 - b); step = Pi + (I - Pi) * e; first = step @ step; within = step   # one pure ACK in between
    else: first = Pi + (I - Pi) * np.exp(-gap / (x * (1 - b))); within = I
    ok = lambda n: (pi @ L @ first @ L @ np.linalg.matrix_power(within @ L, n - 1)).sum()
    return 1 - ok(m) * ok(k)
def q_repeat(kind, mean, x, wait):
    """Closed form: probability that a packet resent `wait` ms after a loss is lost again (no other packet in between)."""
    if kind == "uniform": return mean
    b = share(mean); V = b * (1 - b) * (LB - LG) ** 2
    rho = 1 - x - x * b / (1 - b) if kind == "packets" else np.exp(-wait / (x * (1 - b)))
    return mean + V / mean * rho
def repeat_stage(kind, mean, x, wait):
    """Closed form: probability that a stage of one packet each way (SYN and SYN-ACK, or a one-packet ClientHello and server flight)
    that has failed once fails again. The first loss is in either direction; the other direction then loses its packet with the mean rate."""
    q = q_repeat(kind, mean, x, wait); l = mean
    return ((q + (1 - q) * l) + (1 - l) * q) / (2 - l)
def d_star(mean, r, wait):
    """Closed form: mean time-clocked bad period (ms) equivalent to packet-clocked bursts with exit probability r, for a resend after `wait` ms."""
    b = share(mean); return -wait / ((1 - b) * np.log(1 - r - r * b / (1 - b)))
def recovery(kind, mean, x, prof, group, pace=0, n=1_000_000, seed=1):
    p = PROFILES[prof]; a = [ROOT / "bin/hsmodel", {"uniform": "u", "packets": "p", "time": "t"}[kind], mean, x, LB, LG, p["rtt"], p["rate"], *GROUPS[group], pace, n, seed]
    return dict(zip(COLS, map(float, subprocess.run(list(map(str, a)), capture_output=True, text=True, check=True).stdout.split())))
if __name__ == "__main__" and sys.argv[1:2] == ["calibrate"]:
    out = open(sys.argv[2], "w"); out.write("profile,model,x,nominal,group,p_delay_closed," + ",".join(COLS) + "\n")
    for prof, p in PROFILES.items():
        for kind, x in [("uniform", 0), ("packets", .2)] + [("time", b) for b in (50, 100, 250, 500, 1000)]:
            nom = p["loss"]
            if kind == "time":
                for _ in range(6):
                    seen = np.mean([recovery(kind, nom, x, prof, g, p["pace"], 3_000_000)["loss"] for g in GROUPS]); nom *= p["loss"] / seen
            for g, s in GROUPS.items():
                r = recovery(kind, nom, x, prof, g, p["pace"], 3_000_000); out.write(f"{prof},{kind},{x},{nom:.6f},{g},{p_delay(kind, nom, x, s[0], s[1], p['rtt']):.5f}," + ",".join(f"{r[c]:.5f}" for c in COLS) + "\n")
if __name__ == "__main__" and sys.argv[1:2] == ["equivalence"]:   # design and predictions of the equivalence campaign: equivalence OUT.csv
    out = open(sys.argv[2], "w"); out.write("profile,name,model,x,nominal,group,closed_syn,closed_data," + ",".join(COLS) + "\n")
    for prof in ("poor", "severe"):
        p = PROFILES[prof]; W = p["rtt"] + max(2 * p["rtt"], 200); cells = [("uniform", "uniform", 0)]
        for r in (.2, .5):
            tag = f"r{int(10 * r):02d}"; cells += [(f"bursty_{tag}", "packets", r), (f"bursty_{tag}_data", "time", round(d_star(p["loss"], r, W))), (f"bursty_{tag}_syn", "time", round(d_star(p["loss"], r, 1000)))]
        for name, kind, x in cells:
            nom = p["loss"]
            if kind == "time":
                for _ in range(6): nom *= p["loss"] / np.mean([recovery(kind, nom, x, prof, g, p["pace"], 4_000_000)["loss"] for g in ("X25519", "X25519MLKEM768")])
            for g in ("X25519", "X25519MLKEM768"):
                r = recovery(kind, nom, x, prof, g, p["pace"], 4_000_000); out.write(f"{prof},{name},{kind},{x},{nom:.6f},{g},{repeat_stage(kind, nom, x, 1000):.5f},{repeat_stage(kind, nom, x, W):.5f}," + ",".join(f"{r[c]:.5f}" for c in COLS) + "\n")
if __name__ == "__main__" and sys.argv[1:2] == ["evaluate"]:   # evaluate FIXED.csv OUT.csv: same nominal loss, corrected failure marker
    import csv
    rows = list(csv.DictReader(open(sys.argv[2]))); w = csv.DictWriter(open(sys.argv[3], "w", newline=""), rows[0]); w.writeheader()
    for r in rows:
        r.update({k: f"{v:.5f}" for k, v in recovery(r["model"], float(r["nominal"]), float(r["x"]), r["profile"], r["group"], PROFILES[r["profile"]]["pace"], 3_000_000).items()}); w.writerow(r)
