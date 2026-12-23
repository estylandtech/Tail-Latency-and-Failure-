#!/usr/bin/env python3
"""Statistics for the PQC handshake campaign (matches the manuscript's section "Statistical analysis").

Inputs (from run_campaign.py): <run_dir>/trials.csv and <run_dir>/blocks.csv.
Outputs in <run_dir>/analysis/: cells.csv, contrasts.csv, size_check.csv, table_main.tex, figures (pdf).

Method
  * Warm-up handshakes are dropped. Runs whose negotiated group differs from the requested one are excluded
    and reported (they must be zero).
  * Failures are right-censored. Percentiles are therefore computed on handshake time with each failed
    handshake set to the timeout T ("censored" percentiles); success-only percentiles are also reported.
  * When the failure rate exceeds (100-q)% the q-th censored percentile equals the timeout T. Such cells are
    flagged (`*_censored`), shown as '>= T' in the table, and their percentile contrasts are marked `saturated`
    (not interpretable); use the failure-rate contrast and the success-only percentiles there.
  * Uncertainty: block bootstrap over ROUNDS (resample whole rounds with replacement, same draw for every
    cell, so the pairing of groups within a round is preserved). Failure rates also carry Wilson intervals
    (which ignore clustering, so they are narrower than the bootstrap intervals).
  * Pre-specified contrasts: hybrid vs classical and pure ML-KEM vs classical (within each profile, loss
    model and mss), and bursty vs uniform loss (within each group). Metrics: log-ratio of p99, and failure-rate
    difference. Two-sided bootstrap p-values, Holm-adjusted over the family of the 'main' experiment.
"""
import argparse, math
from pathlib import Path
import numpy as np, pandas as pd

KEYSHARE = {"X25519": 32, "MLKEM512": 800, "MLKEM768": 1184, "MLKEM1024": 1568, "X25519MLKEM768": 1216,
            "SecP256r1MLKEM768": 65 + 1184, "SecP384r1MLKEM1024": 97 + 1568}
CELL = ["experiment", "profile", "loss_model", "mss", "group"]


def wilson(k, n, z=1.959964):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def holm(p):
    p = np.asarray(p, float); order = np.argsort(p); m = len(p); out = np.empty(m); run = 0.0
    for rank, i in enumerate(order):
        run = max(run, (m - rank) * p[i]); out[i] = min(1.0, run)
    return out


def load(run_dir, timeout_ms):
    t = pd.read_csv(Path(run_dir) / "trials.csv"); b = pd.read_csv(Path(run_dir) / "blocks.csv")
    # A block cut off by an interruption is measured again on resume: keep only the last copy of each trial.
    t = t.drop_duplicates(["block_id", "trial"], keep="last")
    d = t.merge(b[["block_id", "round", "experiment", "profile", "loss_model", "mss", "group"]], on="block_id", how="left")
    if d["round"].isna().any():
        raise SystemExit("trials without a matching block - incomplete blocks.csv?")
    mism = int((d.error == "group_mismatch").sum())
    d = d[d.is_warmup == 0]
    d = d[d.error != "group_mismatch"].copy()
    if timeout_ms is None:
        timeout_ms = float(d.loc[d.error.isin(["timeout_connect", "timeout_tls"]), "total_ms"].max()) if (d.success == 0).any() else float(d.total_ms.max())
    d["t_cens"] = np.where(d.success == 1, d.total_ms, timeout_ms)
    return d, mism, timeout_ms


def stat(arr_t, arr_f):
    return np.array([*np.percentile(arr_t, [50, 95, 99]), arr_f.sum() / len(arr_f)])


def run_bootstrap(d, B, seed):
    rounds = np.sort(d["round"].unique()); R = len(rounds); ridx = {r: i for i, r in enumerate(rounds)}
    cells = {}
    for key, g in d.groupby(CELL):
        per_t = [np.empty(0)] * R; per_f = [np.empty(0)] * R
        for r, gg in g.groupby("round"):
            per_t[ridx[r]] = gg.t_cens.to_numpy(); per_f[ridx[r]] = (1 - gg.success).to_numpy(float)
        cells[key] = (per_t, per_f)
    rng = np.random.default_rng(seed); draws = rng.integers(0, R, size=(B, R))
    boot = {k: np.empty((B, 4)) for k in cells}
    for b in range(B):
        for k, (pt, pf) in cells.items():
            t = np.concatenate([pt[i] for i in draws[b]]); f = np.concatenate([pf[i] for i in draws[b]])
            boot[k][b] = stat(t, f) if len(t) else np.nan
    return cells, boot


