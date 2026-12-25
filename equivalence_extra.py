#!/usr/bin/env python3
"""Analyses of the equivalence campaign that were NOT in the plan. usage: equivalence_extra.py OUT_DIR   (after equivalence.py)
1. Hybrid against X25519 (p99, failure rate), one Holm family of 28. 2. Burst duration that matches the measured repeat rate of packet-clocked bursts,
by interpolation in log duration over campaigns 2 and 3. 3. Sensitivity of the model to the deviation of achieved loss."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); import handshake_model as H; from analyze import holm
out = Path(sys.argv[1]); R, B = 50, 10000; draw = np.random.default_rng(12345).integers(0, R, (B, R)); G = ("X25519", "X25519MLKEM768"); ci = lambda v: np.percentile(v, [2.5, 97.5])
def load(name, p):
    D = []
    for i in range(R):
        d = Path(f"runs/{name}_{p}/lane{i}"); t = pd.read_csv(d / "trials.csv").merge(pd.read_csv(d / "blocks.csv")[["block_id", "loss_model"]], on="block_id"); t["lane"] = i; D.append(t)
    D = pd.concat(D); D = D[D.is_warmup == 0]; D["t"] = np.where(D.success == 1, D.total_ms, 10000.); r = H.PROFILES[p]["rtt"]; W = r + max(2 * r, 200)
    D["s1"], D["s2"], D["d1"], D["d2"] = D.tcp_ms > r + 500, D.tcp_ms > r + 1500, D.tls_ms > r + .5 * W, D.tls_ms > r + 1.5 * W; return D
K, M, Q, pred = [], [], [], pd.read_csv("results/equivalence_predictions.csv")
for p in ("poor", "severe"):
    e, t = load("equiv", p), load("time", p); t = t[t.group_req.isin(G)]
    for m in pred.name.unique():
        bs, pt, fb, fp = {}, {}, {}, {}
        for g in G:
            y = e[(e.loss_model == m) & (e.group_req == g)]; A = np.array([v.t.to_numpy() for _, v in y.groupby("lane")]); f = 1 - y.groupby("lane").success.mean().to_numpy()
            bs[g] = np.concatenate([np.percentile(A[draw[s:s + 500]].reshape(500, -1), 99, axis=1) for s in range(0, B, 500)]); pt[g] = np.percentile(A, 99); fb[g] = f[draw].mean(1); fp[g] = f.mean()
        r = bs[G[1]] / bs[G[0]]; d = 100 * (fb[G[1]] - fb[G[0]]); q = lambda v, z: min(1, 2 * min((np.sum(v <= z) + 1) / (B + 1), (np.sum(v >= z) + 1) / (B + 1)))
        K += [dict(profile=p, loss_model=m, metric="p99", est=pt[G[1]] / pt[G[0]], lo=ci(r)[0], hi=ci(r)[1], p=q(r, 1)), dict(profile=p, loss_model=m, metric="fail", est=100 * (fp[G[1]] - fp[G[0]]), lo=ci(d)[0], hi=ci(d)[1], p=q(d, 0))]
    s = lambda x, a, b: x.groupby("lane")[[a, b]].sum().reindex(range(R), fill_value=0).to_numpy()
    for st, a, b in (("syn", "s1", "s2"), ("data", "d1", "d2")):
        P = [(x, s(t[t.loss_model == f"bursty_t{x:04d}"], a, b)) for x in (50, 100, 250, 500, 1000)] + [(float(pred[(pred.profile == p) & (pred.name == n)].x.iloc[0]), s(e[e.loss_model == n], a, b)) for n in ("bursty_r05_data", "bursty_r05_syn", "bursty_r02_data", "bursty_r02_syn")]
        P.sort(key=lambda v: v[0]); X = np.log([v[0] for v in P]); Y = np.array([v[1][:, 1].sum() / v[1][:, 0].sum() for v in P]); YB = np.array([v[1][draw, 1].sum(1) / np.maximum(1, v[1][draw, 0].sum(1)) for v in P])
        Q += [dict(profile=p, stage=st, D=v[0], rep=100 * y, lo=100 * ci(b)[0], hi=100 * ci(b)[1]) for v, y, b in zip(P, Y, YB)]
        inv = lambda y, c: np.exp(np.interp(y, np.maximum.accumulate(c) + 1e-12 * np.arange(len(c)), X))
        for r in (.2, .5):
            k = s(e[e.loss_model == f"bursty_r{int(10*r):02d}"], a, b); y = k[:, 1].sum() / k[:, 0].sum(); yb = k[draw, 1].sum(1) / k[draw, 0].sum(1); Q.append(dict(profile=p, stage=st, D=-r, rep=100 * y, lo=100 * ci(yb)[0], hi=100 * ci(yb)[1])); z = np.array([inv(yb[j], YB[:, j]) for j in range(B)])
            W = 1000 if st == "syn" else H.PROFILES[p]["rtt"] + max(2 * H.PROFILES[p]["rtt"], 200); ds = H.d_star(H.PROFILES[p]["loss"], r, W); M.append(dict(profile=p, stage=st, r=r, D_star=ds, D_matched=inv(y, Y), lo=ci(z)[0], hi=ci(z)[1], ratio=ds / inv(y, Y)))
        print(p, st, dict(zip([int(v[0]) for v in P], (100 * Y).round(1))))
pd.DataFrame(Q).to_csv(out / "equiv_repeat.csv", index=False); K = pd.DataFrame(K); K["p_holm"] = holm(K.p); K.to_csv(out / "equiv_hybrid.csv", index=False); print(K.round(4).to_string()); M = pd.DataFrame(M); M.to_csv(out / "equiv_matched.csv", index=False); print(M.round(2).to_string())
L = pd.read_csv("runs/ext/time_loss.csv"); V = pd.read_csv("results/model_predictions_corrected.csv"); S = []
for _, l in L[L.loss_model.str.contains("bursty_t")].iterrows():
    x = int(l.loss_model[-4:]); q = V[(V.profile == l.profile) & (V.model == "time") & (V.x == x)]; nom = q.nominal.iloc[0] if "nominal" in q else None
    a, b = (H.recovery("time", nom * f, x, l.profile, "X25519MLKEM768", H.PROFILES[l.profile]["pace"], 2_000_000) for f in (1, l.achieved / l.target)); S.append(dict(profile=l.profile, D=x, dev=l.rel_dev_pct, delayed_change=100 * (b["delayed"] - a["delayed"]), p99_ratio=b["p99"] / a["p99"]))
S = pd.DataFrame(S); S.to_csv(out / "loss_sensitivity.csv", index=False); print(S.round(3).to_string())
