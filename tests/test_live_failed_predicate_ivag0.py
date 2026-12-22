#!/usr/bin/env python3
"""est-ivag0 acceptance 1: one live-failed predicate, false terminal stamp.

A run with one failed node and live siblings rolls run_state up to `failed`.
The runner is still working, so the read model's `terminal` stamp must be
false while the status word stays `failed` (wait/wakes/redrive/steer/stop/kill
keep their main behaviour). One predicate in wfcommon owns the question:
status failed + runner live + no stop.request + no abort flag; the kill seam
deliberately passes honor_abort=False (the #977 abort-flagged guarantee).

RED on main: wfcommon has no predicate, and act_status, act_list and the
dashboard view all stamp terminal=true on this shape.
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
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import wf_caller_scrub  # noqa: E402
wf_caller_scrub.scrub_caller_identity()

BASE = Path(tempfile.mkdtemp(prefix="wf-ivag0-pred-"))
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


door = load("ivag0_door", ROOT / "__init__.py")
import wf_test_isolation as _iso71  # noqa: E402

_iso71.install(door)
api = load("ivag0_api", ROOT / "dashboard" / "plugin_api.py")
api._workflow_common().set_owner_setting_reader(
    lambda key: str(RUNS) if key == "runs_root" else None)
W = door._common

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

NODES = [
    {"id": "dead1", "type": "agent", "goal": "d1"},
    {"id": "dead2", "type": "agent", "goal": "d2"},
    {"id": "dead3", "type": "agent", "goal": "d3"},
    {"id": "dead4", "type": "agent", "goal": "d4"},
    {"id": "slow1", "type": "agent", "goal": "s1"},
    {"id": "slow2", "type": "agent", "goal": "s2", "after": ["dead1"]},
]
FDS = []
PROCS = []


def spawn_running_child(rid, nid, byid):
    title = f"wf-ivag0-{rid}-{nid}-skey#a1"
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", title])
    PROCS.append(proc)
    rec = {"status": "running", "pid": proc.pid, "skey": title, "attempt": 1,
           "spawn_cmd": f"python --continue {title}",
           "efp": W.efp(byid, byid[nid]), "fp_rule_version": W.FP_RULE_VERSION,
           "started": "2026-12-22T10:01:00+00:00"}
    return rec


def make_fixture(rid, *, live=True, stop=False, abort=False, working=True, exit_receipt=False):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    graph = {"name": rid, "nodes": NODES}
    (r / "graph.json").write_text(json.dumps(graph))
    (r / "run.json").write_text(json.dumps({"name": rid, "started": "2026-12-22T10:00:00+00:00"}))
    byid = {n["id"]: n for n in NODES}
    for nid in ("dead1", "dead2", "dead3", "dead4"):
        (r / "nodes" / f"{nid}.json").write_text(json.dumps({
            "status": "failed", "error": "boom", "error_class": "provider_400",
            "efp": W.efp(byid, byid[nid])}))
    if live and working:
        (r / "nodes" / "slow1.json").write_text(json.dumps(spawn_running_child(rid, "slow1", byid)))
    elif not working:
        (r / "nodes" / "slow1.json").write_text(json.dumps({
            "status": "done", "efp": W.efp(byid, byid["slow1"])}))
    if exit_receipt:
        (r / "runner_exit.json").write_text(json.dumps({
            "reason": "blocked by failed bad", "outcome": "failed",
            "at": "2026-12-22T10:06:00+00:00",
            "graph_fingerprint": W.graph_fingerprint(graph),
            "fp_rule_version": W.FP_RULE_VERSION}))
    if stop:
        (r / "stop.request").write_text("2026-12-22T10:05:00+00:00")
    if abort:
        (r / "abort.json").write_text(json.dumps({
            "node": "dead1", "source": "on_fail", "reason": "doomed",
            "at": "2026-12-22T10:04:00+00:00"}))
    if live:
        fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        FDS.append(fd)
    return r


try:
    # ---- the ONE predicate exists and answers all four terms -----------------
    pred = getattr(W, "failed_run_still_working", None)
    check("predicate exists in wfcommon", callable(pred))
    pred = pred or (lambda *a, **k: False)

    live_r = make_fixture("ivag0-live")
    abort_r = make_fixture("ivag0-abort", abort=True)
    stop_r = make_fixture("ivag0-stop", stop=True)
    gone_r = make_fixture("ivag0-gone", live=False)

    st_live = W.run_state(live_r)
    check("predicate true on failed + runner live + no stop/abort",
          pred(live_r, st_live) is True, json.dumps({k: st_live.get(k) for k in ("status", "runner_live")}))
    check("predicate false when runner is gone",
          pred(gone_r, W.run_state(gone_r)) is False)
    check("predicate false when stop.request is present",
          pred(stop_r, W.run_state(stop_r)) is False)
    check("predicate false when abort.json is present (honor_abort default)",
          pred(abort_r, W.run_state(abort_r)) is False)
    check("kill seam's honor_abort=False keeps the #977 abort-flagged guarantee",
          pred(abort_r, W.run_state(abort_r), honor_abort=False) is True)

    # ---- terminal stamp false everywhere, status word stays failed -----------
    st = door.act_status({"run_id": live_r.name}) or {}
    check("act_status: status stays failed, runner_live true, terminal false",
          st.get("status") == "failed" and st.get("runner_live") is True and st.get("terminal") is False,
          json.dumps({k: st.get(k) for k in ("status", "runner_live", "terminal")}))
    check("act_status publishes the four failed nodes (failed count source)",
          len(st.get("failed_nodes") or []) == 4, json.dumps(st.get("failed_nodes")))

    row = next((x for x in (door.act_list({}) or {}).get("runs", []) if x.get("run_id") == live_r.name), {})
    check("door act_list row: status failed, terminal false, nodes_failed 4",
          row.get("status") == "failed" and row.get("terminal") is False
          and row.get("nodes_failed") == 4,
          json.dumps({k: row.get(k) for k in ("status", "terminal", "nodes_failed")}))

    short = api._view(live_r) or {}
    full = api._view(live_r, full=True) or {}
    check("dashboard _view short: status failed, terminal false, nodes_failed 4",
          short.get("status") == "failed" and short.get("terminal") is False
          and short.get("nodes_failed") == 4,
          json.dumps({k: short.get(k) for k in ("status", "terminal", "nodes_failed")}))
    check("dashboard _view full: status failed, terminal false, nodes_failed 4",
          full.get("status") == "failed" and full.get("terminal") is False
          and full.get("nodes_failed") == 4,
          json.dumps({k: full.get(k) for k in ("status", "terminal", "nodes_failed", "failed_nodes")}))

    # ---- status word and its terminal vocabulary are unchanged ---------------
    check("run_is_terminal('failed') stays true: wakes/redrive vocabulary unchanged",
          W.run_is_terminal("failed") is True)
    check("run.failed keeps its terminal event class",
          W.event_has_class("run.failed", "terminal") is True)

    # ---- wait behaves as on main (no respawn on a failed rollup) -------------
    with patch.object(door, "_spawn_runner") as spawn:
        waited = door.act_wait({"run_id": live_r.name, "timeout": 0}) or {}
    check("wait returns the failed rollup immediately and spawns nothing (main behaviour)",
          waited.get("status") == "failed" and spawn.call_count == 0
          and waited.get("terminal") is False,
          json.dumps({k: waited.get(k) for k in ("status", "terminal")}))

    # ---- redrive refuses the live failed rollup as on main -------------------
    rd_res = door.act_redrive({"run_id": live_r.name}) or {}
    check("redrive refuses the live failed rollup as on main",
          rd_res.get("ok") is not True and "runner alive with failed lanes" in str(rd_res.get("error")),
          json.dumps(rd_res)[:240])

    # ---- steer accepts a live sibling on the failed rollup -------------------
    st_res = door.act_steer({"run_id": live_r.name, "node": "slow1", "text": "ivag0 steer"}) or {}
    check("steer accepts a live sibling on the failed rollup (behaves as on main)",
          st_res.get("ok") is True and (live_r / "inbox.jsonl").exists(),
          json.dumps(st_res)[:240])

    # ---- stop writes stop.request (no already: failed) -----------------------
    stop_live_r = make_fixture("ivag0-stop-live")
    with patch.object(door, "_resume_after_action", lambda *a, **k: "live"):
        stop_res = door.act_stop({"run_id": stop_live_r.name}) or {}
    check("stop accepts the live failed rollup and writes stop.request",
          stop_res.get("ok") is True and "already" not in stop_res
          and (stop_live_r / "stop.request").exists(), json.dumps(stop_res)[:240])

    # ---- kill accepts a live sibling (both doors) ----------------------------
    kill_live_r = make_fixture("ivag0-kill-live")
    kill_res = door.act_kill({"run_id": kill_live_r.name, "node": "slow1"}) or {}
    check("kill accepts a live sibling on the failed rollup and writes its marker",
          kill_res.get("ok") is True and "already" not in kill_res
          and (kill_live_r / "kill" / "slow1.json").exists(), json.dumps(kill_res)[:240])

    # ---- an aborted run: terminal true, stop refuses (as now), kill still accepted
    ab_st = door.act_status({"run_id": abort_r.name}) or {}
    check("aborted live run: status failed, terminal true (no new-stamp carve-out)",
          ab_st.get("status") == "failed" and ab_st.get("terminal") is True,
          json.dumps({k: ab_st.get(k) for k in ("status", "terminal")}))
    ab_stop = door.act_stop({"run_id": abort_r.name}) or {}
    check("aborted run: stop answers already failed and writes no stop.request",
          ab_stop.get("ok") is True and ab_stop.get("already") == "failed"
          and not (abort_r / "stop.request").exists(), json.dumps(ab_stop))
    ab_kill = door.act_kill({"run_id": abort_r.name, "node": "slow1"}) or {}
    check("aborted run: kill is still accepted with its marker (kill's omitted abort check)",
          ab_kill.get("ok") is True and "already" not in ab_kill
          and (abort_r / "kill" / "slow1.json").exists(), json.dumps(ab_kill)[:240])

    # ---- a stopping run / a gone runner are terminal as now ------------------
    sp_st = door.act_status({"run_id": stop_r.name}) or {}
    check("stopping live run: status failed, terminal true",
          sp_st.get("status") == "failed" and sp_st.get("terminal") is True,
          json.dumps({k: sp_st.get(k) for k in ("status", "terminal")}))
    sp_kill = door.act_kill({"run_id": stop_r.name, "node": "slow1"}) or {}
    check("stopping run: kill answers already stopping and writes no marker",
          sp_kill.get("ok") is True and sp_kill.get("already") == "stopping"
          and not (stop_r / "kill" / "slow1.json").exists(), json.dumps(sp_kill))

    gone_st = door.act_status({"run_id": gone_r.name}) or {}
    check("gone-runner failed run: status failed, terminal true",
          gone_st.get("status") == "failed" and gone_st.get("terminal") is True,
          json.dumps({k: gone_st.get(k) for k in ("status", "terminal")}))

    # ---- a closing failure (lock held, no step working) stays terminal as on main
    close_r = make_fixture("ivag0-closing", live=True, working=False)
    close_st = W.run_state(close_r)

    def stamp_pred(run_dir, state):
        try:
            return pred(run_dir, state, require_running_steps=True)
        except TypeError:
            return None  # pre-review predicate cannot express the closing guard

    check("closing failure (live lock, all steps settled): stamp predicate false",
          stamp_pred(close_r, close_st) is False,
          json.dumps({k: close_st.get(k) for k in ("status", "runner_live")}))
    check("closing failure: door contract (steer/stop/kill) stays main's default",
          pred(close_r, close_st) is True,
          json.dumps({k: close_st.get(k) for k in ("status", "runner_live")}))
    check("closing failure: no node is shown running",
          getattr(W, "running_step_count", lambda s: -1)(close_st) == 0)
    for label, payload in (
            ("act_status", door.act_status({"run_id": close_r.name}) or {}),
            ("act_list", next((x for x in (door.act_list({}) or {}).get("runs", [])
                               if x.get("run_id") == close_r.name), {})),
            ("dashboard view", api._view(close_r) or {})):
        check(f"closing failure {label}: status failed, terminal true, no nodes_failed",
              payload.get("status") == "failed" and payload.get("terminal") is True
              and "nodes_failed" not in payload,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed")}))
    post_r = make_fixture("ivag0-postmortem", live=True, working=False, exit_receipt=True)
    post_st = W.run_state(post_r)
    check("terminal exit receipt with live on_exit lock: stamp predicate false",
          stamp_pred(post_r, post_st) is False,
          json.dumps({k: post_st.get(k) for k in ("status", "runner_live")}))
    post_payload = door.act_status({"run_id": post_r.name}) or {}
    check("terminal exit receipt with live on_exit lock: terminal true",
          post_payload.get("status") == "failed" and post_payload.get("terminal") is True,
          json.dumps({k: post_payload.get(k) for k in ("status", "terminal")}))

    # ---- review 379 finding 1: a human gate declared BEFORE an independent
    # armed timer. A failed rollup skips the gate arm above; the read model
    # must surface EVERY ready armed wait gate, not just the first ready gate
    # (the human gate has no `wait` and must not hide the armed timer).
    def make_timer_gate_fixture(rid, *, human_first=True, stop=False, abort=False):
        r = RUNS / rid
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        nodes = []
        if human_first:
            nodes.append({"id": "human", "type": "gate",
                          "question": "Still waiting?", "options": ["go", "hold"]})
        nodes += [
            {"id": "bad", "type": "agent", "goal": "fail"},
            {"id": "timer", "type": "gate", "wait": {"wait_s": 5}},
            {"id": "next", "type": "agent", "goal": "ok", "after": ["timer"]},
        ]
        graph = {"name": rid, "nodes": nodes}
        (r / "graph.json").write_text(json.dumps(graph))
        (r / "run.json").write_text(json.dumps({
            "name": rid, "started": "2026-12-22T10:00:00+00:00"}))
        byid = {n["id"]: n for n in nodes}
        (r / "nodes" / "bad.json").write_text(json.dumps({
            "status": "failed", "error": "boom", "error_class": "provider_400",
            "efp": W.efp(byid, byid["bad"])}))
        (r / "gates" / "timer.parked.json").write_text(json.dumps({
            "_def": W.efp(byid, byid["timer"]), "fp_rule_version": W.FP_RULE_VERSION,
            "kind": "timer", "attempt": 0, "started": 1000.0,
            "deadline": 9999999999.0, "next_at": None}))
        if stop:
            (r / "stop.request").write_text("2026-12-22T10:05:00+00:00")
        if abort:
            (r / "abort.json").write_text(json.dumps({
                "node": "bad", "source": "on_fail", "reason": "doomed",
                "at": "2026-12-22T10:04:00+00:00"}))
        fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        FDS.append(fd)
        return r

    h_r = make_timer_gate_fixture("ivag0-human-before-timer")
    h_st = W.run_state(h_r)
    check("human-first failed timer: timer node reads parked, predicate true",
          isinstance(h_st["nodes"]["timer"].get("parked"), dict)
          and pred(h_r, h_st, require_running_steps=True) is True
          and getattr(W, "live_work_step_count", lambda s: 0)(h_st) >= 1,
          json.dumps(h_st["nodes"]["timer"]))
    h_status = door.act_status({"run_id": h_r.name}) or {}
    h_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                  if x.get("run_id") == h_r.name), {})
    h_short = api._view(h_r) or {}
    h_full = api._view(h_r, full=True) or {}
    for label, payload in (("act_status", h_status), ("act_list", h_row),
                           ("dashboard short", h_short), ("dashboard full", h_full)):
        count_ok = (len(payload.get("failed_nodes") or []) == 1 if label == "act_status"
                    else payload.get("nodes_failed") == 1)
        check(f"human-first armed timer {label}: status failed, terminal false, failed count 1",
              payload.get("status") == "failed" and payload.get("terminal") is False and count_ok,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed", "failed_nodes")})[:300])

    # ---- review 379 finding 2: a pending dependency-ready successor the
    # scheduler refused to launch (RunBudget skip-debt terminal wake) is not
    # evidence of live work; main stays terminal.
    bud_r = RUNS / "ivag0-never-launched-pending"
    (bud_r / "nodes").mkdir(parents=True)
    (bud_r / "gates").mkdir()
    bnodes = [
        {"id": "bad", "type": "agent", "goal": "fail"},
        {"id": "fo", "type": "agent", "goal": "fan", "budget": {"tokens": 1000}},
        {"id": "late", "type": "agent", "goal": "ok", "after": ["fo"],
         "after_partial": True},
    ]
    bgraph = {"name": bud_r.name, "nodes": bnodes}
    (bud_r / "graph.json").write_text(json.dumps(bgraph))
    (bud_r / "run.json").write_text(json.dumps({
        "name": bud_r.name, "started": "2026-12-22T10:00:00+00:00"}))
    bbyid = {n["id"]: n for n in bnodes}
    (bud_r / "nodes" / "bad.json").write_text(json.dumps({
        "status": "failed", "error": "boom", "error_class": "provider_400",
        "efp": W.efp(bbyid, bbyid["bad"])}))
    (bud_r / "nodes" / "fo.json").write_text(json.dumps({
        "status": "partial", "efp": W.efp(bbyid, bbyid["fo"])}))
    bfd = os.open(bud_r / "runner.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(bfd, fcntl.LOCK_EX)
    FDS.append(bfd)
    b_st = W.run_state(bud_r)
    check("never-launched pending successor is derived pending and not live work",
          b_st["nodes"]["late"]["status"] == "pending"
          and getattr(W, "live_work_step_count", lambda s: -1)(b_st) == 0
          and pred(bud_r, b_st, require_running_steps=True) is False,
          json.dumps(b_st["nodes"]["late"]))
    b_status = door.act_status({"run_id": bud_r.name}) or {}
    b_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                  if x.get("run_id") == bud_r.name), {})
    b_view = api._view(bud_r) or {}
    for label, payload in (("act_status", b_status), ("act_list", b_row),
                           ("dashboard view", b_view)):
        check(f"RunBudget terminal-wake {label}: status failed, terminal true, no nodes_failed",
              payload.get("status") == "failed" and payload.get("terminal") is True
              and "nodes_failed" not in payload,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed")}))

    # ---- review 382: a retained park mirror does not prove the scheduler is
    # still working it. A RunBudget skip-debt refusal retries its terminal
    # failure wake with the sibling timer's valid, non-ended mirror still on
    # disk; the current execution has already published run.blocked (no newer
    # exec boundary), so the failed parked arm must not stamp the gate and the
    # run stays terminal as on main. A newer run.resumed boundary ends that
    # close and restores the live armed gate.
    def make_parked_close_fixture(rid, events):
        r = RUNS / rid
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        nodes = [
            {"id": "bad", "type": "agent", "goal": "fail"},
            {"id": "timer", "type": "gate", "wait": {"wait_s": 5}},
            {"id": "late", "type": "agent", "goal": "ok", "after": ["bad"]},
        ]
        graph = {"name": rid, "nodes": nodes}
        (r / "graph.json").write_text(json.dumps(graph))
        (r / "run.json").write_text(json.dumps({
            "name": rid, "started": "2026-12-22T10:00:00+00:00"}))
        byid = {n["id"]: n for n in nodes}
        (r / "nodes" / "bad.json").write_text(json.dumps({
            "status": "failed", "error": "boom", "error_class": "provider_400",
            "efp": W.efp(byid, byid["bad"])}))
        (r / "gates" / "timer.parked.json").write_text(json.dumps({
            "_def": W.efp(byid, byid["timer"]), "fp_rule_version": W.FP_RULE_VERSION,
            "kind": "timer", "attempt": 0, "started": 1000.0,
            "deadline": 9999999999.0, "next_at": None}))
        rows = [
            {"event": "run.started", "ts": "2026-12-22T10:00:00+00:00"},
            {"event": "gate.parked", "node": "timer", "kind": "timer"},
            {"event": "node.failed", "node": "bad", "error_class": "provider_400"},
        ]
        if events in ("blocked", "resumed"):
            rows.append({"event": "run.blocked", "failed": ["bad"], "blocked": ["late"]})
        if events == "resumed":
            rows.append({"event": "run.resumed", "reason": "terminal_handoff"})
        (r / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        FDS.append(fd)
        return r

    pc_r = make_parked_close_fixture("ivag0-parked-close", "blocked")
    pc_st = W.run_state(pc_r)
    check("terminal close: retained park mirror is not stamped and is not live work",
          "parked" not in pc_st["nodes"]["timer"]
          and getattr(W, "live_work_step_count", lambda s: -1)(pc_st) == 0
          and stamp_pred(pc_r, pc_st) is False,
          json.dumps({"timer": pc_st["nodes"]["timer"],
                      "count": getattr(W, "live_work_step_count", lambda s: -1)(pc_st)}))
    pc_status = door.act_status({"run_id": pc_r.name}) or {}
    pc_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                   if x.get("run_id") == pc_r.name), {})
    pc_view = api._view(pc_r) or {}
    pc_full = api._view(pc_r, full=True) or {}
    for label, payload in (("act_status", pc_status), ("act_list", pc_row),
                           ("dashboard view", pc_view), ("dashboard full", pc_full)):
        check(f"parked terminal wake {label}: status failed, terminal true, no nodes_failed",
              payload.get("status") == "failed" and payload.get("terminal") is True
              and "nodes_failed" not in payload,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed")}))
    for label, evs in (("no-close", "open"), ("resumed-boundary", "resumed")):
        lv_r = make_parked_close_fixture(f"ivag0-parked-{label}", evs)
        lv_st = W.run_state(lv_r)
        lv_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                       if x.get("run_id") == lv_r.name), {})
        check(f"parked {label}: armed timer still reads live work and terminal false",
              isinstance(lv_st["nodes"]["timer"].get("parked"), dict)
              and getattr(W, "live_work_step_count", lambda s: 0)(lv_st) >= 1
              and stamp_pred(lv_r, lv_st) is True
              and lv_row.get("terminal") is False and lv_row.get("nodes_failed") == 1,
              json.dumps({"timer": lv_st["nodes"]["timer"],
                          "terminal": lv_row.get("terminal"),
                          "nodes_failed": lv_row.get("nodes_failed")})[:300])

    # ---- review 391: an open global seat wait of the current execution is
    # live work. A failed peer + pending node queued on the seat semaphore
    # (seat.wait event, no renderer/child yet) is not a settled run: the same
    # runner takes the freed seat and finishes the step. A pending node with
    # no seat wait (never launched) is still not live work, and a terminal
    # close of this execution is not reopened (later resume puts a new wait in
    # the new execution).
    def make_seat_wait_fixture(rid, rows):
        r = RUNS / rid
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        nodes = [
            {"id": "bad", "type": "agent", "goal": "fail"},
            {"id": "next", "type": "agent", "goal": "ok"},
            {"id": "never", "type": "agent", "goal": "unlaunched", "after": ["next"]},
        ]
        graph = {"name": rid, "nodes": nodes}
        (r / "graph.json").write_text(json.dumps(graph))
        (r / "run.json").write_text(json.dumps({
            "name": rid, "started": "2026-12-22T10:00:00+00:00"}))
        byid = {n["id"]: n for n in nodes}
        (r / "nodes" / "bad.json").write_text(json.dumps({
            "status": "failed", "error": "boom", "error_class": "provider_400",
            "efp": W.efp(byid, byid["bad"])}))
        (r / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        fd = os.open(r / "runner.lock", os.O_RDWR | os.O_CREAT)
        fcntl.flock(fd, fcntl.LOCK_EX)
        FDS.append(fd)
        return r

    base_rows = [
        {"event": "run.started", "ts": "2026-12-22T10:00:00+00:00"},
        {"event": "node.failed", "node": "bad", "error_class": "provider_400"},
        {"event": "seat.wait", "node": "next", "ts": "2026-12-22T10:02:00+00:00",
         "cap": 4, "spawn": "waiting for a global agent seat"},
    ]
    sw_r = make_seat_wait_fixture("ivag0-seat-wait-open", base_rows)
    sw_st = W.run_state(sw_r)
    check("open seat wait: next node carries seat_wait, never-launched peer does not",
          isinstance(sw_st["nodes"]["next"].get("seat_wait"), dict)
          and "seat_wait" not in sw_st["nodes"]["never"]
          and sw_st["nodes"]["never"]["status"] == "pending",
          json.dumps(sw_st["nodes"])[:400])
    check("open seat wait: live_work_step_count counts the waiting step, not the unlaunched one",
          getattr(W, "live_work_step_count", lambda s, **k: -1)(sw_st) == 1
          and stamp_pred(sw_r, sw_st) is True,
          json.dumps({"count": getattr(W, "live_work_step_count", lambda s, **k: -1)(sw_st)}))
    sw_status = door.act_status({"run_id": sw_r.name}) or {}
    sw_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                   if x.get("run_id") == sw_r.name), {})
    sw_short = api._view(sw_r) or {}
    sw_full = api._view(sw_r, full=True) or {}
    for label, payload in (("act_status", sw_status), ("act_list", sw_row),
                           ("dashboard short", sw_short), ("dashboard full", sw_full)):
        count_ok = (len(payload.get("failed_nodes") or []) == 1 if label == "act_status"
                    else payload.get("nodes_failed") == 1)
        check(f"open seat wait {label}: status failed, terminal false, failed count 1",
              payload.get("status") == "failed" and payload.get("terminal") is False and count_ok,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed", "failed_nodes")})[:300])
    check("open seat wait: census counts the run as running, not failed",
          W.run_summary([sw_short])["counts"].get("running") == 1
          and W.run_summary([sw_short])["counts"].get("failed", 0) == 0,
          json.dumps(W.run_summary([sw_short])["counts"]))

    # Terminal close of the current execution: a seat.wait that preceded the
    # close is not reopened; faces stamp terminal true as on main.
    sw_close_r = make_seat_wait_fixture("ivag0-seat-wait-close", base_rows + [
        {"event": "run.blocked", "failed": ["bad"], "blocked": ["next"]},
    ])
    sw_close_st = W.run_state(sw_close_r)
    check("seat wait before a terminal close: not live work, stamp predicate false",
          getattr(W, "live_work_step_count", lambda s, **k: -1)(
              sw_close_st, gate_close=W.latest_gate_close_event(sw_close_r) is not None) == 0
          and stamp_pred(sw_close_r, sw_close_st) is False,
          json.dumps({"count": getattr(W, "live_work_step_count", lambda s, **k: -1)(
              sw_close_st, gate_close=W.latest_gate_close_event(sw_close_r) is not None)}))
    for label, payload in (
            ("act_status", door.act_status({"run_id": sw_close_r.name}) or {}),
            ("act_list", next((x for x in (door.act_list({}) or {}).get("runs", [])
                               if x.get("run_id") == sw_close_r.name), {})),
            ("dashboard view", api._view(sw_close_r) or {})):
        check(f"seat wait + terminal close {label}: status failed, terminal true, no nodes_failed",
              payload.get("status") == "failed" and payload.get("terminal") is True
              and "nodes_failed" not in payload,
              json.dumps({k: payload.get(k) for k in ("status", "terminal", "nodes_failed")}))

    # A newer resume puts a fresh seat wait in the new execution: live again.
    sw_res_r = make_seat_wait_fixture("ivag0-seat-wait-resumed", base_rows + [
        {"event": "run.blocked", "failed": ["bad"], "blocked": ["next"]},
        {"event": "run.resumed", "reason": "terminal_handoff"},
        {"event": "seat.wait", "node": "next", "ts": "2026-12-22T10:04:00+00:00",
         "cap": 4, "spawn": "waiting for a global agent seat"},
    ])
    sw_res_st = W.run_state(sw_res_r)
    sw_res_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                       if x.get("run_id") == sw_res_r.name), {})
    check("seat wait after a newer resume boundary: live work, terminal false",
          isinstance(sw_res_st["nodes"]["next"].get("seat_wait"), dict)
          and getattr(W, "live_work_step_count", lambda s, **k: 0)(sw_res_st) >= 1
          and stamp_pred(sw_res_r, sw_res_st) is True
          and sw_res_row.get("terminal") is False and sw_res_row.get("nodes_failed") == 1,
          json.dumps({"terminal": sw_res_row.get("terminal"),
                      "nodes_failed": sw_res_row.get("nodes_failed")}))

    # A redrive is a new execution boundary: a wait from the previous execution
    # no longer counts.
    sw_rd_r = make_seat_wait_fixture("ivag0-seat-wait-redriven", base_rows + [
        {"event": "run.redriven", "mode": "fresh", "ts": "2026-12-22T10:03:00+00:00"},
    ])
    sw_rd_st = W.run_state(sw_rd_r)
    check("stale seat wait before run.redriven is cleared", 
          "seat_wait" not in sw_rd_st["nodes"]["next"]
          and getattr(W, "live_work_step_count", lambda s, **k: -1)(sw_rd_st) == 0,
          json.dumps(sw_rd_st["nodes"]["next"])[:300])

    # ---- review 379 finding 3: aborted and stopping failed timer graphs keep
    # main's pending node detail and blocked_by (no parked stamp on a doomed run)
    for tag, kw in (("stop", {"stop": True, "human_first": False}),
                    ("abort", {"abort": True, "human_first": False})):
        d_r = make_timer_gate_fixture(f"ivag0-doomed-timer-{tag}", **kw)
        d_st = W.run_state(d_r)
        d_status = door.act_status({"run_id": d_r.name}) or {}
        d_full = api._view(d_r, full=True) or {}
        check(f"doomed ({tag}) failed timer: terminal true, no parked face, blocker stays pending",
              d_status.get("status") == "failed" and d_status.get("terminal") is True
              and "parked" not in d_st["nodes"]["timer"]
              and "parked" not in (d_full.get("nodes") or {}).get("timer", {})
              and d_st["nodes"]["next"].get("blocked_by") == ["timer: pending"],
              json.dumps({"timer": d_st["nodes"]["timer"], "next": d_st["nodes"]["next"]})[:300])

    # ---- armed timer gate: a REAL runner keeps executing after a peer fails.
    # bad fails while timer is parked; the runner owns the timer deadline and
    # releases it to run aftertimer. The read model must call that live work,
    # not closing, until the timer actually releases.
    import datetime
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class _Sink(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(502)
            self.end_headers()
            self.wfile.write(b"deliberately unavailable local fixture")

        def log_message(self, *_):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    timer_rid = "ivag0-failed-timer"
    tr = RUNS / timer_rid
    (tr / "nodes").mkdir(parents=True)
    (tr / "gates").mkdir()
    tnodes = [
        {"id": "bad", "type": "agent", "goal": "FAILME"},
        {"id": "timer", "type": "gate", "wait": {"wait_s": 4}},
        {"id": "aftertimer", "type": "agent", "goal": "OK", "after": ["timer"]},
    ]
    (tr / "graph.json").write_text(json.dumps({"name": timer_rid, "nodes": tnodes}))
    (tr / "run.json").write_text(json.dumps({
        "name": timer_rid, "hermes_bin": str(HERE / "fake"), "concurrency": 4,
        "node_timeout": 30,
        "started": datetime.datetime.now(datetime.timezone.utc).isoformat()}))
    tenv = {**os.environ, "WORKFLOW_TEST_MODE": "1",
            "WF_WAKE_SINK_PORT": str(srv.server_port),
            "WF_WAKE_TERMINAL_DELAYS": "0,0", "WF_WAKE_NATIVE_ATTEMPTS": "1",
            "FAKE_LOG": str(BASE / "timer-fake.log")}
    (BASE / "timer-fake.log").touch()
    tproc = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", timer_rid],
                             cwd=str(ROOT), env=tenv,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        armed = False
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            st_t = W.run_state(tr)
            ev_text = (tr / "events.jsonl").read_text() if (tr / "events.jsonl").exists() else ""
            if (st_t and st_t.get("status") == "failed" and st_t.get("runner_live")
                    and "gate.parked" in ev_text
                    and (tr / "gates" / "timer.parked.json").is_file()):
                armed = True
                break
            if tproc.poll() is not None:
                break
            time.sleep(0.08)
        check("real runner: failed peer + armed timer observed live", armed)
        if armed:
            st_t = W.run_state(tr)
            check("armed timer node reads pending with the parked face",
                  st_t["nodes"]["timer"]["status"] == "pending"
                  and isinstance(st_t["nodes"]["timer"].get("parked"), dict)
                  and st_t["nodes"]["timer"]["parked"].get("kind") == "timer",
                  json.dumps(st_t["nodes"]["timer"]))
            check("live_work_step_count counts the armed timer as live work",
                  getattr(W, "live_work_step_count", lambda s: 0)(st_t) >= 1,
                  json.dumps({k: v for k, v in st_t["nodes"].items()}))
            check("stamp predicate true for failed + armed timer",
                  stamp_pred(tr, st_t) is True,
                  json.dumps({k: st_t.get(k) for k in ("status", "runner_live")}))
            t_status = door.act_status({"run_id": timer_rid}) or {}
            check("armed timer act_status: status failed, terminal false",
                  t_status.get("status") == "failed" and t_status.get("terminal") is False,
                  json.dumps({k: t_status.get(k) for k in ("status", "terminal")}))
            t_row = next((x for x in (door.act_list({}) or {}).get("runs", [])
                          if x.get("run_id") == timer_rid), {})
            check("armed timer act_list row: status failed, terminal false, nodes_failed 1",
                  t_row.get("status") == "failed" and t_row.get("terminal") is False
                  and t_row.get("nodes_failed") == 1,
                  json.dumps({k: t_row.get(k) for k in ("status", "terminal", "nodes_failed")}))
            for label, view in (("short", api._view(tr) or {}), ("full", api._view(tr, full=True) or {})):
                check(f"armed timer dashboard {label}: status failed, terminal false, nodes_failed 1",
                      view.get("status") == "failed" and view.get("terminal") is False
                      and view.get("nodes_failed") == 1,
                      json.dumps({k: view.get(k) for k in ("status", "terminal", "nodes_failed")}))
            # The same runner then releases the timer and completes its descendant.
            tproc.wait(timeout=40)
            st_done = W.run_state(tr)
            check("timer released: descendant ran to done, run closed failed",
                  st_done["nodes"]["bad"]["status"] == "failed"
                  and st_done["nodes"]["timer"]["status"] == "done"
                  and st_done["nodes"]["aftertimer"]["status"] == "done"
                  and st_done["status"] == "failed",
                  json.dumps({k: v["status"] for k, v in st_done["nodes"].items()}))
            t_final = door.act_status({"run_id": timer_rid}) or {}
            check("after timer completion: terminal true, no nodes_failed stamp",
                  t_final.get("status") == "failed" and t_final.get("terminal") is True
                  and "nodes_failed" not in t_final,
                  json.dumps({k: t_final.get(k) for k in ("status", "terminal", "nodes_failed")}))
    finally:
        if tproc.poll() is None:
            tproc.terminate()
            try:
                tproc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                tproc.kill()
        srv.shutdown()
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
