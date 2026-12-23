#!/usr/bin/env python3
"""Figures 3 and 4 of the paper. usage: figures_ext.py EXT_DIR OUT_DIR   (after time_and_model.py)"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); import handshake_model as H
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
E, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 9, "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
                     "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight"})
C = pd.read_csv(E / "time_cells.csv"); F = pd.read_csv(E / "model_first.csv")
nm = {"X25519": "X25519", "MLKEM768": "ML-KEM-768", "X25519MLKEM768": "X25519MLKEM768"}; col = dict(zip(nm, ("#4D4D4D", "#0072B2", "#D55E00"))); mk = dict(zip(nm, "os^"))
X = ["uniform"] + [f"bursty_t{t:04d}" for t in (50, 100, 250, 500, 1000)] + ["bursty"]
fig, ax = plt.subplots(1, 3, figsize=(6.6, 3.1), layout="constrained", gridspec_kw=dict(width_ratios=[1.25, 1.25, 1]))
for a, p in zip(ax, ("poor", "severe")):
    for w, g in enumerate(nm):
        r = C[(C.profile == p) & (C.group == g)].set_index("loss_model").loc[X]
        a.errorbar(np.arange(7) + (w - 1) * .22, r.p99 / 1000, yerr=[np.maximum(0, r.p99 - r.p99_lo) / 1000, np.maximum(0, r.p99_hi - r.p99) / 1000], fmt=mk[g], ms=3.5, lw=.8, color=col[g], label=nm[g])
        if g == "X25519MLKEM768": a.plot(np.arange(7), r.p99_pred / 1000, marker="_", ms=17, ls="none", color="#009E73", mew=1.4, label="Model, hybrid", zorder=0)
    a.axvline(.5, color="#C8C8C8", lw=.7); a.axvline(5.5, color="#C8C8C8", lw=.7)
    a.set_xticks(range(7), ["Uniform", "50", "100", "250", "500", "1,000", "Per packet"], rotation=45, ha="right", rotation_mode="anchor")
    a.set(ylim=(0, 3 if p == "poor" else 7.5), title=p.capitalize() + " profile", xlabel="Loss model; bursts in ms")
ax[0].set_ylabel("p99 handshake time (s)"); b = ax[2]; t = np.logspace(1.3, 4.3, 200)
b.plot(t, [100 * H.q_repeat("time", .02, q, 366) for q in t], color="#0072B2", label="Resent after 0.37 s"); b.plot(t, [100 * H.q_repeat("time", .02, q, 1000) for q in t], color="#D55E00", ls="--", label="Resent after 1 s")
b.axhline(100 * H.q_repeat("packets", .02, .2, 0), color="#4D4D4D", lw=1, ls=":", label="Per packet, r = 0.2"); b.set_xscale("log"); b.set_xlim(18, 22000); b.set_xticks([100, 1000, 10000], ["100", "1,000", "10,000"]); b.minorticks_off()
b.set(ylim=(-1, 76), yticks=range(0, 60, 10), xlabel="Mean burst (ms)", ylabel="Lost again (%)", title="Closed form, 2% loss"); b.legend(loc="upper left")
fig.legend(*ax[0].get_legend_handles_labels(), loc="outside lower center", ncols=4); fig.savefig(out / "fig_burst.pdf"); plt.close(fig)
pk = {"X25519": (2, 2, 2), "MLKEM512": (3, 3, 4), "MLKEM768": (3, 4, 5), "X25519MLKEM768": (3, 4, 5), "MLKEM1024": (4, 4, 5), "SecP384r1MLKEM1024": (4, 5, 6)}; M = F[F.experiment == "mechanism"]
fig, (a, b) = plt.subplots(1, 2, figsize=(6.6, 3.0), layout="constrained"); seen, n, S = set(), {}, (0, 1200, 900)
for _, r in M.iterrows():
    k = pk[r.group][S.index(r.mss)]; j = n.get((k, r.mss), 0); n[(k, r.mss)] = j + 1; i = S.index(r.mss)
    a.errorbar(k + (-.14, 0, .14)[i] + .05 * j, 100 * r.delayed, yerr=[[100 * (r.delayed - r.delayed_lo)], [100 * (r.delayed_hi - r.delayed)]], fmt="os^"[i], ms=4, lw=.8, color=("#0072B2", "#8A5A00", "#444444")[i], label=None if i in seen else ("1,448 bytes", "1,188 bytes", "888 bytes")[i]); seen.add(i)
f = np.polyfit([pk[g][S.index(m)] for g, m in zip(M.group, M.mss)], 100 * M.delayed, 1); t = np.array([2, 6]); a.plot(t, np.polyval(f, t), color="#9A9A9A", lw=1, zorder=0)
a.set(xlabel="Packets in the two flights", ylabel="Delayed handshakes (%)", ylim=(4, 13), title="Poor profile, bursty loss"); a.legend(title="Segment payload", loc="upper left")
for q, l, c, m in ((F, "First campaign", "#0072B2", "o"), (C, "Second campaign", "#D55E00", "^")):
    b.errorbar(100 * q.delayed_pred, 100 * q.delayed, yerr=[100 * (q.delayed - q.delayed_lo), 100 * (q.delayed_hi - q.delayed)], fmt=m, ms=3.2, lw=.6, color=c, label=l, mfc="none" if m == "o" else c)
b.plot([0, 30], [0, 30], color="#9A9A9A", lw=1, zorder=0); b.set(xlabel="Predicted delayed handshakes (%)", ylabel="Observed (%)", xlim=(0, 30), ylim=(0, 30), title="Recovery model against 111 cells"); b.legend(loc="upper left"); fig.savefig(out / "fig_mechanism.pdf")
