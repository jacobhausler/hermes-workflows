#!/usr/bin/env python3
"""est-sy342.49 (option 2) — a live lane whose def an amend moved earns NO wall extension.

Field (tracking item est-sy342.49, run 20261206-170731-lap-6): a node's goal was
amended while its child was live. The door said the node WILL be reset; the
runner did nothing to the lane (correct for option 2 — the hot reload never
stops a running child), and then granted the stale lane the one 50 %
node.extended grace — 25 more wall minutes spent on a def that no longer
exists, delaying the new goal's run.

The law pinned here (operator ruling: option 2, no kill-and-re-drive):
  * EXTEND-NOT-KILL (#11) now ALSO requires the def to stand: at the wall, the
    runner compares the effective fingerprint the live spawn was launched
    against the node's CURRENT graph.json definition (wf._spawn_def_moved —
    the ONE comparison behind the est-byft8 launch-instant refusal, which is
    the replay-skip staleness law itself — there is no second fingerprint rule).
  * def moved (or the node deleted) -> NO extension: the wall ends the stale
    lane, its death record commits efp-stale, and the node re-drives under the
    CURRENT definition by the existing replay-skip path.
  * budgets are not work: a timeout-only / max_turns-only amend does NOT move
    the efp and MUST still extend.
  * an unreadable graph.json at the check fails OPEN (extend as today).
  * no new event is required to say so: the absence of node.extended beside
    the graph.amended/graph.reloaded pair IS the story.

Rows: U1-U7 the comparison unit (unchanged / budgets / goal / deleted /
ancestor / unreadable graph.json / the est-byft8 delegation byte-shape);
E1 the incident, amended goal (case b — RED at base: the stale lane extends);
E2 no amend (case a — the grace fires exactly as before);
E3 timeout-only amend mid-run (case c — the grace still fires, single spawn).

Run (stdlib only): python3 tests/test_amend_stale_lane_no_extension_sy34249.py
"""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))
os.environ.setdefault("HERMES_HOME", str(HERE / "home-sy34249"))
import wf  # noqa: E402  (in-process: the comparison under direct test + efp re-export)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

HOME = HERE / "home-sy34249"
RUNS = HOME / "workflows"
if HOME.exists():
    shutil.rmtree(HOME)               # hermetic: never trust leftovers
RUNS.mkdir(parents=True)
FAKE = str(HERE / "fake")

# ---------------- unit: the ONE def-moved comparison ----------------
import tempfile
def unit_case(graph_nodes, node, byid):
    d = Path(tempfile.mkdtemp(prefix="sy34249-u-"))
    (d / "graph.json").write_text(json.dumps({"name": "u", "nodes": graph_nodes}))
    return wf._spawn_def_moved(d, node, byid)

A = {"id": "a", "type": "agent", "goal": "GO a"}
B = {"id": "b", "type": "agent", "goal": "GO b", "after": ["a"]}
byid = {A["id"]: A, B["id"]: B}

# The comparison lands with this change; at base the unit rows skip and the
# E1 row carries the red (an AttributeError there would mask the pin).
if hasattr(wf, "_spawn_def_moved"):
    check("U1 unchanged def -> proceed (None)", unit_case([A, B], B, byid) is None)
    A2 = {**A, "timeout": 999, "max_turns": 77, "shape": "build"}
    check("U2 budgets are not work: ancestor timeout/max_turns/shape amend -> proceed",
          unit_case([A2, B], B, byid) is None)
    B_ALT = dict(B); B_ALT["goal"] = "GO b REVISED"
    why = unit_case([A, B_ALT], B, byid)
    check("U3 own goal amended -> why names the amend", why is not None and "amended" in why, str(why))
    why = unit_case([A], B, byid)
    check("U4 node deleted from the graph -> why names the delete", why is not None and "deleted" in why, str(why))
    A3 = dict(A); A3["goal"] = "GO a CHANGED"
    why = unit_case([A3, B], B, byid)
    check("U5 ancestor amended (own def identical) -> why names the amend (efp covers ancestors)",
          why is not None and "amended" in why, str(why))
    d_bad = Path(tempfile.mkdtemp(prefix="sy34249-bad-"))
    (d_bad / "graph.json").write_text("{not json")
    check("U6 unreadable graph.json -> proceed (fail-open: extend as today, never invent a death)",
          wf._spawn_def_moved(d_bad, B, byid) is None)
    # The est-byft8 launch-instant refusal delegates to the SAME comparison and its
    # record shape is byte-stable (the byft8 suite keeps its own pins; this is the
    # refactor's own contract row).
    unit_dir = Path(tempfile.mkdtemp(prefix="sy34249-ref-"))
    (unit_dir / "graph.json").write_text(json.dumps({"name": "u", "nodes": [A, B_ALT]}))
    r3 = wf._stale_spawn_refusal(unit_dir, B, byid)
    w3 = wf._spawn_def_moved(unit_dir, B, byid)
    check("U7 _stale_spawn_refusal delegates: a record iff the comparison moved, same why inside",
          r3 is not None and w3 is not None and r3["error_class"] == "stale_graph"
          and w3 in r3["error"]
          and r3["error"].startswith(f"stale_graph: node {B['id']} was {w3};"), json.dumps(r3))
