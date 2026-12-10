#!/usr/bin/env python3
"""est-g255 P255-1 (zap, HIGH) — a fan-out straggler waiting on the GLOBAL seat
must honour quorum cancellation: once `quorum` items are done, an item still
blocked in _seat_acquire must NEVER spawn.

Base failure (zap quorum-control.json: cap=1, fanout_concurrency=2, quorum=1):
the winner's child exited, quorum fired, _cancel_stragglers set fo_cancel — and
the blocked straggler, whose acquire loop only checks meta['_stop'], took the
just-freed ticket and spawned AFTER the winner committed done (its subprocess
span starts after the first child's end; both items reported done).

Fix contract (wf.py):
  * the fan-out cancel Event is passed into the seat-wait/spawn seam
    (run_child seat_cancel=...): the acquire abort predicate AND the atomic
    pre-Popen guard both honour it;
  * the winner's final-seat release and the quorum cancel are ATOMIC against
    ticket creation (shared admit lock == the fan-out results lock), so no
    straggler can observe a free ticket before fo_cancel is visible.

Control (est-mg5o2 band law: the admitted floor is 4, so the parked shape is
five items against a cap of four): cap=4, item_concurrency=5, quorum=1, five
items (one fast default answer, four QSLEEP stragglers). Exactly four children
may ever spawn — the four seat-holders; the one item still parked in
_seat_acquire when quorum fires must land cancelled, never as a spawn.

Run: HERMES_HOME=$(mktemp -d) PYTHONPATH=/opt/hermes python3 tests/test_seat_quorum_straggler_g255.py
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = HERE / "home-p255-1"
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir()
RUNS = HOME / "workflows"
SEATS = HOME / "seats"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins straggler/seat law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

def mk(run_id):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    # cap=4 (the validator's floor — the per-run meta ceiling is deleted,
    # SLIM-30 WP-23) + FIVE concurrent items: four win seats, the FIFTH is
    # already parked inside _seat_acquire (all threads enter within ms; the
    # winner's child lives >= ~0.5 s) when the winner's completion fires
    # quorum. Base code checks neither fo_cancel inside the acquire loop nor
    # at the pre-Popen guard -> the parked item takes the freed ticket and
    # spawns; that is the violation, whichever item parked.
    # (est-qzw4q load-harden) stragglers are STAGGERED (3/5/7/9 s), not equal:
    # with four equal QSLEEP-3 lanes the winner's commit->kill must outrun the
    # siblings' own 0.03 s sleep-finish skew — a millisecond race the estate
    # box loses under concurrent suite load (observed red as 4x done + parked
    # cancelled in a serial cert shard). Staggered ends give the quorum cancel
    # a 2 s window against a first lane that still finishes first: the shape
    # pinned (one done, four cancelled, never a fifth spawn) is unchanged.
    node = {"id": "w", "type": "agent",
            "fanout": {"goal": "{item.goal}", "quorum": 1,
                       "items": [{"goal": "QSLEEP %d slow lane %d" % (3 + 2 * i, i)} for i in range(4)]
                                 + [{"goal": "PLAIN quick lane"}]}}
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": [node]}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": str(HERE / "fake"), "concurrency": 1, "item_concurrency": 5,
         "node_timeout": 60}))
    return r

def events(r):
    p = r / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

def wait_done(r, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        p = r / "nodes" / "w.json"
        if p.exists():
            try:
                d = json.loads(p.read_text())
            except Exception:
                d = {}
            if d.get("status") in ("done", "failed"):
                return d
        time.sleep(0.1)
    raise AssertionError("node w never committed")

r = mk("g255-quorum-straggler")
fake_log = HOME / "fake_p255_1.log"
fake_log.write_text("")
env = dict(os.environ, HERMES_HOME=str(HOME), WF_SEATS_DIR=str(SEATS),
           WORKFLOW_MAX_SEATS="4", FAKE_LOG=str(fake_log))
proc = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", r.name],
                        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rec = wait_done(r)
proc.wait(timeout=90)

# The straggler may poll for a moment after the node commits; give the late
# spawn a full window before asserting nothing ever spawned for item 2.
time.sleep(3)
spawns = [l for l in fake_log.read_text().splitlines() if l.strip()]
check("quorum node committed done on one answer", rec.get("status") == "done",
      json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")})[:200])

results = (rec.get("output") or {}).get("all_results") or []
done = [x for x in results if x.get("status") == "done"]
cancel = [x for x in results if x.get("error_class") == "cancelled"]
check("exactly one item done", len(done) == 1, json.dumps([x.get("status") for x in results]))
check("the four stragglers are cancelled (the parked one never late-spawns)",
      len(cancel) == 4, json.dumps([{k: x.get(k) for k in ("status", "error_class", "error")}
                                    for x in results])[:300])
check("NEVER a child spawns for the parked straggler after quorum (FAKE_LOG: the four seat-holders, never a fifth)",
      len(spawns) == 4, f"{len(spawns)} children spawned: {spawns}")
check("straggler cancelled, not typed seat_wait (it was cancelled, the seat existed)",
      all(x.get("error_class") != "seat_wait" for x in results),
      json.dumps([x.get("error_class") for x in results]))

shutil.rmtree(HOME, ignore_errors=True)
print(("" if ok else "FAILURES PRESENT ") + "DONE")
sys.exit(0 if ok else 1)
