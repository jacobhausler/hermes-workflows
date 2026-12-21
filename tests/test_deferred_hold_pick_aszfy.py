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
  (e) B1a: an earlier gate whose unmet `requires` can fail immediately is
      actionable in declaration order, before a later answered gate.
  (f) B1b: a fresh timeout/default hold is not ripe and must not jump ahead
      of the first-declared unanswered hold or delay a later valid answer.
  (g) B3a: a park/watch mirror that aliases a legal dotted gate id
      (`gates/A.held.json` for A declared alongside gate `A.held`) is not an
      answer receipt and cannot reset the terminal-handoff cap.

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
import importlib.util, json, os, sys, threading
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
node_map = {n["id"]: n for n in load(RUN / "graph.json")["nodes"]}


def log(run, ev, **kv):
    live_log(run, ev, **kv)
    if MODE == "deferred-one" and ev == "gate.held" and kv.get("node") == "B":
        latch.set()


def worker(run, meta, byid, node, *a, **kw):
    if MODE == "deferred-one" and node["id"] == "pre":
        assert latch.wait(6), "pre never saw gate.held B"
    return live_worker(run, meta, byid, node, *a, **kw)


def unlock(run):
    global n_fence
    i = n_fence
    n_fence += 1
    if MODE == "stop-bound" and i == 8:
        res = door.act_stop({"run_id": run.name})
        put(RUN.parent.parent / "stop-reply.json", res)
        assert res.get("ok") and (run / "stop.request").exists(), res
    if MODE in ("dotted-held", "dotted-parked") and i == 8:
        reply("A.held" if MODE == "dotted-held" else "A.parked")
    if MODE == "machine-fallback":
        if i == 8:
            got = wf._write_gate_machine_answer(
                run, node_map["W"], node_map,
                {"answer": "timer", "kind": "timer"}, kind="timer", routing_face={})
            assert wc.gate_answer_valid(run, node_map["W"], node_map) == got
        if i == 9:
            reply("A")
            reply("W.machine")
    if MODE == "deferred-one" and i == 0:
        reply("B")
    if MODE == "mirror-only" and i < 12:
        put(run / "gates" / "ghost.held.json", {"since": i})
        put(run / "gates" / "W.parked.json", {"kind": "timer", "started": i})
    return live_unlock(run)


wf.log = log
wf.run_agent_node = worker
wf._release_terminal_lock = unlock
if MODE == "watch-overlap":
    os.environ["WF_PARK_WATCHDOG"] = "1"
    old_notify = wf.notify
    outcomes = []

    def wake_with_jitter(run, event, *a, **kw):
        if (event == "gate.held" and kw.get("node") == "A"
                and sys._getframe(1).f_code.co_name == "park_gate"):
            outcome = "undelivered" if len(outcomes) % 2 == 0 else None
            outcomes.append(outcome)
            return outcome
        return old_notify(run, event, *a, **kw)

    wf.notify = wake_with_jitter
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
        resumed = ev_names(rd).count("run.resumed")
        leg("d", resumed == b.get("resumes") and b.get("resumes", 0) >= 1,
            "the resume count equals the stated bound", (resumed, b))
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
    leg("b2-stop-at-bound", not evs(rstop, "terminal_handoff.bounded"),
        "the spin cap did not stamp over the arriving stop",
        len(evs(rstop, "terminal_handoff.bounded")))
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
        leg(f"b3-{_mode}", hand >= 9
            and not evs(rd_, "terminal_handoff.bounded"),
            "progressed past the 8-resume cap without a bounded event",
            (hand, len(evs(rd_, "terminal_handoff.bounded"))))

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
    leg("b3-machine-fallback", hand_mf >= 10
        and not evs(rmf, "terminal_handoff.bounded"),
        "the nested machine answer reset the handoff cap",
        (hand_mf, len(evs(rmf, "terminal_handoff.bounded"))))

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
    leg("b3-mirror-only", exit_reason(rmir) == "held at A" and hand_mir == 8
        and len(bmir) == 1 and bmir[0].get("gates") == ["G"],
        "mirror churn does not reset the cap; bound at exactly 8 handoffs, one event names G",
        (exit_reason(rmir), hand_mir, bmir))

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

# ---- B1a: earlier unmet-requires failure is actionable in declaration order -
G_B1A = [
    {"id": "pre", "type": "echo", "output": {"val": 42}},
    {"id": "Z", "type": "gate", "after": ["pre"],
     "requires": {"pre": ["missing"]}, "question": "Z?", "options": ["go"]},
    {"id": "B", "type": "gate", "after": ["pre"], "question": "B?",
     "options": ["go"]},
]
rr = mkrun("leg_b1a_order_requires", G_B1A)
answer(rr, G_B1A, "B")
pr, err_r = drive(rr)
leg("b1a-order-requires", err_r is None, "runner terminated", err_r)
if err_r is None:
    names_r = [f"{e.get('event')}:{e.get('node', '')}" for e in events(rr)]
    ifail = names_r.index("node.failed:Z") if "node.failed:Z" in names_r else -1
    irb = names_r.index("gate.released:B") if "gate.released:B" in names_r else -1
    leg("b1a-order-requires", 0 <= ifail < irb,
        "earlier unmet-requires Z fails before later answered B releases",
        (ifail, irb, names_r[:12]))
    leg("b1a-order-requires", rec_status(rr, "Z") == "failed"
        and rec_status(rr, "B") == "done" and exit_reason(rr) == "blocked by failed Z",
        "Z commits its typed precondition failure and B still commits",
        (rec_status(rr, "Z"), rec_status(rr, "B"), exit_reason(rr)))

