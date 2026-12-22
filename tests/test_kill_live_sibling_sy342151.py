#!/usr/bin/env python3
"""est-sy342.151: lane kill must stay alive on a run rolled up to `failed`.

One failed node + live siblings rolls run_state up to `failed` (terminal)
while the sibling lanes are RUNNING. Before the fix, act_kill and act_stop
short-circuited on that rollup: they answered {already: failed} and wrote
nothing, so the operator's only sanctioned way to end a hung child was
disabled for the rest of the run (issue #849, run 20990101-000115-fixture lane
fix_notefu2). After the fix:

  RUN 1 (rollup + live siblings):
    - kill node=<live sibling> is accepted (no `already`), writes the kill
      marker, the runner SIGKILLs the child within the kill contract, and the
      lane commits failed / error_class=killed;
    - the same through the steer door (cmd=kill);
    - `already` on a committed lane answers from the NODE's own status
      (kill the done lane -> already: done, not the run's failed);
    - once the runner is gone, the rollup still answers (kill/stop on the
      terminal run -> already: failed, zero writes).
  RUN 2 (the second site — act_stop):
    - stop on a live runner whose run rolled up to failed is accepted and
      consumed (the run lands stopped, the live lane cancelled);
    - a second stop on the terminal run answers already: stopped.
  RUN 3 (done run): whole-run stop/kill keep their current answers
    (already: done, no stop.request written).

RED before the fix: run 1's two kills and run 2's stop answer already from
the rollup (no markers, no SIGKILL), and killing the done lane reports the
RUN's status, not the NODE's. All subprocess legs use the fake hermes; no
live gateway. The spawn env is filtered (shelf-isolation S6: a new test that
inherits the caller's env would raise the counted debt).

RUN 4 (est-sy342.160, the #977 follow-ups): three windows a subprocess run
cannot park a runner in deterministically are pinned as exact run-dir bytes
instead — the test process holds `runner.lock` over a crafted dir (the ONE
liveness law: a HELD flock => live), so the door answers over the same bytes
an exiting runner leaves behind. The legs cover the act_stop carve-out's
preservation clauses (F1: a present stop.request / abort.json keep answering
`already: failed`), the node arm's full committed vocabulary (F3: partial and
skipped answer from the NODE even with the runner live), and the kill/stop
asymmetry (F4: a kill on the stop-cancelled lane of a run that already logged
`run.stopped` while its runner exits answers `already: stopped` and writes NO
marker — a marker there would last the whole run; red at forge/main), plus
kill's symmetry with act_stop on the pending-stop shape (also red at
forge/main): the deferral is act_stop's clause, and est-sy342.175 FU1 answers
the pending stop (`already: stopping`) instead of predicting `failed`. On the
doomed-by-abort shape kill deliberately OMITS act_stop's abort clause: the
clause there cost the operator the only verb that ends
a live lane of a run abort.json cannot end (the fan-out-with-empty-items shape
dies fanout_empty, flags the run, and strands the sibling to its wall), so the
leg pins main's accepted+marker answer as the #977 guarantee for
abort-flagged runs.

RUN 5 (est-sy342.175 FU3): the abort-flagged guarantee on a REAL runner. RUN 4
leg (b) pins the door's answer over crafted bytes only — the flipped shape's
"lane commits failed/killed within the F2 bound" was proven by a live probe,
not by this file. This leg closes the gap: an echo seed resolving to `[]`, a
fan-out over `items_from` with no else-arm (dies fanout_empty, writes
abort.json, flags the run), and a SLEEP sibling; a kill inside the abort
window, then the record must commit failed/killed less than 8 s after the call.
"""
import fcntl
import importlib.util
import json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
HOME = BUILD / "home_sy342151"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
RUNS = HOME / "workflows"
FAKE = str(BUILD / "fake")

# Shelf-isolation S6: never hand a door child the caller's identity — strip the
# HERMES_*/WF_* families and re-add exactly what this run needs.
_F = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_", "WF_"))}

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

