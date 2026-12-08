#!/usr/bin/env python3
"""est-orcj9.161 — a lane killed while PARKED (before its spawn) ends `killed`.

Defect shape (run 20261026-142738-pstack-bug-fix-by266-exe): a field-patch amend
plus action=kill lands on a lane parked at seat admission. Every pre-spawn abort
site in `run_child` classified the abort `cancelled` and appended the prose
`(quorum already met)` whenever `_stop` was unset, so the run-lifetime kill
marker met the resume law's cancelled re-drive (`wfcommon.node_rec`) and every
pump pass re-spent a zero-millisecond attempt (481 re-admissions in 6 s) on a
graph holding no quorum at all.

Corrected acceptance (operator ruling 2026-12-07): a kill of a parked lane
launches ZERO children; with no amendment between park and kill there are ZERO
target `node.started` rows after the kill; with an amendment of the parked lane
there is AT MOST ONE such row per definition revision, it launches nothing, and
the record under the CURRENT definition is `killed` — the first `killed` was
written under the pre-amend definition and does not settle the amended one, so
the scheduler starts the lane once under the new key and the run-lifetime kill
marker refuses it before any spawn (the start row is logged outside `run_child`;
stale-record law). Three legs, all red on the pre-fix bytes:
  L1 seat-park, amend-then-kill (the incident): four blockers hold every seat (pool
     cap 4) and the target — which joins by amendment, so its arrival at an
     already-full pool is deterministic — parks at seat admission; a field-patch
     amend then `action=kill` land while it is parked. Asserted from the run dir:
     at most one post-kill target `node.started` row — the bounded replay the
     invalidate law forces — and that replay LAUNCHED NOTHING (no fake-child
     line, no spawn record, no session key for the target); the final committed
     record is terminal `killed` under the CURRENT definition; a BOUNDED total of
     target events (a fixed ceiling, never a timing); and no record anywhere
     carries the false `(quorum already met)` prose.
  L3 seat-park, kill with NO amend (the exact zero): the same parked lane is
     killed without any field patch. Exactly zero target `node.started` rows
     after the kill marker, nothing launched, terminal `killed` record.
  L2 door-park (the cheaper twin of item (a)): the real `_door_gate_wait` parks
     the spawn on its documented input (a hand-seeded red ledger), the kill
     marker makes the door's own `abort` speak, and `run_child` relabels that
     `cancelled` refusal as `killed` at its return site, keeping the door's real
     park time. Nothing is patched out of the function under test.

Style: stdlib-only serial script, PASS/FAIL lines, exit 0 = green, whole file
well under 40 s wall.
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
SETTLE_S = 2.0                  # bounded window after a kill: the pre-fix storm re-admits hundreds per second
QUORUM_PROSE = "(quorum already met)"

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
door = load_door()
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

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
check("L1 at most one post-kill target node.started row — the single bounded replay the "
      "amendment's invalidate law forces, proven below to launch no child",
      len(post_started) <= 1,
      f"{len(post_started)} after the kill, {len(tgt_started)} total")
fake1 = (HOME / "l1-fake.log").read_text(encoding="utf-8").splitlines()
led1 = [json.loads(l) for l in (r1 / "spawn-ledger.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
byid1 = {n["id"]: n for n in json.loads((r1 / "graph.json").read_text(encoding="utf-8"))["nodes"]}
check("L1 the replay launched no child: the fake-child log holds only the four blocker "
      "lines, none for the target",
      len(fake1) == 4 and all(ln.startswith("blocker ") for ln in fake1),
      json.dumps(fake1)[:200])
check("L1 no spawn record and no session key exist for the target",
      not [x for x in led1 if x.get("node") == "fix"] and "skey" not in rec and "spawn_cmd" not in rec,
      json.dumps([x for x in led1 if x.get("node") == "fix"])[:200] + " rec.skey=" + str(rec.get("skey")))
check("L1 the final committed record is killed under the CURRENT (amended) definition",
      rec.get("error_class") == "killed" and rec.get("efp") == door._common.efp(byid1, byid1["fix"]),
      json.dumps({"error_class": rec.get("error_class"), "efp": rec.get("efp"),
                  "current_efp": door._common.efp(byid1, byid1["fix"])}))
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

# ---------------- L3 — kill while parked with NO amend: the exact zero ----------
# The corrected acceptance's zero clause: nothing between park and kill changes
# the lane's definition, so no replay is owed and not one further node.started
# row may appear after the kill marker. BLOCK_HOLD=4 only shortens the leg; the
# parked lane must hold its refusal from park to commit, and 4 s covers it.
rid3 = "orcj9161-noamend"
r3 = RUNS / rid3
(r3 / "nodes").mkdir(parents=True)
(r3 / "gates").mkdir()
(r3 / "graph.json").write_text(json.dumps({"name": rid3, "nodes": list(BLOCKERS)}))
(r3 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 8, "node_timeout": 60}))
env3 = dict(env1, WF_SEATS_DIR=str(HOME / "seats-l3"), FAKE_LOG=str(HOME / "l3-fake.log"),
            FAKE_SEAT_HOLD="4")
proc3 = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", rid3], env=env3,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
seated3 = wait_for(r3, lambda e: (e.get("event") == "node.started"
                                  and sum(1 for x in rows(r3) if x.get("event") == "node.started") >= 4), 30)
check("L3 the four blockers are in flight and hold every seat (cap 4)", seated3 >= 0,
      json.dumps([e.get("event") for e in rows(r3)][:20]))
am3 = door.act_amend({"run_id": rid3, "graph": {"name": rid3, "nodes": list(BLOCKERS) + [TARGET]}})
check("L3 the target lane joins by amendment while the pool is full", "error" not in am3,
      json.dumps(am3)[:300])
parked3 = wait_for(r3, lambda e: e.get("event") == "seat.wait" and e.get("node") == "fix", 30)
check("L3 the target lane parked at seat admission (a seat.wait row exists)", parked3 >= 0,
      json.dumps([e.get("event") for e in rows(r3)][:40]))
time.sleep(0.5)                     # let the pass head consume the add-amend's restart.request
kr3 = door.act_kill({"run_id": rid3, "node": "fix"})
check("L3 act_kill accepts the parked lane (no field-patch amend before it)",
      kr3.get("ok") is True, json.dumps(kr3)[:300])
after_kill3 = len(rows(r3))         # rows(after_kill3:) is 'everything after the kill'
failed3 = wait_for(r3, lambda e: e.get("event") == "node.failed" and e.get("node") == "fix", 15)
check("L3 the killed parked lane commits within 15 s", failed3 >= 0, "no node.failed row for the target")
time.sleep(SETTLE_S)
evs3 = rows(r3)
post3 = [e for e in evs3[after_kill3:] if e.get("event") == "node.started" and e.get("node") == "fix"]
rec3 = json.loads((r3 / "nodes" / "fix.json").read_text()) if (r3 / "nodes" / "fix.json").exists() else {}
byid3 = {n["id"]: n for n in json.loads((r3 / "graph.json").read_text(encoding="utf-8"))["nodes"]}
fake3 = (HOME / "l3-fake.log").read_text(encoding="utf-8").splitlines() if (HOME / "l3-fake.log").exists() else []
led3p = r3 / "spawn-ledger.jsonl"
led3 = [json.loads(l) for l in led3p.read_text(encoding="utf-8").splitlines() if l.strip()] if led3p.exists() else []
check("L3 zero target node.started rows after the kill (no amendment, so no replay is owed)",
      len(post3) == 0,
      f"{len(post3)} post-kill starts, {len([e for e in evs3 if e.get('event') == 'node.started' and e.get('node') == 'fix'])} total")
check("L3 the committed record is error_class=killed under the current definition",
      rec3.get("error_class") == "killed" and rec3.get("efp") == door._common.efp(byid3, byid3["fix"]),
      json.dumps({k: rec3.get(k) for k in ("status", "error_class", "efp")}))
check("L3 the kill launched no child (fake log holds only the blockers; no spawn record for the target)",
      all(ln.startswith("blocker ") for ln in fake3)
      and not [x for x in led3 if x.get("node") == "fix" and x.get("role") != "runner"],
      json.dumps([x for x in led3 if x.get("node") == "fix"])[:200])
try:
    proc3.wait(timeout=15)
except subprocess.TimeoutExpired:
    proc3.kill()
    check("L3 the run reached its terminal verdict within 15 s", False, "timeout")

# release the blockers: the runner is reaped and its children die with the run.
for p in (proc, proc2, proc3):
    if p.poll() is None:
        p.kill()
print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