def cell_table(d, boot, timeout_ms):
    rows = []
    for key, g in d.groupby(CELL):
        k = tuple(key); n = len(g); nf = int((g.success == 0).sum())
        pt = stat(g.t_cens.to_numpy(), (1 - g.success).to_numpy(float)); ok = g[g.success == 1]
        ci = np.nanpercentile(boot[k], [2.5, 97.5], axis=0); wl, wh = wilson(nf, n)
        row = dict(zip(CELL, k)); row.update(n=n, failures=nf, fail_rate=nf / n, fail_wilson_lo=wl, fail_wilson_hi=wh,
                   p50_ms=pt[0], p95_ms=pt[1], p99_ms=pt[2],
                   p50_lo=ci[0, 0], p50_hi=ci[1, 0], p95_lo=ci[0, 1], p95_hi=ci[1, 1], p99_lo=ci[0, 2], p99_hi=ci[1, 2],
                   fail_boot_lo=ci[0, 3], fail_boot_hi=ci[1, 3],
                   p50_success_ms=np.percentile(ok.total_ms, 50) if len(ok) else np.nan,
                   p99_success_ms=np.percentile(ok.total_ms, 99) if len(ok) else np.nan,
                   p95_tls_success_ms=np.percentile(ok.tls_ms, 95) if len(ok) else np.nan,
                   p99_tls_success_ms=np.percentile(ok.tls_ms, 99) if len(ok) else np.nan,
                   cpu_ms_median=ok.cpu_ms.median() if len(ok) else np.nan, retrans_mean=g.retrans.mean(),
                   bytes_out_median=ok.bytes_out.median() if len(ok) else np.nan, bytes_in_median=ok.bytes_in.median() if len(ok) else np.nan)
        for nm, v in (("p50", pt[0]), ("p95", pt[1]), ("p99", pt[2])):
            row[f"{nm}_censored"] = bool(v >= timeout_ms - 1e-6)   # percentile equals the timeout: only '>= T' is known
        rows.append(row)
    return pd.DataFrame(rows)


def contrasts(boot, cells_df, ref, hybrid, pure):
    out = []
    keys = set(boot)
    def add(kind, a, b, label):
        if a not in keys or b not in keys:
            return
        for metric, idx, mode in (("p99", 2, "logratio"), ("fail_rate", 3, "diff"), ("p50", 0, "logratio"), ("p95", 1, "logratio")):
            ba, bb = boot[a][:, idx], boot[b][:, idx]
            if mode == "logratio":
                d_b = np.log(ba) - np.log(bb); pa = cells_df.set_index(CELL).loc[a]; pb = cells_df.set_index(CELL).loc[b]
                col = {"p99": "p99_ms", "p95": "p95_ms", "p50": "p50_ms"}[metric]
                est = math.log(pa[col]) - math.log(pb[col])
            else:
                d_b = ba - bb; est = cells_df.set_index(CELL).loc[a]["fail_rate"] - cells_df.set_index(CELL).loc[b]["fail_rate"]
            d_b = d_b[~np.isnan(d_b)]; B = len(d_b)
            lo, hi = np.percentile(d_b, [2.5, 97.5])
            p = min(1.0, 2 * min((np.sum(d_b <= 0) + 1) / (B + 1), (np.sum(d_b >= 0) + 1) / (B + 1)))
            ca = cells_df.set_index(CELL).loc[a]; cb = cells_df.set_index(CELL).loc[b]
            sat = bool(metric != "fail_rate" and (ca[f"{metric}_censored"] or cb[f"{metric}_censored"]))
            row = dict(kind=kind, contrast=label, metric=metric, saturated=sat, scale="log ratio" if mode == "logratio" else "difference",
                       estimate=est, lo=lo, hi=hi, p_raw=p, inconclusive=bool(lo <= 0 <= hi),
                       ratio=math.exp(est) if mode == "logratio" else np.nan,
                       ratio_lo=math.exp(lo) if mode == "logratio" else np.nan, ratio_hi=math.exp(hi) if mode == "logratio" else np.nan,
                       experiment=a[0], profile=a[1], loss_model=a[2], mss=a[3], group_a=a[4], group_b=b[4], loss_a=a[2], loss_b=b[2])
            out.append(row)
    for (ex, pr, lm, mss, g) in sorted(keys):
        if g == hybrid:
            add("group", (ex, pr, lm, mss, g), (ex, pr, lm, mss, ref), f"{hybrid} - {ref}")
        if g == pure:
            add("group", (ex, pr, lm, mss, g), (ex, pr, lm, mss, ref), f"{pure} - {ref}")
        if lm.startswith("bursty"):
            add("loss", (ex, pr, lm, mss, g), (ex, pr, "uniform", mss, g), f"{lm} - uniform [{g}]")
    df = pd.DataFrame(out)
    if len(df):
        fam = (df.experiment == "main") & df.metric.isin(["p99", "fail_rate"])
        df["p_holm"] = np.nan
        if fam.any():
            df.loc[fam, "p_holm"] = holm(df.loc[fam, "p_raw"])
    return df


