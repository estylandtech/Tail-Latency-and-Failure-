"""Network profiles: Gilbert-Elliott parameter solver, netem argument builder, and derivation of
profiles from M-Lab NDT percentiles.

Gilbert-Elliott (per packet): good->bad probability p, bad->good probability r, loss probability lG in the
good state and lB in the bad state. Stationary mean loss and mean bad-state sojourn (packets):
    mean = r/(p+r)*lG + p/(p+r)*lB ,   burst = 1/r
Solving for p given the mean:  p = r*(mean - lG)/(lB - mean)    (requires lG <= mean < lB).

netem mapping (tc-netem(8)):  loss gemodel PERCENT [R [1-H [1-K]]]  with
    PERCENT = p, R = r, 1-H = loss probability in the bad state (lB), 1-K = loss probability in the good state (lG).
The argument syntax is accepted by `tc` (checked); verify the achieved loss with verify_emulation.py.
"""
from __future__ import annotations
import math


def ge_mean(p, r, lG, lB):
    return r / (p + r) * lG + p / (p + r) * lB


def ge_p_from_mean(mean, r, lG, lB):
    if not (0 <= lG <= mean < lB <= 1):
        raise ValueError(f"need lG <= mean < lB, got lG={lG}, mean={mean}, lB={lB}")
    if not (0 < r <= 1):
        raise ValueError("r must be in (0,1]")
    p = r * (mean - lG) / (lB - mean)
    if p > 1:
        raise ValueError(f"mean loss {mean} not reachable with r={r}, lB={lB}: p={p:.3f} > 1 (raise r or lB)")
    return p


def pct(x: float) -> str:
    """netem percent string with enough precision, trimmed."""
    s = f"{x * 100:.6f}".rstrip("0").rstrip(".")
    return (s or "0") + "%"


def netem_args(rtt_ms: float, jitter_ms: float = 0.0, rate_kbit: float = 0.0, loss_mean: float = 0.0,
               loss_model: dict | None = None, limit: int = 1000) -> str:
    """Arguments for `tc qdisc replace dev IF root netem ...`. RTT is split evenly over the two
    directions (the same qdisc is installed on both emulator interfaces)."""
    parts = [f"limit {limit}"]
    one_way = rtt_ms / 2.0
    if one_way > 0 or jitter_ms > 0:
        parts.append(f"delay {one_way:g}ms" + (f" {jitter_ms / 2.0:g}ms" if jitter_ms > 0 else ""))
    kind = (loss_model or {}).get("kind", "none")
    if loss_mean > 0 and kind == "uniform":
        parts.append(f"loss random {pct(loss_mean)}")
    elif loss_mean > 0 and kind == "bursty":
        r, lG, lB = loss_model["r"], loss_model.get("lG", 0.0), loss_model["lB"]
        p = ge_p_from_mean(loss_mean, r, lG, lB)
        parts.append(f"loss gemodel {pct(p)} {pct(r)} {pct(lB)} {pct(lG)}")
    elif loss_mean > 0 and kind == "bursty_time":  # user-space emulator only: the chain runs in time, not per packet
        loss_mean = loss_model.get("nominal_mean", loss_mean)  # set by calibrate_time.py so that packets see the profile's mean loss
        lG, lB = loss_model.get("lG", 0.0), loss_model["lB"]
        if not (lG <= loss_mean < lB):
            raise ValueError("need lG <= mean < lB")
        parts.append(f"loss getime {pct((loss_mean - lG) / (lB - lG))} {loss_model['burst_ms']:g} {pct(lB)} {pct(lG)}")
    if rate_kbit and rate_kbit > 0:
        parts.append(f"rate {rate_kbit:g}kbit")
    return " ".join(parts)


def derive_profiles(df, rtt_col, loss_col, tput_col=None, rtt_pcts=(50, 90, 99), loss_pcts=(50, 90, 99),
                    tput_pcts=(50, 10, 1), names=("typical", "poor", "severe")):
    """Percentile-based profiles from an M-Lab NDT table (pandas DataFrame, one row per test).
    RTT and loss are taken at increasing percentiles (higher = worse); throughput at decreasing
    percentiles (lower = worse). Rows with missing values are dropped. Loss is a fraction (0..1)."""
    import numpy as np
    out = []
    d = df.dropna(subset=[rtt_col, loss_col] + ([tput_col] if tput_col else []))
    for i, name in enumerate(names):
        row = {"name": name,
               "rtt_ms": float(np.percentile(d[rtt_col], rtt_pcts[i])),
               "loss_mean": float(np.percentile(d[loss_col], loss_pcts[i])),
               "rate_kbit": float(np.percentile(d[tput_col], tput_pcts[i]) * 1000) if tput_col else 0.0,
               "n_tests": int(len(d)),
               "source_percentiles": {"rtt": rtt_pcts[i], "loss": loss_pcts[i], "tput": tput_pcts[i] if tput_col else None}}
        out.append(row)
    return out


