#!/usr/bin/env python3
"""hwsep-pyn T13 (w2-23): the read answer carries its OWN observation instant.

The status payload publishes `runner_live` and `runner_lock` — facts about a
DYING process, read once (the A2 one-read law). What it never said was WHEN
that read happened: freshness was a property of the call site (act_status
re-threaded a derivation it had computed itself), not of the payload. Now the
read model stamps `observed_at` on the one derivation and every liveness field
in that payload is true as of that instant.

Pinned here: the stamp exists, it is a fresh wall-clock second (never a cached
constant), it rides telemetry=False reads too (it is not a telemetry field),
one derivation reads the clock ONCE for it, and the door's status answer
carries the read model's own stamp (the derived/one-read path carries it
exactly).

Hermetic: a synthetic run dir under TMPDIR; no HOME, no children.
Run: python3 tests/test_liveness_stamp_pyn.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {str(detail)[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


def make_run(root):
    run = root / "run"
    (run / "nodes").mkdir(parents=True)
    graph = {"id": "g", "title": "t", "defaults": {"seat": "s"}, "nodes": [
        {"id": "a", "task": "t", "seat": "s", "type": "echo", "output": {"ok": True}}]}
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps({"id": "g", "status": "done", "graph": graph}))
    byid = {n["id"]: n for n in graph["nodes"]}
    (run / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "attempt": 1, "output": {"ok": True},
         "efp": wfcommon.efp(byid, byid["a"]),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    (run / "runner_exit.json").write_text(json.dumps(
        {"reason": "done", "at": "x", "graph_fingerprint": wfcommon.graph_fingerprint(graph),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    return run


TMP = Path(tempfile.mkdtemp(prefix="liveness-stamp-", dir=os.environ.get("TMPDIR") or None))
run = make_run(TMP)
before = time.time()
st = wfcommon.run_state(run)
after = time.time()

check("1 the read model stamps an observation instant on every payload",
      isinstance(st.get("observed_at"), (int, float)) and not isinstance(st.get("observed_at"), bool),
      st.get("observed_at"))
check("2 the stamp is THIS read's wall clock, not a stored or cached constant",
      int(before) <= st["observed_at"] <= int(after), (before, st.get("observed_at"), after))
check("3 it rides beside runner_live — the field whose freshness it qualifies",
      st["runner_live"] is False and st["observed_at"] <= time.time())

real_time0 = wfcommon.time.time
try:
    wfcommon.time.time = lambda: 1_700_000_000.99
    a = wfcommon.run_state(run)["observed_at"]
    wfcommon.time.time = lambda: 1_700_000_001.01
    b = wfcommon.run_state(run)["observed_at"]
finally:
    wfcommon.time.time = real_time0
check("4 a second derivation re-observes (monotonic, never the first call's value)",
      (a, b) == (1_700_000_000, 1_700_000_001), (a, b))
check("4b whole seconds: the stamp's own width never drifts with the payload size"
      " (the output-budget arithmetic reads payload_bytes)",
      isinstance(a, int) and not isinstance(a, bool) and isinstance(b, int)
      and len(str(a)) == len(str(b)), (a, b))

st3 = wfcommon.run_state(run, telemetry=False)
check("5 telemetry=False still stamps it (the instant is not a telemetry field)",
      isinstance(st3.get("observed_at"), (int, float)) and st3.get("observed_at") is not None)
check("6 telemetry=False still carries no accounting (the two switches stay independent)",
      "accounting" not in st3 or st3.get("accounting") == {})

# one clock read per derivation for the stamp itself: the accounting fold reuses
# the SAME instant instead of taking a second (a second read a millisecond later
# is exactly the disagreement the stamp exists to end).
real_time = wfcommon.time.time
stamps = []


def counting_time(*a, **k):
    stamps.append(real_time(*a, **k))
    return stamps[-1]


try:
    wfcommon.time.time = counting_time
    st4 = wfcommon.run_state(run)
finally:
    wfcommon.time.time = real_time
check("7 the stamp is the derivation's FIRST clock read (liveness precedes the folds)",
      bool(stamps) and st4["observed_at"] == int(stamps[0]), (stamps[:1], st4.get("observed_at")))

os.environ["HERMES_HOME"] = str(TMP / "home")
(TMP / "home").mkdir()
try:
    import importlib.util
    spec = importlib.util.spec_from_file_location("_pyn_door_stamp", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    out = door.act_status({"run_id": run.name}, _derived=(run, st))
    check("8 the door's status carries the read model's OWN stamp on the one-read path"
          " (no re-probe, no second clock)", out.get("observed_at") == st["observed_at"],
          (out.get("observed_at"), st["observed_at"]))
    check("9 runner_live and the stamp travel together in the same answer",
          out.get("runner_live") is False and "observed_at" in out)
finally:
    os.environ.pop("HERMES_HOME", None)

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
