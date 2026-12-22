#!/usr/bin/env python3
"""est-sy342.11 — a gate.held wake RENDERED after its gate was answered or
after its run went terminal must not read as a live hold.

The incident (run 20990101-000071-fixturexxxxxxxx, gate remit): hold at
18:23:26Z, released at 18:23:50Z, run.done at 19:12:25Z — and the hold wake
still POSTed after all of it, worded "The workflow is HELD at a human gate"
with gate_hold_dwell_s=0. The 2h20m delivery lag itself is owner-session turn
backlog (named on the bead 2026-12-05 20:52Z); what this leg pins is the
renderer's own inference: main worded a hold it never re-checked.

The law pinned here, at the notify render point, from the run's committed
bytes (the same authority the E13 pointers already ride):
  * an efp-VALID answer for the gate under the CURRENT definition
    (`wfcommon.gate_answer_valid` — the door's own release record) means the
    hold is superseded history: drop the wake, one funnel-style audit row
    naming the release time, zero owner turns, verdict "skipped" (a
    suppressed hold is one dispatcher strike at the entry — #561 law, so the
    watchdog shape is unchanged);
  * a committed terminal verdict (a runner_exit.json whose `reason` is
    terminal under wf._terminal_status — est-sy342.144 FU-d folded this arm
    off the bare existence predicate, so a `held at <gate>` park and an
    unparseable record read LIVE, matching the spool fold's
    _exit_reason_terminal mirror — or a run.done/run.failed/run.partial line
    as the newest lifecycle fact in the bounded events tail) means the run
    is gone: same drop, same audit row;
  * every NOT-provable case passes exactly as before — no answer, an answer
    invalidated by an amend (the A->B->A law: a re-hold at a new definition
    is live even with the old answer on disk), a resumed run (run.resumed
    after the lifecycle line), or an unreadable store. Fail-open is the
    coalescer's law: a double wake is harmless, a lost transition is not.

Run: cd tests && python3 test_gate_hold_stale_render_sy342_11.py
"""
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST",
           "API_SERVER_PORT"):
    os.environ.pop(_k, None)
HOME = Path(tempfile.mkdtemp(prefix="wf-stale11-home-"))
os.environ["HERMES_HOME"] = str(HOME)
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
os.environ["WF_RUNS_ROOT"] = str(RUNS)         # the #71 pin
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"
DN = open(os.devnull, "w")

POSTS = []
class Fake:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        POSTS.append({"tid": tid, "text": text})
        return {"outcome": "delivered", "admission_id": "adm-fake-1",
                "status": "queued"}

wf._native_wake = lambda: Fake()

GATE = {"id": "remit", "type": "gate", "question": "Ship the cut?",
        "options": ["ship", "hold"]}
T1_ISO = "2026-12-05T18:23:26+00:00"           # the bead timeline
T2_ISO = "2026-12-05T18:23:50+00:00"
T3_ISO = "2026-12-05T19:12:25+00:00"


def seed(name, nodes, events=None):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "stale-sy342-11", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    if events:
        (r / "events.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in events))
    return r


def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []


def held_face(r, gate, since):
    (r / "gates" / f"{gate['id']}.held.json").write_text(json.dumps(
        {"since": since, "_def": wf.efp({gate["id"]: gate}, gate),
         "fp_rule_version": wf.FP_RULE_VERSION}))


def answer_face(r, gate_def, at_iso):
    byid = {gate_def["id"]: gate_def}
    (r / "gates" / f"{gate_def['id']}.json").write_text(json.dumps(
        {"answer": "ship", "_def": wf.efp(byid, gate_def),
         "fp_rule_version": wf.FP_RULE_VERSION, "at": at_iso}))


def ev(name, **kw):
    return dict(event=name, **kw)


def notify_hold(r, gate_id, gate_def, out=None):
    byid = {gate_id: gate_def}
    key = f"{gate_id}:{wf.efp(byid, gate_def)}"
    with redirect_stdout(out if out is not None else DN):
        return wf.notify(r, "gate.held", key=key, node=gate_id)


# ---- 1. the bead timeline: hold, release, run.done, THEN the render. RED on
# origin/main, where the wake POSTs and still words a live hold.
try:
    r = seed("fixture-takeover", [dict(GATE)],
             events=[ev("run.started", ts=T1_ISO),
                     ev("gate.held", node="remit", ts=T1_ISO),
                     ev("gate.released", node="remit", ts=T2_ISO),
                     ev("run.done", ts=T3_ISO)])
    held_face(r, GATE, 1764959006.0)
    answer_face(r, GATE, T2_ISO)
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held rendered after the release and after run.done makes NO "
          "POST and returns skipped (RED on main: it POSTs, worded as a live "
          f"hold) — got {v!r}, {len(POSTS) - n_before} posts",
          v == "skipped" and len(POSTS) == n_before, f"{v} {POSTS[n_before:]}")
    supp = [w for w in wake_rows(r)
            if w.get("funnel") == "suppressed" and w.get("event") == "gate.held"]
    check("the drop is an audit row, not a hole: one suppressed wake naming "
          "the supersession and carrying the release time in the reason",
          len(supp) == 1 and supp[0].get("delivered") is False
          and "gate_hold_stale" in str(supp[0].get("suppressed"))
          and T2_ISO in str(supp[0].get("suppressed")), str(wake_rows(r)))
