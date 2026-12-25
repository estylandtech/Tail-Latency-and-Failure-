#!/usr/bin/env python3
"""Figure 4 of the paper: repeat rate against burst duration. usage: figure_equiv.py EQUIV_DIR OUT_DIR   (after equivalence_extra.py)"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); import handshake_model as H
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
Q = pd.read_csv(Path(sys.argv[1]) / "equiv_repeat.csv"); out = Path(sys.argv[2])
plt.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 9, "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "savefig.bbox": "tight"})
# Shows: repeat rate of a resent packet (y) against mean burst duration (x, log), time-clocked bursts; bands show packet-clocked bursts; stars the closed-form equivalent duration
# Methods:
# 1. Handshakes of the second and third campaigns, X25519 and hybrid pooled; warm-up left out
# 2. Repeat rate: share of delayed stages delayed by a second resend; 95% bootstrap intervals over links
# 3. Bands: the same rate under packet-clocked bursts, r = 0.2 and 0.5; stars: closed-form equivalent duration placed at that rate
fig, ax = plt.subplots(2, 2, figsize=(6.6, 4.5), layout="constrained", sharex=True, sharey=True); t = np.logspace(np.log10(40), np.log10(6500), 200)
for i, (st, lab) in enumerate((("syn", "connection stage"), ("data", "data stage"))):
    for j, p in enumerate(("poor", "severe")):
        a = ax[i][j]; l = H.PROFILES[p]["loss"]; W = 1000 if st == "syn" else H.PROFILES[p]["rtt"] + max(2 * H.PROFILES[p]["rtt"], 200); q = Q[(Q.profile == p) & (Q.stage == st)]; z = q[q.D > 0]
        a.plot(t, [100 * H.repeat_stage("time", l, x, W) for x in t], color="#4D4D4D", lw=1, ls=":", label="Closed form, time-clocked")
        for r, c, n in ((.2, "#D55E00", "five-packet"), (.5, "#0072B2", "two-packet")):
            k = q[q.D == -r].iloc[0]; a.axhspan(k.lo, k.hi, color=c, alpha=.18, lw=0); a.axhline(k.rep, color=c, lw=1, ls="--" if r == .2 else "-", label=f"Packet-clocked, {n} bursts"); a.plot(H.d_star(l, r, W), k.rep, marker="*" if r == .2 else "D", ms=9 if r == .2 else 5, color=c, mec="k", mew=.5, ls="none", label=f"Equivalent duration D*, {n}", zorder=5)
        a.errorbar(z.D, z.rep, yerr=[z.rep - z.lo, z.hi - z.rep], fmt="o", ms=3.5, lw=.9, color="k", label="Measured, time-clocked", zorder=4)
        a.set_xscale("log"); a.set_xlim(40, 6500); a.set_ylim(0, 60); a.set_xticks([100, 1000, 5000], ["100", "1,000", "5,000"]); a.minorticks_off(); a.set_title(f"({'abcd'[2*i+j]}) {p.capitalize()} profile, {lab}")
for a in ax[1]: a.set_xlabel("Mean burst duration (ms)")
for a in ax[:, 0]: a.set_ylabel("Delayed again (%)")
h, l = ax[0][0].get_legend_handles_labels(); o = [l.index(x) for x in ("Measured, time-clocked", "Closed form, time-clocked", "Packet-clocked, five-packet bursts", "Packet-clocked, two-packet bursts", "Equivalent duration D*, five-packet", "Equivalent duration D*, two-packet")]
fig.legend([h[k] for k in o], [l[k] for k in o], loc="outside lower center", ncols=3); fig.savefig(out / "fig_equiv.pdf"); fig.savefig("/tmp/fig_equiv.png", dpi=170); plt.close(fig)
