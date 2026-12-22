"""est-m4ep3: a second ready wait gate starves every spawn while another wait
gate is parked (hermes-workflows 2.8.1, _sched_tick wait-gate branch).

Field: run 20990101-000091-fixturexxxxxxxx (4 root wait gates) parked one wait
gate and then started NO root agent; a pump pass kept picking the next pending
wait gate and returning 'pass' before the spawn stage. Rebuilt here as the two
probe graphs the bead spec names, plus the N-concurrent leg its acceptance
sentence requires:

  (1) TWO-GATES PROBE (scaled from the field's 15 min / 60 s to 8 s / 2 s so
      the case stays inside the per-file CI wall): gate_long (wait_s 8) and
      gate_short (wait_s 2) are both root-ready alongside an echo that commits
      in the same instant; worker_a runs after that echo. gate_short must
      release at its OWN ~2 s deadline and worker_a must start at once WHILE
      gate_long is still parked (its deadline ~8 s).
  (2) CONTROL: one root wait gate plus one ready agent — the agent starts at
      once while the gate polls its own deadline.
  (3) N CONCURRENT ROOT WAIT GATES (wait_s 3, 1, 2 declared out of order):
      every timer arms on the same pass and each releases at its own deadline,
      never behind its siblings' clocks.

At origin/main (pre-fix): the pick parks gate_long synchronously; every pump
pass meets gate_short, returns 'pass' ahead of the spawn stage, and neither
gate_short nor worker_a moves until gate_long ends — (1) and (3) go RED.
Real runner + fake hermes; nothing mocked inside the engine.
Issue #651 law: the fixture home lives OUTSIDE the checkout (linked worktree
residency rule).
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(HERE))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
home = Path(tempfile.mkdtemp(prefix="wf-home-m4ep3-")).resolve()
(home / "config.yaml").write_text("model:\n  default: seat-default\n")

ok = 0
fails = 0


def check(cond, msg):
    global ok, fails
    if cond:
        ok += 1
        print("PASS", msg)
    else:
        fails += 1
        print("FAIL", msg)


def delta(a, b):
    return a - b if (a is not None and b is not None) else float("nan")


def one(lst):
    return lst[0] if isinstance(lst, list) and len(lst) == 1 else None


fake = str(HERE / "fake")
runs = home / "workflows"
runs.mkdir()
# Filtered env (never a dict(os.environ) carrier): the shelf-isolation
# subprocess-inherit census stays clean and the seat's extra pins are dropped.
ENV = {k: v for k, v in os.environ.items()
       if k not in ("HERMES_SESSION_ID", "HERMES_UI_SESSION_ID",
                    "HERMES_WF_RUN_ID", "HERMES_WF_RUN_DIR",
                    "WF_RUN_ID", "WF_RUN_DEPTH", "HERMES_WRITE_SAFE_ROOT",
                    "WORKFLOW_CHILD_MANAGED", "WORKFLOW_SPAWN_SPACING_S")}
ENV.update({"HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
            "WF_ARGV_STABLE_ROOTS": str(home),
            "FAKE_LOG": str(home / "fake.log"),
            "FAKE_PROMPT_LOG": str(home / "prompts.log"),
            "WORKFLOW_CHILD_MANAGED": "0",
            "WORKFLOW_SPAWN_SPACING_S": "0"})


def mkrun(name, graph):
    run = runs / f"20990101-1400{len(list(runs.iterdir())):02d}-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": fake, "concurrency": 4,
         "node_timeout": 30, "started": "2099-01-01T00:00:00+00:00"}))
    return run


def runner(run, timeout=90):
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                          capture_output=True, text=True, timeout=timeout, env=ENV)


def events(run):
    return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]


def ts(ev, event, node):
    for e in ev:
        if e["event"] == event and e.get("node") == node:
            return datetime.fromisoformat(e["ts"]).timestamp()
    return None


def releases_by_timer(ev, node):
    return [datetime.fromisoformat(e["ts"]).timestamp() for e in ev
            if e["event"] == "gate.released" and e.get("node") == node
            and e.get("by") == "timer"]


# ---- (1) TWO-GATES PROBE: short gate + worker_a move while long gate parks ----
g = {"name": "two-gates", "nodes": [
    {"id": "seed", "type": "echo", "output": {"tick": 1}},
    {"id": "gate_long", "type": "gate", "wait": {"wait_s": 8}},
    {"id": "gate_short", "type": "gate", "wait": {"wait_s": 2}},
    {"id": "worker_a", "type": "agent", "after": ["seed"], "goal": "A OK"},
]}
run = mkrun("two-gates", g)
t0 = time.time()
pr = runner(run)
wall = time.time() - t0
ev = events(run)
rlong = releases_by_timer(ev, "gate_long")
rshort = releases_by_timer(ev, "gate_short")
check(len(rlong) == 1 and len(rshort) == 1,
      f"both timer gates released by timer (long={rlong}, short={rshort})")
check("WORKFLOW_FAILED" not in pr.stdout, "run did not fail")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", f"two-gates run closed done: {st.get('reason')}")
_rl, _rs = one(rlong), one(rshort)
_pl = ts(ev, "gate.parked", "gate_long")
_ps = ts(ev, "gate.parked", "gate_short")
d_long = delta(_rl, _pl)
d_short = delta(_rs, _ps)
check(8.0 <= d_long <= 9.5, f"gate_long released at its own 8 s deadline (got {d_long:.1f}s)")
check(2.0 <= d_short <= 3.5,
      f"gate_short released at its own 2 s deadline (got {d_short:.1f}s)")
wstart = ts(ev, "node.started", "worker_a")
check(wstart is not None, "worker_a started")
check(wstart is not None and _rl is not None and wstart < _rl,
      f"worker_a started WHILE gate_long was still parked (start={wstart}, "
      f"long_release={_rl})")
check(delta(wstart, min(_pl, _ps) if (_pl and _ps) else None) <= 1.5,
      f"worker_a started at once when its echo committed, not behind a gate "
      f"(delta {delta(wstart, min(_pl, _ps) if (_pl and _ps) else None):.2f}s)")
check(_rs is not None and _rl is not None and _rs < _rl,
      f"the short gate's release precedes the long gate's (short={_rs}, long={_rl})")
check(wall <= 12.0, f"whole probe ran on the long gate's clock only ({wall:.1f}s)")

# ---- (2) CONTROL: one wait gate + one ready agent ----
g = {"name": "one-gate", "nodes": [
    {"id": "gate", "type": "gate", "wait": {"wait_s": 2}},
    {"id": "worker", "type": "agent", "goal": "OK"},
]}
run = mkrun("one-gate", g)
runner(run)
ev = events(run)
grel = releases_by_timer(ev, "gate")
_g = one(grel)
ws = ts(ev, "node.started", "worker")
check(_g is not None and ws is not None and ws < _g,
      "control: the ready agent starts at once while the single gate parks")
d = delta(_g, ts(ev, "gate.parked", "gate"))
check(2.0 <= d <= 3.5, f"control: the gate still releases at its own 2 s deadline ({d:.1f}s)")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "control: run closed done")

# ---- (3) N CONCURRENT ROOT WAIT GATES, declared out of deadline order ----
g = {"name": "n-gates", "nodes": [
    {"id": "g3", "type": "gate", "wait": {"wait_s": 3}},
    {"id": "g1", "type": "gate", "wait": {"wait_s": 1}},
    {"id": "g2", "type": "gate", "wait": {"wait_s": 2}},
]}
run = mkrun("n-gates", g)
t0 = time.time()
runner(run)
wall = time.time() - t0
ev = events(run)
parks = {n: ts(ev, "gate.parked", n) for n in ("g1", "g2", "g3")}
rels = {n: releases_by_timer(ev, n) for n in ("g1", "g2", "g3")}
check(all(parks[n] is not None for n in parks), "all three timers journalled gate.parked")
check(all(len(rels[n]) == 1 for n in rels), "all three timers released by timer")
_pv = [parks[n] for n in parks if parks[n] is not None]
spread = (max(_pv) - min(_pv)) if len(_pv) == 3 else float("nan")
check(spread <= 1.0,
      f"all three timers armed concurrently (gate.parked spread {spread:.2f}s)")
for n, want in (("g1", 1.0), ("g2", 2.0), ("g3", 3.0)):
    got = delta(one(rels[n]), parks[n])
    check(want <= got <= want + 1.5,
          f"{n} released at its own {want:.0f} s deadline (got {got:.2f}s)")
_r1, _r2, _r3 = one(rels["g1"]), one(rels["g2"]), one(rels["g3"])
check(_r1 is not None and _r2 is not None and _r3 is not None
      and _r1 < _r2 < _r3,
      "deadline order held regardless of declaration order")
pmin = min(_pv) if _pv else None
check(delta(_r3, pmin) <= 4.0,
      f"g3 released on its own 3 s clock, not after its siblings "
      f"({delta(_r3, pmin):.2f}s)")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "n-gates run closed done")
check(wall <= 6.0, f"n-gates wall is the longest wait, not the sum ({wall:.1f}s)")

print(f"{'FAILED' if fails else 'ALL'}: {ok} pass, {fails} fail")
raise SystemExit(1 if fails else 0)
