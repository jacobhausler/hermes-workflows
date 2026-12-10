#!/usr/bin/env python3
"""est-sy342.38 — pure-append amend response semantics for will_reset_running
(PR #809 followup).

Field (02:56Z dogfood on est-sy342.21, live 2.3.1+): a PURE APPEND (two new nodes
behind a running one, nothing else touched) answered `changed=[] will_rerun=[rx,mx]`
and ALSO `will_reset_running=[fx,f808,f807]` with the hint "Recovery with a fresh
runner may reset live work" — one clause per class, neither true: the live runner
consumes an append at node-fire and its OWN live lanes ride the reload (the
continuous scheduler's `_live_ids` anti-relaunch law, wf.py: "lane already live:
never re-launch"); a dead runner's recovery DOES reset them, and "may" hid it.

The contract this row pins (PR #809's response-semantics follow-up):
  * `will_reset_running` names only REAL resets: moved def, dead spawn record,
    a child parented outside the current runner, or ANY live record on a dead
    runner (fresh-runner recovery re-drives each; the respawn seam reaps survivors).
  * `will_keep_running` names the opposite class — the live runner's own
    verifiable children under unchanged defs — and the door's survival promise
    is bounded to it.
  * `runner_live` rides the response iff a live record was observed, so the two
    lists are self-describing. Unknown parentage counts as RESET (every real
    reset stays visible); the door NEVER promises survival on the recovery path.
  * #366's unconditional naming is preserved exactly where the runner is dead
    (the fixture class its own tests used), so the pre-#809 pins hold byte-
    shape unchanged for that class.

Isolated by construction: fixtures hand-write node records (the #366 defdiff
convention) around a fake_runner-shaped stub runner (guard argv `wf.py run
<id>`, self-stamped wf.pid, WF_RUNS_ROOT-pinned env) whose seat child carries a
verifiable skey token. NEVER amended the original live run. No network.
"""
import importlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-sy34238-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True)

import wfcommon  # noqa: E402
from wfcommon import efp, FP_RULE_VERSION  # noqa: E402

FAILS = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

# ---- stub runner: fake_runner's identity shape + a seat child we can NAME ----
# The twin must be findable by _spawn_rec_identity: a live non-zombie pid whose
# argv carries the recorded skey title, parented to the runner itself.
_STUB_SRC = '''\
import os, signal, subprocess, sys, time
from pathlib import Path
run_dir = Path(sys.argv[0]).resolve().parent / sys.argv[2]
(run_dir / "wf.pid").write_text(str(os.getpid()))
tok = os.environ["WF_TEST_SKEY"]
_child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", tok])
(run_dir / "test_child_pid").write_text(str(_child.pid))
def _done(*_):
    try: _child.kill()
    except Exception: pass
    os._exit(0)
signal.signal(signal.SIGTERM, _done)
signal.signal(signal.SIGINT, _done)
while _child.poll() is None:
    time.sleep(0.2)
os._exit(1)
'''
STUBS = []   # (Popen, run_dir, child_pid) for teardown

def spawn_live_runner(r, skey):
    """Start the stub runner for run dir r; returns the child pid recorded in
    nodes/<b> fixture rows. Guard shape per tests/fake_runner.py."""
    shim = r.parent / "wf.py"
    shim.write_text(_STUB_SRC)   # one stub body per runs root; tests are serial
    p = subprocess.Popen([sys.executable, str(shim), "run", r.name],
                         env=dict(os.environ, WF_TEST_SKEY=skey))
    for _ in range(200):
        cp = r / "test_child_pid"
        if cp.exists():
            pid = int(cp.read_text())
            STUBS.append((p, r, pid))
            return pid
        time.sleep(0.05)
    raise RuntimeError("stub runner never stamped")

def kill_live_runner(entry):
    p, r, pid = entry
    p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill(); p.wait(timeout=5)
    for _ in range(100):   # the child dies with the stub; reap it
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)

def agent(nid, model="m-a", provider="p1", after=()):
    return {"id": nid, "type": "agent", "after": list(after), "timeout": 30,
            "goal": "say hi", "model": model, "provider": provider}

