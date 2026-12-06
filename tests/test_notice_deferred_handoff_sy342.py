#!/usr/bin/env python3
"""est-sy342.22 — pending-versus-terminal handoff: a miss whose retry is
queued says DEFERRED with the retry handle; only a settled nowhere-ever miss
says DROP; and when the terminal exit ladder runs out, wake.jsonl carries a
settle row so one file shows the final observed outcome.

The measured field shape (live 2.3.1, canaries 20261206-005639 / 005735):
every lifecycle notice sent while the owner session was mid-turn logged
`notice.drop error_class=native_retry` next to run.done/run.failed —
'drop' reads as lost while the exit ladder was still queueing re-drives, and
after the ladder died the ledger's last row was still an open delivered:false
with nothing left to re-drive it.

Pins (observable outcomes):
  * busy owner with a genuinely queued retry: events.jsonl row is
    `notice.deferred` carrying `retry_handle` = the instance id the wake
    ledger row rides (the same value as the Idempotency-Key); the marker row
    says outcome:"deferred"; stdout is WORKFLOW_NOTICE_DEFERRED. NO
    notice.drop row is written for a deferral.
  * busy-to-delivered: the re-drive appends delivered:true under the same id,
    the marker deferral flips to outcome:"delivered", the finalize-line
    notice-drop suffix is empty (a resolved deferral is not a miss), and the
    tally counts the instance ONCE, delivered.
  * terminal-not-delivered: after the WF_WAKE_TERMINAL_DELAYS ladder runs
    out, wake.jsonl's last row for the instance settles it
    (delivered:None, error_class:"retry_exhausted"), events.jsonl gets the
    now-true notice.drop, the suffix reports notice_drop=retry_exhausted,
    and the tally counts the instance missed — an owner reading wake.jsonl
    alone can tell the wake will NOT arrive.
  * a true non-retrying failure (nowhere-ever) remains notice.drop with an
    outcome:"dropped" marker row and no retry handle.

Run: cd tests && python3 test_notice_deferred_handoff_sy342.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import types
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST",
           "API_SERVER_PORT", "WF_RUNS_ROOT"):
    os.environ.pop(_k, None)  # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-defer-home-"))
os.environ["HERMES_HOME"] = str(HOME)          # no config.yaml: no legacy route
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"    # one in-call attempt: every
# further retry is the QUEUED handoff this row is about, not the in-call ladder.
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"  # bounded, wall-free ladder

RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
NODES = [{"id": "g1", "type": "gate", "question": "q?", "options": ["y"]},
         {"id": "e", "type": "echo", "output": "x"}]

def mk_run(name):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": NODES}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "defer-sy342-22", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r

def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []

def events(r):
    p = r / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []

def marker(r):
    p = r / "notice_drop.json"
    return json.loads(p.read_text())["rows"] if p.exists() else []

SCRIPT = {"mode": "retry"}
class FakeNative:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        if SCRIPT["mode"] == "retry":
            return {"outcome": "retry", "reason": "session_busy"}
        if SCRIPT["mode"] == "deliver":
            return {"outcome": "delivered", "admission_id": "adm-fake-1",
                    "status": "queued"}
        return {"outcome": "unavailable"}

wf._native_wake = lambda: FakeNative()

# ---------------- 1. busy owner with a queued retry: DEFERRED, not drop --------
r = mk_run("defer-busy")
buf = io.StringIO()
with redirect_stdout(buf):
    v = wf.notify(r, "gate.held", key="g1:abc", node="g1")
out = buf.getvalue()
w = wake_rows(r)
check("try-later verdict unchanged: undelivered, row stays delivered:false",
      v == "undelivered" and w[-1].get("delivered") is False
      and w[-1].get("error_class") == "native_retry", f"{v} {w[-1:]}")
tid = w[-1].get("id")
evs = [e for e in events(r) if e.get("event") in ("notice.deferred", "notice.drop")]
check("a queued retry logs notice.deferred, never notice.drop",
      len(evs) == 1 and evs[0]["event"] == "notice.deferred"
      and evs[0].get("notice_event") == "gate.held"
      and evs[0].get("error_class") == "native_retry", str(evs))
check("the deferral carries the retry handle (the instance id the ledger row rides)",
      evs and evs[0].get("retry_handle") == tid == w[-1].get("key"), str(evs))
check("the marker row types the miss as an open deferral with the handle",
      marker(r)[-1].get("outcome") == "deferred"
      and marker(r)[-1].get("retry_handle") == tid
      and marker(r)[-1].get("class") == "native_retry", str(marker(r)))
check("stdout says DEFERRED with the handle",
      "WORKFLOW_NOTICE_DEFERRED" in out and str(tid) in out, out[:200])

# ---------------- 2. busy-to-delivered: the deferral resolves -------------------
SCRIPT["mode"] = "deliver"
buf = io.StringIO()
with redirect_stdout(buf):
    v2 = wf.notify(r, "gate.held", key="g1:abc", node="g1")
w = wake_rows(r)
check("the re-drive delivers under the SAME instance id",
      v2 == "delivered" and w[-1].get("delivered") is True
      and w[-1].get("id") == tid, f"{v2} {w[-1:]}")
check("the marker deferral flips to delivered",
      marker(r)[-1].get("outcome") == "delivered", str(marker(r)))
check("a resolved deferral is not a miss: no drop suffix on the lifecycle line",
      wf._notice_drop_suffix(r) == "", repr(wf._notice_drop_suffix(r)))
t = wfcommon.wake_tally(r)
check("the tally counts the instance ONCE, delivered",
      t.get("delivered") == 1 and t.get("missed") == 0 and t.get("unsettled") == 0,
      str(t))

# ---------------- 3. terminal-not-delivered: the ladder dying is the DROP ------
SCRIPT["mode"] = "retry"
r2 = mk_run("defer-terminal")
buf = io.StringIO()
with redirect_stdout(buf):
    v3 = wf._notify_terminal(r2, "run.failed", nodes=NODES)
out3 = buf.getvalue()
w3 = wake_rows(r2)
tt = w3[0].get("id")
check("terminal wake undelivered after the whole ladder", v3 == "undelivered", v3)
check("every attempt recorded a try-later row",
      sum(1 for x in w3 if x.get("delivered") is False) == 3, str(w3))
check("wake.jsonl's last row SETTLES the instance with the final observed outcome",
      w3[-1].get("delivered") is None
      and w3[-1].get("error_class") == "retry_exhausted"
      and w3[-1].get("id") == tt, str(w3[-1:]))
_rows, settled = wf._wake_ledger_read(r2)
check("the settle row closes the retry path in the dedupe law", tt in settled,
      str(sorted(settled)))
evs3 = [e for e in events(r2) if e.get("event") in ("notice.deferred", "notice.drop")]
check("ladder re-drive also defers, and the death of the ladder is the drop",
      len(evs3) == 4 and all(e["event"] == "notice.deferred" for e in evs3[:3])
      and evs3[-1]["event"] == "notice.drop"
      and evs3[-1].get("error_class") == "retry_exhausted"
      and evs3[-1].get("notice_event") == "run.failed", str(evs3))
check("the finalize-line suffix reports the terminal drop",
      wf._notice_drop_suffix(r2) == " notice_drop=retry_exhausted",
      repr(wf._notice_drop_suffix(r2)))
check("the terminal drop marker row is settled, not open",
      marker(r2)[-1].get("outcome") == "dropped"
      and marker(r2)[-1].get("class") == "retry_exhausted", str(marker(r2)))
t3 = wfcommon.wake_tally(r2)
check("the tally counts the terminal instance missed",
      t3.get("missed") == 1 and t3.get("unsettled") == 0, str(t3))
check("WORKFLOW_NOTICE_DEFERRED rides stdout for the re-drives",
      out3.count("WORKFLOW_NOTICE_DEFERRED") == 3, out3[:300])

# ---------------- 4. a true non-retrying failure remains a DROP -----------------
SCRIPT["mode"] = "unavailable"   # native not ready -> legacy -> no endpoint
r4 = mk_run("drop-nowhere")
buf = io.StringIO()
with redirect_stdout(buf):
    v4 = wf.notify(r4, "gate.held", key="g1:abc", node="g1")
out4 = buf.getvalue()
w4 = wake_rows(r4)
check("nowhere-ever miss: undelivered-as-settled, row is delivered:None",
      v4 is None and w4[-1].get("delivered") is None
      and w4[-1].get("error_class") == "missing_endpoint", f"{v4} {w4[-1:]}")
evs4 = [e for e in events(r4) if e.get("event") in ("notice.deferred", "notice.drop")]
check("no retry means notice.drop, with no retry handle",
      len(evs4) == 1 and evs4[0]["event"] == "notice.drop"
      and "retry_handle" not in evs4[0], str(evs4))
check("the marker row is a settled drop",
      marker(r4)[-1].get("outcome") == "dropped"
      and marker(r4)[-1].get("class") == "missing_endpoint", str(marker(r4)))
check("WORKFLOW_NOTICE_DROP unchanged for the settled miss",
      "WORKFLOW_NOTICE_DROP" in out4 and "missing_endpoint" in out4, out4[:200])

shutil.rmtree(HOME, ignore_errors=True)
print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
