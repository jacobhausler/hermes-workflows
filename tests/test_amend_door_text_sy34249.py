#!/usr/bin/env python3
"""est-sy342.49 (option 2, door text) — the live-runner reset note must tell the
truth about a def-moved lane: no "re-drives each at its next pass".

Field: an amend moved a RUNNING node's goal; the reply promised "1 RUNNING
node(s) WILL be reset: fx40 ... the live runner re-drives each at its next
pass". The engine did nothing of the sort at the next pass: the hot reload
keeps live lanes, the old child ran on under the superseded def (and, before
this item, even collected the one 50 % wall-extension grace), and the new
def only ran after that child ended on its own and its record read efp-stale.

The contract pinned here (the sibling change wf._spawn_def_moved makes the
sentence true):
  * the LIVE-RUNNER branch of the reset note says: the apply stops no running
    child — a lane whose def moved runs to its own end or its wall WITHOUT a
    wall extension — and the node then re-runs from zero under the new
    definition. The phrase "re-drives each at its next pass" is gone from
    that branch (it stays honest only for the dead-runner branch, whose copy
    already names the fresh-runner recovery, unchanged).
  * one composition site, two surfaces: the same _rz_note rides the dry_run/
    diff hint and the applied amend hint (built on the est-sy342.50 reply
    shape — no new reply fields).
  * the dead-runner copy ("live workers do NOT survive this apply") rides on
    unchanged — this row re-pins it so a future reword of the live branch
    cannot silently eat the recovery truth.

  * the runbook copy (references/death-table.md timeout row,
    references/operations.md reset paragraph, and the folded release note in
    CHANGELOG.md) scopes the no-extension rule to the NORMAL SPAWN PUMP: a child
    adopted after a runner restart still receives its `node.extended`
    (`adopted: true`) after an amend of its definition — the adopted path
    is unchanged (review 12-07 follow-up; pinned by rows 4-6, est-sy342.75
    point 1: each row pins the FULL clause, not the word "adopted", so the
    reversed sentences fail; point 4: row 6 reads the folded CHANGELOG.md
    entry — changelog.d/845.md was consumed by the v2.5.0 release fold and
    the old exists-else-pass shape went vacuous).

Isolated by construction (est-sy342.38 fixture convention): hand-written
records around a fake_runner-shaped stub runner (guard argv `wf.py run <id>`,
self-stamped wf.pid, WF_RUNS_ROOT-pinned env) whose seat child carries a
verifiable skey token. No network.

Run (stdlib only): python3 tests/test_amend_door_text_sy34249.py
"""
import importlib, json, os, signal, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-sy34249-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True)
# D2 must not spend its wall waiting for a stub runner that never reloads:
# the consumption watch gets a zero bound (it parses to an immediate scan).
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0"

import wfcommon  # noqa: E402
from wfcommon import efp, FP_RULE_VERSION  # noqa: E402

FAILS = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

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
STUBS = []

def spawn_live_runner(r, skey):
    shim = r.parent / "wf.py"
    shim.write_text(_STUB_SRC)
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
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)

SKEY = "sy34249-door#a1"

def running_rec(pid, skey):
    return {"status": "running", "pid": pid, "spawn_cmd": ["fake", skey],
            "log_path": "logs/b.a1.log", "skey": skey, "attempt": 1}

# ---------------- door wiring (est-sy342.38 convention) ----------------
door = importlib.import_module("__init__")
import wf_test_isolation as _iso  # noqa: E402
_iso.install(door)
door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model", "manager": "seat-model", "frontier": "seat-model"}
    if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
RESPAWN_CALLS = []
door._respawn_runner = lambda r: RESPAWN_CALLS.append(Path(r).name)

def seed(rid):
    # Baked-form defs; node a is done, node b will carry the live RUNNING row.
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
    return r, g

def moved_graph():
    """b's goal MOVES (the efP-bearing edit) plus a pure append x — the field shape."""
    return {"nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65},
        {"id": "b", "type": "agent", "goal": "g REVISED", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65},
        {"id": "x", "type": "agent", "goal": "g", "model": "seat-model",
         "tier": "manager", "timeout": 1500, "max_turns": 65, "after": ["a"]}]}

NO_STOP = "the apply stops no running child"
HONEST = ("runs to its own end or its wall WITHOUT a wall extension")
LIE = "re-drives each at its next pass"
# (review 12-07) the no-stop clause is ASSERTED, not just labeled: a wrong copy
# ("the apply stops the running child") must fail rows 1 and 2.

# ---- row 1: the dry_run/diff surface — RED AT BASE (base ships the lie) ----
r1, g1 = seed("sy34249-d1")
byid1 = {n["id"]: n for n in g1["nodes"]}
stub1 = spawn_live_runner(r1, SKEY)
(r1 / "nodes" / "b.json").write_text(json.dumps(
    {**running_rec(stub1, SKEY), "efp": efp(byid1, byid1["b"]),
     "fp_rule_version": FP_RULE_VERSION}))
out1 = door.act_diff({"run_id": "sy34249-d1", "graph": moved_graph()})
h1 = out1.get("hint", "")
check("row 1 fixture: a def-moved live lane is named a reset under a live runner",
      out1.get("will_reset_running") == ["b"] and out1.get("will_keep_running") == []
      and out1.get("runner_live") is True,
      json.dumps({k: out1.get(k) for k in ("will_reset_running", "will_keep_running", "runner_live")}))
