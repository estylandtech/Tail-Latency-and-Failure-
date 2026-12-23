"""Self-checks: python tests/test_harness.py   (exits non-zero on failure)"""
import math, subprocess, sys, tempfile
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "python"))
import profiles as P, analyze as A
ok = True
def check(name, cond, info=""):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))

# 1. Gilbert-Elliott algebra and a packet-level simulation
p = P.ge_p_from_mean(0.02, 0.2, 0.001, 0.5); check("GE solver round-trip", abs(P.ge_mean(p, 0.2, 0.001, 0.5) - 0.02) < 1e-12)
rng = np.random.default_rng(1); n = 3_000_000; state = 0; lost = 0; bad_runs = []; run = 0
u = rng.random(n); v = rng.random(n)
for i in range(n):
    if state == 0:
        if u[i] < p: state = 1; run = 0
    else:
        run += 1
        if u[i] < 0.2: state = 0; bad_runs.append(run)
    lost += v[i] < (0.5 if state else 0.001)
emp = lost / n
check("GE simulation reproduces mean loss", abs(emp - 0.02) < 0.002, f"empirical {emp:.4f} vs 0.02")
check("GE mean bad-state sojourn = 1/r", abs(np.mean(bad_runs) - 5) < 0.3, f"empirical {np.mean(bad_runs):.2f} vs 5")
try: P.ge_p_from_mean(0.9, 0.2, 0.0, 0.5); check("GE solver rejects unreachable mean", False)
except ValueError: check("GE solver rejects unreachable mean", True)
# 2. Wilson interval and Holm
lo, hi = A.wilson(10, 100); check("Wilson 10/100", abs(lo - 0.0552) < 1e-3 and abs(hi - 0.1744) < 1e-3, f"{lo:.4f},{hi:.4f}")
check("Holm adjustment", np.allclose(A.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06]))
# 3. analysis recovers known synthetic effects
tmp = Path(tempfile.mkdtemp()); subprocess.run([sys.executable, str(ROOT / "tests/make_synthetic.py"), str(tmp)], check=True)
subprocess.run([sys.executable, str(ROOT / "python/analyze.py"), str(tmp), "--boot", "400"], check=True, capture_output=True)
con = pd.read_csv(tmp / "analysis/contrasts.csv"); cells = pd.read_csv(tmp / "analysis/cells.csv")
r = con[(con.kind == "loss") & (con.group_a == "X25519") & (con.metric == "fail_rate")].iloc[0]
check("bursty-uniform failure diff recovered (true +0.010)", r.lo < 0.010 < r.hi and r.lo > 0, f"{r.estimate:.4f} [{r.lo:.4f},{r.hi:.4f}]")
r = con[(con.kind == "loss") & (con.group_a == "X25519") & (con.metric == "p50")].iloc[0]
check("p50 unaffected by loss model (CI contains 0)", r.lo <= 0 <= r.hi, f"{r.estimate:.3f}")
r = con[(con.kind == "group") & (con.group_a == "X25519MLKEM768") & (con.loss_model == "uniform") & (con.metric == "p50")].iloc[0]
check("hybrid p50 +3 ms recovered (log ratio ~0.0488)", r.lo < math.log(63 / 60) < r.hi and r.lo > 0, f"{r.estimate:.4f} [{r.lo:.4f},{r.hi:.4f}]")
c = cells[(cells.group == "X25519") & (cells.loss_model == "bursty")].iloc[0]
check("failure rate point estimate near truth 0.015", abs(c.fail_rate - 0.015) < 0.006, f"{c.fail_rate:.4f}")
check("Holm p-values present for main family", con.loc[con.metric.isin(["p99", "fail_rate"]), "p_holm"].notna().all())
check("LaTeX table written", (tmp / "analysis/table_main.tex").read_text().count("\\\\") >= 4)
# 4. rows repeated by an interrupted and resumed block are counted once
t = pd.read_csv(tmp / "trials.csv"); pd.concat([t[(t.block_id == 1) & (t.trial < 40)], t]).to_csv(tmp / "trials.csv", index=False)
d, _, _ = A.load(tmp, 10000); check("interrupted block not double-counted", len(d) == int((t.is_warmup == 0).sum()), f"{len(d)}")
# 5. monthly-stats percentiles (labels inverted for latency and loss)
m = pd.DataFrame([dict(country_code="XX", latency_p50=50, latency_p10=120, latency_p1=300, loss_p50=.001, loss_p10=.03, loss_p1=.2,
                       download_p50=8, download_p10=1, download_p1=.1, sample_count=1000)])
q = P.profiles_from_monthly(m, "XX"); check("monthly stats: poor = 90th pct RTT, 10th pct rate", q[1]["rtt_ms"] == 120 and q[1]["rate_kbit"] == 1000)
print("ALL PASSED" if ok else "SOME FAILED"); sys.exit(0 if ok else 1)