def load_door():
    spec = importlib.util.spec_from_file_location("kill_live_sibling_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    return door

def mk_run(rid, nodes):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 60}))
    log = BUILD / f"fake_sy342151_{rid}.log"
    if log.exists(): log.unlink()
    env = dict(_F, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS), FAKE_LOG=str(log))
    proc = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", rid], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return r, proc

def wait_rollup_live(door, rid, live_nodes, gone_node, done_node=None, deadline=45):
    """Poll until the run reads `failed` from the dead lane's rollup while the
    named lanes are still running (the incident shape). Returns the last st."""
    t0 = time.time()
    st = {}
    while time.time() - t0 < deadline:
        st = door.act_status({"run_id": rid}) or {}
        ns = st.get("nodes", {})
        if (st.get("status") == "failed" and st.get("runner_live")
                and all((ns.get(n) or {}).get("status") == "running" for n in live_nodes)
                and (ns.get(gone_node) or {}).get("status") == "failed"
                and (done_node is None or (ns.get(done_node) or {}).get("status") == "done")):
            return st
        time.sleep(0.1)
    return st

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
door = load_door()

# ---------------- RUN 1: failed rollup, two live siblings, kill via both doors
r1, p1 = mk_run("sy342151-rollup", [
    {"id": "dead", "type": "agent", "goal": "CRASHME dies first"},
    {"id": "fast", "type": "agent", "goal": "quick honest answer"},
    {"id": "sib", "type": "agent", "goal": "SLEEP 12 live sibling lane"},
    {"id": "sib2", "type": "agent", "goal": "SLEEP 12 second live sibling lane"},
])
st = wait_rollup_live(door, "sy342151-rollup", ["sib", "sib2"], "dead", "fast")
check("rollup shape reached: run failed, runner live, both siblings running",
      st.get("status") == "failed" and st.get("runner_live")
      and (st.get("nodes", {}).get("sib") or {}).get("status") == "running"
      and (st.get("nodes", {}).get("sib2") or {}).get("status") == "running",
      json.dumps({k: st.get(k) for k in ("status", "runner_live")}))

t_k1 = time.time()
k1 = door.act_kill({"run_id": "sy342151-rollup", "node": "sib"})
check("act_kill accepts the live sibling on a failed-rollup run (no `already`)",
      k1.get("ok") is True and "already" not in k1, json.dumps(k1))
check("act_kill wrote the kill marker", (r1 / "kill" / "sib.json").exists())

t_k2 = time.time()
k2 = door.act_steer({"run_id": "sy342151-rollup", "node": "sib2", "cmd": "kill"})
check("steer cmd=kill accepts the live sibling on a failed-rollup run (no `already`)",
      k2.get("ok") is True and "already" not in k2, json.dumps(k2))
check("steer cmd=kill wrote the kill marker", (r1 / "kill" / "sib2.json").exists())

k3 = door.act_kill({"run_id": "sy342151-rollup", "node": "fast"})
check("kill of a committed lane answers already from the NODE's status, not the run's",
      k3.get("ok") is True and k3.get("already") == "done", json.dumps(k3))

try:
    p1.wait(timeout=240)
except subprocess.TimeoutExpired:
    p1.kill()
    check("run 1 finished within 240s", False, "timeout")

rec_sib = json.loads((r1 / "nodes" / "sib.json").read_text()) if (r1 / "nodes" / "sib.json").exists() else {}
rec_sib2 = json.loads((r1 / "nodes" / "sib2.json").read_text()) if (r1 / "nodes" / "sib2.json").exists() else {}
check("killed sibling commits failed / error_class=killed",
      rec_sib.get("status") == "failed" and rec_sib.get("error_class") == "killed",
      json.dumps(rec_sib)[:300])
check("steer-killed sibling commits failed / error_class=killed",
      rec_sib2.get("status") == "failed" and rec_sib2.get("error_class") == "killed",
      json.dumps(rec_sib2)[:300])