def size_check(d):
    ok = d[d.success == 1]
    g = ok.groupby("group").agg(ch_len=("ch_len", "median"), sh_len=("sh_len", "median"), bytes_out=("bytes_out", "median"),
                                bytes_in=("bytes_in", "median"), snd_mss=("snd_mss", "median"), n=("ch_len", "size")).reset_index()
    base = g[g.group == "X25519"]
    for i, r in g.iterrows():
        g.loc[i, "keyshare_expected"] = KEYSHARE.get(r.group, np.nan)
        if len(base) and r.group in KEYSHARE:
            exp = KEYSHARE[r.group] - KEYSHARE["X25519"]; obs = r.ch_len - float(base.ch_len.iloc[0])
            g.loc[i, "ch_delta_expected"] = exp; g.loc[i, "ch_delta_observed"] = obs; g.loc[i, "within_16B"] = abs(obs - exp) <= 16
    mss = g.snd_mss.replace(0, np.nan)
    g["est_segments_clienthello"] = np.ceil((g.ch_len + 5) / mss)  # +5 TLS record header; rough (ignores TCP options)
    g["est_segments_server_flight"] = np.ceil(g.bytes_in / mss)
    return g


def latex_main(cells, ref_order):
    m = cells[(cells.experiment == "main") & (cells.loss_model.str.startswith("bursty"))]
    names = {"X25519": "X25519", "MLKEM768": "ML-KEM-768", "X25519MLKEM768": "X25519MLKEM768"}
    L = [r"\begin{tabular}{@{}llcccc@{}}", r"\toprule", r"Profile & Key exchange & p50 (ms) & p95 (ms) & p99 (ms) & Failure (\%) \\", r"\midrule"]
    profs = list(dict.fromkeys(m.profile))
    for pi, pr in enumerate(profs):
        sub = m[m.profile == pr].set_index("group")
        gs = [g for g in ref_order if g in sub.index]
        for gi, g in enumerate(gs):
            r = sub.loc[g]
            def f(v, lo, hi, cens=False):
                return (r"$\geq$%.0f" % v) if cens else f"{v:.0f} ({lo:.0f}--{hi:.0f})"
            first = (r"\multirow{%d}{*}{%s}" % (len(gs), pr.capitalize())) if gi == 0 else ""
            L.append(f"{first} & {names.get(g, g)} & {f(r.p50_ms, r.p50_lo, r.p50_hi, r.p50_censored)} & {f(r.p95_ms, r.p95_lo, r.p95_hi, r.p95_censored)} & "
                     f"{f(r.p99_ms, r.p99_lo, r.p99_hi, r.p99_censored)} & {r.fail_rate * 100:.2f} ({r.fail_wilson_lo * 100:.2f}--{r.fail_wilson_hi * 100:.2f}) \\\\")
        if pi < len(profs) - 1:
            L.append(r"\midrule")
    L += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(L)


