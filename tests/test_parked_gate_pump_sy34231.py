"""est-sy342.31: a parked wait gate must not freeze the pump's spawn stage.

Field case (run 20261206-122549-lap-5, plugin origin/main d148d05c): a root
wait gate parked at run start and the scheduler recorded ZERO node.started
for 184 s — every pump pass re-picked the still-pending parked gate and
returned before the spawn stage, so the pump never pumped. The docs promise
the opposite (grammar.md continuous-scheduling; the park_gate docstring: "a
parked gate does not freeze the run ... a sibling branch keeps flowing").

Both witnesses are red at d148d05c:
  (1) ROOT: a root wait gate whose probe never passes parks while one ready
      sibling agent never starts — node.started lands ~30 s (the whole gate
      wall) after gate.parked, not within 5 s.
  (2) MID-RUN: a gate parks while lane A is live; a sibling B (after A, NOT
      after the gate) may only start when A commits — while the gate is still
      parked it does not; and a plain hold that becomes ready mid-park is
      announced but its deferral never reaches the spawn stage, starving B a
      second way.
Green-side invariants (both cases): exactly one gate.parked row (a re-park
would buy a fresh window); the gate commits AT its own original deadline
(the timeout wall in the failure record spans the FIRST park, unchanged by
anything the pump did mid-park); the gate's own descendants never start;
each lane spawned exactly once (the pump does not double-fire); the run's
terminal verdict is the gate's/hold's own — never a bogus "graph stuck"
while a live park owns the run. The re-park timer-anchoring law itself stays
pinned by test_gate_park_residency_lenient_orcj9233 and test_park_watchdog
(park_gate is untouched by this change); these cases pin the spawn freeze.

Issue #651 law: the fixture home lives OUTSIDE the checkout (linked worktree
residency rule).
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
home = Path(tempfile.mkdtemp(prefix="wf-home-sy34231-")).resolve()
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402
sys.modules.pop("hermes_cli.config", None)
spec = importlib.util.spec_from_file_location("door_sy34231", BUILD / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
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
probe = home / "never.sh"
probe.write_text("#!/bin/sh\nexit 1\n")
probe.chmod(0o755)
ENV = {**os.environ, "HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
       "WF_ARGV_STABLE_ROOTS": str(home),
       "FAKE_LOG": str(home / "fake.log"), "FAKE_PROMPT_LOG": str(home / "prompts.log")}


def never(**extra):
    return {"until_argv": [str(probe)], "every_s": 1, **extra}


def mkrun(name, graph):
    run = runs / f"20990101-1300{len(list(runs.iterdir())):02d}-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": fake, "concurrency": 4,
         "node_timeout": 60, "started": "2099-01-01T00:00:00+00:00"}))
    return run


def events(run):
    return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]


def evts(run, event, node=None):
    out = [e for e in events(run) if e["event"] == event]
    return [e for e in out if node is None or e.get("node") == node]


def ts(run, event, node):
    rows = evts(run, event, node)
    return [datetime.fromisoformat(r["ts"]).timestamp() for r in rows]


def fakespawned(tag):
    p = home / "fake.log"
    if not p.exists():
        return 0
    return sum(1 for l in p.read_text().splitlines() if l.startswith(tag))


# ---- (1) ROOT parked gate: a ready sibling starts within 5 s of the park ----
g = {"name": "rootpark", "nodes": [
    {"id": "w", "type": "gate", "wait": never(timeout_s=30)},
    {"id": "a", "type": "agent", "goal": "A QSLEEP 3"},
    {"id": "kid", "type": "agent", "after": ["w"], "goal": "OK"},
]}
run = mkrun("rootpark", g)
pr = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                    capture_output=True, text=True, timeout=90, env=ENV)
pk = ts(run, "gate.parked", "w")
check(len(pk) == 1, f"exactly ONE gate.parked row (no re-park fresh window): {len(pk)}")
check(pk[0] is not None and evts(run, "gate.parked", "w")[0]["timeout_s"] == 30,
      "the park journalled the gate's ORIGINAL 30 s wall")
st = ts(run, "node.started", "a")
check(len(st) == 1 and 0 <= st[0] - pk[0] <= 5.0,
      f"sibling agent started within 5 s of gate.parked (field case: ~30 s freeze; "
      f"got delta={None if not st else round(st[0] - pk[0], 1)}s)")
wt = ts(run, "gate.wait_timeout", "w")
check(len(wt) == 1, "the gate committed AT its own deadline mid-run (one timeout row)")
rec = json.loads((run / "nodes" / "w.json").read_text())
m = re.search(r"timed out after (\d+)s", rec.get("error", ""))
check(rec["status"] == "failed" and m and 30 <= int(m.group(1)) <= 40,
      f"the timeout spans the FIRST park's wall, not an extended window: {rec.get('error')}")
check(rec["output"]["attempt"] >= 15,
      f"the probe kept its 1 s cadence across the whole park (attempt {rec['output']['attempt']})")
check(not ts(run, "node.started", "kid"), "the parked gate's OWN descendant never started")
check(fakespawned("A") == 1, "the sibling lane spawned exactly once")
check("graph stuck" not in pr.stdout,
      "the pump never finalised the run around the live park (no 'graph stuck')")
stt = wfcommon.run_state(run)
check(stt["status"] == "failed" and stt["nodes"]["a"]["status"] == "done",
      "the run settled through the gate's own failure, sibling done")

# ---- (2) MID-RUN: a sibling released by a live lane starts while parked ----
(home / "fake.log").unlink(missing_ok=True)
g = {"name": "midpark", "nodes": [
    {"id": "r", "type": "agent", "goal": "OK"},
    {"id": "A", "type": "agent", "after": ["r"], "goal": "A QSLEEP 4"},
    {"id": "h", "type": "gate", "after": ["A"], "question": "go?", "options": ["yes", "no"]},
    {"id": "B", "type": "agent", "after": ["A"], "goal": "B OK"},
    {"id": "w", "type": "gate", "after": ["r"], "wait": never(timeout_s=20)},
    {"id": "hk", "type": "agent", "after": ["h"], "goal": "OK"},
    {"id": "kid", "type": "agent", "after": ["w"], "goal": "OK"},
]}
run = mkrun("midpark", g)
pr = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                    capture_output=True, text=True, timeout=90, env=ENV)
pk = ts(run, "gate.parked", "w")
check(len(pk) == 1, f"one gate.parked row again: {len(pk)}")
fa = ts(run, "node.finished", "A")
sb = ts(run, "node.started", "B")
wt = ts(run, "gate.wait_timeout", "w")
check(fa and sb and wt and fa[0] <= sb[0] < wt[0],
      f"B started AFTER A committed and BEFORE the gate settled — i.e. while it "
      f"was still parked: finished_A={fa}, started_B={sb}, wait_timeout={wt}")
check(sb and fa and 0 <= sb[0] - fa[0] <= 5.0,
      f"B landed within 5 s of A's commit (field shape: not until the gate's wall)")
hh = ts(run, "gate.held", "h")
check(hh and hh[0] < wt[0] and (run / "gates" / "h.held.json").exists(),
      "the sibling hold was ANNOUNCED (held face seeded) mid-park, not parked")
check(len(hh) == 1, "the hold announced exactly once (dedupe key intact)")
rec = json.loads((run / "nodes" / "w.json").read_text())
m = re.search(r"timed out after (\d+)s", rec.get("error", ""))
check(rec["status"] == "failed" and m and 20 <= int(m.group(1)) <= 30,
      f"the gate committed at its own ORIGINAL 20 s wall while lanes ran under it: "
      f"{rec.get('error')}")
check(not ts(run, "node.started", "kid"), "the gate's own descendant still waits")
check(not ts(run, "node.started", "hk"), "the deferred hold binds its descendants")
check(fakespawned("A") == 1 and fakespawned("B") == 1,
      "neither lane re-fired through the pump's repeated passes")
check("graph stuck" not in pr.stdout, "no bogus terminal around the live park")
rx = json.loads((run / "runner_exit.json").read_text())
check(rx.get("reason") == "held at h",
      f"the run went held at the DEFERRED hold once quiescent — the park's "
      f"deferral law, not a freeze: {rx.get('reason')}")

print(f"ALL PASS ({ok})")
