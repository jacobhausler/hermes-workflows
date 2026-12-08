#!/usr/bin/env python3
"""est-orcj9.161 — a lane killed while PARKED (before its spawn) ends `killed`.

Defect shape (run 20261026-142738-pstack-bug-fix-by266-exe): a field-patch amend
plus action=kill lands on a lane parked at seat admission. Every pre-spawn abort
site in `run_child` classified the abort `cancelled` and appended the prose
`(quorum already met)` whenever `_stop` was unset, so the run-lifetime kill
marker met the resume law's cancelled re-drive (`wfcommon.node_rec`) and every
pump pass re-spent a zero-millisecond attempt (481 re-admissions in 6 s) on a
graph holding no quorum at all.

Two legs, both red on the pre-fix bytes:
  L1 seat-park (the incident): four blockers hold every seat (pool cap 4) and the
     target — which joins by amendment, so its arrival at an already-full pool is
     deterministic — parks at seat admission; a field-patch amend then
     `action=kill` land while it is parked. Asserted from the run dir: zero
     target `node.started` after the kill marker (at most the one re-drive the
     amend itself forces), a BOUNDED total of target events (a fixed ceiling,
     never a timing), the committed record is terminal `error_class=killed`, and
     no record anywhere carries the false `(quorum already met)` prose.
  L2 door-park (the cheaper twin of item (a)): the real `_door_gate_wait` parks
     the spawn on its documented input (a hand-seeded red ledger), the kill
     marker makes the door's own `abort` speak, and `run_child` relabels that
     `cancelled` refusal as `killed` at its return site. Nothing is patched out
     of the function under test.

Style: stdlib-only serial script, PASS/FAIL lines, exit 0 = green, whole file
well under 30 s wall.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
HOME = BUILD / "home_orcj9161"
RUNS = HOME / "workflows"
FAKE = str(BUILD / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""), flush=True)
    fails += 0 if cond else 1

def load_door():
    spec = importlib.util.spec_from_file_location("killpark_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    return door

def rows(run_dir):
    p = Path(run_dir) / "events.jsonl"
    try:
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return []

def wait_for(run_dir, pred, timeout):
    """Poll the event log until `pred(row)` is true; returns the row count at
    that instant (the boundary the assertions after a marker measure against)."""
    end = time.time() + timeout
    while time.time() < end:
        rs = rows(run_dir)
        if any(pred(e) for e in rs):
            return len(rs)
        time.sleep(0.05)
    return -1

# ---------------- L1 — kill while parked at seat admission -------------------
# The four blockers are launched ALONE and provably hold every seat; the target
# then joins by amendment, so its arrival at the pool is deterministic (the
# first-launch shape races the pool and any of the five lanes may be the parked
# one). BLOCK_HOLD comfortably covers park -> amend -> kill -> commit.
BLOCK_HOLD = "12"
CEIL_TARGET_EVENTS = 12
QUORUM_PROSE = "(quorum already met)"

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
door = load_door()

rid = "orcj9161-seatpark"
r1 = RUNS / rid
(r1 / "nodes").mkdir(parents=True)
(r1 / "gates").mkdir()
BLOCKERS = [{"id": f"blk{i}", "type": "agent", "goal": f"blocker {i}"} for i in range(1, 5)]
TARGET = {"id": "fix", "type": "agent", "goal": "target parked at seat admission"}
(r1 / "graph.json").write_text(json.dumps({"name": rid, "nodes": list(BLOCKERS)}))
(r1 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 8, "node_timeout": 60}))
env1 = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
            WF_SEATS_DIR=str(HOME / "seats-l1"), FAKE_LOG=str(HOME / "l1-fake.log"),
            FAKE_MODE="seat_timing", FAKE_SEAT_HOLD=BLOCK_HOLD, WORKFLOW_MAX_SEATS="4")
proc = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", rid], env=env1,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

seated = wait_for(r1, lambda e: (e.get("event") == "node.started"
                                 and sum(1 for x in rows(r1) if x.get("event") == "node.started") >= 4), 30)
check("L1 the four blockers are in flight and hold every seat (cap 4)", seated >= 0,
      json.dumps([e.get("event") for e in rows(r1)][:20]))

am0 = door.act_amend({"run_id": rid, "graph": {"name": rid, "nodes": list(BLOCKERS) + [TARGET]}})
check("L1 the target lane joins by amendment while the pool is full",
      "error" not in am0, json.dumps(am0)[:300])
parked_at = wait_for(r1, lambda e: e.get("event") == "seat.wait" and e.get("node") == "fix", 30)
check("L1 the target lane parked at seat admission (a seat.wait row exists)", parked_at >= 0,
      json.dumps([e.get("event") for e in rows(r1)][:40]))
check("L1 nothing was committed for the target while it parked",
      not (r1 / "nodes" / "fix.json").exists())

am = door.act_amend({"run_id": rid, "patch": {"nodes": {"fix": {"goal": "field-patch amend while parked"}}}})
check("L1 field-patch amend is accepted while the lane is parked", "error" not in am,
      json.dumps(am)[:300])
time.sleep(1.0)                     # let the pass head consume restart.request
kr = door.act_kill({"run_id": rid, "node": "fix"})
check("L1 act_kill accepts the parked lane", kr.get("ok") is True, json.dumps(kr)[:300])
after_kill = len(rows(r1))          # rows(after_kill:) is 'everything after the kill'

try:
    proc.wait(timeout=90)
except subprocess.TimeoutExpired:
    proc.kill()
    check("L1 the run reached its terminal verdict within 90 s", False, "timeout")

rec = json.loads((r1 / "nodes" / "fix.json").read_text()) if (r1 / "nodes" / "fix.json").exists() else {}
evs = rows(r1)
tgt_started = [e for e in evs if e.get("event") == "node.started" and e.get("node") == "fix"]
tgt_events = [e for e in evs if e.get("node") == "fix"]
post_started = [e for e in evs[after_kill:] if e.get("event") == "node.started" and e.get("node") == "fix"]
prose = [p for p in list((r1 / "nodes").glob("*.json")) + [r1 / "events.jsonl"]
         if QUORUM_PROSE in p.read_text(encoding="utf-8")]

check("L1 the committed record is error_class=killed (not cancelled)",
      rec.get("error_class") == "killed", json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")}))
check("L1 the record names the lane kill and carries no quorum prose",
      "lane kill" in (rec.get("error") or "") and QUORUM_PROSE not in (rec.get("error") or ""),
      str(rec.get("error"))[:200])
check("L1 zero target node.started rows after the kill marker (the one re-drive the amend "
      "forces is allowed, a storm is not)", len(post_started) <= 1,
      f"{len(post_started)} after the kill, {len(tgt_started)} total")
check("L1 the target's event count stays bounded (no zero-ms re-admission storm)",
      len(tgt_events) <= CEIL_TARGET_EVENTS,
      f"{len(tgt_events)} target events (ceiling {CEIL_TARGET_EVENTS}); {len(tgt_started)} node.started")
check("L1 no record or event in the run carries the false quorum prose", not prose,
      ",".join(str(p) for p in prose))
st = door.act_status({"run_id": rid})
check("L1 the read model reports the kill as terminal (node failed, not pending)",
      (st.get("nodes") or {}).get("fix", {}).get("status") == "failed",
      json.dumps({"status": st.get("status"), "fix": (st.get("nodes") or {}).get("fix")})[:300])
blocked = [(i, (st.get("nodes") or {}).get(f"blk{i}", {}).get("status")) for i in range(1, 5)]
check("L1 the four blockers kept their seats and finished (siblings unaffected)",
      all(s == "done" for _, s in blocked), json.dumps(blocked))
check("L1 the run settled without a global stop", not (r1 / "stop.request").exists())

# ---------------- L2 — door-park refusal relabelled at the return site -------
rid2 = "orcj9161-doorpark"
r2 = RUNS / rid2
(r2 / "nodes").mkdir(parents=True)
(r2 / "gates").mkdir()
(r2 / "graph.json").write_text(json.dumps({"name": rid2, "nodes": [
    {"id": "solo", "type": "agent", "goal": "target parked at the admission door"}]}))
(r2 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 10}))
seats2 = HOME / "seats-l2"
seats2.mkdir(parents=True)
led = seats2 / door._common.DOOR_FILE_NAME if hasattr(door, "_common") else seats2 / "door.jsonl"
# the documented input for a red door: >=3 convoy outcomes inside the storm window
led.write_text("".join(json.dumps({"ts": int(time.time() - i), "runner": "hand", "outcome": "convoy"},
                                  separators=(",", ":")) + "\n" for i in (1, 2, 3)))
env2 = dict(env1, WF_SEATS_DIR=str(seats2), FAKE_LOG=str(HOME / "l2-fake.log"),
            WORKFLOW_MAX_SEATS="0")
proc2 = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", rid2], env=env2,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
parked2 = wait_for(r2, lambda e: e.get("event") == "door.park" and e.get("node") == "solo", 30)
check("L2 the real door parked the spawn (door.park on the red ledger, unpatched)",
      parked2 >= 0, json.dumps([e.get("event") for e in rows(r2)][:40]))
before2 = len(rows(r2))
kr2 = door.act_kill({"run_id": rid2, "node": "solo"})
check("L2 act_kill accepts the door-parked lane", kr2.get("ok") is True, json.dumps(kr2)[:300])
after_kill2 = max(before2, len(rows(r2)))

try:
    proc2.wait(timeout=30)
except subprocess.TimeoutExpired:
    proc2.kill()
    check("L2 the run reached its terminal verdict within 30 s (no cancelled re-drive)",
          False, "timeout")

rec2 = json.loads((r2 / "nodes" / "solo.json").read_text()) if (r2 / "nodes" / "solo.json").exists() else {}
evs2 = rows(r2)
tgt2 = [e for e in evs2 if e.get("node") == "solo"]
check("L2 the door's cancelled refusal reaches the record as error_class=killed",
      rec2.get("error_class") == "killed",
      json.dumps({k: rec2.get(k) for k in ("status", "error_class", "error")}))
check("L2 the door-parked lane's event surface stays bounded", len(tgt2) <= CEIL_TARGET_EVENTS,
      f"{len(tgt2)} target events")
check("L2 no door_wait or quorum death was invented on the way",
      QUORUM_PROSE not in (r2 / "events.jsonl").read_text(encoding="utf-8")
      and not [e for e in evs2 if e.get("error_class") == "door_wait"],
      json.dumps([e for e in evs2 if e.get("error_class")])[:300])
check("L2 the parked broker stamped nothing new (the seeded ledger is untouched)",
      len(led.read_text().splitlines()) == 3, str(len(led.read_text().splitlines())))

# release the blockers: the runner is reaped and its children die with the run.
for p in (proc, proc2):
    if p.poll() is None:
        p.kill()
print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
