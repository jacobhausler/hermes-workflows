"""est-y27zd sweep-c: batch-12 direct contract pins for `wfcommon.event_has_class`
and `wfcommon.latest_gate_close_event` — the ONE event-class table's lookup
(`EVENT_CLASSES`, read by the wake tiers, the notice spool and both tail scans)
and the gate-close-as-verdict predicate ("a close is history only until a newer
start/resume/release boundary"). Measured ZERO direct test references in the
219-public-callable census of wfcommon.py vs tests/ (20 zero-ref at 84babb03,
after batch-11 pinned graph_json_bytes).
Pins: class membership for every class the table declares (terminal, urgent,
tiered, verdict_stop, exec_boundary) with the exact event rows that carry them;
unknown events, unknown categories and non-string event values are False; the
table's vocabulary is exactly those five classes. latest_gate_close_event
returns the newest terminal row after the last exec boundary, skips trailing
non-boundary rows, returns None when a newer exec boundary (run.started /
run.resumed / run.redriven / graph.reloaded / gate.released) follows the close,
None with no terminal row, None for a missing run, and a garbled line never
hides the close. Notice lives here, not in AGENTS.md: the docs hint-cap
(test_docs_hint_cap_73c.py) caps that file at 32,000 chars and any addition is
born-red. Batch-11 house shape, batch-3..11 precedent. Stdlib, serial,
auto-discovered by scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


# ---- event_has_class: the ONE table lookup -------------------------------
check(
    "event_has_class: terminal rows match the terminal class",
    W.event_has_class("run.done", "terminal")
    and W.event_has_class("run.failed", "terminal")
    and W.event_has_class("run.partial", "terminal")
    and W.event_has_class("run.stopped", "terminal")
    and W.event_has_class("run.blocked", "terminal"),
)
check(
    "event_has_class: exec_boundary rows match (started/resumed/redriven/graph.reloaded/gate.released)",
    all(W.event_has_class(e, "exec_boundary") for e in
        ("run.started", "run.resumed", "run.redriven", "graph.reloaded",
         "gate.released"))
    and not W.event_has_class("run.done", "exec_boundary"),
)
check(
    "event_has_class: verdict_stop is run.stopped ONLY — not a run.failed or run.blocked close",
    W.event_has_class("run.stopped", "verdict_stop")
    and not W.event_has_class("run.failed", "verdict_stop")
    and not W.event_has_class("run.blocked", "verdict_stop"),
)
check(
    "event_has_class: urgent/tiered notice classes follow the table (gate.held is both, fanout.stragglers tiered only)",
    W.event_has_class("gate.held", "urgent")
    and W.event_has_class("gate.held", "tiered")
    and W.event_has_class("node.action_required", "urgent")
    and W.event_has_class("run.failed", "urgent")
    and W.event_has_class("fanout.stragglers", "tiered")
    and not W.event_has_class("fanout.stragglers", "urgent")
    and not W.event_has_class("run.done", "urgent"),
)
check(
    "event_has_class: unknown events, unknown categories and non-string event values are False, never a KeyError/TypeError",
    W.event_has_class("run.exploded", "terminal") is False
    and W.event_has_class("run.done", "nope") is False
    and W.event_has_class(None, "terminal") is False
    and W.event_has_class(5, "terminal") is False
    and W.event_has_class(["run.done"], "terminal") is False,
)
_classes = {c for classes in W.EVENT_CLASSES.values() for c in classes}
check(
    "EVENT_CLASSES: the class vocabulary is exactly the five declared classes",
    _classes == {"urgent", "tiered", "terminal", "verdict_stop", "exec_boundary"},
)

# ---- latest_gate_close_event: close is history after an exec boundary -----
base = tempfile.mkdtemp(prefix="wf-batch12-")


def mkrun(name, rows):
    d = os.path.join(base, name)
    os.makedirs(d, exist_ok=True)
    if rows is not None:
        with open(os.path.join(d, "events.jsonl"), "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    return d


d1 = mkrun("done-after-start", [
    {"ts": "t1", "event": "run.started"},
    {"ts": "t2", "event": "node.done", "node": "a"},
    {"ts": "t3", "event": "run.done", "result": "ok"},
])
ev = W.latest_gate_close_event(d1)
check(
    "latest_gate_close_event: returns the newest terminal row after the last exec boundary",
    isinstance(ev, dict) and ev.get("event") == "run.done" and ev.get("ts") == "t3",
)

d2 = mkrun("resumed-after-close", [
    {"ts": "t1", "event": "run.done"},
    {"ts": "t2", "event": "run.resumed"},
])
check(
    "latest_gate_close_event: a close followed by a newer exec boundary is history (None), never a current verdict",
    W.latest_gate_close_event(d2) is None,
)

d3 = mkrun("boundary-then-close", [
    {"ts": "t1", "event": "run.started"},
    {"ts": "t2", "event": "run.done"},
    {"ts": "t3", "event": "graph.reloaded"},
    {"ts": "t4", "event": "run.stopped"},
])
ev3 = W.latest_gate_close_event(d3)
check(
    "latest_gate_close_event: reads past an earlier close to the newest terminal after graph.reloaded (run.stopped counts as terminal)",
    isinstance(ev3, dict) and ev3.get("event") == "run.stopped" and ev3.get("ts") == "t4",
)

d4 = mkrun("trailing-noise", [
    {"ts": "t1", "event": "run.blocked"},
    {"ts": "t2", "event": "steer.queued"},
    {"ts": "t3", "event": "node.action_required"},
])
ev4 = W.latest_gate_close_event(d4)
check(
    "latest_gate_close_event: trailing non-boundary rows do not hide the close (run.blocked stays the verdict)",
    isinstance(ev4, dict) and ev4.get("event") == "run.blocked" and ev4.get("ts") == "t1",
)

d5 = mkrun("no-terminal", [
    {"ts": "t1", "event": "run.started"},
    {"ts": "t2", "event": "node.done"},
])
check(
    "latest_gate_close_event: None when no terminal row exists",
    W.latest_gate_close_event(d5) is None,
)

check(
    "latest_gate_close_event: None for a missing run dir (no events file) — never a raise",
    W.latest_gate_close_event(os.path.join(base, "does-not-exist")) is None,
)

d6 = mkrun("garbled-tail", None)
with open(os.path.join(d6, "events.jsonl"), "w", encoding="utf-8") as f:
    f.write(json.dumps({"ts": "t1", "event": "run.failed"}) + "\n")
    f.write("{not json\n")
ev6 = W.latest_gate_close_event(d6)
check(
    "latest_gate_close_event: a garbled events line is skipped, never hides a real terminal row",
    isinstance(ev6, dict) and ev6.get("event") == "run.failed",
)

d7 = mkrun("nan-event", [
    {"ts": "t1", "event": None},
    {"ts": "t2", "event": "run.partial"},
])
ev7 = W.latest_gate_close_event(d7)
check(
    "latest_gate_close_event: a non-string event value in the tail is tolerated (skipped, not a crash)",
    isinstance(ev7, dict) and ev7.get("event") == "run.partial",
)

shutil.rmtree(base, ignore_errors=True)
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
