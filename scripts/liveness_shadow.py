#!/usr/bin/env python3
"""liveness_shadow.py — read-only agreement census for the T15 liveness shadow.

Derives the three stuck states the estate's watchers own today —

  * dead_runner   a run with unfinished work and no verified live runner
                  (runner_watchdog.tick's revival candidacy);
  * orphan_held   a gate held by an owner session that will never answer
                  (orphan_watch.status_info's fact, read without its
                  reattach side effect);
  * expired_park  a parked wait the park watchdog would settle now
                  (park_watch.tick over a COPY of the persisted watch);

— through `wfcommon.liveness_shadow`, and compares every slot with the LIVE
watcher function over the same observation instant. It repairs NOTHING: no
respawn, no reattach, no revise, no settle, no lock heal, and no write to any
run dir. r is an explicit root and the bound is a positive --limit, so the
census cannot walk a fleet by accident.

Exit: 0 when every comparable slot agrees (unknowns are reported apart);
1 on any disagreement (the FIRST one is reported, nothing is repaired);
2 on usage error.

Usage:
    python3 scripts/liveness_shadow.py                 # resolved roots, 25 runs
    python3 scripts/liveness_shadow.py --limit 50 --root ~/.hermes/workflows
    python3 scripts/liveness_shadow.py --json
"""
import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name, alias):
    spec = importlib.util.spec_from_file_location(alias, ROOT / name)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {name} beside {ROOT}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _park_verdict(common, run, byid, now):
    """The watcher's verdict, computed independently of the shadow: find the
    current efp-valid park mirror here, then tick a COPY of its watch."""
    pw = common.load_sibling(common.sibling_path("park_watch.py", beside=ROOT),
                             "_hermes_workflows_park_watch")
    cfg = pw.config(common) if pw is not None else None
    for gate in byid.values():
        if gate.get("type") != "gate":
            continue
        for name in ("parked", "held"):
            rec = common.jload(run / "gates" / f"{gate['id']}.{name}.json")
            if not (isinstance(rec, dict) and isinstance(rec.get("watch"), dict)
                    and common.record_efp_valid(rec, byid, gate, "_def")):
                continue
            if cfg is None:
                return None, f"{gate['id']}.{name}: watchdog disabled"
            reason = pw.tick(dict(rec["watch"]), now, dispatch_failed=False,
                             timeout_s=cfg[0], strikes_max=cfg[1])
            return reason is not None, f"{gate['id']}.{name}: {reason or 'legitimate'}"
    return False, "no active park"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", action="append", default=None,
                    help="explicit runs root (repeatable); default: resolved roots")
    ap.add_argument("--limit", type=int, default=25,
                    help="max run dirs, newest first (positive; default 25)")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    args = ap.parse_args(argv)
    if args.limit <= 0:
        ap.error("--limit must be positive")

    common = _load("wfcommon.py", "_liveness_shadow_wfcommon")
    door_common = common  # one read model; no door module is loaded
    orphan = _load("orphan_watch.py", "_liveness_shadow_orphan")
    orphan.bind(door_common)

    roots = [Path(p).expanduser().resolve() for p in (args.root or common.runs_root_list())]
    runs = []
    for root in roots:
        if not root.is_dir():
            continue
        for d in root.iterdir():
            if d.is_dir() and (d / "graph.json").is_file() and (d / "events.jsonl").is_file():
                runs.append(d)
    runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    runs = runs[:args.limit]

    now = time.time()
    lock_states = common.runner_lock_states(runs)
    rows, disagreements, unknowns, compared = [], [], 0, 0
    for run in runs:
        ls = lock_states.get(run)
        try:
            state = common.run_state(run, telemetry=False, lock_state=ls)
            shadow = common.liveness_shadow(run, state=state, lock_state=ls, now=now)
        except Exception as e:                       # a read fault is reported, not repaired
            rows.append({"run": run.name, "error": f"{type(e).__name__}: {e}"})
            unknowns += 1
            continue
        if not shadow:
            rows.append({"run": run.name, "error": "unreadable run dir"})
            unknowns += 1
            continue
        graph = common.jload(run / "graph.json") or {}
        byid = {n["id"]: n for n in graph.get("nodes", []) if isinstance(n, dict) and n.get("id")}
        dead_w = bool(common.dead_runner_candidate(state)) if state else None
        try:
            orphan_w = bool(orphan.status_info(run, state))          # observer None: read-only
        except Exception:
            orphan_w = None
        park_w, park_note = _park_verdict(common, run, byid, now)
        # dead_runner's watcher candidacy is the pre-wedge arm; a wedged lock is
        # the heal path's fact, so the shadow answers None there (not compared).
        dead_cmp = None if shadow["dead_runner"] is None else shadow["dead_runner"] == dead_w
        orphan_cmp = shadow["orphan_held"] == orphan_w
        park_cmp = (None if shadow["expired_park"] is None else shadow["expired_park"] == park_w)
        for label, cmp_ in (("dead_runner", dead_cmp), ("orphan_held", orphan_cmp),
                            ("expired_park", park_cmp)):
            if cmp_ is None:
                unknowns += 1
            else:
                compared += 1
                if not cmp_:
                    disagreements.append({"run": run.name, "slot": label,
                                          "shadow": shadow[label],
                                          "watcher": {"dead_runner": dead_w,
                                                      "orphan_held": orphan_w,
                                                      "expired_park": park_w}[label]})
        rows.append({"run": run.name, "status": (state or {}).get("status"),
                     "dead_runner": {"shadow": shadow["dead_runner"], "watcher": dead_w, "agree": dead_cmp},
                     "orphan_held": {"shadow": shadow["orphan_held"], "watcher": orphan_w, "agree": orphan_cmp},
                     "expired_park": {"shadow": shadow["expired_park"], "watcher": park_w,
                                      "agree": park_cmp, "note": park_note},
                     "basis": shadow["basis"]})
    report = {"roots": [str(r) for r in roots], "limit": args.limit, "runs": len(rows),
              "observed_at": int(now), "compared_slots": compared, "unknown_slots": unknowns,
              "disagreements": len(disagreements), "first_disagreement": disagreements[:1],
              "rows": rows}
    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True))
    else:
        print(f"liveness shadow census — {len(rows)} run(s), observed_at={int(now)}")
        for row in rows:
            if row.get("error"):
                print(f"  {row['run']}: ERROR {row['error']}")
                continue
            print(f"  {row['run']} [{row['status']}] "
                  f"dead={row['dead_runner']['shadow']}~{row['dead_runner']['watcher']} "
                  f"orphan={row['orphan_held']['shadow']}~{row['orphan_held']['watcher']} "
                  f"park={row['expired_park']['shadow']}~{row['expired_park']['watcher']}")
        print(f"compared={compared} unknown={unknowns} disagreements={len(disagreements)}")
        if disagreements:
            first = disagreements[0]
            print(f"FIRST DISAGREEMENT: {first['run']} {first['slot']} "
                  f"shadow={first['shadow']} watcher={first['watcher']}")
    return 1 if disagreements else 0


if __name__ == "__main__":
    sys.exit(main())