except Exception as exc:
    check("bead-timeline leg runs", False, repr(exc))

# ---- 2. terminal by the durable verdict file (no answer face needed).
try:
    r = seed("term-exit", [dict(GATE)])
    held_face(r, GATE, 1764959006.0)
    (r / "runner_exit.json").write_text(json.dumps({"reason": "done"}))
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held rendered once the run holds a committed terminal verdict "
          "is dropped as run_terminal history",
          v == "skipped" and len(POSTS) == n_before
          and any("run_terminal" in str(w.get("suppressed"))
                  for w in wake_rows(r)), f"{v} {wake_rows(r)}")
except Exception as exc:
    check("runner_exit leg runs", False, repr(exc))

# ---- 3. a live hold still wakes (the guard against over-suppression).
try:
    r = seed("live-hold", [dict(GATE)],
             events=[ev("run.started"), ev("gate.held", node="remit")])
    held_face(r, GATE, 1764959006.0)
    n_before = len(POSTS)
    out = __import__("io").StringIO()
    v = notify_hold(r, "remit", GATE, out=out)
    row = [w for w in wake_rows(r) if not w.get("funnel")]
    check("a live hold (no answer, no terminal line) still delivers exactly as "
          "before, byte-shape unchanged",
          v == "delivered" and len(POSTS) == n_before + 1
          and len(row) == 1 and row[0].get("delivered") is True
          and row[0].get("gate") == "remit", f"{v} {row}")
except Exception as exc:
    check("live-hold leg runs", False, repr(exc))

# ---- 4. an amend re-held the gate: the OLD answer is efp-invalid, the hold
# is live, the wake rides (the A->B->A law of the re-fire adjudication).
try:
    r = seed("reheld", [dict(GATE, question="Ship the cut? (amended)")])
    held_face(r, dict(GATE, question="Ship the cut? (amended)"), 1764959010.0)
    answer_face(r, GATE, T2_ISO)               # answered under the OLD def
    n_before = len(POSTS)
    v = notify_hold(r, "remit", dict(GATE, question="Ship the cut? (amended)"))
    check("a hold re-taken under an amended definition is LIVE despite the "
          "stale answer face on disk (the A->B->A law)",
          v == "delivered" and len(POSTS) == n_before + 1, f"{v} {POSTS[n_before:]}")
except Exception as exc:
    check("amended-rehold leg runs", False, repr(exc))

# ---- 5. a resumed run is not terminal: run.resumed rides AFTER the lifecycle
# line (redrive discipline — the tail adjudicates by the NEWEST fact).
try:
    r = seed("resumed", [dict(GATE)],
             events=[ev("run.started"),
                     ev("gate.held", node="remit"),
                     ev("run.failed", ts=T3_ISO),
                     ev("run.resumed")])
    held_face(r, GATE, 1764959006.0)
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a resumed run wakes (the terminal line is history, the hold is "
          "current again)",
          v == "delivered" and len(POSTS) == n_before + 1, f"{v} {POSTS[n_before:]}")
except Exception as exc:
    check("resumed-run leg runs", False, repr(exc))

# ---- 6. est-sy342.144 FU-d: a `held at <gate>` runner_exit is a LIVE PARK,
# not a close. The #959 spool fold (B1) made the fold re-check reason-aware;
# the render point kept the bare existence predicate, so a gate.held
# (re-)render over a parked close was dropped as run_terminal — the same
# false verdict the sibling already refuses. RED on origin/main (dropped);
# green here (delivered, live wording).
try:
    r = seed("parked-held", [dict(GATE)],
             events=[ev("run.started"), ev("gate.held", node="remit")])
    held_face(r, GATE, 1764959006.0)
    (r / "runner_exit.json").write_text(json.dumps(
        {"reason": "held at remit", "at": T2_ISO}))
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held over a `held at <gate>` runner_exit is LIVE (RED on main: "
          "the bare existence predicate drops the re-notify as run_terminal — "
          "est-sy342.144 FU-d)",
          v == "delivered" and len(POSTS) == n_before + 1
          and "gate_hold_stale" not in str(POSTS[-1]["text"])
          and not any(w.get("funnel") == "suppressed" for w in wake_rows(r)),
          f"{v} {wake_rows(r)}")
