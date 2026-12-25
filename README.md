# TLS 1.3 handshake benchmark under packet loss: code and data

Code and data for the paper "When Loss Bursts Outlast the Retransmission Timer: Modelling and Measuring the Tail Latency of Post-Quantum TLS 1.3 Handshakes" by Charles Yao Azameti and Patrick Kwabena Mensah, University of Energy and Natural Resources, Sunyani, Ghana.

## First step

The files are stored here in one folder. The scripts expect subfolders (`config/`, `data/`, `python/`, `results/`, `scripts/`, `src/`, `tests/`). Make them once, after downloading:

    python3 organise.py

Python 3.11 or later with numpy, pandas and matplotlib is needed for the analysis, and gcc for the model.

## Data (`data/`)

* `runs.tar.gz`: all raw data. Unpack it in this folder; it makes `runs/`.
  * `runs/all`: first campaign (`trials.csv`, one row per handshake; `blocks.csv`, one row per block). 313,500 rows, warm-up included.
  * `runs/time_typical`, `runs/time_poor`, `runs/time_severe`: second campaign, one folder per link. 346,500 rows, warm-up included.
  * `runs/emu`: emulator counters per link and condition: condition, direction, packets in, lost, queue drops, out, loss runs, mean lateness (ms), largest lateness (ms), packets over 1 ms late.
  * `runs/vm`: NetEm and the user-space emulator side by side: handshakes, UDP probes, kernel TCP counters.
* `runs_equivalence.tar.gz`: raw data of the third campaign (308,000 rows, warm-up included) and of the low-load check. Unpack it in the same folder.
  * `runs/equiv_poor`, `runs/equiv_severe`: test of the equivalent burst duration, one folder per link. `runs/lowload`: four links at a time.
* `tables/`: the tables that the analysis writes.
* `results/equivalence_plan.md`, `results/equivalence_predictions.csv`: analysis plan and predictions of the third campaign, stored before it, with their SHA-256 and time.
* `results/model_predictions.csv`: model predictions stored before the second campaign, with their SHA-256 and time. `results/model_predictions_corrected.csv`: the same after the failure marker was corrected (`src/hsmodel.c` returned 1e9 ms for a failed flight, which later start times could exceed).

## Repeat the analysis

    gcc -O3 -march=native -o bin/hsmodel src/hsmodel.c -lm
    tar xzf data/runs.tar.gz
    python python/analyze.py runs/all                            # Tables 8 and 9
    python python/paper_extras.py runs/all runs/emu figures      # Figure 4, size test, median penalty
    python python/time_and_model.py runs/ext                     # Table 4, model checks
    python python/compare_emulators.py runs/vm runs/vm/analysis  # Table 3
    python python/figures_ext.py runs/ext figures                # Figures 2 and 5
    tar xzf data/runs_equivalence.tar.gz
    python python/equivalence.py runs/equiv                      # Table 5, planned analysis
    python python/equivalence_extra.py runs/equiv                # Tables 5 and 7, analyses outside the plan
    python python/figure_equiv.py runs/equiv figures             # Figure 3
    python python/lowload.py                                     # low-load check

## Repeat the measurements (one Linux host, root)

    PREFIX=$HOME/opt/openssl-3.5.10 scripts/build_openssl.sh && make OPENSSL=$HOME/opt/openssl-3.5.10
    gcc -O2 -o bin/uemu src/uemu.c -lm
    OPENSSL_BIN=$HOME/opt/openssl-3.5.10/bin/openssl scripts/make_certs.sh certs
    sudo sysctl -w net.ipv4.tcp_congestion_control=cubic
    sudo scripts/run_lanes.sh config/reference.toml.in 1
    sudo scripts/run_lanes.sh config/loss.toml.in 50             # first campaign, about 35 minutes
    python python/merge_lanes.py runs/all runs/reference runs/loss
    python python/handshake_model.py calibrate results/model_predictions.csv
    sudo scripts/run_time.sh                                     # second campaign, about 45 minutes
    python python/handshake_model.py equivalence results/equivalence_predictions.csv
    sudo scripts/run_equiv.sh                                    # third campaign, about 55 minutes
    sudo SEED=20270501 scripts/run_lanes.sh config/lowload.toml.in 4   # low-load check, about 35 minutes

