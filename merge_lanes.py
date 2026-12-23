#!/usr/bin/env python3
"""Merge lane folders into one run folder for analyze.py. usage: merge_lanes.py OUT CAMPAIGN_DIR [CAMPAIGN_DIR ...]
Block numbers are made unique; round = position of the round within its campaign (lane by lane)."""
import sys, shutil
from pathlib import Path
import pandas as pd
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); B, T = [], []; off = 0
for camp in sys.argv[2:]:
    rnd = 0
    for lane in sorted(Path(camp).glob("lane*"), key=lambda p: int(p.name[4:])):
        b = pd.read_csv(lane / "blocks.csv"); t = pd.read_csv(lane / "trials.csv")
        n = b["round"].max() + 1; b["round"] += rnd; rnd += n
        b["block_id"] += off; t["block_id"] += off; off = int(b.block_id.max()); B.append(b); T.append(t)
        shutil.copy(lane / "config.toml", out / "config.toml")
pd.concat(B).to_csv(out / "blocks.csv", index=False); pd.concat(T).to_csv(out / "trials.csv", index=False)
print(sum(map(len, B)), "blocks,", sum(map(len, T)), "trials")
