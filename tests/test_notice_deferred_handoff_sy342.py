#!/usr/bin/env python3
"""est-sy342.22 — the settlement contract: a miss is named by the retry
obligation the machinery actually holds, not by the transport verdict.

The measured field shape (live 2.3.1, canaries 20261206-005639 / 005735):
every lifecycle notice sent while the owner session was mid-turn logged
`notice.drop error_class=native_retry` next to run.done/run.failed —
'drop' reads as lost while the exit ladder was still queueing re-drives, and
after the ladder died the ledger's last row was still an open delivered:false
with nothing left to re-drive it. The r807 review tightened the other side:
a RETRYABLE verdict is not a scheduled retry — a once-per-wave
fanout.stragglers miss with no trailing re-check armed is a LOSS (main said
so) — and the terminal settle must stamp the id that was ATTEMPTED, not one
an amend just minted mid-send.

The law pinned here, by what a consumer observes (wake.jsonl rows,
events.jsonl lines, the notice_drop.json marker, the finalize-line verdict,
the status tally, stdout, and the POSTs the owner's core received):
  * DEFERRED only while a re-drive is ARMED for the instance — a remaining
    exit-ladder rung, an open cascade record, a trailing re-check on the
    coalescer marker. The event carries retry_handle = the instance id the
    wake row rides; no notice.drop is written for it.
  * A deferral resolves: its marker rows flip to "delivered" when the
    re-drive lands (the finalize line then carries no suffix — a wake that
    deferred then landed is not a miss) or to "dropped" when the instance's
    last attempt dies.
  * The dead ladder SETTLES the ATTEMPTED id (wake.jsonl last row
    delivered:null, error_class:retry_exhausted, same id as the attempts)
    and the generation an amend minted mid-send still gets its own wake.
  * Any other undelivered miss reports the loss exactly as main did:
    notice.drop, marker outcome "dropped", no retry handle, and the
    finalize line carries notice_drop=<real class>.

Run: cd tests && python3 test_notice_deferred_handoff_sy342.py
"""
import io
import json
import os
import shutil
import sys
import tempfile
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
# further try is the QUEUED re-drive this row is about, not the in-call ladder.
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"  # bounded, wall-free exit ladder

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

def miss_events(r):
    return [e for e in events(r)
            if e.get("event") in ("notice.deferred", "notice.drop")]

def marker(r):
    p = r / "notice_drop.json"
    return json.loads(p.read_text())["rows"] if p.exists() else []

QUEUE = []            # per-POST script: "retry" | "deliver" | "unavailable" | callable
POSTED = []           # what the OWNER's core observed: {"tid": ..., "outcome": ...}
class FakeNative:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        if not QUEUE:
            raise AssertionError("POST without a scripted outcome")
        act = QUEUE.pop(0)
        if callable(act):
            act()                              # the amend door lands INSIDE the send
            act = "retry"
        POSTED.append({"tid": tid, "outcome": act})
        if act == "deliver":
            return {"outcome": "delivered", "admission_id": "adm-fake-1",
                    "status": "queued"}
        if act == "unavailable":
            return {"outcome": "unavailable"}
        return {"outcome": "retry", "reason": "session_busy"}

wf._native_wake = lambda: FakeNative()

# ---------------- 1. rungs still to fire: DEFERRED, and it RESOLVES ------------
r = mk_run("defer-rungs")
QUEUE[:] = ["retry", "retry", "deliver"]
buf = io.StringIO()
with redirect_stdout(buf):
    v = wf._notify_terminal(r, "run.failed", nodes=NODES)
out = buf.getvalue()
w = wake_rows(r)
tid = w[0].get("id")
check("every rung re-drove the SAME instance id and the last landed",
      v == "delivered" and len({x.get("id") for x in w}) == 1
      and w[-1].get("delivered") is True and tid, f"{v} {w}")
evs = miss_events(r)
check("a rung with a re-drive queued logs notice.deferred, never notice.drop",
      len(evs) == 2 and all(e["event"] == "notice.deferred" for e in evs)
      and all(e.get("notice_event") == "run.failed"
              and e.get("error_class") == "native_retry" for e in evs), str(evs))
check("the deferrals carry the retry handle (the id the ledger rows ride)",
      all(e.get("retry_handle") == tid for e in evs), str(evs))
check("the landed re-drive resolves the marker: every row under the id delivered",
      marker(r) and all(m.get("outcome") == "delivered" for m in marker(r)),
      str(marker(r)))
check("a resolved deferral is not a miss: no drop suffix on the lifecycle line",
      wf._notice_drop_suffix(r) == "", repr(wf._notice_drop_suffix(r)))
