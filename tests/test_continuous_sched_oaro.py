"""bd_2026-11-13-oaro: the wave is deleted as the scheduling unit.

Proves the three owner rulings on a REAL runner + fake hermes (nothing
mocked inside the engine):

  (1) CONVOY: a machine gate that becomes ready while an unrelated agent
      lane is running parks ON ITS OWN THREAD and commits AT ITS DEADLINE
      — mid-run, on its own clock from readiness, not at a shared drain
      boundary and not behind another gate's serial park — and an unrelated
      sibling SPAWNS DURING its park window (the potwide2 / closecrew-1129
      defect shape, and the adversarial review's EXP-C: the review caught
      the fixpass-era design parking inline with a pump whose launch arm
      never reached, so a parked gate still held non-descendant spawns for
      its full window; the absolute-clock asserts below fail under that
      design and under the old wave).
      A plain human hold announces gate.held at readiness while the
      sibling lane still runs, and its descendants wait for it while an
      unrelated branch keeps flowing (a gate holds DESCENDANTS, never
      siblings).
  (2) O-9: an amendment may remove a node's graph entry while its child
      lives; the kill door validates the target against the SPAWN-RECORD
      identity, not current graph membership, and the lane settles
      typed-killed instead of stranding the amend.
  (3) deterministic admission: with the budget at 1, two nodes that
      become ready in the same pass launch in (pass, node-id) order
      regardless of declaration order.

Issue #651 law: the fixture home lives OUTSIDE the checkout (linked
worktree residency rule)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
home = Path(tempfile.mkdtemp(prefix="wf-home-oaro-")).resolve()
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402
sys.modules.pop("hermes_cli.config", None)
spec = importlib.util.spec_from_file_location("door_oaro", BUILD / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
# #71 S3 law: WF_RUNS_ROOT alone is not a sandbox — settings.runs_root
# outranks it, so every in-process door writer also pins the resolver side.
import wf_test_isolation  # noqa: E402
wf_test_isolation.install(door)

ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1
    print("PASS", msg)


fake = str(HERE / "fake")
runs = home / "workflows"
runs.mkdir()
ENV = {**os.environ, "HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
       "WF_ARGV_STABLE_ROOTS": str(home),
       "FAKE_LOG": str(home / "fake.log"), "FAKE_PROMPT_LOG": str(home / "prompts.log")}


def mkrun(name, graph, concurrency=4):
    run = runs / f"20990101-1200{len(list(runs.iterdir())):02d}-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": fake, "concurrency": concurrency,
         "node_timeout": 60, "started": "2099-01-01T00:00:00+00:00"}))
    return run


def runner(run, timeout=120):
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                          capture_output=True, text=True, timeout=timeout, env=ENV)


def events(run):
    return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]


# ---- (1) convoy: timer gates release mid-lane on their OWN clocks from
# readiness, and an unrelated sibling spawns DURING their park windows ----
# (adversarial-review fixpass — the EXP-C regression. Absolute clocks, all
# anchored at r's commit instant a: g1 must land at a+2s, g2 at a+4s, the
# sibling's node.started before g1's release and within a+3.2s. Under the
# pre-fix wave everything collapsed at slow's drain (a+6s+); under the
# reviewed inline-park/pump_mode design the sibling started at g1's release
# and g2 re-anchored serially behind g1 (a+6s+); only parks on their own
# threads satisfy all four windows.)
g = {"name": "convoy", "nodes": [
    {"id": "r", "type": "agent", "goal": "OK"},
    {"id": "slow", "type": "agent", "after": ["r"], "goal": "OK QSLEEP 6"},
    {"id": "par", "type": "agent", "after": ["r"], "goal": "OK"},
    {"id": "g1", "type": "gate", "after": ["r"], "wait": {"wait_s": 2}},
    {"id": "g2", "type": "gate", "after": ["r"], "wait": {"wait_s": 4}},
    {"id": "d1", "type": "agent", "after": ["g1"], "goal": "OK"},
    {"id": "d2", "type": "agent", "after": ["g2"], "goal": "OK"},
]}
run = mkrun("convoy", g, concurrency=4)
runner(run)
ev = events(run)


def _ts(evn, node):
    for e in ev:
        if e["event"] == evn and e.get("node") == node:
            return e["ts"]
    return None


from datetime import datetime


def _epoch(ts):
    return datetime.fromisoformat(ts).timestamp()


slow_done = _ts("node.finished", "slow")
r_done = _ts("node.finished", "r")
r1 = _ts("gate.released", "g1")
r2 = _ts("gate.released", "g2")
par_start = _ts("node.started", "par")
check(r_done is not None and slow_done is not None and r1 is not None
      and r2 is not None and par_start is not None,
      "every clock this case asserts is journalled")
a = _epoch(r_done)
check(a + 1.7 <= _epoch(r1) <= a + 3.4,
      f"g1 released at +{_epoch(r1) - a:.1f}s — its own window counted from READINESS "
      "(neither a drain boundary nor a pump-frozen park)")
check(a + 3.7 <= _epoch(r2) <= a + 5.4,
      f"g2 released at +{_epoch(r2) - a:.1f}s — its own 4s clock from readiness, not a "
      f"serial re-anchor behind g1's park (that lands at ~+6s)")
check(_epoch(par_start) < _epoch(r1) and _epoch(par_start) <= a + 3.2,
      f"unrelated sibling spawned DURING the gate parks (started +{_epoch(par_start) - a:.1f}s, "
      f"before g1's release at +{_epoch(r1) - a:.1f}s) — a machine gate holds no non-descendant "
      "(review attack 1, closed at the root)")
check(_epoch(r1) < _epoch(slow_done) and _epoch(r2) < _epoch(slow_done),
      f"gates committed WHILE the sibling lane ran ({r1} < {slow_done}) — no drain boundary")
check(not any(e["event"] == "gate.deferred" for e in ev),
      "no gate.deferred rows exist at all (the boundary was the only producer)")
st = wfcommon.run_state(run)
check(st["status"] == "done" and st["nodes"]["d1"]["status"] == "done"
      and st["nodes"]["d2"]["status"] == "done", "gates' descendants ran off the releases")
log_lines = (home / "fake.log").read_text().splitlines()
check(sum(1 for l in log_lines if "QSLEEP" in l) == 1,
      "the long lane spawned exactly once (live-lane ledger blocks re-launch)")

# ---- (2) plain human hold: announced mid-run, descendants wait, siblings run ----
(home / "fake.log").unlink()
g = {"name": "holdmid", "nodes": [
    {"id": "r", "type": "agent", "goal": "OK"},
    {"id": "slow", "type": "agent", "after": ["r"], "goal": "OK QSLEEP 6"},
    {"id": "h", "type": "gate", "after": ["r"], "question": "go?", "options": ["yes", "no"]},
    {"id": "kid", "type": "agent", "after": ["h"], "goal": "OK"},
]}
run = mkrun("holdmid", g, concurrency=4)
proc = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
deadline = time.time() + 15
seen_held = None
while time.time() < deadline:
    p = (run / "gates" / "h.held.json")
    if p.exists():
        seen_held = time.time()
        break
    time.sleep(0.2)
check(seen_held is not None, "plain hold announced (held read-face seeded) while ready")
_seed_ts = json.loads((run / "gates" / "h.held.json").read_text())["since"]
res = door._release_core(run, "h", "yes")
check(res.get("ok") is True, "human release accepted while the sibling lane still ran")
st = wfcommon.run_state(run)
check(st["status"] == "held" or st["nodes"]["slow"]["status"] in ("running", "done"),
      "the run is held at the gate while the sibling lane is untouched by it")
proc.wait(timeout=90)
ev = events(run)
hs = next((e["ts"] for e in ev if e["event"] == "gate.held"), None)
sd = next((e["ts"] for e in ev if e["event"] == "node.finished" and e.get("node") == "slow"), None)
from datetime import datetime, timezone
check(hs is not None and sd is not None, "both the hold and the sibling settle are journalled")
check(datetime.fromisoformat(sd).timestamp() > _seed_ts,
      "the sibling lane finished AFTER the hold was announced "
      "(the hold deferred, never parked, around it)")
st = wfcommon.run_state(run)
check(st["status"] == "done" and st["nodes"]["kid"]["status"] == "done",
      "release committed at the next pass; the descendant ran; the run closed done")

# ---- (3) O-9: amend removes a live node; the kill door must still reach it ----
g = {"name": "o9", "nodes": [
    {"id": "x", "type": "agent", "goal": "OK QSLEEP 10"},
    {"id": "y", "type": "agent", "after": ["x"], "goal": "OK"},
]}
run = mkrun("o9", g)
proc = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
deadline = time.time() + 15


def _x_running():
    p = run / "nodes" / "x.json"
    if not p.exists():
        return False
    try:
        return json.loads(p.read_text()).get("status") == "running"
    except Exception:
        return False


while time.time() < deadline and not _x_running():
    time.sleep(0.2)
check(_x_running(), "the long lane is a live RUNNING spawn record before the amend")
time.sleep(0.3)
# The amendment drops x and keeps the run LIVE on its own new work — the
# amended-away child is exactly the straggler the kill door must still reach
# (O-9: the door that validates against the NEW graph calls it unkillable).
newg = {"name": "o9", "nodes": [
    {"id": "w", "type": "agent", "goal": "W QSLEEP 8"},
    {"id": "y", "type": "agent", "after": ["w"], "goal": "OK"},
]}
resp = door.act_amend({"run_id": run.name, "graph": newg, "dry_run": False})
check(resp.get("ok") is True, f"amend admitted while x lived: {resp}")
time.sleep(1.0)   # let the reload land (one pass) and w start
k = door.act_kill({"run_id": run.name, "node": "x"})
check(k.get("ok") is True and "already" not in k,
      f"kill door accepted AND armed the AMENDED-AWAY live node (O-9): {k}")
deadline = time.time() + 15
while time.time() < deadline:
    rec = json.loads((run / "nodes" / "x.json").read_text()) if (run / "nodes" / "x.json").exists() else {}
    if rec.get("status") == "failed":
        break
    time.sleep(0.2)
check(rec.get("status") == "failed" and rec.get("error_class") == "killed",
      f"killed lane settled typed-killed, not stranded: {rec.get('status')}/{rec.get('error_class')}")
proc.wait(timeout=90)
st = wfcommon.run_state(run)
check(st["status"] == "done" and st["nodes"]["y"]["status"] == "done",
      "the run completed on the NEW graph — the amend was not stranded behind the lane")

# ---- (4) steer survives the same asymmetry ----
g = {"name": "o9s", "nodes": [
    {"id": "x", "type": "agent", "goal": "OK QSLEEP 8"},
]}
run = mkrun("o9s", g)
_base = (home / "fake.log").read_text().count("QSLEEP") if (home / "fake.log").exists() else 0
proc = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                        env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
deadline = time.time() + 15
while time.time() < deadline and \
        (home / "fake.log").read_text().count("QSLEEP") < _base + 1:
    time.sleep(0.2)
time.sleep(0.5)
resp = door.act_amend({"run_id": run.name, "graph": {"name": "o9s", "nodes": [
    {"id": "z", "type": "agent", "goal": "Z QSLEEP 6"}]}, "dry_run": False})
check(resp.get("ok") is True, "amend removed the live node x")
s = door.act_steer({"run_id": run.name, "node": "x", "text": "STEER-late"})
check(s.get("ok") is True, f"steer reaches the amended-away live child: {s}")
check("inbox" in json.dumps(s), "delivery note names the inbox pull as the only channel")
k = door.act_kill({"run_id": run.name, "node": "x"})
check(k.get("ok") is True, "kill closes the lane out (test leaves no live child)")
proc.wait(timeout=60)

# ---- (5) deterministic admission under a budget of 1 ----
(home / "fake.log").unlink()
g = {"name": "detorder", "nodes": [
    {"id": "root", "type": "agent", "goal": "OK"},
    {"id": "b2", "type": "agent", "after": ["root"], "goal": "B2 QSLEEP 3"},
    {"id": "b1", "type": "agent", "after": ["root"], "goal": "B1 QSLEEP 3"},
]}
run = mkrun("detorder", g, concurrency=1)
runner(run)
lines = [l for l in (home / "fake.log").read_text().splitlines()]
order = [l for l in lines if l.startswith(("B1", "B2"))]
check(order[:2] == ["B1 QSLEEP 3", "B2 QSLEEP 3"],
      f"budget-1 admission is (pass, node-id) deterministic, not declaration order: {order[:2]}")

print(f"ALL PASS ({ok})")
