#!/usr/bin/env python3
"""est-ivag0 held-run acceptance: held with running steps stays needs-you,
keeps its question, publishes the running-step count, and counts globally.

A held run whose sibling steps are still running reads status=held with
terminal=false on main already; the read model now stamps nodes_running (only
while a step is running) so the desktop can show the live count and keep the
clock/timeline moving. The status word stays held, the gate question stays on
the row/view, and a quiet held run (nothing running) carries no new key.
Global census counts treat a live failed rollup as running across the complete
census, independent of the page a client loads.

RED on main: nodes_running is never stamped, and run_summary counts a live
failed rollup under failed instead of running.
"""
import fcntl
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

BASE = Path(tempfile.mkdtemp(prefix="wf-ivag0-held-"))
HOME = BASE / "home"
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ.pop("HERMES_WRITE_SAFE_ROOT", None)
os.environ.pop("HERMES_WF_RUN_DIR", None)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


door = load("ivag0_held_door", ROOT / "__init__.py")
import wf_test_isolation as _iso71  # noqa: E402

_iso71.install(door)
api = load("ivag0_held_api", ROOT / "dashboard" / "plugin_api.py")
api._workflow_common().set_owner_setting_reader(
    lambda key: str(RUNS) if key == "runs_root" else None)
W = door._common

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

FDS = []
PROCS = []


def spawn_child(title):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", title])
    PROCS.append(proc)
    return proc


def make_run(rid, *, running=False, locked=False):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    nodes = [
        {"id": "ask", "type": "gate", "question": "Ship the fixture?", "options": ["ship", "hold"]},
        {"id": "slow", "type": "agent", "goal": "slow"},
    ]
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": rid, "started": "2026-12-22T10:00:00+00:00"}))
    (r / "events.jsonl").write_text(json.dumps({"event": "run.started", "ts": "2026-12-22T10:00:00+00:00"}) + "\n")
    byid = {n["id"]: n for n in nodes}
    if running:
        title = f"wf-ivag0-held-{rid}-slow#a1"
        proc = spawn_child(title)
        (r / "nodes" / "slow.json").write_text(json.dumps({
            "status": "running", "pid": proc.pid, "skey": title, "attempt": 1,
            "spawn_cmd": f"python --continue {title}",
            "efp": W.efp(byid, byid["slow"]), "fp_rule_version": W.FP_RULE_VERSION,
            "started": "2026-12-22T10:01:00+00:00"}))
    else:
        (r / "nodes" / "slow.json").write_text(json.dumps({
            "status": "done", "efp": W.efp(byid, byid["slow"])}))
    if locked:
        fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        FDS.append(fd)
    return r


def make_failed(rid, *, working):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    nodes = [{"id": "bad", "type": "agent", "goal": "fail"}, {"id": "slow", "type": "agent", "goal": "slow"}]
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": rid, "started": "2026-12-22T10:00:00+00:00"}))
    byid = {n["id"]: n for n in nodes}
    (r / "nodes" / "bad.json").write_text(json.dumps({
        "status": "failed", "error": "boom", "error_class": "provider_400",
        "efp": W.efp(byid, byid["bad"])}))
    if working:
        title = f"wf-ivag0-held-{rid}-slow#a1"
        proc = spawn_child(title)
        (r / "nodes" / "slow.json").write_text(json.dumps({
            "status": "running", "pid": proc.pid, "skey": title, "attempt": 1,
            "spawn_cmd": f"python --continue {title}",
            "efp": W.efp(byid, byid["slow"]), "fp_rule_version": W.FP_RULE_VERSION}))
    else:
        (r / "nodes" / "slow.json").write_text(json.dumps({
            "status": "done", "efp": W.efp(byid, byid["slow"])}))
    fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    FDS.append(fd)
    return r


