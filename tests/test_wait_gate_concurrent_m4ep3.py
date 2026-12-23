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
      release at its OWN 2 s deadline and worker_a must start at once WHILE
      gate_long is still parked (its deadline 8 s).
  (2) CONTROL: one root wait gate plus one ready agent — the agent starts at
      once while the gate parks its own deadline.
  (3) N CONCURRENT ROOT WAIT GATES (wait_s 3, 1, 2 declared out of order):
      every timer arms on the same pass and each releases at its own deadline,
      never behind its siblings' clocks.

At origin/main (pre-fix): the pick parks gate_long synchronously; every pump
pass meets gate_short, returns 'pass' ahead of the spawn stage, and neither
gate_short nor worker_a moves until gate_long ends — (1) and (3) go RED.
Real runner + fake hermes; nothing mocked inside the engine.
Issue #651 law: the fixture home lives OUTSIDE the checkout (linked worktree
residency rule).

LOAD-SAFE JUDGING (est-og0o8, main push run 3149 shard 5/16): runner events
carry SECOND-granularity `ts`, so two releases one wait apart that both land
after a busy-runner stall floor to the same second and a strict `<` between
them goes red with the engine correct. The laws are therefore judged by
journal ORDER and by the engine's OWN recorded deadline: the parked mirror's
float `started` + the declared `wait_s` is the deadline, the by-timer release
row's second-granularity ts must not floor before it, and the machine answer's
`waited_s` = int(now - started) proves "never before" (int(x) >= wait_s =>
x >= wait_s). No narrow wall-clock window is asserted.
"""
import json
import os
import subprocess
import sys
import tempfile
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


def releases_by_timer(ev, node):
    return [datetime.fromisoformat(e["ts"]).timestamp() for e in ev
            if e["event"] == "gate.released" and e.get("node") == node
            and e.get("by") == "timer"]


def ev_index(ev, event, node, by=None):
    for i, e in enumerate(ev):
        if (e["event"] == event and e.get("node") == node
                and (by is None or e.get("by") == by)):
            return i
    return None


def park_started(run, node):
    pk = json.loads((run / "gates" / f"{node}.parked.json").read_text())
    return pk.get("started")


def machine_answer(run, node):
    p = run / "gates" / f"{node}.machine.json"
    return json.loads(p.read_text()) if p.exists() else {}


def own_deadline_ok(run, ev, node, wait_s):
    """True iff the timer release landed AT OR AFTER the engine's recorded
    deadline (started + wait_s), never before it. `waited_s` is the engine's
    own int(now - started) at release: waited_s >= wait_s proves now - started
    >= wait_s. The second-granularity release ts must also floor no earlier
    than the deadline's second."""
    started = park_started(run, node)
    ans = machine_answer(run, node)
    rel_i = ev_index(ev, "gate.released", node, by="timer")
    rel = (datetime.fromisoformat(ev[rel_i]["ts"]).timestamp()
           if rel_i is not None else None)
    deadline = started + wait_s if isinstance(started, (int, float)) else None
    passed = (rel is not None and ans.get("answer") == "timer"
              and isinstance(ans.get("waited_s"), int)
              and ans["waited_s"] >= wait_s
              and deadline is not None and rel >= int(deadline))
    return passed, {"started": started, "deadline": deadline,
                    "release_ts": rel, "waited_s": ans.get("waited_s")}


# ---- (1) TWO-GATES PROBE: short gate + worker_a move while long gate parks ----
g = {"name": "two-gates", "nodes": [
    {"id": "seed", "type": "echo", "output": {"tick": 1}},
    {"id": "gate_long", "type": "gate", "wait": {"wait_s": 8}},
    {"id": "gate_short", "type": "gate", "wait": {"wait_s": 2}},
    {"id": "worker_a", "type": "agent", "after": ["seed"], "goal": "A OK"},
]}
run = mkrun("two-gates", g)
pr = runner(run)
ev = events(run)
rlong = releases_by_timer(ev, "gate_long")
rshort = releases_by_timer(ev, "gate_short")
check(len(rlong) == 1 and len(rshort) == 1,
      f"both timer gates released by timer (long={rlong}, short={rshort})")
check("WORKFLOW_FAILED" not in pr.stdout, "run did not fail")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", f"two-gates run closed done: {st.get('reason')}")
_ok, _d = own_deadline_ok(run, ev, "gate_long", 8)
check(_ok, f"gate_long released by timer at/after its recorded 8 s deadline "
           f"(start={_d['started']}, deadline={_d['deadline']}, "
           f"release_ts={_d['release_ts']}, waited_s={_d['waited_s']})")
