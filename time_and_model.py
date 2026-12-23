#!/usr/bin/env python3
"""Burst-duration campaign and model validation. usage: time_and_model.py OUT_DIR [PREDICTIONS]   (run from the harness folder)
Reads runs/all, runs/time_{typical,poor,severe}, runs/emu, results/model_predictions.csv (fixed before the campaign)."""
import sys, glob, re
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); import handshake_model as H
from analyze import holm
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); R = 50; B = 10000
draw = np.random.default_rng(12345).integers(0, R, (B, R)); RT = dict(typical=60, poor=120, severe=250); G = list(H.GROUPS)
pred = pd.read_csv(sys.argv[2] if len(sys.argv) > 2 else "results/model_predictions_corrected.csv")
def lm(kind, x): return {"uniform": "uniform", "packets": "bursty"}.get(kind) or f"bursty_t{int(x):04d}"
D = []
for p in RT:
    for i in range(R):
        d = Path(f"runs/time_{p}/lane{i}"); b = pd.read_csv(d / "blocks.csv"); t = pd.read_csv(d / "trials.csv").merge(b[["block_id", "profile", "loss_model"]], on="block_id"); t["round"] = i; D.append(t)
D = pd.concat(D); D = D[D.is_warmup == 0]; D["t"] = np.where(D.success == 1, D.total_ms, 10000.); print(len(D), "handshakes; failures", int((D.success == 0).sum()), "; group mismatches", int((D.error == "group_mismatch").sum()))
# achieved loss
E = []
for p in RT:
    for f in glob.glob(f"runs/emu/time_{p}.*.csv"):
        e = pd.read_csv(f, names=["cond", "dir", "in", "lost", "over", "out", "runs", "late", "latemax", "late1"]); e["profile"] = p; e["lane"] = f; E.append(e)
E = pd.concat(E); E = E[E.cond.str.contains("loss")]
def kind(c):
    m = re.search(r"loss (\w+) (\S+)( \S+)?", c); return "uniform" if m[1] == "random" else "bursty" if m[1] == "gemodel" else f"bursty_t{int(float(m[3])):04d}"
E["loss_model"] = E.cond.map(kind); L = E.groupby(["profile", "loss_model", "lane"])[["in", "lost", "runs"]].sum().reset_index(); rows = []
for (p, m), x in L.groupby(["profile", "loss_model"]):
    i, l = x["in"].to_numpy(), x.lost.to_numpy(); b = 100 * l[draw].sum(1) / i[draw].sum(1); t = 100 * H.PROFILES[p]["loss"]; a = 100 * l.sum() / i.sum()
    rows.append(dict(profile=p, loss_model=m, target=t, achieved=a, lo=np.percentile(b, 2.5), hi=np.percentile(b, 97.5), rel_dev_pct=100 * (a / t - 1), run_length=l.sum() / x.runs.sum()))
L = pd.DataFrame(rows); L.to_csv(out / "time_loss.csv", index=False); print(L.round(3).to_string())
print("lateness: mean", round((E.late * E.out).sum() / E.out.sum(), 3), "ms; share >1 ms", round(100 * E.late1.sum() / E.out.sum(), 2), "%; max", E.latemax.max())
# cells
cells, boots, rowsT = {}, {}, {}
for k, x in D.groupby(["profile", "loss_model", "group_req"]):
    y = [q.t.to_numpy() for _, q in x.groupby("round")]; assert len(y) == R, (k, len(y)); M = np.array([v[:100] for v in y]); ok = np.array([v[:100] for _, v in ((0, q.success.to_numpy()) for _, q in x.groupby("round"))])
    rowsT[k] = M; bs = np.empty(B)
    for s in range(0, B, 500): bs[s:s + 500] = np.percentile(M[draw[s:s + 500]].reshape(-1, R * 100), 99, axis=1)
    boots[k] = bs; base = np.percentile(M[ok == 1], 5); dl = (M > base + RT[k[0]] / 2).mean(1); g1 = (M > 1000).mean(1); ci = lambda v: np.percentile(v[draw].mean(1), [2.5, 97.5])
    cells[k] = dict(mean_delay=M.mean() - base, p50=np.median(M), p95=np.percentile(M, 95), p99=np.percentile(M, 99), p99_lo=np.percentile(bs, 2.5), p99_hi=np.percentile(bs, 97.5), fail=int((ok == 0).sum()), delayed=dl.mean(), delayed_lo=ci(dl)[0], delayed_hi=ci(dl)[1], gt1s=g1.mean(), gt1s_lo=ci(g1)[0], gt1s_hi=ci(g1)[1])
C = pd.DataFrame([dict(profile=k[0], loss_model=k[1], group=k[2], **v) for k, v in cells.items()])
pred["loss_model"] = [lm(a, b) for a, b in zip(pred.model, pred.x)]
C = C.merge(pred[["profile", "loss_model", "group", "delayed", "gt1s", "fail", "p50", "p99", "p95", "mean_delay"]].rename(columns=lambda c: c if c in ("profile", "loss_model", "group") else c + "_pred"), on=["profile", "loss_model", "group"])
C.to_csv(out / "time_cells.csv", index=False); print(C.round(4).to_string())
def contrast(a, b): r = boots[a] / boots[b]; q = 2 * min((np.sum(r <= 1) + 1) / (B + 1), (np.sum(r >= 1) + 1) / (B + 1)); return dict(ratio=cells[a]["p99"] / cells[b]["p99"], lo=np.percentile(r, 2.5), hi=np.percentile(r, 97.5), p=min(1, q))
K = []
for p in RT:
    for m in sorted(C.loss_model.unique()):
        if m != "uniform": K += [dict(family="burst", profile=p, loss_model=m, group=g, **contrast((p, m, g), (p, "uniform", g))) for g in G]
        K += [dict(family="group", profile=p, loss_model=m, group=g, **contrast((p, m, g), (p, m, "X25519"))) for g in G[1:]]