try:
    working = make_run("20991222-151001-ivag0-held-working", running=True, locked=True)
    st = W.run_state(working)
    check("real held run with a working sibling: status held, slow node running",
          st.get("status") == "held" and st["nodes"]["slow"]["status"] == "running"
          and (st.get("held_gate") or {}).get("question") == "Ship the fixture?",
          json.dumps({"status": st.get("status"), "slow": st["nodes"]["slow"]["status"]}))
    check("running_step_count reads 1 on the working held run",
          getattr(W, "running_step_count", lambda s: 0)(st) == 1)
    check("held_run_still_working true on the working held run",
          getattr(W, "held_run_still_working", lambda *a: False)(working, st) is True)

    status = door.act_status({"run_id": working.name}) or {}
    check("act_status: status held, terminal false, nodes_running 1, question kept",
          status.get("status") == "held" and status.get("terminal") is False
          and status.get("nodes_running") == 1
          and (status.get("gate") or {}).get("question") == "Ship the fixture?",
          json.dumps({k: status.get(k) for k in ("status", "terminal", "nodes_running", "gate")})[:300])

    row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                if x.get("run_id") == working.name), {})
    check("door act_list row: held, terminal false, nodes_running 1, gate kept",
          row.get("status") == "held" and row.get("terminal") is False
          and row.get("nodes_running") == 1 and row.get("gate") == "ask",
          json.dumps({k: row.get(k) for k in ("status", "terminal", "nodes_running", "gate")}))

    short = api._view(working) or {}
    full = api._view(working, full=True) or {}
    for label, view in (("short", short), ("full", full)):
        check(f"dashboard _view {label}: held, terminal false, nodes_running 1, question kept",
              view.get("status") == "held" and view.get("terminal") is False
              and view.get("nodes_running") == 1
              and (view.get("held_gate") or {}).get("question") == "Ship the fixture?",
              json.dumps({k: view.get(k) for k in ("status", "terminal", "nodes_running")}))
    check("dashboard full detail still shows the sibling node running",
          (full.get("nodes") or {}).get("slow", {}).get("status") == "running")

    # ---- held while stopping: a pending stop.request is already closing the
    # run. Main adds neither the running count nor a moving clock while the
    # engine has yet to consume the request; suppress the stamp on all three
    # faces (the runner settles Stopped next).
    stopping = make_run("20991222-151006-ivag0-held-stopping", running=True, locked=True)
    (stopping / "stop.request").write_text("2026-12-22T10:05:00+00:00")
    st_stop = W.run_state(stopping)
    check("held stopping run: status held, live, one running step",
          st_stop.get("status") == "held" and st_stop.get("runner_live") is True
          and getattr(W, "running_step_count", lambda s: 0)(st_stop) == 1,
          json.dumps({k: st_stop.get(k) for k in ("status", "runner_live")}))
    check("held_run_still_working false while stop.request is pending",
          getattr(W, "held_run_still_working", lambda *a: True)(stopping, st_stop) is False)
    s_status = door.act_status({"run_id": stopping.name}) or {}
    s_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                  if x.get("run_id") == stopping.name), {})
    s_view = api._view(stopping) or {}
    for label, payload in (("act_status", s_status), ("act_list", s_row), ("dashboard view", s_view)):
        _g = payload.get("gate")
        _q = (_g.get("question") if isinstance(_g, dict)
              else (payload.get("held_gate") or {}).get("question")
              if isinstance(payload.get("held_gate"), dict) else None)
        check(f"held stopping {label}: status held, question kept, no nodes_running",
              payload.get("status") == "held" and "nodes_running" not in payload
              and (_q == "Ship the fixture?" or (label == "act_list" and _g == "ask")),
              json.dumps({k: payload.get(k) for k in ("status", "nodes_running", "gate", "held_gate")}))

    # ---- quiet held: nothing running carries no new stamp and matches main ----
    quiet = make_run("20991222-151002-ivag0-held-quiet", running=False, locked=False)
    q_st = W.run_state(quiet)
    check("quiet held run: status held, no running step",
          q_st.get("status") == "held" and getattr(W, "running_step_count", lambda s: 0)(q_st) == 0
          and getattr(W, "held_run_still_working", lambda *a: False)(quiet, q_st) is False)
    q_status = door.act_status({"run_id": quiet.name}) or {}
    q_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                  if x.get("run_id") == quiet.name), {})
    q_view = api._view(quiet) or {}
    for label, payload in (("act_status", q_status), ("act_list", q_row), ("dashboard view", q_view)):
        check(f"quiet held {label}: status held, terminal false, no nodes_running key",
              payload.get("status") == "held" and payload.get("terminal") is False
              and "nodes_running" not in payload,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_running")}))

    # ---- census summary is all-census and counts a live failed rollup as running
    live_failed = make_failed("20991222-151003-ivag0-failed-working", working=True)
    make_failed("20991222-151004-ivag0-failed-closing", working=False)
    done = RUNS / "20991222-151005-ivag0-done"
    (done / "nodes").mkdir(parents=True)
    done_graph = {"name": "done", "nodes": [{"id": "d", "type": "agent"}]}
    (done / "graph.json").write_text(json.dumps(done_graph))
    (done / "run.json").write_text(json.dumps({"name": "done", "started": "2026-12-22T10:00:00+00:00"}))
    dnode = done_graph["nodes"][0]
    (done / "nodes" / "d.json").write_text(json.dumps({
        "status": "done", "efp": W.efp({"d": dnode}, dnode)}))

    counts = (door.act_list({}) or {}).get("counts") or {}
    if "running" not in counts or "failed" not in counts:
        counts = {}
    check("door census counts: live failed rollup counted running, closing failure failed",
          counts.get("running") == 1 and counts.get("failed") == 1
          and counts.get("held") == 3 and counts.get("done") == 1,
          json.dumps((door.act_list({}) or {}).get("counts")))
    page = api._list_runs(offset=0, limit=1)
    check("dashboard page of 1 still carries the complete-census counts",
          (page.get("counts") or {}).get("running") == 1
          and (page.get("counts") or {}).get("failed") == 1,
          json.dumps({"counts": page.get("counts"), "rows": len(page.get("runs") or [])}))
    check("live failed row is in the page-bearing list with terminal false",
          any(r.get("run_id") == live_failed.name and r.get("terminal") is False
              and r.get("nodes_failed") == 1 for r in (door.act_list({}) or {})["runs"]))
finally:
    for proc in PROCS:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    for fd in FDS:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass
    shutil.rmtree(BASE, ignore_errors=True)

print("ALL PASS" if fails == 0 else f"FAILURES {fails}")
sys.exit(0 if fails == 0 else 1)