def figures(d, cells, out):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    m = d[(d.experiment == "main") & d.loss_model.str.startswith("bursty")]
    profs = list(dict.fromkeys(m.profile))
    if profs:
        fig, axs = plt.subplots(1, len(profs), figsize=(4.2 * len(profs), 3.6), squeeze=False)
        for ax, pr in zip(axs[0], profs):
            for g, gg in m[m.profile == pr].groupby("group"):
                x = np.sort(gg.t_cens.to_numpy()); y = 1 - np.arange(1, len(x) + 1) / len(x)
                ax.step(x, np.maximum(y, 1 / len(x) / 2), where="post", label=g)
            ax.set_xscale("log"); ax.set_yscale("log"); ax.set_title(f"{pr} (bursty loss)"); ax.set_xlabel("handshake time (ms; failures at timeout)")
            ax.set_ylabel("P(time > x)")
        axs[0][0].legend(fontsize=7); fig.tight_layout(); fig.savefig(out / "fig_ccdf.pdf"); plt.close(fig)
    lc = cells[(cells.experiment == "main") & (cells.loss_model.isin(["uniform"]) | cells.loss_model.str.startswith("bursty"))]
    if len(lc):
        piv = lc.pivot_table(index=["profile", "group"], columns="loss_model", values="p99_ms")
        if len(piv):
            ax = piv.plot(kind="bar", figsize=(7, 3.6)); ax.set_ylabel("p99 handshake time (ms)"); ax.set_yscale("log"); plt.tight_layout()
            plt.savefig(out / "fig_uniform_vs_bursty_p99.pdf"); plt.close()
    mech = cells[cells.experiment == "mechanism"]
    if len(mech):
        fig, ax = plt.subplots(figsize=(5, 3.6))
        for mss, gg in mech.groupby("mss"):
            gg = gg.copy(); gg["ks"] = gg.group.map(KEYSHARE); gg = gg.sort_values("ks")
            ax.plot(gg.ks, gg.p99_ms, marker="o", label=f"MSS {int(mss) or 'default'}")
        ax.set_xlabel("client key-share size (bytes)"); ax.set_ylabel("p99 handshake time (ms)"); ax.legend(); fig.tight_layout()
        fig.savefig(out / "fig_mechanism_p99.pdf"); plt.close(fig)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("run_dir")
    ap.add_argument("--timeout-ms", type=float, help="campaign timeout (default: read from run_dir/config.toml)")
    ap.add_argument("--boot", type=int, default=10000); ap.add_argument("--seed", type=int, default=12345)
    ap.add_argument("--ref", default="X25519"); ap.add_argument("--hybrid", default="X25519MLKEM768"); ap.add_argument("--pure", default="MLKEM768")
    a = ap.parse_args()
    to = a.timeout_ms
    cfgp = Path(a.run_dir) / "config.toml"
    if to is None and cfgp.exists():
        import tomllib; to = float(tomllib.loads(cfgp.read_text())["run"]["timeout_ms"])
    d, mism, to = load(a.run_dir, to)
    out = Path(a.run_dir) / "analysis"; out.mkdir(exist_ok=True)
    print(f"{len(d)} measured handshakes, {d['round'].nunique()} rounds, group mismatches excluded: {mism}, timeout {to} ms")
    if mism:
        print("WARNING: group mismatches found - fix the configuration before interpreting results")
    cells_b, boot = run_bootstrap(d, a.boot, a.seed)
    cells = cell_table(d, boot, to); cells.to_csv(out / "cells.csv", index=False)
    con = contrasts(boot, cells, a.ref, a.hybrid, a.pure); con.to_csv(out / "contrasts.csv", index=False)
    size_check(d).to_csv(out / "size_check.csv", index=False)
    (out / "table_main.tex").write_text(latex_main(cells, [a.ref, a.pure, a.hybrid]))
    figures(d, cells, out)
    print("wrote", [p.name for p in sorted(out.iterdir())])


if __name__ == "__main__":
    main()