# F2 (est-sy342.160): the bound rides the KILL CONTRACT — time from the kill
# call to the record commit (measured 0.43 s direct / 2.27 s steer), not from
# node start. 8 s is ~3.5x the measured worst and stays under the 12 s hold:
# a no-op kill lands its commit ~10 s after the call and reddens the leg.
# est-sy342.175 FU2: the commit instant is read from the RECORD'S OWN bytes,
# never the file mtime — a later rewrite of nodes/<id>.json by the runner
# would inflate an mtime-derived latency. Fan-out item records carry
# `committed_at` (wf.commit_item_record); a solo record carries `started_ns`
# plus the run's own `ms` (spawn -> return), which lands the commit edge. Both
# are facts the commit wrote; the fs clock is not.
def _iso_epoch(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except Exception:
        return None

def _commit_latency(r, nid, t_call):
    f = r / "nodes" / f"{nid}.json"
    if not f.exists():
        return None
    try:
        rec = json.loads(f.read_text())
    except Exception:
        return None
    if not isinstance(rec, dict):
        return None
    ca = _iso_epoch(rec.get("committed_at")) if rec.get("committed_at") else None
    if ca is not None:
        return ca - t_call
    if rec.get("started_ns") is not None and isinstance(rec.get("ms"), (int, float)):
        return rec["started_ns"] / 1e9 + rec["ms"] / 1000.0 - t_call
    return None
lat_sib = _commit_latency(r1, "sib", t_k1)
lat_sib2 = _commit_latency(r1, "sib2", t_k2)
def _lat_in_bound(lat):
    # committed_at is second-precision (wfcommon.now_iso) so a commit can name
    # the second the call fell in — -1 s is the truncation floor, never slack
    # on the upper bound that carries the teeth.
    return lat is not None and -1.0 < lat < 8.0
check("SIGKILL bound: act_kill call -> killed-record commit < 8 s (kill contract ~2 s; a no-op kill commits at the lane's 12 s hold)",
      _lat_in_bound(lat_sib), f"lat={lat_sib}")
check("SIGKILL bound: steer cmd=kill call -> killed-record commit < 8 s (the steer door keeps the same bound as the direct door)",
      _lat_in_bound(lat_sib2), f"lat={lat_sib2}")
check("lane kill did not globally stop the run (no stop.request)",
      not (r1 / "stop.request").exists())

k4 = door.act_kill({"run_id": "sy342151-rollup", "node": "sib"})
check("re-kill of the killed lane answers already from its committed status",
      k4.get("ok") is True and k4.get("already") == "failed", json.dumps(k4))
sp1 = door.act_stop({"run_id": "sy342151-rollup"})
check("with the runner gone the rollup still answers stop (already: failed, zero writes)",
      sp1.get("ok") is True and sp1.get("already") == "failed" and not (r1 / "stop.request").exists(),
      json.dumps(sp1))

# ---------------- RUN 2: the second site — act_stop on the same rollup shape
r2, p2 = mk_run("sy342151-stop", [
    {"id": "dead", "type": "agent", "goal": "CRASHME dies first"},
    {"id": "slow", "type": "agent", "goal": "SLEEP 12 live lane"},
])
st2 = wait_rollup_live(door, "sy342151-stop", ["slow"], "dead")
check("stop run reached the rollup shape (failed, live sibling)",
      st2.get("status") == "failed" and st2.get("runner_live")
      and (st2.get("nodes", {}).get("slow") or {}).get("status") == "running",
      json.dumps({k: st2.get(k) for k in ("status", "runner_live")}))

sp2 = door.act_stop({"run_id": "sy342151-stop"})
check("act_stop accepts the run whose rollup is failed while the runner is live (no `already`)",
      sp2.get("ok") is True and "already" not in sp2, json.dumps(sp2))

try:
    p2.wait(timeout=240)
except subprocess.TimeoutExpired:
    p2.kill()
    check("run 2 finished within 240s", False, "timeout")

st2b = door.act_status({"run_id": "sy342151-stop"}) or {}
check("the live runner consumed stop.request and the run stopped",
      st2b.get("status") == "stopped" and not (r2 / "stop.request").exists(),
      json.dumps({k: st2b.get(k) for k in ("status", "runner_live")}))
rec_slow = json.loads((r2 / "nodes" / "slow.json").read_text()) if (r2 / "nodes" / "slow.json").exists() else {}
check("the live lane died typed cancelled (re-driveable), not silently",
      rec_slow.get("error_class") == "cancelled", json.dumps(rec_slow)[:300])
sp3 = door.act_stop({"run_id": "sy342151-stop"})
check("stop of the terminal run keeps its current answer (already: stopped)",
      sp3.get("ok") is True and sp3.get("already") == "stopped", json.dumps(sp3))
k6 = door.act_kill({"run_id": "sy342151-stop", "node": "slow"})
check("kill of a stop-cancelled lane on a dead-runner terminal run answers the rollup (already: stopped, no marker)",
      k6.get("ok") is True and k6.get("already") == "stopped" and not (r2 / "kill" / "slow.json").exists(),
      json.dumps(k6))

# ---------------- RUN 3: done run — whole-run answers byte-identical
r3, p3 = mk_run("sy342151-done", [{"id": "solo", "type": "agent", "goal": "honest answer"}])
try:
    p3.wait(timeout=240)
except subprocess.TimeoutExpired:
    p3.kill()
    check("run 3 finished within 240s", False, "timeout")
st3 = door.act_status({"run_id": "sy342151-done"}) or {}
check("run 3 finished done", st3.get("status") == "done", json.dumps({k: st3.get(k) for k in ("status", "runner_live")}))
sp4 = door.act_stop({"run_id": "sy342151-done"})
check("whole-run stop on a done run keeps its answer (already: done, no marker)",
      sp4.get("ok") is True and sp4.get("already") == "done" and not (r3 / "stop.request").exists(),
      json.dumps(sp4))
k5 = door.act_kill({"run_id": "sy342151-done", "node": "solo"})
check("node kill on a done run answers already from the node's committed status",
      k5.get("ok") is True and k5.get("already") == "done", json.dumps(k5))

# ---------------- RUN 4 (est-sy342.160 #977 follow-ups): in-process fixtures --
# The windows the door answers in — failed+live with a stop.request, doomed-by-
# abort, committed partial/skipped, run.stopped with the runner still exiting —
# cannot be parked by a subprocess runner deterministically, so pin the EXACT
# bytes instead: a crafted run dir plus a real flock on runner.lock held by
# THIS process — the one liveness law a runner leaves to a sibling container
# (91b9a3de: a HELD flock => live). No new `wf.py run` launch (shelf-isolation
# S6: the counted debt can only shrink).
_FX_NODES = [{"id": "dead", "type": "agent", "goal": "dies first"},
             {"id": "slow", "type": "agent", "goal": "SLEEP 12 live lane"},
             {"id": "part", "type": "agent", "goal": "dies after a valid answer"},
             {"id": "skip", "type": "agent", "goal": "pruned arm"}]
_fx_fds = []
def mk_fixture(rid):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": _FX_NODES}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 60}))
    fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    _fx_fds.append(fd)
    byid = {n["id"]: n for n in _FX_NODES}
    def rec(nid, payload):
        (r / "nodes" / f"{nid}.json").write_text(
            json.dumps(dict(payload, efp=door._common.efp(byid, byid[nid]))))
    return r, rec

# (a) a stop.request already present on a failed run with a live runner: the
#     carve-out's preservation clause keeps the existing answer (MS2 pinned).
rA, recA = mk_fixture("sy342160-stopclauses")
recA("dead", {"status": "failed", "error": "boom"})
(rA / "stop.request").write_text("SENTINEL-EXISTING")
stA = door.act_status({"run_id": "sy342160-stopclauses"}) or {}
check("F1 fixture shape: failed rollup while the runner is live (held lock)",
      stA.get("status") == "failed" and stA.get("runner_live"),
      json.dumps({k: stA.get(k) for k in ("status", "runner_live")}))
spa = door.act_stop({"run_id": "sy342160-stopclauses"})
check("F1a: a present stop.request keeps already: failed on a failed run with a live runner",
      spa.get("ok") is True and spa.get("already") == "failed", json.dumps(spa))
check("F1a: and no second write happens (the marker keeps its first bytes)",
      (rA / "stop.request").read_text() == "SENTINEL-EXISTING")
kA = door.act_kill({"run_id": "sy342160-stopclauses", "node": "slow"})
check("kill matches act_stop's pending-stop clause — a pending stop.request writes no marker and answers already: stopping (FU1), not the rollup's failed",
      kA.get("ok") is True and kA.get("already") == "stopping" and kA.get("stop_pending") is True
      and not (rA / "kill" / "slow.json").exists(),
      json.dumps(kA))

# (b) the abort flag: the doomed-by-abort run keeps its existing answer at
#     act_stop's door (MS3). act_kill diverges on purpose — see the leg below.
rB, recB = mk_fixture("sy342160-abort")
recB("dead", {"status": "failed", "error": "boom"})
(rB / "abort.json").write_text(json.dumps({"node": "dead", "source": "on_fail",
                                           "reason": "doomed", "at": "2026-12-10T00:00:00+00:00"}))
spb = door.act_stop({"run_id": "sy342160-abort"})
check("F1b: a present abort.json keeps already: failed (the doomed-by-abort run is no carve-out)",
      spb.get("ok") is True and spb.get("already") == "failed", json.dumps(spb))
check("F1b: and no stop.request is written", not (rB / "stop.request").exists())
kB = door.act_kill({"run_id": "sy342160-abort", "node": "slow"})
check("#977 guarantee for abort-flagged runs: kill is ACCEPTED for a doomed-by-abort run with a live runner, marker written (the operator's only verb that ends a lane abort.json cannot end)",
      kB.get("ok") is True and "already" not in kB and (rB / "kill" / "slow.json").exists(),
      json.dumps(kB))

# The node arm's whole committed vocabulary (#4): done is already pinned by
# runs 1/3; partial and skipped pin HERE, on a live-runner run, so the answer
# provably comes from the NODE's record (the rollup reads failed).
rC, recC = mk_fixture("sy342160-vocab")
recC("dead", {"status": "failed", "error": "boom"})
recC("part", {"status": "partial", "output": "half an answer", "error_class": "timeout", "clamped": True})
recC("skip", {"status": "skipped", "reason": "on_skip: prune"})
kC1 = door.act_kill({"run_id": "sy342160-vocab", "node": "part"})
check("F3: kill of a committed PARTIAL lane answers already: partial from the node even with the runner live",
      kC1.get("ok") is True and kC1.get("already") == "partial" and not (rC / "kill" / "part.json").exists(),
      json.dumps(kC1))
kC2 = door.act_kill({"run_id": "sy342160-vocab", "node": "skip"})
check("F3: kill of a committed SKIPPED lane answers already: skipped from the node even with the runner live",
      kC2.get("ok") is True and kC2.get("already") == "skipped" and not (rC / "kill" / "skip.json").exists(),
      json.dumps(kC2))

# (F4) a run that already logged run.stopped while its runner is still exiting
#     (the lock is held; the stop-cancelled lane reads pending — node_rec
#     demotes failed+cancelled to pending). The kill must answer the rollup and
#     write NO marker: a marker there lasts the whole run ("a killed lane stays
#     killed") and a later wait re-drive would honor it on a closed verdict.
#     Red at forge/main: the rollup arm defers to the live runner there.
rD, recD = mk_fixture("sy342160-stopped-exit")
recD("dead", {"status": "failed", "error": "boom"})
recD("slow", {"status": "failed", "error_class": "cancelled", "error": "cancelled by stop"})
(rD / "events.jsonl").write_text(
    json.dumps({"event": "node.failed", "node": "dead"}) + "\n"
    + json.dumps({"event": "node.failed", "node": "slow", "error_class": "cancelled"}) + "\n"
    + json.dumps({"event": "run.stopped", "stopped_ns": time.time_ns()}) + "\n")
stD = door.act_status({"run_id": "sy342160-stopped-exit"}) or {}
check("F4 fixture shape: run.stopped last, lock held, the cancelled lane reads pending",
      stD.get("status") == "stopped" and stD.get("runner_live")
      and (stD.get("nodes", {}).get("slow") or {}).get("status") == "pending",
      json.dumps({k: stD.get(k) for k in ("status", "runner_live")}))
kD = door.act_kill({"run_id": "sy342160-stopped-exit", "node": "slow"})
check("F4: kill on the stop-cancelled lane while the runner exits answers already: stopped, no marker",
      kD.get("ok") is True and kD.get("already") == "stopped" and not (rD / "kill" / "slow.json").exists(),
      json.dumps(kD))

for _fd in _fx_fds:
    fcntl.flock(_fd, fcntl.LOCK_UN); os.close(_fd)

# ---------------- RUN 5 (est-sy342.175 FU3): the abort-flagged shape on a REAL
# runner. RUN 4 leg (b) pins the door's answer over crafted bytes only; the
# flipped shape's actual lane commit ("failed/killed within the F2 bound") was
# proven by a live probe, not by this file. This leg runs it: an echo seed
# resolving to [], a fan-out over items_from with NO else-arm (dies
# fanout_empty, writes abort.json, flags the run), and a SLEEP sibling. A kill
# inside the abort window must be accepted and the record must commit
# failed/killed < 8 s after the call.
r5, p5 = mk_run("sy342175-abort-live", [
    {"id": "seed", "type": "echo", "output": {"items": []}},
    {"id": "fan", "type": "agent", "after": ["seed"], "goal": "empty roster",
     "fanout": {"items_from": "seed.items", "goal": "do {item}"}},
    {"id": "sib", "type": "agent", "goal": "SLEEP 12 live sibling behind the abort window"},
])
t0 = time.time()
st5 = {}
while time.time() - t0 < 45:
    st5 = door.act_status({"run_id": "sy342175-abort-live"}) or {}
    ns5 = st5.get("nodes", {})
    if ((r5 / "abort.json").exists() and st5.get("status") == "failed"
            and st5.get("runner_live")
            and (ns5.get("fan") or {}).get("status") == "failed"
            and ((ns5.get("fan") or {}).get("node_facts") or {}).get("error_class") == "fanout_empty"
            and (ns5.get("sib") or {}).get("status") == "running"):
        break
    time.sleep(0.1)
check("FU3 abort-window shape reached: fanout_empty failed + abort.json flag, run failed, runner live, SLEEP sibling still running",
      (r5 / "abort.json").exists() and st5.get("status") == "failed"
      and st5.get("runner_live")
      and ((st5.get("nodes", {}).get("fan") or {}).get("node_facts") or {}).get("error_class") == "fanout_empty"
      and (st5.get("nodes", {}).get("sib") or {}).get("status") == "running",
      json.dumps({k: st5.get(k) for k in ("status", "runner_live")}))
t_k5 = time.time()
k5r = door.act_kill({"run_id": "sy342175-abort-live", "node": "sib"})
check("FU3: kill inside the abort window is ACCEPTED for the SLEEP sibling (no `already`) and writes its marker",
      k5r.get("ok") is True and "already" not in k5r and (r5 / "kill" / "sib.json").exists(),
      json.dumps(k5r))
try:
    p5.wait(timeout=240)
except subprocess.TimeoutExpired:
    p5.kill()
    check("FU3 run 5 finished within 240s", False, "timeout")
rec_sib5 = json.loads((r5 / "nodes" / "sib.json").read_text()) if (r5 / "nodes" / "sib.json").exists() else {}
check("FU3: the real-runner lane commits failed / error_class=killed",
      rec_sib5.get("status") == "failed" and rec_sib5.get("error_class") == "killed",
      json.dumps(rec_sib5)[:300])
lat5 = _commit_latency(r5, "sib", t_k5)
check("FU3: abort-window kill call -> killed-record commit < 8 s (the F2 bound on a real lane, not a fixture)",
      _lat_in_bound(lat5), f"lat={lat5}")

print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