else:
    print("SKIP U1-U7 (wf._spawn_def_moved lands with this item; E1 carries the red)")

# ---------------- runner harness (fake CLI, per-run ledgers) ----------------
def mk(rid, nodes):
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}))
    return r

def runx(rid, tag, early_sleep, timeout=120):
    """Launch the runner as a subprocess (early-mode fake child: flushes a
    progress line, keeps cooking, answers). FAKE_LOG/FAKE_PROMPT_LOG per run."""
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_MODE="early", FAKE_EARLY_SLEEP=str(early_sleep),
               FAKE_LOG=str(HOME / f"fake-{tag}.log"),
               FAKE_PROMPT_LOG=str(HOME / f"prompts-{tag}.log"))
    for f in (env["FAKE_LOG"], env["FAKE_PROMPT_LOG"]):
        Path(f).write_text("")
    box = {}
    t = threading.Thread(daemon=True,
                         target=lambda: box.update(
                             out=subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                                                env=env, capture_output=True, text=True,
                                                timeout=timeout).stdout.strip()))
    t.start()
    return t, box, env

def child_live(r, timeout=20.0):
    """Deterministic gate: the spawn ledger's first CHILD row (written once the
    pid is proven) — the amend then lands strictly between spawn and wall."""
    t_end = time.time() + timeout
    while time.time() < t_end:
        led = r / "spawn-ledger.jsonl"
        if led.exists() and '"role": "child"' in led.read_text():
            return True
        time.sleep(0.02)
    return False

def amend_graph(r, nodes):
    """The durable pair act_amend leaves for a LIVE runner: whole-file atomic
    graph.json replace + restart.request (same bytes, same names — byft8 shape)."""
    tmp = r / "graph.json.tmp"
    tmp.write_text(json.dumps({"name": r.name, "nodes": nodes}))
    os.replace(tmp, r / "graph.json")
    (r / "restart.request").write_text("1")

def events(r):
    try:
        return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines() if l.strip()]
    except OSError:
        return []

def prompts(env):
    p = Path(env["FAKE_PROMPT_LOG"])
    return p.read_text().split("=====PROMPT=====")[1:] if p.exists() else []

def rec(r):
    return json.loads((r / "nodes" / "a.json").read_text())

# ---------------- E1: the incident — goal amended while the child is live (case b) ----------------
# OLD child: flushes at ~0.15 s, keeps cooking 9 s (never answers before its wall).
# wall 4 s; NO amend on the lane means the wall is the end. The amend moves the
# goal AND lifts the timeout (30 s) so the re-driven lane finishes in one shot.
OLD = "GO sy34249-E1-OLD"
NEW = "GO sy34249-E1-NEW"
rE1 = mk("sy34249-e1", [{"id": "a", "type": "agent", "goal": OLD, "timeout": 4}])
t1, box1, env1 = runx("sy34249-e1", "e1", early_sleep=9)
armed = child_live(rE1)
check("E1 setup: the child was live before the amend (spawn-ledger child row)", armed)
if armed:
    amend_graph(rE1, [{"id": "a", "type": "agent", "goal": NEW, "timeout": 30}])