check("row 1 diff hint tells the truth: no stop, own end or wall, NO extension, re-run from zero",
      "WILL be reset: b" in h1 and NO_STOP in h1 and HONEST in h1
      and "re-runs from zero under the new definition" in h1,
      h1)
check("row 1 RED AT BASE: the false next-pass promise is gone from the live branch",
      LIE not in h1, h1)

# ---- row 2: the APPLIED reply (est-sy342.50 shape) carries the same note ----
out2 = door.act_amend({"run_id": "sy34249-d1", "graph": moved_graph()})
h2 = out2.get("hint", "")
check("row 2 applied hint carries the same honest clause (one composition, both surfaces)",
      out2.get("ok") is True and "WILL be reset: b" in h2 and NO_STOP in h2 and HONEST in h2
      and LIE not in h2, h2)
check("row 2: the applied reply still carries the est-sy342.50 fields (graph_revision; no respawn on a live runner)",
      "graph_revision" in out2 and RESPAWN_CALLS == [], json.dumps(sorted(out2)))

# ---- row 3: dead runner — the recovery copy rides on UNCHANGED ----
kill_live_runner(STUBS.pop(0))
(r1 / "events.jsonl").write_text('{"ts":"2099-12-07T00:00:01+00:00","event":"run.started"}\n')
(r1 / "runner_exit.json").write_text(json.dumps(
    {"reason": "crashed (no exit record)", "at": "2099-12-07T00:00:02+00:00",
     "graph_fingerprint": door._common.graph_fingerprint(json.loads((r1 / "graph.json").read_text())),
     "fp_rule_version": FP_RULE_VERSION}))
out3 = door.act_amend({"run_id": "sy34249-d1", "graph": moved_graph()})
h3 = out3.get("hint", "")
check("row 3 recovery copy unchanged: the dead-runner branch still says live workers do NOT survive",
      "WILL be reset: b" in h3 and "do NOT survive this apply" in h3 and LIE not in h3, h3)
check("row 3: the respawn seam is what the dead-runner note stands on (respawn attempted once)",
      RESPAWN_CALLS == ["sy34249-d1"], RESPAWN_CALLS)

# ---- rows 4-6 (est-sy342.75 points 1 and 4): the runbook copy scopes the rule
# to the NORMAL SPAWN PUMP and spares the adopted path. Each row pins the FULL
# clause, not the word "adopted", so a reversed sentence ("gets no grace either"
# / "receives no extension") reddens the row. Row 6 reads the FOLDED
# CHANGELOG.md release note: changelog.d/845.md was consumed by the v2.5.0
# release fold (verified on the origin/main base of this branch — it is not in
# the tree), and the old "absent-else-pass" shape was therefore vacuous. ----
_DT = (BUILD / "references" / "death-table.md").read_text(encoding="utf-8")
_dtrow = next((ln for ln in _DT.splitlines() if ln.startswith("| `timeout` |")), "")
check("row 4 death-table timeout row scopes the no-extension rule to the normal spawn pump (full clause)",
      "on the normal spawn pump the wall IS the end of a stale lane" in _dtrow.replace("`", ""),
      _dtrow[:300])
check("row 4 death-table timeout row keeps the adopted child's grace after a def amend (full clause)",
      "a child adopted after a runner restart still gets its one grace "
      "(`node.extended` with `adopted: true`) even after an amend of its definition" in _dtrow,
      _dtrow[:300])
_OPS = (BUILD / "references" / "operations.md").read_text(encoding="utf-8")
_opsrow = next((ln for ln in _OPS.splitlines()
                if ln.startswith("On a live run, amendment admission")), "")
check("row 5 operations.md reset paragraph scopes the rule to the normal spawn pump (full clause)",
      "on the normal spawn pump a moved def earns no `node.extended` grace" in _opsrow,
      _opsrow[:300])
check("row 5 operations.md reset paragraph keeps the adopted child's grace after a def amend (full clause)",
      "a child ADOPTED after a runner restart still receives `node.extended` "
      "(with `adopted: true`) after an amend of its definition" in _opsrow,
      _opsrow[:300])
_CL = (BUILD / "CHANGELOG.md").read_text(encoding="utf-8")
_clrow = next((ln for ln in _CL.splitlines()
               if "wall-extension grant now requires the definition to stand" in ln), "")
check("row 6 the FOLDED CHANGELOG.md release note scopes the rule and keeps the adopted "
      "child's extension (full clause; not a vacuous fragment-absent pass)",
      "on the normal spawn pump, when an amend moves a running node's effective fingerprint" in _clrow
      and "a child adopted after a runner restart still receives its extension — `adopted: true` — "
      "that path is unchanged" in _clrow,
      _clrow[:200] or "CHANGELOG.md line not found")

for entry in list(STUBS):
    kill_live_runner(entry)
    STUBS.remove(entry)
_tmp.cleanup()

print(f"\n{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)} "
      f"({12 - len(FAILS)}/12)")
sys.exit(1 if FAILS else 0)
