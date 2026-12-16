"""est-s3ly5 (BUGHUNT-v203 bucket-a row 22, lane wp-w401) — fold the three
low-sev event-surface residues into the ONE writer:

  (1) `wfcommon.append_event_lines` takes a sink path (`sink=`) so a second
      event sink (logs/boundary.log) carries the same row shape through the
      one writer instead of a hand-rolled json.dumps append;
  (2) `runner_watchdog.append_event` is PUBLIC — the door emits its two
      watchdog ledger rows (`watchdog.redrive_consumed`,
      `watchdog.grant_ledger_reset`) through the public name, never a
      cross-module private call, and the diagnostics-only OSError swallow
      stays at that call site;
  (3) ONE UTC stamper: `wf.now()` delegates to `wfcommon.now_iso()` and
      runner_watchdog carries no private `_now_iso`/`_now` twin.

Pins, in order: default sink unchanged; explicit sink writes ONLY the sink
(the run's events.jsonl untouched) and accepts a Path or str; boundary.log
rows land through append_event_lines with sink=<run>/logs/boundary.log (spy
over the real writer, no second dumps site); the public emitter exists, the
private name is gone from every shipped module, an OSError on the append is
swallowed; wf.now() follows wfcommon.now_iso.

Stdlib, serial, auto-discovered by scripts/suite.py.
"""
import ast
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TD = Path(tempfile.mkdtemp(prefix="wf-sink-s3ly5-"))
os.environ["HERMES_HOME"] = str(_TD / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_TD / "hermes" / "workflows")

import wf  # noqa: E402
import wfcommon as W  # noqa: E402
import runner_watchdog as RW  # noqa: E402

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    fails += 0 if cond else 1


# --------------------------------------------------------------- (1) sink path
run = _TD / "run-sink"
run.mkdir(parents=True)

default_rows = [{"ts": "t1", "event": "run.started"},
                {"ts": "t1", "event": "node.started", "node": "a"}]
