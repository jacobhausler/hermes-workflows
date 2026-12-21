#!/usr/bin/env python3
"""est-aszfy: an answered deferred hold is consumed before an earlier
unanswered hold is parked, and the terminal handoff cannot spin forever.

Field case (hermes-workflows 2.8.3, run 20261221-005443-estate-delivery): the
re-entry pick took the FIRST deferred pending hold in declaration order. When
an earlier-declared hold stayed unanswered, a LATER-declared hold that already
carried a valid answer was never committed; the terminal-handoff fence saw the
answered pending gate and logged `run.resumed reason=terminal_handoff` on every
pass, a tight loop (12,755 resumes, 3,127 duplicate gate.held rows in 2 h)
until the earlier hold was answered.

Legs (real runner + fake child, nothing mocked inside the engine):
  (a) two root holds A (declared first) and B, and an agent after B; answer B
      only: B commits, the agent runs, the run ends `held at A`; at most one
      terminal_handoff resume and no repeated gate.held rows for A.
  (b) answer A only: A commits, its descendants run, B stays held (unchanged).
  (c) answer both before the run goes quiescent: both commit in declaration
      order.
  (d) a pending answered gate the loop cannot consume (its `requires`
      precondition is unmet behind a failed ancestor) is not spun on: the
      runner exits after the bound with one typed `terminal_handoff.bounded`
      event naming the answered-but-unconsumed gate and the verdict.

Issue #651 law: the fixture home lives OUTSIDE the checkout (linked worktree
residency rule).
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
home = Path(tempfile.mkdtemp(prefix="wf-home-aszfy-")).resolve()
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"
os.environ["WF_PARK_WATCHDOG"] = "0"   # fixture owns the hold, not the suppressed-transport watchdog
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402
import wf  # noqa: E402
sys.modules.pop("hermes_cli.config", None)
spec = importlib.util.spec_from_file_location("door_aszfy", BUILD / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation  # noqa: E402
wf_test_isolation.install(door)

fake = str(HERE / "fake")
runs = home / "workflows"
runs.mkdir()
# Filtered child env (not an inherited one): the caller's session/nesting
# pins and PYTHONPATH never reach a door spawn, and the file stays out of the
# shelf-isolation subprocess-inherit census (S6d).
ENV = {k: v for k, v in os.environ.items()
       if not k.startswith(("HERMES_", "WF_")) and k != "PYTHONPATH"}
ENV.update({"HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
            "WF_ARGV_STABLE_ROOTS": str(home),
            "WORKFLOW_CHILD_MANAGED": "0", "WORKFLOW_SPAWN_SPACING_S": "0",
            "WF_PARK_WATCHDOG": "0",
            "FAKE_LOG": str(home / "fake.log"),
            "FAKE_PROMPT_LOG": str(home / "prompts.log")})

fails = []


def leg(leg_id, cond, msg, detail=None):
    if cond:
        print(f"PASS [{leg_id}] {msg}")
    else:
        print(f"FAIL [{leg_id}] {msg} detail={detail}")
        fails.append((leg_id, msg))


def mkrun(name, graph):
    run = runs / f"20990101-140000-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps({"name": name, "nodes": graph}))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": fake, "concurrency": 4,
         "node_timeout": 60, "started": "2099-01-01T00:00:00+00:00"}))
    return run


def answer(run, graph, gid, val="go"):
    byid = {n["id"]: n for n in graph}
    (run / "gates" / f"{gid}.json").write_text(json.dumps(
        {"answer": val, "_def": wfcommon.efp(byid, byid[gid]),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))


def drive(run, timeout=25):
    try:
        p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                           capture_output=True, text=True, timeout=timeout, env=ENV)
        return p, None
    except subprocess.TimeoutExpired:
        return None, f"runner did not terminate within {timeout}s (terminal-handoff spin)"


def events(run):
    p = run / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def ev_names(run):
    return [e.get("event") for e in events(run)]


def _idx(names, tok):
    return names.index(tok) if tok in names else -1


def evs(run, name, node=None):
    return [e for e in events(run) if e.get("event") == name
            and (node is None or e.get("node") == node)]


def rec_status(run, nid):
    p = run / "nodes" / f"{nid}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text()).get("status")


def exit_reason(run):
    p = run / "runner_exit.json"
    if not p.exists():
        return None
    return json.loads(p.read_text()).get("reason")


DRIVER_SRC = r'''
import importlib.util, json, os, subprocess, sys, threading, time
from pathlib import Path
BUILD = Path(sys.argv[1]).resolve()
RUN = Path(sys.argv[2]).resolve()
MODE = sys.argv[3]
sys.path[:0] = [str(BUILD), str(BUILD / "tests")]
import wf
import wfcommon as wc
import wf_test_isolation
spec = importlib.util.spec_from_file_location("aszfy_hook_door", BUILD / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)


def load(p):
    return wc.jload(p, {}) or {}


def put(p, obj):
    wc.record_io.write(p, json.dumps(obj))


def reply(nid):
    with door._graph_lock(RUN):
        res = door._release_core(RUN, nid, "go", ui=True)
    assert res.get("ok"), (nid, res)


live_log = wf.log
live_worker = wf.run_agent_node
live_unlock = wf._release_terminal_lock
latch = threading.Event()
n_fence = 0
state = {}
node_map = {n["id"]: n for n in load(RUN / "graph.json")["nodes"]}
real_sleep = time.sleep


def log(run, ev, **kv):
    live_log(run, ev, **kv)
    if MODE == "deferred-one" and ev == "gate.held" and kv.get("node") == "B":
        latch.set()
    if MODE == "reentry-actionable-sibling" and ev == "gate.held" and kv.get("node") == "B":
        latch.set()
    if MODE == "two-unanswered-then-answered" and ev == "gate.held" \
            and kv.get("node") == "B" and not state.get("answered_b"):
        state["answered_b"] = True
        reply("B")
    if MODE == "reload-inloop-fresh-receipt" and ev == "run.resumed" \
            and not state.get("amended"):
        state["amended"] = True
        new = {"name": "amended", "nodes": [
            {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
            {"id": "G", "type": "gate", "question": "Approve G (v2)?", "options": ["go"]},
            {"id": "C", "type": "agent", "after": ["G"], "goal": "AGENTC-work"}]}
        res = door.act_amend({"run_id": run.name, "graph": new})
        state["amend"] = {k: res.get(k) for k in ("ok", "error")}
        put(RUN.parent.parent / "inject.json", state)


def worker(run, meta, byid, node, *a, **kw):
    if MODE in ("deferred-one", "reentry-actionable-sibling") and node["id"] == "pre":
        assert latch.wait(8), "pre never saw gate.held B"
        if MODE == "reentry-actionable-sibling":
            reply("B")
    return live_worker(run, meta, byid, node, *a, **kw)


def unlock(run):
    global n_fence
    i = n_fence
    n_fence += 1
    if MODE == "stop-bound" and i == 1:
        res = door.act_stop({"run_id": run.name})
        put(RUN.parent.parent / "stop-reply.json", res)
        assert res.get("ok") and (run / "stop.request").exists(), res
    if MODE in ("dotted-held", "dotted-parked") and i == 1:
        reply("A.held" if MODE == "dotted-held" else "A.parked")
    if MODE == "machine-fallback":
        if i == 1:
            got = wf._write_gate_machine_answer(
                run, node_map["W"], node_map,
                {"answer": "timer", "kind": "timer"}, kind="timer", routing_face={})
            assert wc.gate_answer_valid(run, node_map["W"], node_map) == got
        if i == 2:
            reply("A")
            reply("W.machine")
    if MODE == "deferred-one" and i == 0:
        reply("B")
    if MODE == "settled-answers" and i < 10:
        reply(f"Z{i}")
    if MODE == "reload-inloop-fresh-receipt" and i == 1 and state.get("amended"):
        with door._graph_lock(run):
            res = door._release_core(run, "G", "go", ui=True)
        state["inject"] = {"at": "fence-1-entry",
                           "ui": {k: res.get(k) for k in ("ok", "error")}}
        put(RUN.parent.parent / "inject.json", state)
    if MODE == "graph-progress":
        if i < 10:
            g = load(run / "graph.json")
            g["name"] = f"graph-revision-{i}"
            put(run / "graph.json", g)
            (run / "restart.request").write_text(f"revision-{i}")
        elif i == 10:
            reply("A")
    if MODE == "marker-second-instance":
        if i == 0:
            (run / "restart.request").write_text("marker-v1")
        elif i == 1:
            (run / "restart.request").write_text("marker-v2-new-instance")
            state["phase"] = 1
        put(RUN.parent.parent / "inject.json", state)
    if MODE == "mirror-only" and i < 12:
        put(run / "gates" / "ghost.held.json", {"since": i})
        put(run / "gates" / "W.parked.json", {"kind": "timer", "started": i})
    return live_unlock(run)


wf.log = log
wf.run_agent_node = worker
wf._release_terminal_lock = unlock
if MODE == "watch-overlap":
    os.environ["WF_PARK_WATCHDOG"] = "1"
    _old_notify = wf.notify
    _outcomes = []

    def _wake_with_jitter(run, event, *a, **kw):
        if (event == "gate.held" and kw.get("node") == "A"
                and sys._getframe(1).f_code.co_name == "park_gate"):
            _outcome = "undelivered" if len(_outcomes) % 2 == 0 else None
            _outcomes.append(_outcome)
            return _outcome
        return _old_notify(run, event, *a, **kw)

    wf.notify = _wake_with_jitter
if MODE == "late-nextpoll":
    _fired = {"x": False}

    def _prof(frame, event, arg):
        if _fired["x"] or event != "return":
            return
        if frame.f_globals is not wf.__dict__:
            return
        if frame.f_code.co_name != "_terminal_action_instances":
            return
        caller = frame.f_back
        if caller is None:
            return
        off = caller.f_locals.get("_offered")
        if off is None or not isinstance(arg, set):
            return
        if arg and not (arg - off):
            _fired["x"] = True
            put(RUN.parent.parent / "inject.json", {"at": "after_fence_read_no_new"})
            reply("A")
    sys.setprofile(_prof)
if MODE in ("tool-lastpoll", "ui-lastpoll", "yield-guard"):
    _fired = {"x": False}

    def _sleep_hook(sec):
        real_sleep(sec)
        if _fired["x"]:
            return
        try:
            f = sys._getframe(1)
        except ValueError:
            return
        if f.f_code.co_name != "main" or f.f_globals is not wf.__dict__:
            return
        dl = f.f_locals.get("_handoff_deadline")
        if dl is None or time.monotonic() < dl:
            return
        # just after the LAST poll of this fence: the runner decided nothing new
        _fired["x"] = True
        if MODE == "tool-lastpoll":
            # The door call is made by the TEST process, outside this runner's
            # process ancestry (production: the gateway). Only signal it.
            put(RUN.parent.parent / "lastpoll.trigger",
                {"at": "after_last_poll", "run": RUN.name,
                 "fence": n_fence - 1})
        elif MODE == "ui-lastpoll":
            # The UI writer (no respawn) writes the receipt; the runner exits.
            with door._graph_lock(RUN):
                res = door._release_core(RUN, "A", "go", ui=True)
            put(RUN.parent.parent / "inject.json",
                {"at": "after_last_poll", "fence": n_fence - 1,
                 "ui": {k: res.get(k) for k in ("ok", "error")}})
        else:  # yield-guard: another process takes the flock at the last poll
            subprocess.Popen([sys.executable, "-c",
                "import fcntl,os,sys,time\n"
                "fd=os.open(sys.argv[1],os.O_CREAT|os.O_RDWR,0o644)\n"
                "fcntl.flock(fd,fcntl.LOCK_EX)\n"
                "open(sys.argv[2],'w').write('held')\n"
                "time.sleep(4)\n"
                "open(sys.argv[3],'w').write('released')\n",
                str(RUN / "runner.lock"), str(RUN.parent.parent / "holder.flag"),
                str(RUN.parent.parent / "holder.done")])
            t_end = time.monotonic() + 3
            while not (RUN.parent.parent / "holder.flag").exists() and time.monotonic() < t_end:
                real_sleep(0.02)
            put(RUN.parent.parent / "inject.json",
                {"at": "after_last_poll",
                 "holder": (RUN.parent.parent / "holder.flag").exists()})

    wf.time.sleep = _sleep_hook
if MODE == "b4-reload-wipes-phase":
    _prior_park = wf.park_gate
    _wrote = {"x": False}

    def _park_with_reload(run, gate, *a, **kw):
        if not _wrote["x"]:
            _wrote["x"] = True
            (run / "restart.request").write_text("restart-inside-hold-park")
        return _prior_park(run, gate, *a, **kw)

    wf.park_gate = _park_with_reload
if MODE == "marker-second-instance":
    _orig_unlink = Path.unlink
    _orig_jload = wf.jload

    def _unlink_retained(p, *a, **kw):
        if p.name == "restart.request" and state.get("phase", 0) == 0:
            raise PermissionError("fixture: retained marker")
        return _orig_unlink(p, *a, **kw)

    def _jload_rejected(p, *a, **kw):
        if p.name == "graph.json" and state.get("phase", 0) == 0 \
                and sys._getframe(1).f_code.co_name == "consume_markers":
            return None
        return _orig_jload(p, *a, **kw)

    Path.unlink = _unlink_retained
    wf.jload = _jload_rejected
if MODE in ("legO-common", "legO-extra"):
    _futs = {}
    _real_tpe = wf.ThreadPoolExecutor
    _fire = {}

    class _Pool(_real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__:
                _futs[fn.__defaults__[0]["id"]] = fut
            return fut

    def _prof2(frame, event, arg):
        if _fire or event != "call":
            return
        if threading.current_thread() is not threading.main_thread():
            return
        if frame.f_globals is not wf.__dict__ and frame.f_globals is not wf.wfcommon.__dict__:
            return
        if MODE == "legO-common":
            if frame.f_code.co_name != "_live":
                return
            parent = frame.f_back
            if parent is None or parent.f_code.co_name != "_sched_tick":
                return
            loc = parent.f_locals
            if "_dh" not in loc or loc.get("_dh") is None or loc.get("pump_mode"):
                return
            st = loc.get("states") or {}
            if st.get("L") not in ("pending", "running"):
                return
            if not (loc.get("_live_ids") or {}).get("L"):
                return
            ft = _futs.get("L")
            if ft is None:
                return
            _fire["at"] = "_live"
            ft.result(timeout=60)
            _fire["retired"] = True
        else:
            if frame.f_code.co_name != "gate_answer_valid":
                return
            if not (frame.f_locals.get("gate") or {}).get("id") == "H":
                return
            gen = frame.f_back
            if gen is None or gen.f_code.co_name != "<genexpr>":
                return
            parent = gen.f_back
            if parent is None or parent.f_code.co_name != "_sched_tick":
                return
            loc = parent.f_locals
            if "_dh_all" not in loc:
                return
            if loc.get("pump_mode") or not (loc.get("_live_ids") or {}).get("L"):
                return
            if (loc.get("states") or {}).get("L") not in ("pending", "running"):
                return
            ft = _futs.get("L")
            if ft is None:
                return
            _fire["at"] = "gate_answer_valid"
            ft.result(timeout=60)
            _fire["retired"] = True

    wf.ThreadPoolExecutor = _Pool
    sys.setprofile(_prof2)
wf.main(RUN.name)
'''



def hooked_drive(run, mode, timeout=40):
    script = home / "hooked_driver_aszfy.py"
    if not script.exists():
        script.write_text(DRIVER_SRC)
    try:
        p = subprocess.run(
            [sys.executable, str(script), str(BUILD), str(run), mode],
            capture_output=True, text=True, timeout=timeout, env=ENV)
        return p, None
    except subprocess.TimeoutExpired:
        return None, f"hooked runner did not terminate within {timeout}s"


def wait_recovery(run):
    return door.act_wait({"run_id": run.name, "timeout": 8})


def answer_on_held(run, graph, gid, timeout=40):
    """Answer `gid` the moment its gate.held row lands (an event wait, never
    a sleep order): the gate is deferred while a sibling lane is live, so the
    answer arrives AFTER the announcement and the deferred pick must consume
    it while the earlier-declared hold stays unanswered."""
    done = threading.Event()
    stop = threading.Event()

    def watch():
        p = run / "events.jsonl"
        deadline = time.monotonic() + timeout
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                lines = p.read_text().splitlines()
            except OSError:
                lines = []
            for ln in lines:
                try:
                    e = json.loads(ln)
                except Exception:
                    continue
                if e.get("event") == "gate.held" and e.get("node") == gid:
                    if not done.is_set():
                        answer(run, graph, gid)
                        done.set()
                    return
            time.sleep(0.01)

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    return done, stop, t


# ---- (a) answer B only: B commits, agent after B runs, run ends held at A ---
G_A = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
       {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
       {"id": "agentB", "type": "agent", "after": ["B"], "goal": "AGENTB-work"}]
ra = mkrun("leg_a", G_A)
answer(ra, G_A, "B")
pa, err_a = drive(ra)
leg("a", err_a is None, "runner terminated (no terminal-handoff spin)", err_a)
if err_a is None:
    leg("a", exit_reason(ra) == "held at A",
        "the run ends held at A", exit_reason(ra))
    leg("a", rec_status(ra, "B") == "done" and rec_status(ra, "agentB") == "done",
        "answered B committed and its agent ran",
        (rec_status(ra, "B"), rec_status(ra, "agentB")))
    leg("a", ev_names(ra).count("run.resumed") <= 1,
        "at most one terminal_handoff resume", ev_names(ra).count("run.resumed"))
    leg("a", len(evs(ra, "gate.held", "A")) <= 1,
        "no repeated gate.held rows for A", len(evs(ra, "gate.held", "A")))

# ---- (a2) deferred answered hold behind a deferred unanswered hold --------
# A sibling lane `pre` is live while A and B are announced, so both defer;
# B's answer arrives after its gate.held row while A stays unanswered. The
# deferred pick must consume B first (est-aszfy Scope 1), not park A.
G_A2 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
        {"id": "pre", "type": "agent", "goal": "PRE-work SLEEP 3"},
        {"id": "agentB", "type": "agent", "after": ["B"], "goal": "AGENTB-work"}]
ra2 = mkrun("leg_a2", G_A2)
done_a2, stop_a2, thr_a2 = answer_on_held(ra2, G_A2, "B")
try:
    pa2, err_a2 = drive(ra2)
finally:
    stop_a2.set()
    thr_a2.join(timeout=2)
leg("a2", err_a2 is None, "runner terminated (deferred answered hold)",
    err_a2)
if err_a2 is None:
    leg("a2", done_a2.is_set(), "B's answer landed after its gate.held row",
        done_a2.is_set())
    leg("a2", exit_reason(ra2) == "held at A",
        "the run ends held at A", exit_reason(ra2))
    leg("a2", rec_status(ra2, "B") == "done"
        and rec_status(ra2, "agentB") == "done",
        "the deferred answered hold B committed and its agent ran",
        (rec_status(ra2, "B"), rec_status(ra2, "agentB")))
    leg("a2", ev_names(ra2).count("run.resumed") <= 1,
        "at most one terminal_handoff resume", ev_names(ra2).count("run.resumed"))
    leg("a2", len(evs(ra2, "gate.held", "A")) <= 1,
        "no repeated gate.held rows for A", len(evs(ra2, "gate.held", "A")))

# ---- (b) answer A only: A commits, descendants run, B stays held ----------
G_B = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
       {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
       {"id": "agentA", "type": "agent", "after": ["A"], "goal": "AGENTA-work"}]
rb = mkrun("leg_b", G_B)
answer(rb, G_B, "A")
pb, err_b = drive(rb)
leg("b", err_b is None, "runner terminated", err_b)
if err_b is None:
    leg("b", exit_reason(rb) == "held at B",
        "the run ends held at B", exit_reason(rb))
    leg("b", rec_status(rb, "A") == "done" and rec_status(rb, "agentA") == "done",
        "answered A committed and its descendant ran",
        (rec_status(rb, "A"), rec_status(rb, "agentA")))
    leg("b", rec_status(rb, "B") in (None, "pending")
        and not evs(rb, "gate.released", "B"),
        "unanswered B stays held", rec_status(rb, "B"))

# ---- (c) answer both before quiescence: declaration order within class -----
G_C = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
       {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
       {"id": "agentA", "type": "agent", "after": ["A"], "goal": "AGENTA-work"},
       {"id": "agentB", "type": "agent", "after": ["B"], "goal": "AGENTB-work"}]
rc = mkrun("leg_c", G_C)
answer(rc, G_C, "A")
answer(rc, G_C, "B")
pc, err_c = drive(rc)
leg("c", err_c is None, "runner terminated", err_c)
if err_c is None:
    rel = [e.get("node") for e in evs(rc, "gate.released")]
    leg("c", rel == ["A", "B"],
        "both answered holds commit in declaration order", rel)
    leg("c", exit_reason(rc) == "done",
        "the run closes done once both descendants ran", exit_reason(rc))
    leg("c", rec_status(rc, "agentA") == "done"
        and rec_status(rc, "agentB") == "done",
        "both descendants ran",
        (rec_status(rc, "agentA"), rec_status(rc, "agentB")))

# ---- (d) spin guard: unconsumable answered gate exits with the verdict -----
G_D = [{"id": "X", "type": "agent", "goal": "CRASHME boom"},
       {"id": "G", "type": "gate", "after": ["X"],
        "requires": {"X": ["result"]}, "question": "G?", "options": ["go"]}]
rd = mkrun("leg_d", G_D)
answer(rd, G_D, "G")
pd, err_d = drive(rd)
leg("d", err_d is None, "runner terminated (spin guard bounded the handoff)", err_d)
if err_d is None:
    bounded = evs(rd, "terminal_handoff.bounded")
    rx = exit_reason(rd)
    leg("d", rx and rx != "done",
        "exits with the terminal verdict instead of looping", rx)
    leg("d", len(bounded) == 1,
        "exactly one typed terminal_handoff.bounded event", len(bounded))
    if bounded:
        b = bounded[0]
        leg("d", "G" in (b.get("gates") or []),
            "the typed event names the answered-but-unconsumed gate(s)", b)
        resumed = sum(1 for e in events(rd) if e.get("event") == "run.resumed"
                      and e.get("reason") == "terminal_handoff")
        leg("d", resumed == 1 and b.get("resumes") == 1,
            "one confirmation resume before the bounded exit", (resumed, b))
    leg("d", rec_status(rd, "G") in (None, "pending"),
        "the unconsumable gate stayed pending (never committed)", rec_status(rd, "G"))
    leg("d", not evs(rd, "gate.released", "G"),
        "no gate.released for the unconsumable gate")

# ---- B1: declaration order for actionable gates (order-check twin) --------
rname_o = "leg_b1_order_check"
run_o = runs / f"20990101-140000-{rname_o}"
G_B1O = [
    {"id": "W", "type": "gate",
     "wait": {"until_argv": ["/usr/bin/test", "!", "-e",
                             str(run_o / "nodes" / "B.json")],
              "timeout_s": 5, "every_s": 1}},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
    {"id": "C", "type": "agent", "after": ["B"], "goal": "AGENTC-work"},
    {"id": "D", "type": "agent", "after": ["W"], "goal": "AGENTD-work"},
]
ro = mkrun(rname_o, G_B1O)
answer(ro, G_B1O, "B")
po, err_o = drive(ro)
leg("b1-order-check", err_o is None, "runner terminated", err_o)
if err_o is None:
    names_o = [f"{e.get('event')}:{e.get('node', '')}" for e in events(ro)]
    def _pos(nm):
        return names_o.index(nm) if nm in names_o else -1
    ipw, irw, irb = _pos("gate.parked:W"), _pos("gate.released:W"), _pos("gate.released:B")
    leg("b1-order-check", exit_reason(ro) == "done"
        and rec_status(ro, "W") == "done" and rec_status(ro, "D") == "done",
        "the machine check W and its child finish done",
        (exit_reason(ro), rec_status(ro, "W"), rec_status(ro, "D")))
    leg("b1-order-check", 0 <= ipw < irw < irb,
        "W parks/releases before the later answered gate B (main's order)",
        (ipw, irw, irb, names_o[:12]))

# ---- B1: false `when` skip is actionable before later answered gate -------
G_B1S = [
    {"id": "A", "type": "gate", "when": "False", "on_skip": "pass",
     "question": "A?", "options": ["go"]},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
]
rs = mkrun("leg_b1_order_skip", G_B1S)
answer(rs, G_B1S, "B")
ps, err_s = drive(rs)
leg("b1-order-skip", err_s is None, "runner terminated", err_s)
if err_s is None:
    names_s = [f"{e.get('event')}:{e.get('node', '')}" for e in events(rs)]
    isk = names_s.index("gate.skipped:A") if "gate.skipped:A" in names_s else -1
    irb = names_s.index("gate.released:B") if "gate.released:B" in names_s else -1
    leg("b1-order-skip", 0 <= isk < irb,
        "false-when A skips before answered B releases (main's order)",
        (isk, irb, names_s))
    leg("b1-order-skip", exit_reason(rs) == "done",
        "the run closes done", exit_reason(rs))

# ---- B1a: an earlier gate that fails on unmet `requires` keeps main's order --
G_B1R = [
    {"id": "pre", "type": "echo", "output": {"val": 42}},
    {"id": "Z", "type": "gate", "after": ["pre"],
     "requires": {"pre": ["missing"]}, "question": "Z?", "options": ["go"]},
    {"id": "B", "type": "gate", "after": ["pre"], "question": "B?",
     "options": ["go"]},
]
r_rq = mkrun("leg_b1_order_requires", G_B1R)
answer(r_rq, G_B1R, "B")
p_rq, err_rq = drive(r_rq)
leg("b1-order-requires", err_rq is None, "runner terminated", err_rq)
if err_rq is None:
    names_rq = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_rq)]
    ifail = names_rq.index("node.failed:Z") if "node.failed:Z" in names_rq else -1
    irel = names_rq.index("gate.released:B") if "gate.released:B" in names_rq else -1
    leg("b1-order-requires", exit_reason(r_rq) == "blocked by failed Z"
        and rec_status(r_rq, "Z") == "failed",
        "unmet-requires Z fails typed in declaration order", exit_reason(r_rq))
    leg("b1-order-requires", 0 <= ifail < irel,
        "node.failed:Z commits before the later answered gate B (main's order)",
        (ifail, irel, names_rq[:12]))

# ---- B1b: a timed hold with unelapsed dwell is not an actionable gate ------
G_B1T = [
    {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
]
r_tu = mkrun("leg_b1_tie_unripe", G_B1T)
p_tu, err_tu = drive(r_tu)
leg("b1b-tie-unripe", err_tu is None, "runner terminated", err_tu)
if err_tu is None:
    names_tu = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_tu)]
    leg("b1b-tie-unripe", exit_reason(r_tu) == "held at Z"
        and rec_status(r_tu, "A") in (None, "pending"),
        "plain Z declared first parks; fresh timed A stays pending (main's order)",
        (exit_reason(r_tu), rec_status(r_tu, "A")))
    leg("b1b-tie-unripe",
        names_tu.count("gate.held:Z") == 1 and names_tu.count("gate.held:A") == 1
        and 0 <= _idx(names_tu, "gate.held:Z") < _idx(names_tu, "gate.held:A")
        and not any(nm.endswith(":A") for nm in names_tu
                    if nm.startswith("gate.") and not nm.startswith("gate.held:")),
        "R-ASZFY-5: each ready hold announced once on first pick; Z parks, A never acts",
        (names_tu,))

# ---- B1c: an aged timed hold without default_option never jumps a plain hold
G_B1C = [
    {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1},
]
r_anc = mkrun("leg_b1c_aged_no_default", G_B1C)
_byid_c = {n["id"]: n for n in G_B1C}
_face_c = wfcommon.held_face(wfcommon.efp(_byid_c, _byid_c["A"]), time.time() - 20)
(r_anc / "gates" / "A.held.json").write_text(json.dumps(_face_c))
p_anc, err_anc = drive(r_anc, timeout=10)
leg("b1c-aged-no-default", err_anc is None, "runner terminated", err_anc)
if err_anc is None:
    names_anc = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_anc)]
    leg("b1c-aged-no-default", exit_reason(r_anc) == "held at Z"
        and rec_status(r_anc, "A") in (None, "pending")
        and len(evs(r_anc, "gate.held", "Z")) == 1,
        "plain Z parks and the run exits held at Z; aged timed A never jumps it",
        (exit_reason(r_anc), rec_status(r_anc, "A"), names_anc[:12]))
    leg("b1c-aged-no-default",
        names_anc.count("gate.held:Z") == 1 and names_anc.count("gate.held:A") == 1
        and not any(nm.endswith(":A") for nm in names_anc
                    if nm.startswith("gate.") and not nm.startswith("gate.held:")),
        "R-ASZFY-5: each ready hold announced once; the aged hold A never parks/expires",
        names_anc)
    leg("b1c-aged-no-default",
        json.loads((r_anc / "gates" / "A.held.json").read_text()).get("since")
        == _face_c["since"],
        "announcing A keeps its existing held face: the dwell clock is not re-seeded",
        json.loads((r_anc / "gates" / "A.held.json").read_text()).get("since"))
    leg("b1c-aged-no-default",
        sum(1 for e in events(r_anc) if e.get("event") == "run.resumed"
            and e.get("reason") == "terminal_handoff") == 0,
        "no terminal handoff resume for the aged timed hold", names_anc)

G_B1U = [
    {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
]
r_ua = mkrun("leg_b1_order_unripe_answer", G_B1U)
answer(r_ua, G_B1U, "B")
p_ua, err_ua = drive(r_ua)
leg("b1b-order-unripe-answer", err_ua is None, "runner terminated", err_ua)
if err_ua is None:
    names_ua = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_ua)]
    irelb = names_ua.index("gate.released:B") if "gate.released:B" in names_ua else -1
    iheldz = names_ua.index("gate.held:Z") if "gate.held:Z" in names_ua else -1
    leg("b1b-order-unripe-answer", exit_reason(r_ua) == "held at Z"
        and rec_status(r_ua, "B") == "done"
        and rec_status(r_ua, "A") in (None, "pending"),
        "answered B commits without waiting on fresh timed A",
        (exit_reason(r_ua), rec_status(r_ua, "B"), rec_status(r_ua, "A")))
    leg("b1b-order-unripe-answer",
        0 <= _idx(names_ua, "gate.held:A") < irelb
        and names_ua.count("gate.held:Z") == 1 and names_ua.count("gate.held:A") == 1
        and not any(nm.endswith(":A") for nm in names_ua
                    if nm.startswith("gate.") and not nm.startswith("gate.held:")),
        "both ready holds announced once before B releases; the run still ends held at Z",
        (irelb, iheldz, names_ua[:12]))

# ---- B2: lifecycle stop arriving at the bound is consumed ------------------
G_B2 = [
    {"id": "X", "type": "agent", "goal": "CRASHME boom"},
    {"id": "G", "type": "gate", "after": ["X"], "requires": {"X": ["result"]},
     "question": "G?", "options": ["go"]},
    {"id": "C", "type": "agent", "after": ["G"], "goal": "AGENTC-work"},
]
rstop = mkrun("leg_b2_stop_bound", G_B2)
answer(rstop, G_B2, "G")
pstop, err_stop = hooked_drive(rstop, "stop-bound")
leg("b2-stop-at-bound", err_stop is None, "runner terminated at the bound", err_stop)
if err_stop is None:
    leg("b2-stop-at-bound", exit_reason(rstop) == "stopped",
        "stop delivered at the bound ends the run stopped (no stale failed stamp)",
        (exit_reason(rstop), pstop.stderr[-400:] if pstop else None))
    leg("b2-stop-at-bound", len(evs(rstop, "run.stopped")) == 1
        and not (rstop / "stop.request").exists(),
        "exactly one run.stopped and no stop marker left",
        (len(evs(rstop, "run.stopped")), (rstop / "stop.request").exists()))
    hand_stop = sum(1 for e in events(rstop) if e.get("event") == "run.resumed"
                    and e.get("reason") == "terminal_handoff")
    leg("b2-stop-at-bound", hand_stop == 2,
        "one confirmation resume, then the arriving stop is consumed", hand_stop)
    wr = wait_recovery(rstop)
    leg("b2-stop-at-bound", wr.get("status") == "stopped"
        and wr.get("runner_exit", {}).get("reason") == "stopped",
        "wait recovery reads the stopped run normally",
        {k: wr.get(k) for k in ("status", "terminal", "runner_exit")})

# ---- B3: legal dotted gate ids answered at arrival 9 ----------------------
for _aid, _mode in (("A.held", "dotted-held"), ("A.parked", "dotted-parked")):
    G_DOT = [
        {"id": _aid, "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "G", "type": "gate", "after": [_aid], "question": "G?",
         "options": ["go"]},
        {"id": "C", "type": "agent", "after": [_aid], "goal": "AGENTC-work"},
    ]
    rd_ = mkrun(f"leg_b3_{_mode}", G_DOT)
    answer(rd_, G_DOT, "G")
    pd_, err_d_ = hooked_drive(rd_, _mode)
    leg(f"b3-{_mode}", err_d_ is None, "runner terminated", err_d_)
    if err_d_ is None:
        hand = sum(1 for e in events(rd_) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
        leg(f"b3-{_mode}", exit_reason(rd_) == "done"
            and rec_status(rd_, _aid) == "done" and rec_status(rd_, "C") == "done",
            f"answer to legal gate {_aid} at arrival 9 commits without a second wait",
            (exit_reason(rd_), rec_status(rd_, _aid), rec_status(rd_, "C")))
        leg(f"b3-{_mode}", hand == 2,
            "one confirmation resume plus the late dotted answer delivery resume",
            hand)

# ---- B3 follow-up 1: nested machine answer slot gates/machine/<id>.json ----
G_MF = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
    {"id": "G", "type": "gate", "after": ["A"], "question": "G?", "options": ["go"]},
    {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"},
    {"id": "W", "type": "gate", "after": ["A"],
     "wait": {"wait_s": 1, "timeout_s": 10}},
    {"id": "W.machine", "type": "gate", "after": ["A"], "question": "Wm?",
     "options": ["go"]},
]
rmf = mkrun("leg_b3_machine_fallback", G_MF)
answer(rmf, G_MF, "G")
pmf, err_mf = hooked_drive(rmf, "machine-fallback")
leg("b3-machine-fallback", err_mf is None, "runner terminated", err_mf)
if err_mf is None:
    nested = rmf / "gates" / "machine" / "W.json"
    hand_mf = sum(1 for e in events(rmf) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("b3-machine-fallback", nested.exists()
        and exit_reason(rmf) == "done"
        and rec_status(rmf, "A") == "done" and rec_status(rmf, "W") == "done"
        and rec_status(rmf, "W.machine") == "done",
        "nested gates/machine/W.json answer is in the signature; run completes",
        (nested.exists(), exit_reason(rmf),
         (rec_status(rmf, "A"), rec_status(rmf, "W"),
          rec_status(rmf, "W.machine"))))
    leg("b3-machine-fallback", hand_mf == 3,
        "one confirmation resume plus the machine answer and sibling deliveries",
        hand_mf)

# ---- B3 regression: read mirrors never reset the signature ----------------
G_MIR = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
    {"id": "G", "type": "gate", "after": ["A"], "question": "G?", "options": ["go"]},
    {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"},
    {"id": "W", "type": "gate", "after": ["A"],
     "wait": {"wait_s": 1, "timeout_s": 10}},
]
rmir = mkrun("leg_b3_mirror_only", G_MIR)
answer(rmir, G_MIR, "G")
pmir, err_mir = hooked_drive(rmir, "mirror-only", timeout=25)
leg("b3-mirror-only", err_mir is None, "runner reached the bounded exit", err_mir)
if err_mir is None:
    bmir = evs(rmir, "terminal_handoff.bounded")
    hand_mir = sum(1 for e in events(rmir) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
    leg("b3-mirror-only", exit_reason(rmir) == "held at A" and hand_mir == 1
        and len(bmir) == 1 and bmir[0].get("gates") == ["G"],
        "mirror churn buys no resume: one confirmation resume, one event names G",
        (exit_reason(rmir), hand_mir, bmir))

# ---- B3a: an aliased held mirror never resets the handoff progress ---------
# Legal gates A and A.held coexist: gates/A.held.json is A's real watchdog
# mirror AND A.held's nominal answer slot. The fixture alternates transport
# outcomes at the synchronous park notification so the mirror bytes churn;
# no answer commits and no node record changes. The bound must hold at 8.
G_WO = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
    {"id": "G", "type": "gate", "after": ["A"], "question": "G?",
     "options": ["go"]},
    {"id": "W", "type": "gate", "after": ["A"],
     "wait": {"wait_s": 1, "timeout_s": 10}},
    {"id": "A.held", "type": "gate", "after": ["A"], "question": "H?",
     "options": ["go"]},
]
r_wo = mkrun("leg_b3a_watch_overlap", G_WO)
answer(r_wo, G_WO, "G")
p_wo, err_wo = hooked_drive(r_wo, "watch-overlap", timeout=14)
leg("b3a-watch-overlap", err_wo is None,
    "runner reached the bounded exit (mirror churn never resets the signature)",
    err_wo)
if err_wo is None:
    b_wo = evs(r_wo, "terminal_handoff.bounded")
    hand_wo = sum(1 for e in events(r_wo) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("b3a-watch-overlap",
        (r_wo / "gates" / "A.held.json").exists()
        and rec_status(r_wo, "A") in (None, "pending")
        and rec_status(r_wo, "A.held") in (None, "pending"),
        "the aliased mirror exists and neither legal gate committed",
        ((r_wo / "gates" / "A.held.json").exists(),
         rec_status(r_wo, "A"), rec_status(r_wo, "A.held")))
    leg("b3a-watch-overlap", exit_reason(r_wo) == "held at A"
        and hand_wo == 1 and len(b_wo) == 1 and b_wo[0].get("gates") == ["G"],
        "mirror churn buys no resume: one confirmation resume, one event names G",
        (exit_reason(r_wo), hand_wo, b_wo))

# ---- B4: unchanged earlier hold A announced once across the handoff --------
G_B4 = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
    {"id": "C", "type": "agent", "after": ["B"], "goal": "AGENTC-work"},
    {"id": "pre", "type": "agent", "goal": "PRE-work"},
]
rb4 = mkrun("leg_b4_deferred_one", G_B4)
pb4, err_b4 = hooked_drive(rb4, "deferred-one")
leg("b4-deferred-one", err_b4 is None, "runner terminated", err_b4)
if err_b4 is None:
    held_a = evs(rb4, "gate.held", "A")
    hand_b4 = sum(1 for e in events(rb4) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("b4-deferred-one", exit_reason(rb4) == "held at A"
        and rec_status(rb4, "B") == "done" and rec_status(rb4, "C") == "done",
        "B commits and its child runs in the same runner; run ends held at A",
        (exit_reason(rb4), rec_status(rb4, "B"), rec_status(rb4, "C")))
    leg("b4-deferred-one", len(held_a) == 1,
        "the unchanged earlier hold A is announced exactly once (1 gate.held, not 2)",
        len(held_a))
    leg("b4-deferred-one", hand_b4 == 1 and not evs(rb4, "terminal_handoff.bounded"),
        "one quiescent handoff, no bounded event",
        (hand_b4, len(evs(rb4, "terminal_handoff.bounded"))))

# ---- R-ASZFY-5: every ready hold announced on the pass that first picks it -
# The four ann-* shapes of review 251's probe_r4.py. Order is asserted from
# the event log against a sibling's node.started row, never from wall time.
G_ANN_Q = [{"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
           {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
           {"id": "C", "type": "agent", "after": ["B"], "goal": "QSLEEP 3"}]
r_aq = mkrun("leg_ann_quiescent", G_ANN_Q)
answer(r_aq, G_ANN_Q, "B")
_, err_aq = drive(r_aq, timeout=60)
leg("ann-quiescent", err_aq is None, "runner terminated", err_aq)
if err_aq is None:
    names_aq = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_aq)]
    leg("ann-quiescent", exit_reason(r_aq) == "held at Z"
        and rec_status(r_aq, "B") == "done" and rec_status(r_aq, "C") == "done",
        "park order and exit verdict unchanged: B and C finish, run ends held at Z",
        (exit_reason(r_aq), rec_status(r_aq, "B"), rec_status(r_aq, "C")))
    leg("ann-quiescent", names_aq.count("gate.held:Z") == 1
        and 0 <= _idx(names_aq, "gate.held:Z") < _idx(names_aq, "node.started:C"),
        "quiescent Z is announced once on its first pick, before sibling C starts",
        names_aq[:12])

G_ANN_F = [{"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
           {"id": "B", "type": "gate", "when": "False", "on_skip": "pass",
            "question": "B?", "options": ["go"]},
           {"id": "C", "type": "agent", "after": ["B"], "goal": "QSLEEP 3"}]
r_af = mkrun("leg_ann_fwhen", G_ANN_F)
_, err_af = drive(r_af, timeout=60)
leg("ann-fwhen", err_af is None, "runner terminated", err_af)
if err_af is None:
    names_af = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_af)]
    leg("ann-fwhen", exit_reason(r_af) == "held at Z"
        and "gate.skipped:B" in names_af and rec_status(r_af, "B") == "done"
        and rec_status(r_af, "C") == "done",
        "the false-when sibling skips and C runs; the run ends held at Z",
        (exit_reason(r_af), rec_status(r_af, "B"), rec_status(r_af, "C")))
    leg("ann-fwhen", names_af.count("gate.held:Z") == 1
        and 0 <= _idx(names_af, "gate.held:Z") < _idx(names_af, "node.started:C"),
        "quiescent Z is announced once before the skipping sibling's child starts",
        names_af[:12])

G_ANN_T = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"],
            "hold_timeout": 2},
           {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
           {"id": "C", "type": "agent", "after": ["B"], "goal": "QSLEEP 3"}]
r_at = mkrun("leg_ann_timed_nodefault", G_ANN_T)
answer(r_at, G_ANN_T, "B")
_, err_at = drive(r_at, timeout=13)
# A hold_timeout with no default_option keeps holding after expiry: the drive
# cap is expected and the leg reads the event order only.
leg("ann-timed-nodefault", err_at is not None,
    "timed hold with no default stays resident after expiry (drive capped)", err_at)
names_at = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_at)]
leg("ann-timed-nodefault", names_at.count("gate.held:A") == 1
    and 0 <= _idx(names_at, "gate.held:A") < _idx(names_at, "node.started:C"),
    "the timed hold A is announced once on its first pick, before sibling C starts",
    names_at[:12])

G_ANN_L = [{"id": "L", "type": "agent", "goal": "QSLEEP 2"},
           {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
           {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
           {"id": "C", "type": "agent", "after": ["B"], "goal": "QSLEEP 3"}]
r_al = mkrun("leg_ann_live", G_ANN_L)
answer(r_al, G_ANN_L, "B")
_, err_al = drive(r_al, timeout=60)
leg("ann-live", err_al is None, "runner terminated", err_al)
if err_al is None:
    names_al = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_al)]
    leg("ann-live", exit_reason(r_al) == "held at Z"
        and rec_status(r_al, "B") == "done" and rec_status(r_al, "C") == "done",
        "the live control is unchanged: B and C finish, the run ends held at Z",
        (exit_reason(r_al), rec_status(r_al, "B"), rec_status(r_al, "C")))
    leg("ann-live", names_al.count("gate.held:Z") == 1
        and 0 <= _idx(names_al, "gate.held:Z") < _idx(names_al, "node.started:L"),
        "control: on a live pass Z was already announced before sibling L starts",
        names_al[:12])

# ---- B3b: a late answer at the fence is never stranded --------------------
def _late_graph():
    return [
        {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "G", "type": "gate", "after": ["A"], "question": "G?", "options": ["go"]},
        {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"},
    ]


G_LATE = _late_graph()
r_ln = mkrun("leg_b3b_late_nextpoll", G_LATE)
answer(r_ln, G_LATE, "G")
p_ln, err_ln = hooked_drive(r_ln, "late-nextpoll", timeout=30)
leg("b3b-late-nextpoll", err_ln is None, "runner terminated", err_ln)
if err_ln is None:
    leg("b3b-late-nextpoll", (r_ln.parent.parent / "inject.json").exists(),
        "the late UI receipt landed just after a fence read that found nothing new",
        (r_ln.parent.parent / "inject.json").exists())
    leg("b3b-late-nextpoll", exit_reason(r_ln) == "done"
        and rec_status(r_ln, "A") == "done" and rec_status(r_ln, "C") == "done",
        "the next poll picked A up and consumed it; the run closes done",
        (exit_reason(r_ln), rec_status(r_ln, "A"), rec_status(r_ln, "C")))

# ---- B3b: a late answer at the last poll. The tool writer's door call runs
# from THIS process — outside the runner's process ancestry (production: the
# gateway) — so the successor it spawns is not the runner's descendant and
# cannot die in the runner's exit orphan sweep.
G_LATE2 = _late_graph()
r_ll = mkrun("leg_b3b_tool_lastpoll", G_LATE2)
answer(r_ll, G_LATE2, "G")
_script_ll = home / "hooked_driver_aszfy.py"
if not _script_ll.exists():
    _script_ll.write_text(DRIVER_SRC)
p_ll = subprocess.Popen(
    [sys.executable, str(_script_ll), str(BUILD), str(r_ll), "tool-lastpoll"],
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
_trig_ll = r_ll.parent.parent / "lastpoll.trigger"
_dl_ll = time.monotonic() + 40
while time.monotonic() < _dl_ll and not _trig_ll.exists() and p_ll.poll() is None:
    time.sleep(0.02)
leg("b3b-tool-lastpoll", _trig_ll.exists(),
    "the trigger fired after the last poll of the exit fence", _trig_ll.exists())
if _trig_ll.exists():
    os.environ.update({k: ENV[k] for k in
                       ("HERMES_HOME", "WF_RUNS_ROOT", "WF_ARGV_STABLE_ROOTS",
                        "WORKFLOW_CHILD_MANAGED", "WORKFLOW_SPAWN_SPACING_S",
                        "WF_PARK_WATCHDOG", "FAKE_LOG", "FAKE_PROMPT_LOG")})
    res_ll = door.act_release({"run_id": r_ll.name, "gate_id": "A", "answer": "go"})
    leg("b3b-tool-lastpoll", res_ll.get("ok") and res_ll.get("auto_resumed"),
        "the tool act_release from outside the runner respawned a successor",
        {k: res_ll.get(k) for k in ("ok", "auto_resumed", "resume_mode", "error")})
    _dl_done = time.monotonic() + 40
    while time.monotonic() < _dl_done:
        if (exit_reason(r_ll) == "done" and rec_status(r_ll, "A") == "done"
                and rec_status(r_ll, "C") == "done"):
            break
        time.sleep(0.1)
    leg("b3b-tool-lastpoll", exit_reason(r_ll) == "done"
        and rec_status(r_ll, "A") == "done" and rec_status(r_ll, "G") == "done"
        and rec_status(r_ll, "C") == "done",
        "the door-spawned successor consumed the late receipt; the run closes done",
        (exit_reason(r_ll), rec_status(r_ll, "A"), rec_status(r_ll, "G"),
         rec_status(r_ll, "C")))
try:
    p_ll.wait(timeout=20)
except subprocess.TimeoutExpired:
    p_ll.kill()

# ---- B3b: the UI writer never respawns. Its backstop is the watchdog's
# dead-runner candidate: the read model says interrupted + candidate, and the
# watchdog bridge's respawn consumes the receipt.
G_LATE3 = _late_graph()
r_ul = mkrun("leg_b3b_ui_lastpoll", G_LATE3)
answer(r_ul, G_LATE3, "G")
p_ul, err_ul = hooked_drive(r_ul, "ui-lastpoll", timeout=30)
leg("b3b-ui-lastpoll", err_ul is None, "runner terminated", err_ul)
if err_ul is None:
    _ul_inj = {}
    _ul_ip = r_ul.parent.parent / "inject.json"
    if _ul_ip.exists():
        _ul_inj = json.loads(_ul_ip.read_text())
    leg("b3b-ui-lastpoll", _ul_inj.get("at") == "after_last_poll"
        and _ul_inj.get("ui", {}).get("ok") and exit_reason(r_ul) == "held at A"
        and rec_status(r_ul, "A") in (None, "pending"),
        "the UI writer (never respawns) wrote the receipt; the runner exits held at A",
        (_ul_inj, exit_reason(r_ul), rec_status(r_ul, "A")))
    st_ul = wfcommon.run_state(r_ul, telemetry=False)
    leg("b3b-ui-lastpoll", st_ul.get("status") == "interrupted"
        and wfcommon.dead_runner_candidate(st_ul),
        "the read model calls the dead runner an interrupted candidate (watchdog backstop)",
        {k: st_ul.get(k) for k in ("status", "runner_exit")})
    if wfcommon.dead_runner_candidate(st_ul):
        door._respawn_runner(r_ul)   # what runner_watchdog.tick does for a candidate
        _dl_ul = time.monotonic() + 30
        while time.monotonic() < _dl_ul:
            if (exit_reason(r_ul) == "done" and rec_status(r_ul, "A") == "done"
                    and rec_status(r_ul, "C") == "done"):
                break
            time.sleep(0.1)
        leg("b3b-ui-lastpoll", exit_reason(r_ul) == "done"
            and rec_status(r_ul, "A") == "done" and rec_status(r_ul, "C") == "done",
            "the watchdog respawn consumes the UI receipt; the run closes done",
            (exit_reason(r_ul), rec_status(r_ul, "A"), rec_status(r_ul, "C")))

# ---- B3b negative control: settled answers never extend the handoff ------
G_SET = ([{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
          {"id": "G", "type": "gate", "after": ["A"], "question": "G?", "options": ["go"]},
          {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"}]
         + [{"id": f"Z{i}", "type": "gate", "question": f"Z{i}?", "options": ["go"]}
            for i in range(10)])
r_set = mkrun("leg_b3b_settled_answers", G_SET)
_byid_set = {n["id"]: n for n in G_SET}
for i in range(10):
    wf.save_node(r_set, _byid_set[f"Z{i}"], _byid_set,
                 {"status": "done", "output": {"answer": "go"}})
answer(r_set, G_SET, "G")
p_set, err_set = hooked_drive(r_set, "settled-answers", timeout=20)
leg("b3b-settled-answers", err_set is None, "runner terminated", err_set)
if err_set is None:
    hand_set = sum(1 for e in events(r_set) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
    b_set = evs(r_set, "terminal_handoff.bounded")
    leg("b3b-settled-answers", exit_reason(r_set) == "held at A" and hand_set <= 1
        and len(b_set) == 1 and b_set[0].get("gates") == ["G"],
        "answers to already-done gates extend nothing: at most one confirmation resume",
        (exit_reason(r_set), hand_set, b_set))

# ---- Follow-up 2: main's `type == gate` filter in the handoff action set ---
# A receipt-shaped gates/X.json on an AGENT node is not an action: main refuses
# it (its terminal_action_pending filters on type == gate), so no resume and no
# terminal_handoff.bounded event may be produced for it.
G_NG = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "X", "type": "agent", "after": ["A"], "goal": "AGENTX-work"}]
r_ng = mkrun("leg_nongate_receipt", G_NG)
_bm_ng = {n["id"]: n for n in G_NG}
(r_ng / "gates" / "X.json").write_text(json.dumps(
    {"answer": "go", "_def": wfcommon.efp(_bm_ng, _bm_ng["X"]),
     "fp_rule_version": wfcommon.FP_RULE_VERSION}))
assert wfcommon.gate_answer_valid(r_ng, _bm_ng["X"], _bm_ng) is not None
_, err_ng = drive(r_ng, timeout=40)
leg("nongate-receipt", err_ng is None, "runner terminated", err_ng)
if err_ng is None:
    hand_ng = sum(1 for e in events(r_ng) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("nongate-receipt", exit_reason(r_ng) == "held at A" and hand_ng == 0
        and not evs(r_ng, "terminal_handoff.bounded"),
        "a receipt-shaped answer on an agent node buys no resume and no bounded event",
        (exit_reason(r_ng), hand_ng, evs(r_ng, "terminal_handoff.bounded")))

# ---- Follow-up 1: legs for the guards that survived their own deletion -----
# M10: the answered-first preference in the deferred pick. A1/A2 unanswered
# are deferred ahead of the answered B; B (answered) must be consumed and its
# child run before the first unanswered hold parks.
G_M10 = [{"id": "A1", "type": "gate", "question": "A1?", "options": ["go"]},
         {"id": "A2", "type": "gate", "question": "A2?", "options": ["go"]},
         {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
         {"id": "C", "type": "agent", "after": ["B"], "goal": "AGENTC-work"},
         {"id": "pre", "type": "agent", "goal": "QSLEEP 2"}]
r_m10 = mkrun("leg_m10_answered_first", G_M10)
_, err_m10 = hooked_drive(r_m10, "two-unanswered-then-answered", timeout=45)
leg("m10-answered-first", err_m10 is None, "runner terminated", err_m10)
if err_m10 is None:
    hand_m10 = sum(1 for e in events(r_m10) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
    leg("m10-answered-first", exit_reason(r_m10) == "held at A1"
        and rec_status(r_m10, "B") == "done" and rec_status(r_m10, "C") == "done"
        and hand_m10 == 0,
        "the answered deferred hold B commits and C runs before A1 parks",
        (exit_reason(r_m10), rec_status(r_m10, "B"), rec_status(r_m10, "C"),
         hand_m10))
    leg("m10-answered-first",
        [len(evs(r_m10, "gate.held", g)) for g in ("A1", "A2", "B")] == [1, 1, 1],
        "each of A1, A2 and B is announced exactly once",
        (len(evs(r_m10, "gate.held", "A1")), len(evs(r_m10, "gate.held", "A2")),
         len(evs(r_m10, "gate.held", "B"))))

# M11: the `_dh_answered is not None` conjunct. A ready non-deferred sibling
# gate W (a check gate) is pick-actionable without the operator, so the
# re-entry must NOT park the deferred hold A over it: B releases, W parks and
# succeeds, D runs.
r_m11 = runs / "20990101-140000-leg_m11_actionable_sibling"
G_M11 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
         {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
         {"id": "pre", "type": "agent", "goal": "AGENTPRE-work"},
         {"id": "W", "type": "gate", "after": ["pre"],
          "wait": {"until_argv": ["/usr/bin/test", "-e", str(r_m11 / "nodes" / "B.json")],
                   "timeout_s": 5, "every_s": 1}},
         {"id": "D", "type": "agent", "after": ["W"], "goal": "AGENTD-work"}]
r_m11 = mkrun("leg_m11_actionable_sibling", G_M11)
_, err_m11 = hooked_drive(r_m11, "reentry-actionable-sibling", timeout=45)
leg("m11-actionable-sibling", err_m11 is None, "runner terminated", err_m11)
if err_m11 is None:
    hand_m11 = sum(1 for e in events(r_m11) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
    leg("m11-actionable-sibling", exit_reason(r_m11) == "held at A"
        and rec_status(r_m11, "B") == "done" and rec_status(r_m11, "W") == "done"
        and rec_status(r_m11, "D") == "done" and hand_m11 == 0,
        "the sibling W parks and succeeds, D runs, only then A parks",
        (exit_reason(r_m11), rec_status(r_m11, "B"), rec_status(r_m11, "W"),
         rec_status(r_m11, "D"), hand_m11))

# M12: `_gate_announced.clear()` on reload. A reload inside the hold park is a
# new park generation: the hold re-announces exactly once (2 gate.held rows).
G_M12 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"],
          "hold_timeout": 1, "default_option": "go"}]
r_m12 = mkrun("leg_m12_reload_reannounce", G_M12)
_, err_m12 = hooked_drive(r_m12, "b4-reload-wipes-phase", timeout=40)
leg("m12-reload-reannounce", err_m12 is None, "runner terminated", err_m12)
if err_m12 is None:
    leg("m12-reload-reannounce", exit_reason(r_m12) == "done"
        and len(evs(r_m12, "gate.held", "A")) == 2
        and len(evs(r_m12, "graph.reloaded")) == 1,
        "the reload opens a new park generation: A re-announces exactly once",
        (exit_reason(r_m12), len(evs(r_m12, "gate.held", "A")),
         len(evs(r_m12, "graph.reloaded"))))

# M5: the post-loop yield guard. Another process holds the run's flock at the
# exit fence: the runner must yield without stamping a stale `held at A`.
G_M5 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"}]
r_m5 = mkrun("leg_m5_yield_guard", G_M5)
_, err_m5 = hooked_drive(r_m5, "yield-guard", timeout=30)
leg("m5-yield-guard", err_m5 is None, "runner terminated", err_m5)
if err_m5 is None:
    _inj_m5 = json.loads((r_m5.parent.parent / "inject.json").read_text())
    _stamped_m5 = exit_reason(r_m5)
    _dl_m5 = time.monotonic() + 6
    while (time.monotonic() < _dl_m5
           and not (r_m5.parent.parent / "holder.done").exists()):
        time.sleep(0.1)
    leg("m5-yield-guard", _inj_m5.get("holder") is True,
        "another process held the flock at the last poll", _inj_m5)
    leg("m5-yield-guard", _stamped_m5 is None,
        "the runner yielded to the flock holder and stamped no stale verdict",
        _stamped_m5)

# M6: the bounded-event dedup. Ten reload-driven exits with the same offered
# answered gate log ONE terminal_handoff.bounded event, not ten.
G_LATE6 = _late_graph()
r_m6 = mkrun("leg_m6_bounded_dedup", G_LATE6)
answer(r_m6, G_LATE6, "G")
_, err_m6 = hooked_drive(r_m6, "graph-progress", timeout=60)
leg("m6-bounded-dedup", err_m6 is None, "runner terminated", err_m6)
if err_m6 is None:
    b_m6 = evs(r_m6, "terminal_handoff.bounded")
    leg("m6-bounded-dedup", exit_reason(r_m6) == "done"
        and rec_status(r_m6, "A") == "done" and rec_status(r_m6, "C") == "done"
        and len(evs(r_m6, "graph.reloaded")) == 10,
        "the reload chain runs to done: A and C finish",
        (exit_reason(r_m6), rec_status(r_m6, "A"), rec_status(r_m6, "C"),
         len(evs(r_m6, "graph.reloaded"))))
    leg("m6-bounded-dedup", len(b_m6) == 1 and b_m6[0].get("gates") == ["G"],
        "ten exits with the same offered gate log ONE terminal_handoff.bounded",
        b_m6)

# M4: the marker's stat identity. A retained restart.request (unlink refused,
# reload refused) is rewritten as a NEW instance: the fence must resume for it.
G_M4 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "C", "type": "agent", "after": ["A"], "goal": "AGENTC-work"}]
r_msi = mkrun("leg_m4_marker_new_instance", G_M4)
_, err_msi = hooked_drive(r_msi, "marker-second-instance", timeout=40)
leg("m4-marker-new-instance", err_msi is None, "runner terminated", err_msi)
if err_msi is None:
    hand_msi = sum(1 for e in events(r_msi) if e.get("event") == "run.resumed"
                   and e.get("reason") == "terminal_handoff")
    leg("m4-marker-new-instance", exit_reason(r_msi) == "held at A"
        and hand_msi == 2 and len(evs(r_msi, "graph.reloaded")) == 1
        and not (r_msi / "restart.request").exists(),
        "the rewritten retained marker is a new instance: one resume each, reload consumed",
        (exit_reason(r_msi), hand_msi, len(evs(r_msi, "graph.reloaded")),
         (r_msi / "restart.request").exists()))

# M3: the receipt digest in the gate identity. A receipt written under an
# amended graph is a new instance for the same gate id; the fence resumes on
# it and the amended branch (G, C) commits.
G_M3 = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
        {"id": "G", "type": "gate", "after": ["A"], "question": "G?",
         "options": ["go"]},
        {"id": "C", "type": "agent", "after": ["G"], "goal": "AGENTC-work"}]
r_m3 = mkrun("leg_m3_receipt_digest", G_M3)
answer(r_m3, G_M3, "G")
_, err_m3 = hooked_drive(r_m3, "reload-inloop-fresh-receipt", timeout=45)
leg("m3-receipt-digest", err_m3 is None, "runner terminated", err_m3)
if err_m3 is None:
    hand_m3 = sum(1 for e in events(r_m3) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("m3-receipt-digest", exit_reason(r_m3) == "held at A"
        and rec_status(r_m3, "G") == "done" and rec_status(r_m3, "C") == "done"
        and hand_m3 == 2 and len(evs(r_m3, "graph.reloaded")) == 1,
        "the fresh receipt under the amended definition is a new gate instance",
        (exit_reason(r_m3), rec_status(r_m3, "G"), rec_status(r_m3, "C"),
         hand_m3, len(evs(r_m3, "graph.reloaded"))))

# ---- CI legO: a retirement inside the re-entry receipt window re-passes ---
SIB = [{"id": "H", "type": "gate", "question": "hold? answer go", "options": ["go"]},
       {"id": "L", "type": "agent", "goal": "L-work SLEEP 1"},
       {"id": "W", "type": "gate", "after": ["L"], "wait": {"wait_s": 1}},
       {"id": "post", "type": "agent", "after": ["W"], "goal": "POST-work"},
       {"id": "ship", "type": "agent", "after": ["H"], "goal": "SHIP-work"}]
for _mode in ("legO-common", "legO-extra"):
    r_lo = mkrun(f"leg_{_mode.replace('-', '_')}", [dict(n) for n in SIB])
    p_lo, err_lo = hooked_drive(r_lo, _mode, timeout=40)
    leg(f"c-{_mode}", err_lo is None, "runner terminated", err_lo)
    if err_lo is None:
        names_lo = [f"{e.get('event')}:{e.get('node', '')}" for e in events(r_lo)]
        w_park = evs(r_lo, "gate.parked", "W")
        w_rel = [e for e in evs(r_lo, "gate.released", "W") if e.get("by") == "timer"]
        post_start = evs(r_lo, "node.started", "post")
        w_tout = evs(r_lo, "gate.wait_timeout", "W")
        leg(f"c-{_mode}", exit_reason(r_lo) == "held at H" and bool(w_park)
            and bool(w_rel) and bool(post_start) and not w_tout
            and rec_status(r_lo, "post") == "done",
            "the stale sample is re-passed: W parks, post finishes before held at H",
            (exit_reason(r_lo), names_lo[:20], rec_status(r_lo, "post")))

if fails:
    print(f"FAILS {len(fails)}")
    raise SystemExit(1)
print("ALL PASS")
