#!/usr/bin/env python3
"""est-qcoa9 — the ordinary miss writer isolates its report channels.

The measured failure (sibling gap surfaced by #824's deep-lane adversary):
with events.jsonl unwritable (a directory squats on the path), the
notice.deferred / notice.drop append raises inside _notice_miss, and because
marker write, event line and the WORKFLOW_NOTICE_* stdout line sat under ONE
try/except, the stdout naming is skipped for a row already durably marked
dropped/deferred — a healthy stdout loses the very name of the loss and the
marker reads as a silent drop. #824 fixed this isolation inside
_notice_abandon (r5: per row AND per channel); this pins the same law in the
ordinary miss writer.

Pinned here (observable outcomes):
  * events.jsonl unwritable does NOT forfeit the stdout naming: the marker
    carries the dropped row AND WORKFLOW_NOTICE_DROP prints on stdout;
  * the deferred branch isolates identically (WORKFLOW_NOTICE_DEFERRED with
    the retry handle on stdout despite the unwritable events file);
  * a stdout fault does NOT forfeit the events.jsonl name (mirror direction);
  * a marker that cannot be written names NOTHING: no WORKFLOW_NOTICE_* line
    and no events row for a miss that never became durable — the channels
    report recorded losses, not hoped-for ones.

Run: cd tests && python3 test_notice_miss_channels_qcoa9.py
"""
import io
import json
import os
import shutil
import sys
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
HOME = HERE / "home-qcoa9-channels"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ.pop("WF_WAKE_SINK_PORT", None)
os.environ.pop("API_SERVER_KEY", None)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL " ) + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)

REC = {"id": "tid-qcoa9", "error_class": "transport",
       "error": "no reachable api_server for owner session"}

def mk_run(name):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "events.jsonl").touch()
    return r

def miss(run, deferred):
    buf = io.StringIO()
    with redirect_stdout(buf):
        wf._notice_miss(run, "gate.held", dict(REC), deferred=deferred)
    return buf.getvalue()

# ---------------- 1. unwritable events.jsonl keeps the stdout naming ----------------
r = mk_run("qcoa9-drop-unwritable")
(r / "events.jsonl").unlink()
(r / "events.jsonl").mkdir()          # the ONE append now raises IsADirectoryError
out = miss(r, deferred=False)
drop = json.loads((r / "notice_drop.json").read_text())
check("unwritable events file still marks the miss dropped in the marker",
      drop["rows"][-1]["outcome"] == "dropped"
      and drop["rows"][-1]["event"] == "gate.held"
      and drop["rows"][-1].get("tid") == REC["id"], str(drop))
check("the marker row already flipped still names the loss on healthy stdout",
      f"WORKFLOW_NOTICE_DROP {r.name} gate.held transport" in out, out[:300])

# ---------------- 2. the deferred branch isolates identically ----------------
r = mk_run("qcoa9-defer-unwritable")
(r / "events.jsonl").unlink()
(r / "events.jsonl").mkdir()
out = miss(r, deferred=True)
drop = json.loads((r / "notice_drop.json").read_text())
check("unwritable events file still defers in the marker with the retry handle",
      drop["rows"][-1]["outcome"] == "deferred"
      and drop["rows"][-1].get("retry_handle") == REC["id"], str(drop))
check("a deferral is promised on stdout even when the event channel faults",
      f"WORKFLOW_NOTICE_DEFERRED {r.name} gate.held transport retry={REC['id']}" in out,
      out[:300])

# ---------------- 3. the mirror direction: a stdout fault keeps the event ----------------
def _raiser(line):
    raise OSError("stdout closed")

r = mk_run("qcoa9-emit-faults")
_real_emit, wf.emit = wf.emit, _raiser
try:
    out = miss(r, deferred=False)
finally:
    wf.emit = _real_emit
evs = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
check("a faulted stdout line does not forfeit the events.jsonl name",
      any(e.get("event") == "notice.drop" and e.get("notice_event") == "gate.held"
          and e.get("error_class") == "transport" for e in evs), str(evs))

# ---------------- 4. marker-first law: an unwritable marker names NOTHING ----------------
r = mk_run("qcoa9-marker-unwritable")
_marker = r / "notice_drop.json"      # the durable write itself faults
if _marker.exists():
    _marker.unlink()
_marker.mkdir()
out = miss(r, deferred=False)
evs = (r / "events.jsonl").read_text().splitlines()
check("a miss that never became durable prints no WORKFLOW_NOTICE_* line",
      "WORKFLOW_NOTICE_" not in out, out[:300])
check("and appends no events row either — the channels report recorded losses only",
      evs == [], str(evs))

sys.exit(0 if ok else 1)