`src/uemu.c` is the user-space link emulator. `scripts/vm/` holds the files of the NetEm comparison (QEMU, Ubuntu kernel 6.8); its paths are those of our machine.
`sudo scripts/capture_sizes.sh` makes the table of message sizes.

The rest of this file describes the older set-up with a separate Raspberry Pi client and NetEm. The published study did not use it.

---

## Three-machine set-up (not used in the paper)

Measures full TLS 1.3 handshakes (classical X25519, pure ML-KEM, hybrid X25519MLKEM768, plus size-test groups) from a
constrained ARM client to a server across an emulated link, and produces every number the manuscript's Results section needs:
tail percentiles, failure rates, wire sizes, client CPU, bootstrap intervals, Holm-adjusted contrasts, tables and figures.

```
 client (Raspberry Pi) --- link emulator (Linux, netem) --- server (x86 or Pi)
   pqc_client + run_campaign.py          netem_apply.sh            pqc_server
```

## What was tested here, and what was not

| Component | Status |
|---|---|
| C client and server, all 7 TLS groups (X25519, MLKEM512/768/1024, X25519MLKEM768, SecP256r1MLKEM768, SecP384r1MLKEM1024) | **Tested** on x86 Linux loopback with OpenSSL 3.5.10: every handshake completes, negotiated group read back and checked |
| Failure handling, duplicate-header bug, resumable campaign, schedule determinism | **Tested** (loopback campaign: 78 blocks, interrupted/resumed with no new rows; one header row) |
| Gilbert-Elliott solver, Wilson, Holm, bootstrap contrasts, censoring flags | **Tested** (`tests/test_harness.py`: 12 checks incl. recovery of planted effects from synthetic data) |
| `tc netem` arguments (incl. `loss gemodel`) | **Syntax accepted by `tc`**, but the sandbox kernel has no netem, so **actual loss emulation is untested** |
| `verify_emulation.py` | **Tested** against a simulated Gilbert-Elliott echo server (loss 0.0233 vs 0.0238 expected; loss-run length 1.64 vs 1.66) |
| Raspberry Pi behaviour (timing, thermal, governor), SSH emulator control, M-Lab BigQuery export | **Not tested** - needs your hardware / account |

Loopback *timings* are self-checks of the harness, **not** study results. Never put them in the paper.

## Quick start

1. **OpenSSL 3.5** on every host: `scripts/build_openssl.sh` (resumable; set `PREFIX`). Then `make OPENSSL=/path/to/openssl-3.5.x`.
   Check names: `LD_LIBRARY_PATH=<prefix>/lib <prefix>/bin/openssl list -tls1_3 -tls-groups`
   (3.5.10 offers MLKEM512/768/1024, X25519MLKEM768, SecP256r1MLKEM768, SecP384r1MLKEM1024; there is no X25519MLKEM512).
2. `scripts/make_certs.sh certs` (ECDSA P-256 CA + server cert, SAN pqc.test). Copy `ca.pem` to the client, `server.pem/key` to the server.
3. Server: `bin/pqc_server --cert certs/server.pem --key certs/server.key --port 4433` (forks per connection; accepts all groups).
4. Emulator: Linux host between client and server (routing or bridge), `scripts/netem_apply.sh` installed at the path in the config, passwordless sudo for it.
   Both emulator interfaces get the same qdisc, so each direction is impaired; `rtt_ms` is split in two.
5. Client: `scripts/prepare_client.sh` (performance governor; logs temperature/throttling). Fix a heatsink/fan; keep ambient temperature stable.
6. Profiles, simplest route: download one month's `downloads_by_country/data.parquet` (addresses are in the manifest linked from
   https://measurementlab.net/kb/monthly-stats-dataset/), then `python python/profiles.py --input data.parquet --monthly GH`.
   In that file `latency_pN` and `loss_pN` are labelled the other way round (p10 is the 90th percentile); the script handles it.
   Alternative, one row per test: export NDT tests for Ghana from BigQuery (`python python/profiles.py --print-sql 2026-01-01 2026-06-30 GH`,
   verify column names against the current schema), then `python python/profiles.py --input export.csv --tput-col tput_mbps`.
   If a percentile has zero loss it warns: use higher loss percentiles. Put the profiles in the TOML.