except Exception as exc:
    check("parked-held leg runs", False, repr(exc))

# ---- 7. FU-d sibling face: an UNPARSEABLE runner_exit.json names no verdict
# and reads live (fail-open, the mirror's documented behaviour; est-sy342.144
# FU-h records the fold face — this pins the render point to the same law).
try:
    r = seed("unparsed-exit", [dict(GATE)],
             events=[ev("run.started"), ev("gate.held", node="remit")])
    held_face(r, GATE, 1764959006.0)
    (r / "runner_exit.json").write_text("{not json")
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held over an UNPARSEABLE runner_exit is LIVE, not a fabricated "
          "terminal (RED on main: exists ⇒ run_terminal)",
          v == "delivered" and len(POSTS) == n_before + 1
          and not any(w.get("funnel") == "suppressed" for w in wake_rows(r)),
          f"{v} {wake_rows(r)}")
except Exception as exc:
    check("unparseable-exit leg runs", False, repr(exc))

# ---- 8. est-sy342.155 FU-1 (MD2 survivor class): the arm keys on
# `_terminal_status(reason)`, NOT on `not reason.startswith("held at")`. The
# seven legs above seed only `done`, `held at <gate>`, and an unparseable
# record — under mutant MD2 (arm := not reason.startswith("held at")) every
# one of those keeps its verdict, so MD2 survives the battery (8/8 measured
# on origin/main). A NON-terminal, non-held reason — `interrupted: runner
# killed` (the `blocked: …` face reads the same; leg 9 pins it, est-sy342.165
# FU-A) — would read terminal again
# under MD2 and drop a live hold. This leg seeds exactly that reason with NO
# run.* line in the tail, so the exit-doc arm is the sole decider: the wake
# must be delivered with live wording. It is not reached in ordinary use (a
# resume boot deletes runner_exit.json before any gate.held render), which is
# why a pin, not a production change, is the close.
try:
    r = seed("interrupted-exit", [dict(GATE)],
             events=[ev("gate.held", node="remit")])
    held_face(r, GATE, 1764959006.0)
    (r / "runner_exit.json").write_text(json.dumps(
        {"reason": "interrupted: runner killed", "at": T2_ISO}))
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held over a NON-terminal, non-held `interrupted: runner "
          "killed` runner_exit is LIVE, not a terminal drop (MD2 reddens "
          "this leg and its `blocked: …` sibling leg 9 — est-sy342.155 FU-1)",
          v == "delivered" and len(POSTS) == n_before + 1
          and "gate_hold_stale" not in str(POSTS[-1]["text"])
          and not any(w.get("funnel") == "suppressed" for w in wake_rows(r)),
          f"{v} {wake_rows(r)}")
except Exception as exc:
    check("interrupted-exit leg runs", False, repr(exc))

# ---- 9. est-sy342.165 FU-A: the `blocked: …` face, pinned. Under mutant MD3
# (arm := not str(reason).startswith(("held at", "interrupted:"))) the three
# `blocked: …` runner_exit write sites — `blocked: plugin version handshake`,
# `blocked: lane wreckage …`, `blocked: proctree boot sweep …` — all read
# terminal, and legs 1-8 seed only `done`, `held at <gate>`, `interrupted: …`
# and an unparseable record, so MD3 survived #979 at 9 PASS / 0 FAIL, rc 0
# (re-measured on forge/main 4970fcdb here). The face is not reached in
# ordinary use either: a resume boot unlinks a non-terminal exit doc before any
# gate.held render, so a pin — not a production change — is the close. Seed
# the reason with NO run.* line in the tail so the exit-doc arm is the sole
# decider: the wake must be delivered, worded live.
try:
    r = seed("blocked-exit", [dict(GATE)],
             events=[ev("gate.held", node="remit")])
    held_face(r, GATE, 1764959006.0)
    (r / "runner_exit.json").write_text(json.dumps(
        {"reason": "blocked: plugin version handshake", "at": T2_ISO}))
    n_before = len(POSTS)
    v = notify_hold(r, "remit", GATE)
    check("a gate.held over a `blocked: plugin version handshake` runner_exit "
          "is LIVE, not a terminal drop (MD3 reddens only this leg — "
          "est-sy342.165 FU-A)",
          v == "delivered" and len(POSTS) == n_before + 1
          and "gate_hold_stale" not in str(POSTS[-1]["text"])
          and not any(w.get("funnel") == "suppressed" for w in wake_rows(r)),
          f"{v} {wake_rows(r)}")
except Exception as exc:
    check("blocked-exit leg runs", False, repr(exc))

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
