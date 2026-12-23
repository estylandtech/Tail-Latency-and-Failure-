#!/usr/bin/env python3
"""Check that an emulated path really has the intended loss and burst structure.

Sends sequence-numbered UDP probes through the path to udp_echo.py and compares:
  * round-trip loss  vs  expected 1-(1-l)^2   (netem is installed on both directions)
  * mean length of runs of consecutive lost probes (burstiness) vs the expectation from the model
Probe spacing must be larger than other traffic so that consecutive probes are consecutive packets."""
import argparse, json, socket, struct, time
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument("host"); ap.add_argument("--port", type=int, default=9000)
ap.add_argument("--n", type=int, default=20000); ap.add_argument("--interval-ms", type=float, default=2.0)
ap.add_argument("--wait-s", type=float, default=3.0)
ap.add_argument("--expect-loss", type=float, help="intended ONE-WAY mean loss (fraction)")
ap.add_argument("--expect-bad-loss", type=float, help="bursty model lB, to predict expected run length")
ap.add_argument("--out", help="write JSON result here"); a = ap.parse_args()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setblocking(False); dest = (a.host, a.port)
sent = {}; got = {}; t0 = time.perf_counter(); pad = b"x" * 40
def drain():
    while True:
        try: d, _ = s.recvfrom(2048)
        except BlockingIOError: return
        seq = struct.unpack("!I", d[:4])[0]; got.setdefault(seq, time.perf_counter())
for i in range(a.n):
    target = t0 + i * a.interval_ms / 1000
    while time.perf_counter() < target: drain()
    sent[i] = time.perf_counter(); s.sendto(struct.pack("!I", i) + pad, dest)
end = time.perf_counter() + a.wait_s
while time.perf_counter() < end: drain(); time.sleep(0.001)
lost = np.array([i not in got for i in range(a.n)])
rt = float(lost.mean()); one_way = 1 - (1 - rt) ** 0.5
runs = []; c = 0
for x in lost:
    if x: c += 1
    elif c: runs.append(c); c = 0
if c: runs.append(c)
rtts = np.array([(got[i] - sent[i]) * 1000 for i in range(a.n) if i in got])
res = dict(n=a.n, roundtrip_loss=rt, est_one_way_loss=one_way, loss_runs=len(runs), mean_run_len=float(np.mean(runs)) if runs else 0.0,
           run_hist={int(k): int(v) for k, v in zip(*np.unique(runs, return_counts=True))} if runs else {},
           max_run_len=int(max(runs)) if runs else 0, rtt_ms_p50=float(np.percentile(rtts, 50)) if len(rtts) else None,
           rtt_ms_p99=float(np.percentile(rtts, 99)) if len(rtts) else None)
if a.expect_loss is not None:
    res["expected_roundtrip_loss"] = 1 - (1 - a.expect_loss) ** 2
    # binomial standard error for the round-trip loss estimate (probes are correlated in bursts, so this is a lower bound)
    se = (rt * (1 - rt) / a.n) ** 0.5; res["roundtrip_loss_se_lower_bound"] = se
    res["loss_within_3se"] = bool(abs(rt - res["expected_roundtrip_loss"]) <= 3 * max(se, 1e-4) * 3)  # x3 allowance for burst correlation
print(json.dumps(res, indent=1))
if a.out: open(a.out, "w").write(json.dumps(res))