def fresh(rid, nodes, records):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": rid, "hermes_bin": "fake",
                                            "concurrency": 4, "owner": "test"}))
    byid = {n["id"]: n for n in nodes}
    for nid, rec in records.items():
        rec.setdefault("efp", efp(byid, byid[nid]))
        rec.setdefault("fp_rule_version", FP_RULE_VERSION)
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return r, byid

def running_rec(pid, skey):
    return {"status": "running", "pid": pid, "spawn_cmd": ["fake", skey],
            "log_path": "logs/b.a1.log", "skey": skey, "attempt": 1}

SKEY = "sy34238-skill#a1"

def appended(nodes):
    return [dict(n) for n in nodes] + [agent("x", model="m-x", provider="p1", after=["a"])]

# ================= row 1: dead runner — #366 class names the reset =================
# The pre-#809 contract, kept byte-shape for this class: an interrupted/dead run
# with a running record and a pure append RESETS it on the fresh-runner boot.
nodes1 = [agent("a"), agent("b"), agent("c", after=["b"])]
r1, _ = fresh("20991206-000001-sy34238", nodes1,
              {"a": {"status": "done", "output": {"ok": True}},
               "b": running_rec(999999, SKEY)})
pv1 = wfcommon.amend_preview(r1, appended(nodes1))
check("1 dead runner: pure append names the reset (will_reset_running intact, #366)",
      pv1["will_reset_running"] == ["b"] and pv1["will_keep_running"] == [], json.dumps(pv1))
check("1 dead runner: runner_live:false rides with the lists",
      pv1.get("runner_live") is False, json.dumps(pv1))
check("1 dead runner: append still reads changed=[] (no phantom def churn)",
      pv1["changed"] == [] and pv1["will_rerun"] == ["x"], json.dumps(pv1))

# ================= row 2: live runner — its own live lane rides the reload =========
nodes2 = [agent("a"), agent("b"), agent("c", after=["b"])]
r2, byid2 = fresh("20991206-000002-sy34238", nodes2, {"a": {"status": "done", "output": {"ok": True}}})
stub2 = spawn_live_runner(r2, SKEY)
child2 = stub2
(r2 / "nodes" / "b.json").write_text(json.dumps(
    {**running_rec(child2, SKEY), "efp": efp(byid2, byid2["b"]),
     "fp_rule_version": FP_RULE_VERSION}))
check("2 fixture: the stub child verifies under the ONE spawn-record law (ppid rides)",
      (wfcommon._verify_spawn_rec(byid2["b"], byid2,
                                  json.loads((r2 / "nodes" / "b.json").read_text())) or {})
      .get("ppid") == int((r2 / "wf.pid").read_text()), "no verified identity + ppid")
pv2 = wfcommon.amend_preview(r2, appended(nodes2))
check("2 live runner: def-identical own lane is KEPT, not named a reset",
      pv2["will_reset_running"] == [] and pv2["will_keep_running"] == ["b"], json.dumps(pv2))
check("2 live runner: runner_live:true rides with the lists",
      pv2.get("runner_live") is True, json.dumps(pv2))
check("2 live runner: the append still previews its own new work",
      pv2["added"] == ["x"] and pv2["will_rerun"] == ["x"], json.dumps(pv2))

# ================= row 3: same bytes, runner killed — recovery resets ==============
kill_live_runner(STUBS.pop(0))
(r2 / "events.jsonl").write_text('{"ts":"2099-12-06T00:00:01+00:00","event":"run.started"}\n')
(r2 / "runner_exit.json").write_text(json.dumps(
    {"reason": "crashed (no exit record)", "at": "2099-12-06T00:00:02+00:00",
     "graph_fingerprint": wfcommon.graph_fingerprint(json.loads((r2 / "graph.json").read_text())),
     "fp_rule_version": FP_RULE_VERSION}))
pv3 = wfcommon.amend_preview(r2, appended(nodes2))
check("3 recovery: the identical bytes flip to a REAL reset (no survival promise)",
      pv3["will_reset_running"] == ["b"] and pv3["will_keep_running"] == []
      and pv3.get("runner_live") is False, json.dumps(pv3))