# ---- B1b: a fresh timeout/default hold does not jump the first park --------
G_B1B = [
    {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
]
rt = mkrun("leg_b1b_tie_unripe", G_B1B)
pt, err_t = drive(rt)
leg("b1b-tie-unripe", err_t is None, "runner terminated", err_t)
if err_t is None:
    leg("b1b-tie-unripe", exit_reason(rt) == "held at Z"
        and len(evs(rt, "gate.held", "Z")) == 1
        and not evs(rt, "gate.held", "A")
        and not evs(rt, "gate.auto_released", "A"),
        "plain Z declared first parks first; fresh timed A stays pending",
        (exit_reason(rt), ev_names(rt)))

G_B1B2 = [
    {"id": "Z", "type": "gate", "question": "Z?", "options": ["go"]},
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
]
ru = mkrun("leg_b1b_order_unripe_answer", G_B1B2)
answer(ru, G_B1B2, "B")
pu, err_u = drive(ru)
leg("b1b-order-unripe-answer", err_u is None, "runner terminated", err_u)
if err_u is None:
    names_u = [f"{e.get('event')}:{e.get('node', '')}" for e in events(ru)]
    irb = names_u.index("gate.released:B") if "gate.released:B" in names_u else -1
    ihz = names_u.index("gate.held:Z") if "gate.held:Z" in names_u else -1
    leg("b1b-order-unripe-answer", 0 <= irb < ihz
        and not evs(ru, "gate.held", "A"),
        "valid B answer commits before Z parks; unripe A never preempts",
        (irb, ihz, names_u[:12]))
    leg("b1b-order-unripe-answer", exit_reason(ru) == "held at Z"
        and rec_status(ru, "B") == "done",
        "run ends held at Z after B commits", (exit_reason(ru), rec_status(ru, "B")))

G_B1B3 = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
]
rw2 = mkrun("leg_b1b_order_unripe_first", G_B1B3)
answer(rw2, G_B1B3, "B")
pw2, err_w2 = drive(rw2)
leg("b1b-order-unripe-first", err_w2 is None, "runner terminated", err_w2)
if err_w2 is None:
    names_w2 = [f"{e.get('event')}:{e.get('node', '')}" for e in events(rw2)]
    irb3 = names_w2.index("gate.released:B") if "gate.released:B" in names_w2 else -1
    iha = names_w2.index("gate.held:A") if "gate.held:A" in names_w2 else -1
    leg("b1b-order-unripe-first", 0 <= irb3 < iha,
        "fresh timed/default A declared first does not delay later valid answer B",
        (irb3, iha, names_w2[:12]))
    leg("b1b-order-unripe-first", exit_reason(rw2) == "done"
        and rec_status(rw2, "B") == "done" and rec_status(rw2, "A") == "done",
        "B commits, then A's own dwell matures and auto-releases to done",
        (exit_reason(rw2), rec_status(rw2, "B"), rec_status(rw2, "A")))

# An already-aged timed/default hold is ripe and legitimately leads.
G_B1R = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
    {"id": "B", "type": "gate", "question": "B?", "options": ["go"]},
]
rv = mkrun("leg_b1b_order_ripe", G_B1R)
answer(rv, G_B1R, "B")
_byid_v = {n["id"]: n for n in G_B1R}
(rv / "gates" / "A.held.json").write_text(json.dumps(
    wfcommon.held_face(wfcommon.efp(_byid_v, _byid_v["A"]), time.time() - 30)))
pv, err_v = drive(rv)
leg("b1b-order-ripe", err_v is None, "runner terminated", err_v)
if err_v is None:
    names_v = [f"{e.get('event')}:{e.get('node', '')}" for e in events(rv)]
    ira = names_v.index("gate.auto_released:A") if "gate.auto_released:A" in names_v else -1
    irb2 = names_v.index("gate.released:B") if "gate.released:B" in names_v else -1
    leg("b1b-order-ripe", 0 <= ira < irb2 and exit_reason(rv) == "done",
        "aged timed/default A auto-releases ahead of later answered B",
        (ira, irb2, names_v[:12]))

# ---- B3a: mirror aliasing a legal dotted gate id cannot reset the cap ------
G_B3A = [
    {"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
    {"id": "G", "type": "gate", "after": ["A"], "question": "G?",
     "options": ["go"]},
    {"id": "W", "type": "gate", "after": ["A"],
     "wait": {"wait_s": 1, "timeout_s": 10}},
    {"id": "A.held", "type": "gate", "after": ["A"], "question": "Ah?",
     "options": ["go"]},
]
rwo = mkrun("leg_b3a_watch_overlap", G_B3A)
answer(rwo, G_B3A, "G")
pwo, err_wo = hooked_drive(rwo, "watch-overlap", timeout=25)
leg("b3a-watch-overlap", err_wo is None, "runner reached the bounded exit", err_wo)
if err_wo is None:
    bwo = evs(rwo, "terminal_handoff.bounded")
    hand_wo = sum(1 for e in events(rwo) if e.get("event") == "run.resumed"
                  and e.get("reason") == "terminal_handoff")
    leg("b3a-watch-overlap", exit_reason(rwo) == "held at A" and hand_wo == 8
        and len(bwo) == 1 and bwo[0].get("gates") == ["G"],
        "A's held mirror aliasing gate A.held does not reset the cap; bound at 8 names G",
        (exit_reason(rwo), hand_wo, bwo))

if fails:
    print(f"FAILS {len(fails)}")
    raise SystemExit(1)
print("ALL PASS")
