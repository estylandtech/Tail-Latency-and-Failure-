#!/usr/bin/env python3
"""Put the files of this repository into the folders that the scripts expect.

GitHub shows all files in one folder. Run this once after downloading:   python3 organise.py
It moves files only inside its own folder, and running it again does no harm."""
from pathlib import Path

FOLDERS = {
    "config": [
        "campaign_example.toml",
        "compare.toml.in",
        "equiv_poor.toml.in",
        "equiv_severe.toml.in",
        "loss.toml.in",
        "lowload.toml.in",
        "reference.toml.in",
        "time_poor.toml.in",
        "time_severe.toml.in",
        "time_typical.toml.in",
    ],
    "data": [
        "runs.tar.gz",
        "runs_equivalence.tar.gz",
    ],
    "data/tables": [
        "cells.csv",
        "contrasts.csv",
        "emulator_latency.csv",
        "emulator_loss.csv",
        "emulator_tcp.csv",
        "equiv_cells.csv",
        "equiv_contrasts.csv",
        "equiv_hybrid.csv",
        "equiv_loss.csv",
        "equiv_matched.csv",
        "equiv_repeat.csv",
        "equivalence.txt",
        "equivalence_extra.txt",
        "loss_sensitivity.csv",
        "lowload.txt",
        "model_first.csv",
        "time_and_model.txt",
        "time_cells.csv",
        "time_contrasts.csv",
        "time_loss.csv",
    ],
    "python": [
        "analyze.py",
        "compare_emulators.py",
        "equivalence.py",
        "equivalence_extra.py",
        "figure_equiv.py",
        "figures_ext.py",
        "handshake_model.py",
        "lowload.py",
        "merge_lanes.py",
        "paper_extras.py",
        "parse_pcap.py",
        "probe_loss.py",
        "profiles.py",
        "run_campaign.py",
        "time_and_model.py",
        "udp_echo.py",
        "verify_emulation.py",
    ],
    "results": [
        "equivalence_plan.md",
        "equivalence_predictions.csv",
        "equivalence_predictions.sha256",
        "model_predictions.csv",
        "model_predictions.sha256",
        "model_predictions_corrected.csv",
        "wire_sizes.csv",
    ],
    "scripts": [
        "build_openssl.sh",
        "capture_sizes.sh",
        "lane_down.sh",
        "lane_up.sh",
        "lane_up_netem.sh",
        "make_certs.sh",
        "netem_apply.sh",
        "netem_clear.sh",
        "prepare_client.sh",
        "run_equiv.sh",
        "run_lanes.sh",
        "run_time.sh",
        "uemu_apply.sh",
        "uemu_clear.sh",
        "vm_apply.sh",
        "vm_clear.sh",
    ],
    "scripts/vm": [
        "compare.sh",
        "init",
        "run.sh",
    ],
    "src": [
        "hsmodel.c",
        "pqc_client.c",
        "pqc_server.c",
        "uemu.c",
    ],
    "tests": [
        "make_synthetic.py",
        "test_harness.py",
    ],
}

root = Path(__file__).resolve().parent
moved, missing = 0, []
(root / "bin").mkdir(exist_ok=True)
for folder, names in FOLDERS.items():
    (root / folder).mkdir(parents=True, exist_ok=True)
    for name in names:
        source, target = root / name, root / folder / name
        if target.exists():
            continue
        if source.exists():
            source.rename(target)
            if name.endswith(".sh"):
                target.chmod(0o755)
            moved += 1
        else:
            missing.append(f"{folder}/{name}")
print(f"{moved} files moved into folders")
if missing:
    raise SystemExit("missing files: " + ", ".join(missing))