# ================= row 4: live runner, def MOVED — reset stays visible =============
r4, byid4 = fresh("20991206-000004-sy34238", nodes2, {"a": {"status": "done", "output": {"ok": True}}})
stub4 = spawn_live_runner(r4, SKEY)
(r4 / "nodes" / "b.json").write_text(json.dumps(
    {**running_rec(stub4, SKEY), "efp": efp(byid4, byid4["b"]),
     "fp_rule_version": FP_RULE_VERSION}))
moved = appended([dict(n) if n["id"] != "b" else {**n, "model": "m-c", "provider": "p9"}
                  for n in nodes2])
pv4 = wfcommon.amend_preview(r4, moved)
check("4 live runner + def drift: the lane is still RESET (changed AND will_reset_running)",
      "b" in pv4["changed"] and pv4["will_reset_running"] == ["b"]
      and pv4["will_keep_running"] == [], json.dumps(pv4))

# ================= row 5: live runner, child parented ELSEWHERE — reset ============
r5, byid5 = fresh("20991206-000005-sy34238", nodes2, {"a": {"status": "done", "output": {"ok": True}}})
stub5 = spawn_live_runner(r5, SKEY)
orphan = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", SKEY])
(r5 / "nodes" / "b.json").write_text(json.dumps(
    {**running_rec(orphan.pid, SKEY), "efp": efp(byid5, byid5["b"]),
     "fp_rule_version": FP_RULE_VERSION}))
pv5 = wfcommon.amend_preview(r5, appended(nodes2))
check("5 cross-generation orphan (verifiable but not this runner's child): RESET, not kept",
      pv5["will_reset_running"] == ["b"] and pv5["will_keep_running"] == []
      and pv5.get("runner_live") is True, json.dumps(pv5))
orphan.terminate(); orphan.wait(timeout=10)

# ================= row 6: live runner, DEAD spawn record — reset ===================
r6, byid6 = fresh("20991206-000006-sy34238", nodes2,
                  {"a": {"status": "done", "output": {"ok": True}},
                   "b": running_rec(999999, SKEY)})
stub6 = spawn_live_runner(r6, SKEY)   # runner live, record pid dead
pv6 = wfcommon.amend_preview(r6, appended(nodes2))
check("6 live runner + dead spawn record: named a reset (unverifiable child)",
      pv6["will_reset_running"] == ["b"] and pv6["will_keep_running"] == [], json.dumps(pv6))

# ================= row 7: no running records — nothing rides ======================
r7, _ = fresh("20991206-000007-sy34238", nodes1,
              {"a": {"status": "done", "output": {"ok": True}}})
pv7 = wfcommon.amend_preview(r7, [dict(n) for n in nodes1])
check("7 running-record-free preview gains no runner_live key (probe is lazy)",
      "runner_live" not in pv7 and pv7["will_reset_running"] == []
      and pv7["will_keep_running"] == [], json.dumps(pv7))

for entry in list(STUBS):
    kill_live_runner(entry)
    STUBS.remove(entry)

# ==================== door rows: the note text is the contract ====================
door = importlib.import_module("__init__")
import wf_test_isolation as _iso  # noqa: E402
_iso.install(door)
door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model", "manager": "seat-model", "frontier": "seat-model"}
    if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
RESPAWN_CALLS = []
door._respawn_runner = lambda r: RESPAWN_CALLS.append(Path(r).name)

def seed(rid, running=True):
    # Baked-form defs — exactly what act_run commits at launch: a raw alias in the
    # on-disk graph would re-bake to a different def under the door's resolver,
    # which is def churn, not a pure append.
    nodes = [{"id": "a", "type": "agent", "goal": "g", "model": "seat-model",
              "tier": "manager", "timeout": 1500, "max_turns": 65},
             {"id": "b", "type": "agent", "goal": "g", "model": "seat-model",
              "tier": "manager", "timeout": 1500, "max_turns": 65}]
    g = door._common.apply_graph_defaults({"name": rid, "nodes": nodes})
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps(g))
    (r / "run.json").write_text(json.dumps({"name": rid}))
    (r / "runner.lock").touch()   # present, unheld
    byid = {n["id"]: n for n in g["nodes"]}
    (r / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "efp": efp(byid, byid["a"]),
         "fp_rule_version": FP_RULE_VERSION, "output": {"ok": True}}))
    if running:
        (r / "nodes" / "b.json").write_text(json.dumps(
            {**running_rec(999999, SKEY), "efp": efp(byid, byid["b"]),
             "fp_rule_version": FP_RULE_VERSION}))
    return r, g

