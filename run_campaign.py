#!/usr/bin/env python3
"""Campaign orchestrator: randomised, interleaved, resumable measurement blocks.

Design (matches the manuscript): a *round* contains, for every condition (experiment, profile, loss model,
mss), one block per key-exchange group, run back to back so that groups are paired in time. Condition order
and group order are shuffled in every round from a fixed seed, so an interrupted campaign resumes with the
same schedule. netem is applied once per condition. Each block discards `warmup` handshakes.

Outputs in out_dir: trials.csv (one row per handshake), blocks.csv (one row per block, with temperature,
frequency, throttling and the netem string), env.json, config.toml (copy), schedule.json.
"""
import argparse, csv, itertools, json, os, platform, random, shlex, shutil, subprocess, sys, time
from pathlib import Path
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import profiles as P


def read_first(path, default=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def client_state():
    t = read_first("/sys/class/thermal/thermal_zone0/temp")
    f = read_first("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    thr = ""
    if shutil.which("vcgencmd"):
        try:
            thr = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            pass
    return (float(t) / 1000 if t else "", float(f) / 1000 if f else "", thr)


def build_schedule(cfg):
    """List of conditions: dicts with experiment, profile, loss_model, mss, groups."""
    conds = []
    seen = set()
    for ex in cfg["experiments"]:
        for prof, lm, mss in itertools.product(ex["profiles"], ex["loss_models"], ex.get("mss", [0])):
            key = (ex["name"], prof, lm, mss)
            if key in seen:
                raise SystemExit(f"duplicate condition {key}")
            seen.add(key)
            conds.append(dict(experiment=ex["name"], profile=prof, loss_model=lm, mss=mss, groups=list(ex["groups"])))
    return conds


class Emulator:
    def __init__(self, cfg):
        self.c = cfg.get("emulator", {"mode": "none"}); self.mode = self.c.get("mode", "none")

    def _run(self, cmd):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError(f"emulator command failed: {cmd}\n{r.stderr}")
        return r.stdout

    def apply(self, args):
        if self.mode == "none":
            return
        remote = f"{self.c['apply_cmd']} {shlex.quote(self.c['ifaces'])} {shlex.quote(args)}"
        self._run(["ssh", self.c["ssh"], remote] if self.mode == "ssh" else ["bash", "-c", remote])

    def clear(self):
        if self.mode == "none":
            return
        remote = f"{self.c['clear_cmd']} {shlex.quote(self.c['ifaces'])}"
        self._run(["ssh", self.c["ssh"], remote] if self.mode == "ssh" else ["bash", "-c", remote])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rounds", type=int, help="override number of rounds (for pilots)")
    ap.add_argument("--sec-per-handshake", type=float, default=0.15, help="for the dry-run time estimate")
    a = ap.parse_args()
    cfg = tomllib.loads(Path(a.config).read_text())
    run, paths = cfg["run"], cfg["paths"]
    profs = {p["name"]: p for p in cfg["profiles"]}
    lms = cfg["loss_models"]
    conds = build_schedule(cfg)
    for c in conds:
        if c["profile"] not in profs or c["loss_model"] not in lms:
            raise SystemExit(f"unknown profile or loss model in {c}")
        pr = profs[c["profile"]]
        P.netem_args(pr["rtt_ms"], pr.get("jitter_ms", 0), pr.get("rate_kbit", 0), pr["loss_mean"], lms[c["loss_model"]])  # validates
    rounds = a.rounds or -(-run["n_per_cell"] // run["block_size"])
    per_block = run["warmup"] + run["block_size"]
    n_blocks = rounds * sum(len(c["groups"]) for c in conds)
    est_h = n_blocks * per_block * a.sec_per_handshake / 3600 + n_blocks * run["cooldown_s"] / 3600
    print(f"{len(conds)} conditions, {rounds} rounds, {n_blocks} blocks, {n_blocks * per_block} handshakes "
          f"(incl. warm-up); estimate ~{est_h:.1f} h at {a.sec_per_handshake}s/handshake (set from a pilot)")
    if a.dry_run:
        return

    out = Path(paths["out_dir"]); out.mkdir(parents=True, exist_ok=True)
    shutil.copy(a.config, out / "config.toml")
    gov = read_first("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", "n/a")
    env = dict(python=platform.python_version(), uname=" ".join(platform.uname()), governor=gov,
               cpu=read_first("/proc/cpuinfo").split("\n")[0:1], started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if gov not in ("performance", "n/a"):
        print(f"WARNING: CPU governor is '{gov}', not 'performance' - run scripts/prepare_client.sh", file=sys.stderr)
    (out / "env.json").write_text(json.dumps(env, indent=1))

    blocks_path = out / "blocks.csv"
    cols = ["block_id", "round", "experiment", "profile", "loss_model", "mss", "group", "netem", "start_ts", "end_ts",
            "temp_start_c", "temp_end_c", "cpu_mhz", "throttled", "client_summary"]
    done = set()
    if blocks_path.exists():
        with open(blocks_path) as f:
            done = {int(r["block_id"]) for r in csv.DictReader(f)}
    else:
        with open(blocks_path, "w", newline="") as f:
            csv.writer(f).writerow(cols)

    emu = Emulator(cfg)
    block_id = 0
    sched = []
    try:
        for rnd in range(rounds):
            rng = random.Random(run["seed"] * 1000 + rnd)
            order = conds[:]; rng.shuffle(order)
            for c in order:
                pr, lm = profs[c["profile"]], lms[c["loss_model"]]
                netem = P.netem_args(pr["rtt_ms"], pr.get("jitter_ms", 0), pr.get("rate_kbit", 0), pr["loss_mean"], lm,
                                     cfg.get("emulator", {}).get("limit", 1000))
                groups = c["groups"][:]; rng.shuffle(groups)
                applied = False
                for g in groups:
                    block_id += 1
                    sched.append(dict(block_id=block_id, round=rnd, **{k: c[k] for k in ("experiment", "profile", "loss_model", "mss")}, group=g))
                    if block_id in done:
                        continue
                    if not applied:
                        emu.apply(netem); applied = True
                    t0 = client_state(); ts0 = time.time()
                    cmd = [paths["client_bin"], "--host", paths["server_host"], "--port", str(paths["server_port"]),
                           "--group", g, "--ca", paths["ca"], "--n", str(per_block), "--warmup", str(run["warmup"]),
                           "--timeout-ms", str(run["timeout_ms"]), "--pace-ms", str(run["pace_ms"]),
                           "--block-id", str(block_id), "--label", f"{c['experiment']}|{c['profile']}|{c['loss_model']}|{c['mss']}|{g}",
                           "--out", str(out / "trials.csv")] + (["--mss", str(c["mss"])] if c["mss"] else [])
                    r = subprocess.run(cmd, capture_output=True, text=True)
                    if r.returncode != 0:
                        raise SystemExit(f"client failed (block {block_id}): {r.stderr}")
                    t1 = client_state()
                    with open(blocks_path, "a", newline="") as f:
                        csv.writer(f).writerow([block_id, rnd, c["experiment"], c["profile"], c["loss_model"], c["mss"], g, netem,
                                                f"{ts0:.3f}", f"{time.time():.3f}", t0[0], t1[0], t1[1], t1[2],
                                                r.stderr.strip().replace("\n", " ")])
                    if run["cooldown_s"]:
                        time.sleep(run["cooldown_s"])
            print(f"round {rnd + 1}/{rounds} done", flush=True)
    finally:
        emu.clear()
        (out / "schedule.json").write_text(json.dumps(sched))


if __name__ == "__main__":
    main()
