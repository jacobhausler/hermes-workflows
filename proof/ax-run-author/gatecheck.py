#!/usr/bin/env python3
"""AX authoring-cohort admission gate — contract §7.3 (machine gate).

Exit 0 admits the wave; nonzero refuses (the graph's machine gate keeps
polling until_argv and fails closed on its own timeout). Checks, all cheap
and read-only:
  * disk free at the ledger volume floor (--min-disk-pct, default 15)
  * sustained load per core ceiling (--max-load-per-core, default 4.0)
  * MemAvailable floor (--min-mem-gb, default 8)
  * prior cohort invocation is terminal: if --prev-run-dir is given and the
    dir has no runner_exit.json / run.json terminal status, refuse (§7.3
    "prior run's terminal record, zero remaining gateway turns from it").
Writes its verdict JSON to --stamp if given (the receipt the tally names).
"""
import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-disk-pct", type=float, default=15.0)
    ap.add_argument("--max-load-per-core", type=float, default=4.0)
    ap.add_argument("--min-mem-gb", type=float, default=8.0)
    ap.add_argument("--disk-path", default=os.environ.get(
        "AX_LEDGER_ROOT", "/home/hermes/.hermes/work"))
    ap.add_argument("--prev-run-dir")
    ap.add_argument("--stamp")
    a = ap.parse_args()
    fails = {}
    du = shutil.disk_usage(a.disk_path)
    pct = 100.0 * du.free / du.total
    if pct < a.min_disk_pct:
        fails["disk_pct"] = pct
    try:
        cores = os.cpu_count() or 1
        load1 = os.getloadavg()[0]
        if load1 / cores > a.max_load_per_core:
            fails["load_per_core"] = round(load1 / cores, 2)
    except OSError:
        pass
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            avail_gb = int(line.split()[1]) / 1048576.0
            if avail_gb < a.min_mem_gb:
                fails["mem_avail_gb"] = round(avail_gb, 2)
            break
    if a.prev_run_dir:
        p = Path(a.prev_run_dir)
        terminal = (p / "runner_exit.json").exists()
        if not terminal and (p / "run.json").exists():
            try:
                terminal = json.loads((p / "run.json").read_text()) \
                    .get("status") in ("done", "failed", "stopped")
            except Exception:
                terminal = False
        if not terminal:
            fails["prior_run_not_terminal"] = str(p)
    verdict = {"admit": not fails, "refusals": fails, "at": int(time.time())}
    text = json.dumps(verdict, indent=1, sort_keys=True) + "\n"
    if a.stamp:
        Path(a.stamp).parent.mkdir(parents=True, exist_ok=True)
        Path(a.stamp).write_text(text)
    print(text, end="")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