def profiles_from_monthly(df, country, names=("typical", "poor", "severe")):
    """Profiles from one M-Lab "monthly stats" file (downloads_by_country/data.parquet, one row per country).
    Its latency_pN and loss_pN labels are INVERTED: pN is the (100-N)th percentile, so the 90th percentile of
    RTT is latency_p10 and the 99th is latency_p1. download_pN is not inverted. Check this against the page
    https://measurementlab.net/kb/monthly-stats-dataset/ ; the ordering is asserted below."""
    d = df[df["country_code"] == country]
    if len(d) != 1:
        raise ValueError(f"expected one row for {country}, found {len(d)}")
    d = d.iloc[0]
    if not (d["latency_p10"] >= d["latency_p50"] and d["loss_p10"] >= d["loss_p50"] and d["download_p10"] <= d["download_p50"]):
        raise ValueError("percentile labels are not in the documented (inverted) order; check the dataset page")
    return [{"name": n, "rtt_ms": float(d[f"latency_p{q}"]), "loss_mean": float(d[f"loss_p{q}"]),
             "rate_kbit": float(d[f"download_p{q}"]) * 1000, "n_tests": int(d["sample_count"])}
            for n, q in zip(names, (50, 10, 1))]


BIGQUERY_TEMPLATE = """-- Export one row per NDT download test for a country (verify column names against the current
-- measurement-lab.ndt.unified_downloads schema before running; run in BigQuery, export as CSV).
SELECT date, a.MinRTT AS min_rtt_ms, a.LossRate AS loss_rate, a.MeanThroughputMbps AS tput_mbps,
       client.Geo.City AS city, client.Network.ASNumber AS asn
FROM `measurement-lab.ndt.unified_downloads`
WHERE date BETWEEN '{start}' AND '{end}'
  AND client.Geo.CountryCode = '{cc}'
  AND a.MinRTT IS NOT NULL AND a.LossRate IS NOT NULL
"""

if __name__ == "__main__":
    import argparse, json, sys
    ap = argparse.ArgumentParser(description="Derive network profiles from an M-Lab NDT export (CSV or parquet).")
    ap.add_argument("--input", help="CSV/parquet export, one row per test")
    ap.add_argument("--monthly", metavar="CC", help="input is a monthly-stats downloads_by_country file; use this country code")
    ap.add_argument("--rtt-col", default="min_rtt_ms"); ap.add_argument("--loss-col", default="loss_rate")
    ap.add_argument("--tput-col", default=None, help="throughput in Mbit/s (optional; gives rate caps)")
    ap.add_argument("--rtt-pcts", default="50,90,99"); ap.add_argument("--loss-pcts", default="50,90,99")
    ap.add_argument("--tput-pcts", default="50,10,1")
    ap.add_argument("--print-sql", nargs=3, metavar=("START", "END", "CC"), help="print the BigQuery template and exit")
    a = ap.parse_args()
    if a.print_sql:
        print(BIGQUERY_TEMPLATE.format(start=a.print_sql[0], end=a.print_sql[1], cc=a.print_sql[2])); sys.exit(0)
    import pandas as pd
    df = pd.read_parquet(a.input) if a.input.endswith(".parquet") else pd.read_csv(a.input)
    prof = profiles_from_monthly(df, a.monthly) if a.monthly else derive_profiles(df, a.rtt_col, a.loss_col, a.tput_col, tuple(map(float, a.rtt_pcts.split(","))),
                           tuple(map(float, a.loss_pcts.split(","))), tuple(map(float, a.tput_pcts.split(","))))
    for p in prof:
        if p["loss_mean"] == 0:
            print(f"# WARNING: profile '{p['name']}' has zero loss at its percentile; burst-vs-uniform is meaningless there. "
                  "Use higher loss percentiles (e.g. --loss-pcts 75,90,99).", file=sys.stderr)
    print(json.dumps(prof, indent=1))
