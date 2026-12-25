#!/usr/bin/env python3
"""Equivalence campaign (results/equivalence_plan.md). usage: equivalence.py OUT_DIR   (run from the harness folder)"""
import sys, glob, re
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); import handshake_model as H
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); R, B = 50, 10000; draw = np.random.default_rng(12345).integers(0, R, (B, R)); P = ("poor", "severe"); G = ("X25519", "X25519MLKEM768")
pred = pd.read_csv("results/equivalence_predictions.csv"); D = []
for p in P:
    for i in range(R):
        d = Path(f"runs/equiv_{p}/lane{i}"); b = pd.read_csv(d / "blocks.csv")[["block_id", "round", "profile", "loss_model"]]; t = pd.read_csv(d / "trials.csv").merge(b, on="block_id"); t["lane"] = i; D.append(t)
D = pd.concat(D); D = D[D.is_warmup == 0]; D["t"] = np.where(D.success == 1, D.total_ms, 10000.)
print(len(D), "handshakes; failures", int((D.success == 0).sum()), "; group mismatches", int((D.error == "group_mismatch").sum()))
rtt = D.profile.map({p: H.PROFILES[p]["rtt"] for p in P}); W = rtt + np.maximum(2 * rtt, 200)
D["s1"], D["s2"], D["d1"], D["d2"] = D.tcp_ms > rtt + 500, D.tcp_ms > rtt + 1500, D.tls_ms > rtt + .5 * W, D.tls_ms > rtt + 1.5 * W
def ratio(x, a, b):  # observed repeat rate and its bootstrap replicates over links
    s = x.groupby("lane")[[a, b]].sum().reindex(range(R), fill_value=0).to_numpy(); return s[:, 1].sum() / s[:, 0].sum(), s[draw, 1].sum(1) / np.maximum(1, s[draw, 0].sum(1)), int(s[:, 0].sum())
ci = lambda v: np.percentile(v, [2.5, 97.5]); C, K, cache = [], [], {}
for p in P:
    for m in pred.name.unique():
        x = D[(D.profile == p) & (D.loss_model == m)]
        for g in (*G, "both"):
            y = x if g == "both" else x[x.group_req == g]; q = pred[(pred.profile == p) & (pred.name == m) & ((pred.group == g) | (g == "both"))]
            r = dict(profile=p, loss_model=m, x=q.x.iloc[0], group=g, n=len(y), fail=int((y.success == 0).sum()), fail_pred=q.fail.mean() * len(y))
            for st, a, b in (("syn", "s1", "s2"), ("data", "d1", "d2")):
                o, bs, k = ratio(y, a, b); cache[p, m, g, st] = o, bs; r |= {f"{st}_first": k, f"{st}_rep": o, f"{st}_lo": ci(bs)[0], f"{st}_hi": ci(bs)[1], f"{st}_pred": q[f"rep_{st}"].mean(), f"{st}_closed": q[f"closed_{st}"].iloc[0]}
            if g != "both":
                base = y[y.success == 1].t.quantile(.05); dl = (y.t > base + H.PROFILES[p]["rtt"] / 2).groupby(y.lane).mean().to_numpy(); M = np.array([v.t.to_numpy() for _, v in y.groupby("lane")]); bs = np.concatenate([np.percentile(M[draw[s:s + 500]].reshape(500, -1), 99, axis=1) for s in range(0, B, 500)])
                r |= dict(p50=np.median(M), p99=np.percentile(M, 99), p99_lo=ci(bs)[0], p99_hi=ci(bs)[1], p99_pred=q.p99.iloc[0], delayed=dl.mean(), delayed_lo=ci(dl[draw].mean(1))[0], delayed_hi=ci(dl[draw].mean(1))[1], delayed_pred=q.delayed.iloc[0])
            C.append(r)