K = pd.DataFrame(K); K["p_holm"] = np.nan
for f in ("burst", "group"): s = K.family == f; K.loc[s, "p_holm"] = holm(K[s].p)
K.to_csv(out / "time_contrasts.csv", index=False); print(K.round(4).to_string())
# model against every lossy cell of the first campaign (written after those data were seen)
c = pd.read_csv("runs/all/analysis/cells.csv"); d = pd.read_csv("runs/all/trials.csv").merge(pd.read_csv("runs/all/blocks.csv")[["block_id", "round", "experiment", "profile", "loss_model", "mss"]], on="block_id")
d = d[(d.is_warmup == 0) & (d.profile != "reference")]; d["t"] = np.where(d.success == 1, d.total_ms, 10000.)
pk = {"X25519": ((1, 1),) * 3 + (230, 816), "MLKEM512": ((1, 2), (1, 2), (2, 2), 990, 1572), "MLKEM768": ((1, 2), (2, 2), (2, 3), 1374, 1892), "X25519MLKEM768": ((1, 2), (2, 2), (2, 3), 1406, 1924), "MLKEM1024": ((2, 2), (2, 2), (2, 3), 1758, 2372), "SecP384r1MLKEM1024": ((2, 2), (2, 3), (3, 3), 1855, 2469)}
F = []
for k, x in d.groupby(["experiment", "profile", "loss_model", "mss", "group_req"]):
    e, p, m, mss, g = k; kd, xx = {"uniform": ("uniform", 0), "bursty": ("packets", .2), "bursty_r05": ("packets", .5), "bursty_r01": ("packets", .1), "bursty_time": ("time", 100)}[m]
    v = pk[g]; H.GROUPS["_"] = (*v[(0, 1200, 900).index(mss)], v[3], v[4]); r = H.recovery(kd, H.PROFILES[p]["loss"], xx, p, "_", 0, 1_000_000)
    base = x[x.success == 1].t.quantile(.05); dl = (x.t > base + RT[p] / 2).groupby(x["round"]).mean().to_numpy(); g1 = (x.t > 1000).groupby(x["round"]).mean().to_numpy(); ci = lambda v: np.percentile(v[draw].mean(1), [2.5, 97.5])
    q = c[(c.experiment == e) & (c.profile == p) & (c.loss_model == m) & (c.mss == mss) & (c.group == g)].iloc[0]
    F.append(dict(experiment=e, profile=p, loss_model=m, mss=mss, group=g, mean_delay=x.t.mean() - base, mean_delay_pred=r["mean_delay"], delayed=dl.mean(), delayed_lo=ci(dl)[0], delayed_hi=ci(dl)[1], delayed_pred=r["delayed"], closed=H.p_delay(kd, H.PROFILES[p]["loss"], xx, *H.GROUPS["_"][:2], RT[p]), gt1s=g1.mean(), gt1s_lo=ci(g1)[0], gt1s_hi=ci(g1)[1], gt1s_pred=r["gt1s"], p99=q.p99_ms, p99_lo=q.p99_lo, p99_hi=q.p99_hi, p99_pred=r["p99"], p50=q.p50_ms, p50_pred=r["p50"], fail=q.failures / 5000, fail_pred=r["fail"]))
F = pd.DataFrame(F); F.to_csv(out / "model_first.csv", index=False); C["closed"] = [pred[(pred.profile == a) & (pred.loss_model == b) & (pred.group == g)].p_delay_closed.iloc[0] for a, b, g in zip(C.profile, C.loss_model, C.group)]; C.to_csv(out / "time_cells.csv", index=False)
for n, t in (("first campaign (model written later)", F), ("second campaign (predicted beforehand)", C)):
    print(n, len(t), "cells")
    for q in ("delayed", "gt1s"): e = 100 * (t[q] - t[q + "_pred"]); print("  ", q, "mean abs error", e.abs().mean().round(2), "bias", e.mean().round(2), "max", e.abs().max().round(2), "points; inside 95% CI", int(((t[q + "_pred"] >= t[q + "_lo"]) & (t[q + "_pred"] <= t[q + "_hi"])).sum()), "corr", np.corrcoef(t[q], t[q + "_pred"])[0, 1].round(4))
    e = t.mean_delay_pred / t.mean_delay; print("   mean delay pred/obs: median", e.median().round(3), "range", e.min().round(2), e.max().round(2)); f = t.fail * (1 if t.fail.max() < 1 else 1 / 5000); print("   failures per cell: observed", round(f.sum() * 5000), "predicted", round(t.fail_pred.sum() * 5000, 1))
    for u, z in t.groupby(t.loss_model == "uniform"): print("   closed form,", "uniform" if u else "bursty", (100 * (z.delayed - z.closed)).abs().mean().round(2), "bias", (100 * (z.delayed - z.closed)).mean().round(2))
    print("   closed form delayed: mean abs error", (100 * (t.delayed - t.closed)).abs().mean().round(2), "bias", (100 * (t.delayed - t.closed)).mean().round(2))
    e = t.p99_pred / t.p99; print("   p99 ratio pred/obs median", e.median().round(3), "within 10%", int((abs(e - 1) < .1).sum()), "within 25%", int((abs(e - 1) < .25).sum()), "in CI", int(((t.p99_pred >= t.p99_lo) & (t.p99_pred <= t.p99_hi)).sum())); e = t.p50_pred - t.p50; print("   p50 error ms", e.min().round(1), e.max().round(1))