t = wfcommon.wake_tally(r)
check("the tally counts the instance ONCE, delivered",
      t.get("delivered") == 1 and t.get("missed") == 0 and t.get("unsettled") == 0,
      str(t))
check("stdout names the deferrals and never a drop for this instance",
      "WORKFLOW_NOTICE_DEFERRED" in out and "WORKFLOW_NOTICE_DROP" not in out,
      out[:200])

# ---------------- 2. the ladder dies: last rung is the DROP, then the settle ---
r2 = mk_run("defer-exhausted")
QUEUE[:] = ["retry", "retry", "retry"]
buf = io.StringIO()
with redirect_stdout(buf):
    v2 = wf._notify_terminal(r2, "run.failed", nodes=NODES)
out2 = buf.getvalue()
w2 = wake_rows(r2)
tt = w2[0].get("id")
check("terminal wake undelivered after the whole ladder", v2 == "undelivered", v2)
check("wake.jsonl's last row SETTLES the attempted instance",
      w2[-1].get("delivered") is None
      and w2[-1].get("error_class") == "retry_exhausted"
      and w2[-1].get("id") == tt and len({x.get("id") for x in w2}) == 1,
      str(w2[-1:]))
_rows, settled = wf._wake_ledger_read(r2)
check("the settle row closes the retry path in the dedupe law", tt in settled,
      str(sorted(settled)))
evs2 = miss_events(r2)
check("the rungs deferred while they had a next rung; the last one dropped",
      [e["event"] for e in evs2] == ["notice.deferred", "notice.deferred",
                                     "notice.drop"]
      and evs2[-1].get("error_class") == "native_retry"
      and evs2[-1].get("notice_event") == "run.failed", str(evs2))
check("the finalize-line suffix reports the loss with its real class, as main",
      wf._notice_drop_suffix(r2) == " notice_drop=native_retry",
      repr(wf._notice_drop_suffix(r2)))
check("the marker's final state is the loss: every row under this id dropped",
      all(m.get("outcome") == "dropped" for m in marker(r2))
      and marker(r2)[-1].get("class") == "native_retry", str(marker(r2)))
t2 = wfcommon.wake_tally(r2)
check("the tally counts the terminal instance missed",
      t2.get("missed") == 1 and t2.get("unsettled") == 0, str(t2))
check("stdout carries exactly one drop line, naming the loss",
      out2.count("WORKFLOW_NOTICE_DROP") == 1, out2[:300])

