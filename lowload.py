#!/usr/bin/env python3
"""Four links at a time against the 100-link equivalence campaign, poor profile. usage: lowload.py"""
import numpy as np, pandas as pd, glob
def load(ds):
    D = []
    for d in ds: t = pd.read_csv(d + "/trials.csv").merge(pd.read_csv(d + "/blocks.csv")[["block_id", "loss_model"]], on="block_id"); t["lane"] = d; D.append(t)
    D = pd.concat(D); D = D[D.is_warmup == 0]; D["t"] = np.where(D.success == 1, D.total_ms, 10000.); D["u"] = D.lane + D.block_id.astype(str); return D
a, b = load(sorted(glob.glob("runs/lowload/lane*"))), load(sorted(glob.glob("runs/equiv_poor/lane*"))); rng = np.random.default_rng(12345)
for m in ("uniform", "bursty_r02"):
    for g in ("X25519", "X25519MLKEM768"):
        r = []
        for x in (a, b):
            x = x[(x.loss_model == m) & (x.group_req == g)]; A = np.array([v.t.to_numpy() for _, v in x.groupby("u")]); base = np.percentile(A[A < 10000], 5); dl = (A > base + 60).mean(1); I = rng.integers(0, len(A), (4000, len(A)))
            r.append((A.size, np.median(A), 100 * dl.mean(), 100 * dl[I].mean(1), np.percentile(A, 95), np.percentile(A, 99)))
        d = r[0][3] - r[1][3]; print(m, g, "n", r[0][0], r[1][0], "p50", r[0][1].round(2), r[1][1].round(2), "| delayed", r[0][2].round(2), r[1][2].round(2), "diff CI", np.percentile(d, [2.5, 97.5]).round(2), "| p95", r[0][4].round(0), r[1][4].round(0), "| p99", r[0][5].round(0), r[1][5].round(0))
