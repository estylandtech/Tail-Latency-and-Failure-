#!/usr/bin/env python3
"""NetEm against the user-space emulator on the same kernel. usage: compare_emulators.py runs/vm OUT_DIR"""
import sys, glob, re
from pathlib import Path
import numpy as np, pandas as pd
R, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True); rng = np.random.default_rng(12345)
names = {1: "uniform 2%", 2: "bursty 2%", 3: "uniform 6%", 4: "bursty 6%"}; rows = []
print("one-way loss pattern from numbered probes (2 lanes x 50,000 per emulator)")
for k in names:
    for kind, lanes in (("netem", (0, 1)), ("uemu", (5, 6))):
        runs = []; lost = n = 0; blocks = []
        for l in lanes:
            s = (R / f"probe/{k}.{l}.txt").read_text(); n += len(s); lost += s.count("0"); runs += [len(m) for m in re.findall("0+", s)]
            blocks += [s[i:i + 1000].count("0") / 1000 for i in range(0, len(s), 1000)]
        runs = np.array(runs); se = np.std(blocks, ddof=1) / len(blocks) ** .5
        rows.append(dict(model=names[k], emulator=kind, probes=n, loss=100 * lost / n, loss_se=100 * se, mean_run=runs.mean(), run1=100 * (runs == 1).mean(), run2=100 * (runs == 2).mean(), run3=100 * (runs == 3).mean(), run4p=100 * (runs >= 4).mean(), n_runs=len(runs)))
p = pd.DataFrame(rows); p.to_csv(out / "emulator_loss.csv", index=False); print(p.round(3).to_string())
D = []
for kind in ("netem", "uemu"):
    for i, d in enumerate(sorted((R / kind).glob("lane*"), key=lambda q: int(q.name[4:]))):
        b = pd.read_csv(d / "blocks.csv"); t = pd.read_csv(d / "trials.csv").merge(b[["block_id", "round", "profile", "loss_model"]], on="block_id"); t["round"] += 100 * i; t["kind"] = kind; D.append(t)
D = pd.concat(D); print(D.groupby("kind").success.agg(["size", "sum"])); D = D[D.is_warmup == 0]; D["t"] = np.where(D.success == 1, D.total_ms, 10000.)
res = []
for (pr, lm, g), x in D.groupby(["profile", "loss_model", "group_req"]):
    A = {k: [q.t.to_numpy() for _, q in y.groupby("round")] for k, y in x.groupby("kind")}; f = lambda v: np.percentile(v, [50, 95, 99])
    est = {k: f(np.concatenate(v)) for k, v in A.items()}; B = {k: np.array([f(np.concatenate([v[i] for i in rng.integers(0, len(v), len(v))])) for _ in range(4000)]) for k, v in A.items()}
    lat = {k: np.mean(np.concatenate(v) > est["netem"][0] + {"poor": 60, "severe": 125}[pr]) for k, v in A.items()}
    r = dict(profile=pr, loss=lm, group=g, n=len(np.concatenate(A["netem"])))
    for j, q in enumerate(("p50", "p95", "p99")):
        ra = B["uemu"][:, j] / B["netem"][:, j]; r |= {q + "_netem": est["netem"][j], q + "_uemu": est["uemu"][j], q + "_ratio": est["uemu"][j] / est["netem"][j], q + "_lo": np.percentile(ra, 2.5), q + "_hi": np.percentile(ra, 97.5)}
    for k in A: r[f"fail_{k}"] = int((x[x.kind == k].success == 0).sum()); r[f"delayed_{k}"] = 100 * lat[k]
    res.append(r)
res = pd.DataFrame(res); res.to_csv(out / "emulator_latency.csv", index=False); print(res.round(3).T.to_string())
T = []
for l in range(10):
    kind = (R / f"ctr/{l}/kind").read_text().strip(); prev = {}
    for line in (R / f"ctr/{l}/tcp").read_text().splitlines():
        cond, side, v = line.split("|"); v = np.array(list(map(int, v.split()))); d = v - prev.get(side, 0 * v); prev[side] = v
        m = re.search(r"delay (\d+)ms loss (\w+)", cond)
        if m and int(m[1]) > 5: T.append([kind, "poor" if m[1] == "60" else "severe", {"random": "uniform", "gemodel": "bursty"}[m[2]], l, *d])
T = pd.DataFrame(T, columns=["kind", "profile", "loss", "lane", "out", "retrans", "timeouts", "tlp", "synretx", "fast"]); g = T.groupby(["profile", "loss", "kind", "lane"]).sum()
hs = 4 * 2 * 110; per = 100 * g / hs; s = per.groupby(["profile", "loss", "kind"]).agg(["mean", "sem"]); s.to_csv(out / "emulator_tcp.csv"); print("TCP events per 100 handshakes, both ends"); print(s.round(2).to_string())