# ---------------- 3. amend mid-send: settle the ATTEMPTED id (must_fix 2) ------
r3 = mk_run("defer-amend")
def _amend_mid_send():
    (r3 / "graph.json").write_text(json.dumps(
        {"name": "defer-amend", "nodes": NODES + [{"id": "extra", "type": "echo",
                                                   "output": "y"}]}))
    (r3 / "events.jsonl").open("a").write(
        json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")
QUEUE[:] = ["retry", "retry", _amend_mid_send, "deliver"]
buf = io.StringIO()
with redirect_stdout(buf):
    v3 = wf._notify_terminal(r3, "run.done", nodes=NODES)
w3 = wake_rows(r3)
attempted = w3[0].get("id")
check("the exhausted ladder settled the id its attempts carried, not the amended one",
      v3 == "undelivered" and w3[-1].get("delivered") is None
      and w3[-1].get("id") == attempted
      and w3[-1].get("error_class") == "retry_exhausted"
      and all(x.get("id") == attempted for x in w3), str(w3))
check("the last rung named the loss on the events channel",
      [e["event"] for e in miss_events(r3)] == ["notice.deferred",
                                                "notice.deferred", "notice.drop"],
      str(miss_events(r3)))
# The amended generation was never attempted — it must still get its wake.
buf = io.StringIO()
with redirect_stdout(buf):
    v3b = wf._notify_terminal(r3, "run.done", nodes=NODES)
w3b = wake_rows(r3)
fresh = [x for x in w3b if x.get("delivered") is True]
check("the amended generation is NOT deduped by the settle: it POSTs and delivers",
      v3b == "delivered" and len(fresh) == 1
      and fresh[0].get("id") != attempted
      and POSTED[-1]["tid"] == fresh[0].get("id"), str(w3b[-2:]))
t3 = wfcommon.wake_tally(r3)
check("the two generations stay distinct instances in the tally",
      t3.get("delivered") == 1 and t3.get("missed") == 1, str(t3))

# ---------------- 4. once-per-wave straggler miss: a LOSS, not a deferral ------
r4 = mk_run("defer-straggler")
QUEUE[:] = ["retry", "deliver"]
buf = io.StringIO()
with redirect_stdout(buf):
    v4 = wf.notify(r4, "fanout.stragglers", key="cohort-a", node="g1")
out4 = buf.getvalue()
check("the admitted straggler send with no trailing re-check armed: undelivered",
      v4 == "undelivered", v4)
evs4 = miss_events(r4)
check("the loss says notice.drop like main — no deferral was promised",
      len(evs4) == 1 and evs4[0]["event"] == "notice.drop"
      and evs4[0].get("error_class") == "native_retry"
      and "retry_handle" not in evs4[0], str(evs4))
check("the marker row is a settled drop",
      marker(r4)[-1].get("outcome") == "dropped"
      and marker(r4)[-1].get("class") == "native_retry", str(marker(r4)))
n_before = len(POSTED)
buf = io.StringIO()
with redirect_stdout(buf):
    wf.finalize(r4, {"name": "defer-straggler", "nodes": NODES}, "done")
fline = [l for l in buf.getvalue().splitlines() if l.startswith("WORKFLOW_DONE")]
check("the finalize flush invents no re-drive for the straggler miss: the one "
      "extra POST is run.done, and the verdict line carries the loss, as main",
      len(POSTED) == n_before + 1
      and fline and "wake: 1/2 delivered notice_drop=native_retry" in fline[0],
      f"{POSTED[n_before:]} {fline}")
check("stdout reported the drop at the miss", "WORKFLOW_NOTICE_DROP" in out4,
      out4[:200])

# ---------------- 5. an open cascade record IS an armed re-drive ----------------
r5 = mk_run("defer-cascade")
QUEUE[:] = ["retry", "retry"]
buf = io.StringIO()
with redirect_stdout(buf):
    wf.notify(r5, "node.action_required", key="k5", node="a1",
              cascade={"root": "a1", "members": []})
check("the scheduler's leading notice (its cascade record stays open) defers",
      marker(r5) and marker(r5)[-1].get("outcome") == "deferred"
      and miss_events(r5)[-1]["event"] == "notice.deferred", str(marker(r5)))
with redirect_stdout(io.StringIO()):
    wf.notify(r5, "node.action_required", key="k5b", node="a2",
              cascade={"root": "a2", "members": []}, retry_queued=False)
check("the same notice at the runner's last boundary (finalize drain) is a loss",
      marker(r5)[-1].get("outcome") == "dropped"
      and miss_events(r5)[-1]["event"] == "notice.drop"
      and miss_events(r5)[-1].get("notice_event") == "node.action_required",
      str(miss_events(r5)))

# ---------------- 6. a true non-retrying failure remains a DROP -----------------
r6 = mk_run("drop-nowhere")          # native not ready -> legacy -> no endpoint
QUEUE[:] = ["unavailable"]
buf = io.StringIO()
with redirect_stdout(buf):
    v6 = wf.notify(r6, "gate.held", key="g1:abc", node="g1")
out6 = buf.getvalue()
w6 = wake_rows(r6)
check("nowhere-ever miss: undelivered-as-settled, row is delivered:None",
      v6 is None and w6[-1].get("delivered") is None
      and w6[-1].get("error_class") == "missing_endpoint", f"{v6} {w6[-1:]}")
evs6 = miss_events(r6)
check("no retry means notice.drop, with no retry handle",
      len(evs6) == 1 and evs6[0]["event"] == "notice.drop"
      and "retry_handle" not in evs6[0], str(evs6))
check("the marker row is a settled drop",
      marker(r6)[-1].get("outcome") == "dropped"
      and marker(r6)[-1].get("class") == "missing_endpoint", str(marker(r6)))
check("WORKFLOW_NOTICE_DROP unchanged for the settled miss",
      "WORKFLOW_NOTICE_DROP" in out6 and "missing_endpoint" in out6, out6[:200])

# ---------------- 7. retryability alone promises nothing -----------------------
r7 = mk_run("drop-unarmed")
QUEUE[:] = ["retry"]
buf = io.StringIO()
with redirect_stdout(buf):
    wf.notify(r7, "gate.held", key="g1:abc", node="g1")
evs7 = miss_events(r7)
check("a busy-owner gate.held with no armed re-drive reports the LOSS (main's "
      "truth): no notice.deferred exists for it",
      len(evs7) == 1 and evs7[0]["event"] == "notice.drop"
      and evs7[0].get("error_class") == "native_retry", str(evs7))

shutil.rmtree(HOME, ignore_errors=True)
print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