7. Copy `config/campaign_example.toml`, edit, then `python python/run_campaign.py my.toml --dry-run`.
8. **Pilot** with `--rounds 2`: measure seconds per handshake, choose `timeout_ms`, check the failure rate; then fix N.
9. **Verify each emulated profile** before measuring: run `python python/udp_echo.py` on the server and
   `python python/verify_emulation.py <server> --expect-loss <one-way mean loss>`; compare loss and mean loss-run length with the model.
10. Full run: `python python/run_campaign.py my.toml` (resumable: re-run the same command after an interruption).
11. `python python/analyze.py runs/<dir>` -> `analysis/` (cells.csv, contrasts.csv, size_check.csv, table_main.tex, figures).

## Methodological notes (read before interpreting results)

* **Failures are censored, not deleted.** Percentiles set a failed handshake to the timeout T. If the failure rate exceeds
  (100-q)%, the q-th percentile equals T; such cells are flagged (`*_censored`), shown as ">= T", and their percentile contrasts are marked
  `saturated`. Use failure-rate contrasts and success-only percentiles there.
* **Bootstrap unit is the round** (all blocks of a round are resampled together) so group pairing in time is preserved. Wilson intervals ignore clustering and are narrower.
* **NetEm's burst model is clocked by packets, not time**, so a bad state can outlast a retransmission timeout. This may overstate repeated losses.
* **SYN loss** adds about 1 s to any group and can dominate p95/p99. `cells.csv` also has TLS-only percentiles (`p95_tls_success_ms`, `p99_tls_success_ms`).
* **Holm family**: p99 and failure-rate contrasts of the `main` experiment (p50/p95 are descriptive).
* **Group check**: the negotiated group is compared with the requested one; mismatches are excluded and reported (must be 0).
  OpenSSL 3.5 offers X25519MLKEM768 by default; this client restricts its group list, so the baseline is truly classical.
* **ClientHello vs server flight.** With OpenSSL 3.5.10 the hybrid ClientHello is about 1,406 bytes (fits in one segment at MSS 1,448) but the server's
  first flight is about 1,920 bytes (two segments); pure MLKEM1024 and SecP384r1MLKEM1024 ClientHellos exceed one segment. `size_check.csv` estimates segments from bytes and `snd_mss`.
* **Packet captures**: segment counts from tcpdump are only meaningful on the emulator, or on the client with `ethtool -K <if> tso off gso off gro off`.
  On loopback/TSO hosts you see coalesced super-packets. `python/parse_pcap.py` gives per-flow bytes, segments and retransmissions.
* **Size test** uses the client's `--mss` (TCP_MAXSEG) to change segmentation without touching interface MTUs.
* M-Lab `LossRate` is a retransmission-based proxy from single-stream tests with coarse geolocation; it has no burst structure, so burst parameters (r, lG, lB) are assumptions - run the sensitivity campaign (several `r`).

## Files

`src/pqc_client.c` timing client (non-blocking connect + handshake with deadline, TCP_INFO retransmissions/MSS, hello sizes, thread CPU time) -
`src/pqc_server.c` forking server - `python/run_campaign.py` orchestrator - `python/analyze.py` statistics - `python/profiles.py` GE solver / netem args / M-Lab derivation -
`python/verify_emulation.py`, `python/udp_echo.py` emulation check - `python/parse_pcap.py` - `scripts/*` - `tests/*`.

## Message sizes

`sudo scripts/capture_sizes.sh` makes the manuscript's table of handshake flights (bytes and packets per group and segment size) without a testbed: these depend on the
protocol messages, not on the processor. `results/wire_sizes.csv` holds the run used in the paper (x86-64 Linux, OpenSSL 3.5.10). It contains no timing.

## Mapping to the manuscript

Table of network profiles <- profiles.py output; table of handshake flights <- `results/wire_sizes.csv` (check against `size_check.csv`); Appendix A <- the `sensitivity` experiment in `cells.csv`; main results table <- `table_main.tex`;
Section 4.3-4.5 text <- `contrasts.csv` (ratios with intervals and Holm p-values); figures <- `analysis/fig_*.pdf`; environment <- `env.json`, `blocks.csv`.