t1.join(110)

ev1 = events(rE1)
ext1 = [e for e in ev1 if e["event"] == "node.extended"]
pr1 = prompts(env1)
fakev = Path(env1["FAKE_LOG"]).read_text()
check("E1 (RED at base): the stale lane earned NO node.extended — the wall ended it",
      len(ext1) == 0, json.dumps(ext1))
check("E1: the death is the wall timeout of attempt 0 — the old child never finished its work",
      (rE1 / "logs" / "a.a0.log").exists()
      and "```json" not in (rE1 / "logs" / "a.a0.log").read_text()
      and "partial progress line" in (rE1 / "logs" / "a.a0.log").read_text())
check("E1: exactly two spawns — OLD first, then the re-drive carrying the NEW goal",
      len(pr1) == 2 and OLD in pr1[0] and NEW in pr1[1] and OLD not in pr1[1],
      f"n={len(pr1)} p0={pr1[0][:60]!r}")
check("E1: the goals each billed exactly one child (no stale relaunch, no double drive)",
      fakev.count(OLD) == 1 and fakev.count(NEW) == 1,
      f"old={fakev.count(OLD)} new={fakev.count(NEW)}")
g2 = json.loads((rE1 / "graph.json").read_text())
byid2 = {n["id"]: n for n in g2["nodes"]}
r1 = rec(rE1)
check("E1: the node re-drove under the CURRENT definition and committed done under its efp",
      r1.get("status") == "done" and r1.get("efp") == wf.efp(byid2, byid2["a"]),
      json.dumps({k: r1.get(k) for k in ("status", "error_class", "efp")}))
check("E1: the scheduler consumed restart.request and reloaded (graph.reloaded, marker gone)",
      any(e["event"] == "graph.reloaded" for e in ev1) and not (rE1 / "restart.request").exists())
check("E1: run completed (WORKFLOW_DONE)", "WORKFLOW_DONE" in box1.get("out", ""), box1.get("out", "")[:80])

# ---------------- E2: no amend — the grace fires exactly as on base (case a) ----------------
rE2 = mk("sy34249-e2", [{"id": "a", "type": "agent", "goal": "GO sy34249-E2", "timeout": 4}])
t2, box2, env2 = runx("sy34249-e2", "e2", early_sleep=5.0)   # answers at ~5.2, inside the +2 grace
t2.join(110)
ev2 = [e for e in events(rE2) if e["event"] == "node.extended"]
check("E2: an unchanged def still gets the ONE 50 % grace (as on base)",
      len(ev2) == 1 and ev2[0].get("extra_s") == 2, json.dumps(ev2))
check("E2: the extended child answered inside the grace and committed done, single spawn",
      rec(rE2).get("status") == "done" and len(prompts(env2)) == 1,
      json.dumps({k: rec(rE2).get(k) for k in ("status", "error_class")}))

# ---------------- E3: timeout-only amend mid-run — budgets are not work (case c) ----------------
rE3 = mk("sy34249-e3", [{"id": "a", "type": "agent", "goal": "GO sy34249-E3", "timeout": 4}])
t3, box3, env3 = runx("sy34249-e3", "e3", early_sleep=5.0)
armed = child_live(rE3)
check("E3 setup: the child was live before the timeout-only amend", armed)
if armed:
    amend_graph(rE3, [{"id": "a", "type": "agent", "goal": "GO sy34249-E3", "timeout": 30}])
t3.join(110)
ev3 = [e for e in events(rE3) if e["event"] == "node.extended"]
check("E3 (RED if the gate over-reads): a timeout-only amend does NOT move the efp — "
      "the grace still fires",
      len(ev3) == 1 and ev3[0].get("extra_s") == 2, json.dumps(ev3))
check("E3: one spawn, done inside the grace (the efp-stale re-drive never triggered)",
      rec(rE3).get("status") == "done" and len(prompts(env3)) == 1,
      json.dumps({k: rec(rE3).get(k) for k in ("status", "error_class")}))

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
