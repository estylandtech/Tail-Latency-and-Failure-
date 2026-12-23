#!/usr/bin/env python3
"""Exploratory results and the two data figures of the paper. usage: paper_extras.py RUN_DIR EMU_DIR OUT_DIR
Run analyze.py on RUN_DIR first. Prints: emulator accuracy, delayed-share contrasts, packet slope, median penalty, CPU cost."""
import sys, glob
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
run, emu, out = map(Path, sys.argv[1:4]); out.mkdir(parents=True, exist_ok=True)
c = pd.read_csv(run / "analysis/cells.csv")
d = pd.read_csv(run / "trials.csv").merge(pd.read_csv(run / "blocks.csv")[["block_id", "round", "experiment", "profile", "loss_model", "mss"]], on="block_id")
d = d[d.is_warmup == 0].copy(); key = ["experiment", "profile", "loss_model", "mss", "group_req"]
d["t"] = np.where(d.success == 1, d.total_ms, 10000.0)
d = d.merge(d[d.success == 1].groupby(key).total_ms.quantile(.05).rename("base").reset_index(), on=key)
d["delayed"] = d.t > d.base + d.profile.map(dict(reference=1, typical=60, poor=120, severe=250)) * .5
R = 50; draw = np.random.default_rng(12345).integers(0, R, (10000, R))
P = d.pivot_table(index="round", columns=key, values="delayed", aggfunc="mean"); X = lambda *a: P[a].to_numpy()
ci = lambda v: np.percentile(v[draw].mean(1), [2.5, 97.5])
G3 = {"X25519": "X25519", "MLKEM768": "ML-KEM-768", "X25519MLKEM768": "X25519MLKEM768"}
E = pd.concat([pd.read_csv(f, names=["cond", "dir", "in", "lost", "over", "out", "runs", "late", "latemax", "late1"]) for f in sorted(glob.glob(str(emu / "loss.*.csv")))])
g = E.groupby("cond")[["in", "lost", "out", "runs", "late1"]].sum(); g["loss_pct"] = 100 * g.lost / g["in"]; g["run_length"] = g.lost / g.runs
g["late_over_1ms_pct"] = 100 * g.late1 / g.out; g["late_mean_ms"] = (E.late * E.out).groupby(E.cond).sum() / g.out; g["late_max_ms"] = E.groupby("cond").latemax.max()
print(g.round(3).to_string())
print("\ndelayed share, % and paired differences in points (95% CI)")
for pr in ("typical", "poor", "severe"):
    for lm in ("uniform", "bursty"):
        ref = X("main", pr, lm, 0, "X25519"); print(pr, lm, "X25519", round(100 * ref.mean(), 2))
        for q in list(G3)[1:]:
            v = X("main", pr, lm, 0, q); print(pr, lm, q, round(100 * v.mean(), 2), "diff", round(100 * (v - ref).mean(), 2), (100 * ci(v - ref)).round(2))
pk = {"X25519": (2, 2, 2), "MLKEM512": (3, 3, 4), "MLKEM768": (3, 4, 5), "X25519MLKEM768": (3, 4, 5), "MLKEM1024": (4, 4, 5), "SecP384r1MLKEM1024": (4, 5, 6)}
rows = [(q, m, pk[q][i], X("mechanism", "poor", "bursty", m, q)) for q in pk for i, m in enumerate((0, 1200, 900))]
x = np.array([r[2] for r in rows], float); Y = np.array([r[3] for r in rows]); xc = x - x.mean()
bs = (xc[:, None] * Y[:, draw].mean(2)).sum(0) / (xc ** 2).sum()
print("\npoints per packet", round(100 * np.polyfit(x, Y.mean(1), 1)[0], 3), (100 * np.percentile(bs, [2.5, 97.5])).round(3))
for q in pk:
    v = 100 * (X("mechanism", "poor", "bursty", 900, q) - X("mechanism", "poor", "bursty", 0, q)); print(q, "888 vs 1,448 bytes", v.mean().round(2), ci(v).round(2))
med = d[d.experiment == "main"].groupby(["profile", "loss_model", "group_req"]).t.median().unstack()
for pr, rate in dict(typical=5000, poor=2000, severe=500).items():
    print(pr, "hybrid extra bytes take", round((1486 + 1924 - 310 - 816 + 52) * 8 / rate, 2), "ms; median rose by", (med.loc[pr]["X25519MLKEM768"] - med.loc[pr]["X25519"]).round(2).to_dict())