C = pd.DataFrame(C); C.to_csv(out / "equiv_cells.csv", index=False); pd.set_option("display.width", 260, "display.max_columns", 40)
for p in P:
    for r in ("r02", "r05"):
        for st, margin in (("syn", 5), ("data", 10)):
            for at in ("syn", "data"):
                for g in ("both", *G):
                    a, b = cache[p, f"bursty_{r}_{at}", g, st], cache[p, f"bursty_{r}", g, st]; d = 100 * (a[0] - b[0]); lo, hi = ci(100 * (a[1] - b[1])); z = C[(C.profile == p) & (C.group == g)].set_index("loss_model")
                    K.append(dict(profile=p, r=r, stage=st, D_star_for=at, D=z.x[f"bursty_{r}_{at}"], group=g, primary=at == st and g == "both", time=100 * a[0], packet=100 * b[0], diff=d, lo=lo, hi=hi, margin=margin, pred_diff=100 * (z[f"{st}_pred"][f"bursty_{r}_{at}"] - z[f"{st}_pred"][f"bursty_{r}"]), verdict="equivalent" if -margin < lo and hi < margin else "different" if lo > 0 or hi < 0 else "inconclusive"))
K = pd.DataFrame(K); K.to_csv(out / "equiv_contrasts.csv", index=False); print(K[K.primary].round(2).to_string()); print(K[~K.primary & (K.group == "both")].round(2).to_string())
print(C[["profile", "loss_model", "x", "group", "fail", "fail_pred", "syn_first", "syn_rep", "syn_lo", "syn_hi", "syn_pred", "syn_closed", "data_first", "data_rep", "data_lo", "data_hi", "data_pred", "data_closed"]].round(3).to_string())
print(C[C.group != "both"][["profile", "loss_model", "group", "p50", "p99", "p99_lo", "p99_hi", "p99_pred", "delayed", "delayed_lo", "delayed_hi", "delayed_pred"]].round(4).to_string())
Z = C[C.group != "both"]; e = 100 * (Z.delayed - Z.delayed_pred); print("delayed share: mean abs error", e.abs().mean().round(2), "bias", e.mean().round(2), "inside CI", int(((Z.delayed_pred >= Z.delayed_lo) & (Z.delayed_pred <= Z.delayed_hi)).sum()), "of", len(Z)); u = Z.p99_pred / Z.p99; print("p99 within 10%", int((abs(u - 1) < .1).sum()), "25%", int((abs(u - 1) < .25).sum()), "; failures observed", Z.fail.sum(), "predicted", Z.fail_pred.sum().round(1))
Y = C[C.group == "both"]
for st in ("syn", "data"): e = 100 * (Y[f"{st}_rep"] - Y[f"{st}_pred"]); f = 100 * (Y[f"{st}_rep"] - Y[f"{st}_closed"]); print(st, "repeat rate: model mean abs error", e.abs().mean().round(2), "bias", e.mean().round(2), "inside CI", int(((Y[f"{st}_pred"] >= Y[f"{st}_lo"]) & (Y[f"{st}_pred"] <= Y[f"{st}_hi"])).sum()), "of", len(Y), "| closed form mean abs error", f.abs().mean().round(2), "bias", f.mean().round(2))
E = []
for p in P:
    for f in glob.glob(f"runs/emu/equiv_{p}.*.csv"): e = pd.read_csv(f, names=["cond", "dir", "in", "lost", "over", "out", "runs", "late", "latemax", "late1"]); e["profile"] = p; E.append(e)
if E:
    E = pd.concat(E); E = E[E.cond.str.contains("loss")]; L = E.groupby(["profile", "cond"])[["in", "lost"]].sum(); L["pct"] = 100 * L.lost / L["in"]; L.to_csv(out / "equiv_loss.csv"); print(L.to_string()); print("lateness mean", round((E.late * E.out).sum() / E.out.sum(), 3), "share >1 ms", round(100 * E.late1.sum() / E.out.sum(), 2), "max", E.latemax.max())