_ok, _d = own_deadline_ok(run, ev, "gate_short", 2)
check(_ok, f"gate_short released by timer at/after its recorded 2 s deadline "
           f"(start={_d['started']}, deadline={_d['deadline']}, "
           f"release_ts={_d['release_ts']}, waited_s={_d['waited_s']})")
i_w = ev_index(ev, "node.started", "worker_a")
i_long = ev_index(ev, "gate.released", "gate_long", by="timer")
i_short = ev_index(ev, "gate.released", "gate_short", by="timer")
check(i_w is not None, "worker_a started")
check(i_w is not None and i_long is not None and i_w < i_long,
      f"worker_a started WHILE gate_long was still parked "
      f"(start idx={i_w}, long release idx={i_long})")
check(i_w is not None and i_short is not None and i_w < i_short,
      f"worker_a started without waiting behind either gate "
      f"(start idx={i_w}, short release idx={i_short})")
check(i_short is not None and i_long is not None and i_short < i_long,
      f"the short gate's release precedes the long gate's "
      f"(indices {i_short} < {i_long})")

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
ws_ev = ev_index(ev, "node.started", "worker")
i_g = ev_index(ev, "gate.released", "gate", by="timer")
check(_g is not None and ws_ev is not None and i_g is not None and ws_ev < i_g,
      f"control: the ready agent starts at once while the single gate parks "
      f"(start idx={ws_ev}, gate release idx={i_g})")
_ok, _d = own_deadline_ok(run, ev, "gate", 2)
check(_ok, f"control: the gate released by timer at/after its recorded 2 s "
           f"deadline (waited_s={_d['waited_s']}, deadline={_d['deadline']})")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "control: run closed done")

# ---- (3) N CONCURRENT ROOT WAIT GATES, declared out of deadline order ----
g = {"name": "n-gates", "nodes": [
    {"id": "g3", "type": "gate", "wait": {"wait_s": 3}},
    {"id": "g1", "type": "gate", "wait": {"wait_s": 1}},
    {"id": "g2", "type": "gate", "wait": {"wait_s": 2}},
]}
run = mkrun("n-gates", g)
runner(run)
ev = events(run)
parks = {n: ev_index(ev, "gate.parked", n) for n in ("g1", "g2", "g3")}
rels = {n: releases_by_timer(ev, n) for n in ("g1", "g2", "g3")}
rel_idx = {n: ev_index(ev, "gate.released", n, by="timer") for n in ("g1", "g2", "g3")}
check(all(parks[n] is not None for n in parks), "all three timers journalled gate.parked")
check(all(len(rels[n]) == 1 for n in rels), "all three timers released by timer")
check(all(parks[n] is not None and rel_idx[n] is not None for n in parks)
      and max(parks.values()) < min(rel_idx.values()),
      f"all three timers armed concurrently: every gate.parked precedes every "
      f"timer release (parks={parks}, releases={rel_idx})")
_deadlines = {}
for n, want in (("g1", 1.0), ("g2", 2.0), ("g3", 3.0)):
    s = park_started(run, n)
    _deadlines[n] = s + want if isinstance(s, (int, float)) else None
check(all(isinstance(v, float) for v in _deadlines.values())
      and _deadlines["g1"] < _deadlines["g2"] < _deadlines["g3"],
      f"engine-recorded deadlines follow wait_s regardless of declaration order "
      f"({_deadlines})")
check(all(rel_idx[n] is not None for n in rel_idx)
      and rel_idx["g1"] < rel_idx["g2"] < rel_idx["g3"],
      f"timer releases follow deadline order regardless of declaration order "
      f"(indices g1={rel_idx['g1']}, g2={rel_idx['g2']}, g3={rel_idx['g3']})")
for n, want in (("g1", 1.0), ("g2", 2.0), ("g3", 3.0)):
    _ok, _d = own_deadline_ok(run, ev, n, want)
    check(_ok, f"{n} released by timer at/after its recorded {want:.0f} s deadline "
               f"(waited_s={_d['waited_s']}, deadline={_d['deadline']})")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "n-gates run closed done")

print(f"{'FAILED' if fails else 'ALL'}: {ok} pass, {fails} fail")
raise SystemExit(1 if fails else 0)