D = d[d.experiment == "cost"].pivot_table(index="round", columns="group_req", values="cpu_ms", aggfunc="median")
for q in D.columns.drop("X25519"):
    v = (D[q] - D["X25519"]).to_numpy(); print("client CPU ms vs X25519", q, v.mean().round(3), ci(v).round(3))
plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 9, "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
                     "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight"})
col = dict(zip(G3, ("#4D4D4D", "#0072B2", "#D55E00"))); ls = dict(zip(G3, ("-", "--", "-.")))
fig, ax = plt.subplots(2, 3, figsize=(6.6, 4.3), sharex=True, sharey=True, layout="constrained")
for i, lm in enumerate(("uniform", "bursty")):
    for j, pr in enumerate(("typical", "poor", "severe")):
        a = ax[i, j]
        for q in G3:
            v = np.sort(d[(d.experiment == "main") & (d.profile == pr) & (d.loss_model == lm) & (d.group_req == q)].t.to_numpy())
            a.step(v, 1 - np.arange(len(v)) / len(v), where="pre", color=col[q], ls=ls[q], lw=1.2, label=G3[q])
        a.axhline(.01, color="#9A9A9A", lw=.7, ls=":", zorder=0); a.set_xscale("log"); a.set_yscale("log"); a.set_xlim(95, 12500); a.set_ylim(1.5e-4, 1.6)
        a.set_xticks([100, 1000, 10000], ["100", "1,000", "10,000"]); a.set_yticks([1, .1, .01, .001], ["100", "10", "1", "0.1"]); a.minorticks_off()
        if i == 0: a.set_title(pr.capitalize() + " profile")
        if j == 0: a.set_ylabel(lm.capitalize() + " loss\nshare slower (%)")
        if i == 1: a.set_xlabel("Handshake time (ms)")
fig.legend(*ax[0, 0].get_legend_handles_labels(), loc="outside lower center", ncols=3); fig.savefig(out / "fig_ccdf.pdf"); plt.close(fig)
fig, (a, b) = plt.subplots(1, 2, figsize=(6.75, 3.0), layout="constrained", gridspec_kw=dict(width_ratios=[1, 1.35])); seen, n = set(), {}
for q, m, k, v in rows:
    h = 100 * ci(v); y = 100 * v.mean(); j = n.get((k, m), 0); n[(k, m)] = j + 1
    a.errorbar(k + {0: -.14, 1200: 0, 900: .14}[m] + .05 * j, y, yerr=[[y - h[0]], [h[1] - y]], fmt={0: "o", 1200: "s", 900: "^"}[m], ms=4, lw=.8,
               color={0: "#0072B2", 1200: "#8A5A00", 900: "#444444"}[m], label=None if m in seen else {0: "1,448 bytes", 1200: "1,188 bytes", 900: "888 bytes"}[m]); seen.add(m)
f = np.polyfit(x, 100 * Y.mean(1), 1); t = np.array([2, 6]); a.plot(t, np.polyval(f, t), color="#9A9A9A", lw=1, zorder=0)
a.set(xlabel="Packets in the two flights", ylabel="Delayed handshakes (%)", ylim=(4, 13), title="Poor profile, bursty loss"); a.legend(title="Segment payload", loc="upper left")
L = [("sensitivity", "uniform", "Uniform"), ("sensitivity", "bursty_time", "Bursts in\ntime, 100 ms"), ("sensitivity", "bursty_r05", "2 packets"), ("main", "bursty", "5 packets"), ("sensitivity", "bursty_r01", "10 packets")]
for w, q in enumerate(G3):
    for i, (e, lm, _) in enumerate(L):
        r = c[(c.experiment == e) & (c.profile == "poor") & (c.loss_model == lm) & (c.group == q)].iloc[0]
        b.errorbar(i + (w - 1) * .2, r.p99_ms / 1000, yerr=[[max(0, r.p99_ms - r.p99_lo) / 1000], [max(0, r.p99_hi - r.p99_ms) / 1000]], fmt="os^"[w], ms=4, lw=.8, color=col[q], label=None if i else G3[q])
b.set_xticks(range(5), [l[2] for l in L]); b.set(ylabel="p99 handshake time (s)", ylim=(0, 3.9), xlabel="Loss model (mean burst length)", title="Poor profile, same nominal mean loss"); b.legend(loc="upper left")
for a_, l in ((a, "a"), (b, "b")): a_.text(-.18, 1.03, l, transform=a_.transAxes, fontweight="bold", fontsize=10)
fig.savefig(out / "fig_mechanism.pdf"); plt.close(fig)
