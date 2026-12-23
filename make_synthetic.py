"""Synthetic campaign with KNOWN effects, in the exact schema of run_campaign.py, to test analyze.py.
Truth (per handshake): time = base + noise + stall (1000 ms w.p. s, 3000 ms w.p. s/4) ; failure w.p. f.
  uniform:  s = 0.02, f = 0.005      bursty: s = 0.04, f = 0.015      hybrid: base +3 ms, s * 1.1
NOT real measurements - used only to check that the statistics recover these settings."""
import sys, numpy as np, pandas as pd
from pathlib import Path
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7); R, K, W = 40, 100, 10
base = {"X25519": 60.0, "MLKEM768": 61.0, "X25519MLKEM768": 63.0}
mult = {"X25519": 1.0, "MLKEM768": 1.0, "X25519MLKEM768": 1.1}
lm_par = {"uniform": (0.02, 0.005), "bursty": (0.04, 0.015)}
blocks, trials, bid = [], [], 0
for r in range(R):
    for lm in lm_par:
        for g in base:
            bid += 1
            blocks.append(dict(block_id=bid, round=r, experiment="main", profile="poor", loss_model=lm, mss=0, group=g))
            s, f = lm_par[lm]; s *= mult[g]
            for i in range(W + K):
                fail = rng.random() < f
                t = base[g] + rng.normal(0, 5)
                if rng.random() < s: t += 1000
                if rng.random() < s / 4: t += 3000
                trials.append(dict(ts_unix=0, block_id=bid, label="x", trial=i, is_warmup=int(i < W), group_req=g, group_neg=g,
                                   success=int(not fail), error="timeout_tls" if fail else "ok", total_ms=10000.0 if fail else t, tcp_ms=1, tls_ms=1,
                                   cpu_ms=5.0, bytes_out=1500, bytes_in=1900, ch_len=1400, sh_len=1200, retrans=0, snd_mss=1448, mss_set=0))
pd.DataFrame(trials).to_csv(out / "trials.csv", index=False); pd.DataFrame(blocks).to_csv(out / "blocks.csv", index=False)
(out / "config.toml").write_text("[run]\ntimeout_ms = 10000\n")