W.append_event_lines(run, default_rows)
got_default = [json.loads(l) for l in
               (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
check("1 append_event_lines default sink is still <run>/events.jsonl in row order",
      got_default == default_rows and not (run / "logs" / "boundary.log").exists(),
      json.dumps(got_default))

events_before = (run / "events.jsonl").read_bytes()
sink = run / "logs" / "boundary.log"
sink.parent.mkdir(parents=True)

sink_row = {"ts": "t2", "event": "amendment.applied", "rev": 1,
            "note": "naïve — raw utf-8"}
W.append_event_lines(run, [sink_row], sink=sink)
got_sink = [json.loads(l) for l in sink.read_text(encoding="utf-8").splitlines()]
check("1 explicit sink= writes the row to that sink and leaves events.jsonl untouched",
      got_sink == [sink_row] and (run / "events.jsonl").read_bytes() == events_before,
      json.dumps(got_sink))

W.append_event_lines(run, [{"ts": "t3", "event": "amendment.row_torn", "rev": 2}],
                     sink=str(sink))
got_sink2 = [json.loads(l) for l in sink.read_text(encoding="utf-8").splitlines()]
check("1 sink accepts a str path and appends (never rewrites) the sink",
      [r.get("event") for r in got_sink2]
      == ["amendment.applied", "amendment.row_torn"],
      json.dumps(got_sink2))
raw = sink.read_bytes()
check("1 the sink carries the one writer's byte shape: raw UTF-8, ensure_ascii=False",
      "naïve".encode("utf-8") in raw and b"\\u00ef" not in raw)

# ------------------------------------- (2) boundary.log lands via the one writer
SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}
run_b = _TD / "run-boundary"
(run_b / "nodes").mkdir(parents=True)
g1 = {"nodes": [
    {"id": "a", "type": "agent", "goal": "ga", "schema": SCHEMA},
    {"id": "b", "type": "agent", "goal": "gb", "after": ["a"], "schema": SCHEMA},
]}
g2 = json.loads(json.dumps(g1))
g2["nodes"][1]["goal"] = "gb AMENDED"
(run_b / "amends.jsonl").write_text("\n".join([
    json.dumps({"at": "t", "old": g1, "new": g2, "base_revision": "0:x", "cas": False}),
    "{torn amends row",
]) + "\n", encoding="utf-8")
(run_b / "graph.json").write_text(json.dumps(g2), encoding="utf-8")

calls = []
# wf.py loads its own wfcommon instance by path (importlib spec_from_file_location),
# so the spy goes on THAT module object — the one the runner calls.
_WC = wf.wfcommon
_real = _WC.append_event_lines


def _spy(run_dir, events, sink=None):
    calls.append((Path(run_dir), sink, [e.get("event") for e in events]))
    return _real(run_dir, events, sink=sink)


setattr(_WC, "append_event_lines", _spy)
try:
    wf._evidence_amendments(run_b, "boot")
finally:
    setattr(_WC, "append_event_lines", _real)

bl = run_b / "logs" / "boundary.log"
bl_rows = [json.loads(l) for l in bl.read_text(encoding="utf-8").splitlines()] if bl.exists() else []
boundary_calls = [c for c in calls if c[1] is not None and Path(c[1]) == bl]
check("2 both boundary.log rows (applied + torn) landed through append_event_lines with sink=boundary path",
      [(r.get("event"), r.get("rev")) for r in bl_rows]
      == [("amendment.applied", 1), ("amendment.row_torn", 2)]
      and [e for _, _, evs in boundary_calls for e in evs]
      == ["amendment.applied", "amendment.row_torn"],
      json.dumps(bl_rows))
check("2 the boundary rows never rode the run's events.jsonl",
      not (run_b / "events.jsonl").exists() or
      "amendment" not in (run_b / "events.jsonl").read_text(encoding="utf-8"))
idem = bl.read_bytes()
wf._evidence_amendments(run_b, "boot")
check("2 re-running the evidence pass is still idempotent (no duplicate boundary rows)",
      bl.read_bytes() == idem)

# ------------------------------------------- (3) public watchdog event emitter
check("3 runner_watchdog exposes append_event PUBLIC and no private _append_event",
      callable(getattr(RW, "append_event", None))
      and not hasattr(RW, "_append_event"))

priv = []
for name in ("__init__.py", "wf.py", "wfcommon.py", "runner_watchdog.py",
             "orphan_watch.py", "park_watch.py", "notice_spool.py", "wf_notice.py",
             "cron_bridge.py"):
    src = (ROOT / name).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "_append_event":
            priv.append((name, node.lineno))
    if re.search(r"^def _append_event\(", src, re.M):
        priv.append((name, "def"))
check("3 no shipped module calls or defines a private _append_event", priv == [], repr(priv))

run_w = _TD / "run-watchdog"
run_w.mkdir()
RW.bind(W)                       # the door's bind(common) seam, same module object
RW.append_event(run_w, "watchdog.probe", n=1)
wrows = [json.loads(l) for l in
         (run_w / "events.jsonl").read_text(encoding="utf-8").splitlines()]
check("3 public append_event writes the standard event row (event + fields + ts)",
      len(wrows) == 1 and wrows[0].get("event") == "watchdog.probe"
      and wrows[0].get("n") == 1
      and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$",
                   str(wrows[0].get("ts"))) is not None,
      json.dumps(wrows))

_orig_common_append = W.append_event


def _boom(*a, **kw):
    raise OSError("disk full")


setattr(W, "append_event", _boom)
try:
    raised = None
    try:
        RW.append_event(run_w, "watchdog.probe2")
    except Exception as e:  # the diagnostics-only swallow must keep this call site quiet
        raised = type(e).__name__
finally:
    setattr(W, "append_event", _orig_common_append)
check("3 an OSError on the append is swallowed at the public emitter", raised is None,
      repr(raised))

# ------------------------------------------------------ (4) single UTC stamper
check("4 runner_watchdog defines no private UTC stamper (_now_iso/_now/now)",
      re.search(r"^def (_now_iso|_now|now)\(", (ROOT / "runner_watchdog.py")
                .read_text(encoding="utf-8"), re.M) is None)

_real_now_iso = _WC.now_iso
setattr(_WC, "now_iso", lambda: "2099-01-01T00:00:00+00:00")
try:
    stamp = wf.now()
finally:
    setattr(_WC, "now_iso", _real_now_iso)
check("4 wf.now() delegates to wfcommon.now_iso (ONE UTC iso-seconds stamper)",
      stamp == "2099-01-01T00:00:00+00:00", repr(stamp))

# the boundary rows above were stamped by that same delegate
check("4 boundary.log rows carry the writer's ts shape",
      all(re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$",
                   str(r.get("ts"))) for r in bl_rows),
      json.dumps(bl_rows))

shutil.rmtree(_TD, ignore_errors=True)
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