def new_graph():
    """The same roster plus node x — a pure append against the baked bytes."""
    return {"nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65},
        {"id": "b", "type": "agent", "goal": "g", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65},
        {"id": "x", "type": "agent", "goal": "g", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65, "after": ["a"]}]}

# ---- row D1: diff on the LIVE-runner bytes — the note promises only what survives
rD, gD = seed("sy-d1", running=False)
byidD = {n["id"]: n for n in gD["nodes"]}
stubD = spawn_live_runner(rD, SKEY)
(rD / "nodes" / "b.json").write_text(json.dumps(
    {**running_rec(stubD, SKEY), "efp": efp(byidD, byidD["b"]),
     "fp_rule_version": FP_RULE_VERSION}))
outD1 = door.act_diff({"run_id": "sy-d1", "graph": new_graph()})
check("D1 diff on a live append: kept rides, reset is empty",
      outD1.get("will_keep_running") == ["b"] and outD1.get("will_reset_running") == []
      and outD1.get("changed") == [] and outD1.get("runner_live") is True,
      json.dumps({k: outD1.get(k) for k in
                  ("changed", "will_reset_running", "will_keep_running", "runner_live")}))
check("D1 diff hint names the kept lane and the old hedge is gone",
      "RUNNING lane(s) kept: b" in outD1.get("hint", "")
      and "may reset live work" not in outD1.get("hint", ""), outD1.get("hint"))

# ---- row D2: kill the runner, APPLY the same append — recovery resets, no promise
kill_live_runner(STUBS.pop(0))
(rD / "events.jsonl").write_text('{"ts":"2099-12-06T00:00:01+00:00","event":"run.started"}\n')
(rD / "runner_exit.json").write_text(json.dumps(
    {"reason": "crashed (no exit record)", "at": "2099-12-06T00:00:02+00:00",
     "graph_fingerprint": door._common.graph_fingerprint(json.loads((rD / "graph.json").read_text())),
     "fp_rule_version": FP_RULE_VERSION}))
outD2 = door.act_amend({"run_id": "sy-d1", "graph": new_graph()})
check("D2 apply into recovery: the reset is named certain",
      outD2.get("will_reset_running") == ["b"] and outD2.get("will_keep_running") == []
      and "WILL be reset: b" in outD2.get("hint", "")
      and "do NOT survive this apply" in outD2.get("hint", ""),
      json.dumps({k: outD2.get(k) for k in ("applies", "hint", "will_reset_running")}))
check("D2 recovery promise honesty: no survival clause reaches the hint",
      "kept" not in outD2.get("hint", "") and "survive the reload" not in outD2.get("hint", ""),
      outD2.get("hint"))
check("D2 the respawn seam is what the note stands on (respawn was attempted once)",
      RESPAWN_CALLS == ["sy-d1"], RESPAWN_CALLS)

# ---- row G: the guard against phantom warnings (no records running, no keys) ----
rG, _ = seed("sy-guard", running=False)
outG = door.act_diff({"run_id": "sy-guard", "graph": new_graph()})
check("G record-free diff: empty lists, no runner_live key, no reset note",
      outG.get("will_reset_running") == [] and outG.get("will_keep_running") == []
      and "runner_live" not in outG and "RUNNING" not in outG.get("hint", ""),
      json.dumps({k: outG.get(k) for k in ("will_reset_running", "runner_live", "hint")}))

print(f"\n{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)} "
      f"({17 - len(FAILS)}/17)")
sys.exit(1 if FAILS else 0)
