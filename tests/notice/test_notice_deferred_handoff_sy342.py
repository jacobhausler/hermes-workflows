#!/usr/bin/env python3
"""est-sy342.22 — the settlement contract: a miss is named by the retry
obligation the machinery actually holds, not by the transport verdict.

The measured field shape (live 2.3.1, canaries 20990101-000106-fixture / 005735):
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
    coalescer marker BOUND TO THIS EXACT WAKE KEY (est-sy342.45: the marker is
    one slot per event, so a re-check an overlapping wave armed under its own
    key promises the miss nothing). The event carries retry_handle = the instance id the
    wake row rides; no notice.drop is written for it.
  * A deferral resolves: its marker rows flip to "delivered" when the
    re-drive lands (the finalize line then carries no suffix — a wake that
    deferred then landed is not a miss) or to "dropped" when the instance's
    last attempt dies. est-sy342.48: a delivery under an id resolves EVERY row
    under that id, reported drops included — a boundary-drain drop rides a
    delivered:false wake row, which the dedupe law leaves re-drivable across a
    restart, and the fact of delivery outranks the earlier report. A
    delivered:true row ALREADY ON DISK (written by a pre-upgrade runner, or
    by a runner killed between the append and the settle) reconciles the
    marker at the ledger read that feeds the dedupe — zero re-POSTs, no stale
    suffix — while a delivered:null (nowhere-ever) row flips nothing (§11).
  * The dead ladder SETTLES the ATTEMPTED id (wake.jsonl last row
    delivered:null, error_class:retry_exhausted, same id as the attempts)
    and the generation an amend minted mid-send still gets its own wake.
    The id is CARRIED out of the send into the settle seam: scanning
    wake.jsonl for it settles the wrong instance when a dead append left
    the attempted row never recorded (est-sy342.46).
  * Any other undelivered miss reports the loss exactly as main did:
    notice.drop, marker outcome "dropped", no retry handle, and the
    finalize line carries notice_drop=<real class>.
  * (est-sy342.90) A runner killed AFTER the durable gate.held commit but
    BEFORE the queued announce executes loses nothing: the boot pass re-requests
    the ONE bounded drain and the announce lands under the SAME B3 instance id
    — exactly one POST, exactly one delivered:true row (no loss, no double).
    WF_SY34290_RESTART=lose|double inverts the claim for the reversal proof.
    (est-sy342.99: the restart leg drives the REAL boot pass — wf.main —
    so the re-announce is the product's pass-head site's act, not a hand
    call the test makes for it, and the ENTERED wait is a named check, not
    a bare assert that crashes the file.)

Run: cd tests && python3 test_notice_deferred_handoff_sy342.py
"""
import builtins
import io
import json
import os
import re
import shutil
import sys
import tempfile
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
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

def _seed(name, nodes):
    """A runner-authored run dir: graph, owner session, protocol marker."""
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "defer-sy342-22", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r

def mk_run(name):
    return _seed(name, NODES)

def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []

def rows_for(r, event):
    return [x for x in wake_rows(r) if x.get("event") == event]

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

def call(fn, *a, **k):
    """Invoke a seam with its stdout captured: (return value, lifecycle bytes)."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        v = fn(*a, **k)
    return v, buf.getvalue()

def failed_lines(out):
    return [l for l in out.splitlines() if l.startswith("WORKFLOW_FAILED ")]

QUEUE = []            # per-POST script: "retry" | "deliver" | "unavailable" | callable
POSTED = []           # what the OWNER's core observed: {"tid": ..., "outcome": ...}
class FakeNative:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        # est-sy342.73(2): the entry is COUNTED BEFORE the scripted result is
        # dequeued, so a POST made with an empty script still lands in POSTED
        # (outcome "unscripted") instead of vanishing behind the tripwire.
        # The outcome is then updated in place — every prior assertion about
        # POSTED entries and their order is unchanged (no script hook POSTs,
        # so entry-time append and return-time append are the same sequence).
        entry = {"tid": tid, "outcome": "unscripted"}
        POSTED.append(entry)
        if not QUEUE:
            raise AssertionError("POST without a scripted outcome")
        act = QUEUE.pop(0)
        if callable(act):
            act = act(text) or "retry"             # the amend door lands INSIDE the send
        entry["outcome"] = act
        if act == "deliver":
            return {"outcome": "delivered", "admission_id": "adm-fake-1",
                    "status": "queued"}
        if act == "unavailable":
            return {"outcome": "unavailable"}
        if act == "refused":
            return {"outcome": "refused", "reason": "fixture_refused"}
        return {"outcome": "retry", "reason": "session_busy"}

wf._native_wake = lambda: FakeNative()

# ---------------- 1. rungs still to fire: DEFERRED, and it RESOLVES ------------
r = mk_run("defer-rungs")
QUEUE[:] = ["retry", "retry", "deliver"]
v, out = call(wf._notify_terminal, r, "run.failed", nodes=NODES)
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
v2, out2 = call(wf._notify_terminal, r2, "run.failed", nodes=NODES)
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
def _amend_mid_send(_text=None):
    (r3 / "graph.json").write_text(json.dumps(
        {"name": "defer-amend", "nodes": NODES + [{"id": "extra", "type": "echo",
                                                   "output": "y"}]}))
    (r3 / "events.jsonl").open("a").write(
        json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")
QUEUE[:] = ["retry", "retry", _amend_mid_send, "deliver"]
v3, _ = call(wf._notify_terminal, r3, "run.done", nodes=NODES)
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
v3b, _ = call(wf._notify_terminal, r3, "run.done", nodes=NODES)
w3b = wake_rows(r3)
fresh = [x for x in w3b if x.get("delivered") is True]
check("the amended generation is NOT deduped by the settle: it POSTs and delivers",
      v3b == "delivered" and len(fresh) == 1
      and fresh[0].get("id") != attempted
      and POSTED[-1]["tid"] == fresh[0].get("id"), str(w3b[-2:]))
t3 = wfcommon.wake_tally(r3)
check("the two generations stay distinct instances in the tally",
      t3.get("delivered") == 1 and t3.get("missed") == 1, str(t3))

# ---------------- 3b. a dead append: the carry settles the ATTEMPTED id --------
# est-sy342.46 (r807d carried follow-up): the settle seam RE-DERIVED the id by
# scanning wake.jsonl for the last try-later row. When the terminal attempt's
# own append dies (WORKFLOW_WAKE_RECORD_FAILED — the attempted instance's row
# was never recorded), the scan stamps an OLDER open row: the wrong instance
# is settled, its retry path closes, and the instance the send actually
# attempted stays nowhere in the probe. The law: the id the send carried rides
# into the settle.
r3b = mk_run("defer-append-fault")
QUEUE[:] = ["retry"]
buf = io.StringIO()
with redirect_stdout(buf):
    v3b0 = wf.notify(r3b, "run.failed", key="gen-one")
old = wake_rows(r3b)[-1].get("id")
check("fixture: an unrelated open try-later row exists on the same event",
      v3b0 == "undelivered" and wake_rows(r3b)[-1].get("delivered") is False,
      f"{v3b0} {wake_rows(r3b)}")
_real_open, _fault = open, [False]
def _fail_append(path, mode="r", *a, **kw):
    if _fault[0] and path == r3b / "wake.jsonl" and mode == "a":
        _fault[0] = False
        raise OSError(28, "simulated failed wake append")
    return _real_open(path, mode, *a, **kw)
os.environ["WF_WAKE_TERMINAL_DELAYS"] = ""    # last-boundary shape: one attempt
QUEUE[:] = ["retry"]                          # the terminal send DOES post
_fault[0] = True
builtins.open = _fail_append
buf = io.StringIO()
errb = io.StringIO()
try:
    with redirect_stdout(buf), redirect_stderr(errb):
        v3b = wf._notify_terminal(r3b, "run.failed", key="gen-two", nodes=NODES)
finally:
    builtins.open = _real_open
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"
attempted = POSTED[-1]["tid"]
w3b = wake_rows(r3b)
check("the dead append is loud on stderr and never fatal",
      v3b == "undelivered" and "WORKFLOW_WAKE_RECORD_FAILED" in errb.getvalue(),
      f"{v3b} {errb.getvalue()[:160]}")
check("the settle stamps the id the send ATTEMPTED, not the scan's stale pick",
      w3b[-1].get("delivered") is None
      and w3b[-1].get("error_class") == "retry_exhausted"
      and w3b[-1].get("id") == attempted != old, str(w3b[-1:]))
check("the unrelated open row keeps its retry path (the settle never consumed it)",
      not any(x.get("id") == old and x.get("delivered") is not False
              for x in w3b[1:]), str(w3b))
_p0 = len(POSTED)
QUEUE[:] = ["deliver"]
with redirect_stdout(io.StringIO()):
    v3b1 = wf.notify(r3b, "run.failed", key="gen-one")
check("the older generation still re-drives and lands",
      v3b1 == "delivered" and len(POSTED) == _p0 + 1
      and POSTED[-1] == {"tid": old, "outcome": "deliver"}, str(POSTED[-1:]))
QUEUE[:] = ["retry"]
with redirect_stdout(io.StringIO()):
    v3b2 = wf.notify(r3b, "run.failed", key="gen-two")
check("the settled attempt dedupes: nowhere-ever, zero POSTs",
      v3b2 == "delivered" and QUEUE == ["retry"], str(v3b2))

# ---------------- 3c. a prep raise: an unsent instance keeps its first wake ----
# est-sy342.46 r1 (zap adversary): the carry publishes at the DELIVERY boundary,
# not at identity resolution. A raise between tid resolution and the
# _wake_deliver hand-off — an invalid-UTF-8 wake_protocol stamp: the proto
# read_text catches only OSError — returns undelivered with ZERO POSTs, and the
# exhausted ladder must settle nothing: settling the never-sent id would let
# the dedupe law swallow this instance's first real wake (the probe reports
# delivered with zero sends — the PR's own law inverted). The removed scan got
# this shape right by construction: a prep row carries no id, so the scan could
# never see an unsent instance.
r3c = mk_run("defer-prep-fault")
(r3c / "wake_protocol").write_bytes(b"\xff\xfe-not-a-valid-utf8-stamp")
os.environ["WF_WAKE_TERMINAL_DELAYS"] = ""    # last-boundary shape: one attempt
_p0 = len(POSTED)
QUEUE[:] = ["deliver"]                       # an eligible instance WOULD post
buf = io.StringIO()
with redirect_stdout(buf):
    v3c = wf._notify_terminal(r3c, "run.failed", key="gen-unsent", nodes=NODES)
w3c = wake_rows(r3c)
check("a prep raise is reported undelivered, id-less, zero POSTs, no settle row",
      v3c == "undelivered" and len(POSTED) == _p0 and QUEUE == ["deliver"]
      and len(w3c) == 1 and w3c[0].get("error_class") == "notify_prep"
      and "id" not in w3c[0]
      and not any(x.get("delivered") is None for x in w3c), str(w3c))
(r3c / "wake_protocol").write_text("runner-authored/v1")     # repaired stamp
with redirect_stdout(io.StringIO()):
    v3c1 = wf.notify(r3c, "run.failed", key="gen-unsent")
check("the never-delivered generation keeps first-wake eligibility: one real POST",
      v3c1 == "delivered" and len(POSTED) == _p0 + 1
      and POSTED[-1]["outcome"] == "deliver"
      and wake_rows(r3c)[-1].get("id") == POSTED[-1]["tid"]
      and wake_rows(r3c)[-1].get("delivered") is True,
      f"{v3c1} {POSTED[-1:]} {wake_rows(r3c)[-1:]}")
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"

# ---------------- 3d. an in-adapter raise: entering the send is not a result ---
# est-sy342.46 r2 (zap adversary, upheld by reconcile): _wake_deliver can raise
# in its OWN preparation (endpoint config expansion, the native seam) — zero
# POSTs, id-less notify_prep — so the carry must publish only when the attempt
# RETURNS a disposition. An id carried from a raise inside the adapter settles
# a never-POSTed instance, and the dedupe law swallows its first real wake: the
# scan era's law, one layer deeper. This section is the in-adapter half that
# 3c's wake_protocol fault (which raises BEFORE the call) cannot reach.
r3d = mk_run("defer-adapter-fault")
class _BoomNative:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        raise RecursionError("simulated self-referential platform config")
_real_native = wf._native_wake
wf._native_wake = lambda: _BoomNative()
os.environ["WF_WAKE_TERMINAL_DELAYS"] = ""    # last-boundary shape: one attempt
_p1 = len(POSTED)
QUEUE[:] = ["deliver"]
with redirect_stdout(io.StringIO()):
    v3d = wf._notify_terminal(r3d, "run.failed", key="gen-inadapter", nodes=NODES)
w3d = wake_rows(r3d)
wf._native_wake = _real_native
check("an in-adapter raise is undelivered, id-less, zero POSTs, no settle row",
      v3d == "undelivered" and len(POSTED) == _p1 and QUEUE == ["deliver"]
      and len(w3d) == 1 and w3d[0].get("error_class") == "notify_prep"
      and "id" not in w3d[0]
      and not any(x.get("delivered") is None for x in w3d), str(w3d))
with redirect_stdout(io.StringIO()):
    v3d1 = wf.notify(r3d, "run.failed", key="gen-inadapter")
check("the in-adapter-raised generation keeps first-wake eligibility: one real POST",
      v3d1 == "delivered" and len(POSTED) == _p1 + 1
      and POSTED[-1]["outcome"] == "deliver"
      and wake_rows(r3d)[-1].get("id") == POSTED[-1]["tid"]
      and wake_rows(r3d)[-1].get("delivered") is True,
      f"{v3d1} {POSTED[-1:]} {wake_rows(r3d)[-1:]}")
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"

# ---------------- 3e. mixed rungs: the settle closes the deferral it strands ---
# est-sy342.46 r3 (R6/R8, zap adversary): a first rung that POSTs try-later but
# loses its wake append leaves the deferral marker standing; a final rung that
# raises before delivery is id-less, so no later miss can ever name the tid and
# flip it (the flip loop lives in _notice_miss). The exhausted settle IS the
# last boundary — docs/notice-ledger.md: a deferral becomes `dropped` when the
# last attempt dies, never later than the runner. Without closing it here, the
# marker promises a re-drive forever that the dedupe law already forbids: a
# post-repair re-drive reports the settled tid nowhere-ever with zero POSTs and
# the deferred row never resolves.
r3e = mk_run("defer-mixed-rung")
def _poison(text):
    raise RecursionError("simulated final-rung in-adapter raise")
_real_open_e = builtins.open
_fault_e = [False]
def _fail_append_e(path, mode="r", *a, **kw):
    if _fault_e[0] and path == r3e / "wake.jsonl" and mode == "a":
        _fault_e[0] = False
        raise OSError(28, "simulated failed wake append")
    return _real_open_e(path, mode, *a, **kw)
_p3e0 = len(POSTED)
QUEUE[:] = ["retry", _poison, _poison]           # rung 1 posts try-later; every
                                                 # later rung dies before delivery
_fault_e[0] = True
builtins.open = _fail_append_e
buf = io.StringIO()
try:
    with redirect_stdout(buf), redirect_stderr(io.StringIO()):
        v3e = wf._notify_terminal(r3e, "run.failed", key="gen-mixed", nodes=NODES)
finally:
    builtins.open = _real_open_e
tid3e = POSTED[_p3e0]["tid"]                      # rung 1's attempted instance
mk3e = [r for r in marker(r3e) if r.get("tid") == tid3e]
# est-sy342.73(2) migration: the entry-counting fake records the two raised
# rungs too (each ENTERED the transport; the script was consumed) — under the
# old dequeue-first fake those POSTs vanished unrecorded. The ledger law is
# unchanged (est-sy342.46 r2: entering the send is no disposition — zero
# disposition rows below); only the fake's instrumentation now sees them.
check("mixed-rung shape: undelivered, one dispositioned POST plus two raised "
      "entries the fake still counts (outcome 'unscripted'), settle rides "
      "the carried id",
      v3e == "undelivered" and len(POSTED) == _p3e0 + 3
      and [POSTED[_p3e0]["outcome"]] + [p.get("outcome")
                                        for p in POSTED[_p3e0 + 1:]]
      == ["retry", "unscripted", "unscripted"]
      and {p["tid"] for p in POSTED[_p3e0:_p3e0 + 3]} == {tid3e}
      and wake_rows(r3e)[-1].get("error_class") == "retry_exhausted"
      and wake_rows(r3e)[-1].get("id") == tid3e, f"{v3e} {wake_rows(r3e)}")
check("the settle closes the stranded deferral as dropped (ledger contract)",
      len(mk3e) == 1 and mk3e[0]["outcome"] == "dropped", str(marker(r3e)))
_e3e = [e for e in miss_events(r3e) if e.get("event") == "notice.drop"]
check("the abandonment names the loss where losses are read: one notice.drop"
      " event from the flipped row's own fields, one WORKFLOW_NOTICE_DROP line",
      len(_e3e) == 1 and _e3e[0].get("notice_event") == "run.failed"
      and _e3e[0].get("error_class") == "native_retry"
      and buf.getvalue().count("WORKFLOW_NOTICE_DROP") == 1,
      f"{miss_events(r3e)} {buf.getvalue()[:200]}")
_p3e = len(POSTED)
QUEUE[:] = ["deliver", _poison]     # poison stands guard: a real POST means the
                                    # dedupe law failed, not just a marker issue
with redirect_stdout(io.StringIO()):
    v3e1 = wf.notify(r3e, "run.failed", key="gen-mixed")
check("re-drive after repair: the settled tid dedupes nowhere-ever, zero POSTs"
      " (est-sy342.73(2): not even an entry — the fake was never entered; the"
      " guard script is untouched), and the marker holds no open deferral",
      v3e1 == "delivered" and len(POSTED) == _p3e
      and QUEUE == ["deliver", _poison]
      and not any(r.get("outcome") == "deferred" for r in marker(r3e)),
      f"{v3e1} {POSTED[-3:]} {marker(r3e)}")

# ---------------- 3f. a dying REPORT may not relabel an accepted delivery ------
# est-sy342.46 r4 (R6/R8, zap adversary): _wake_append's never-raises law IS
# the contract, but the WORKFLOW_WAKE_RECORD_FAILED report inside its
# `except OSError` can itself raise (EPIPE on stderr during runner shutdown).
# The raise escaped into notify's broad handler — an accepted wake read as a
# prep failure, the carry re-armed the ladder (a second POST of a delivered
# notice), and exhaustion tombstoned retry_exhausted under the DELIVERED id:
# the false-miss-at-the-settle-boundary class this PR exists to kill.
r3f = mk_run("defer-report-fault")
_real_open_f = builtins.open
_fault_f = [False]
def _fail_append_f(path, mode="r", *a, **kw):
    if _fault_f[0] and path == r3f / "wake.jsonl" and mode == "a":
        _fault_f[0] = False
        raise OSError(28, "simulated failed wake append")
    return _real_open_f(path, mode, *a, **kw)
class _PipeDead:
    def write(self, *a, **kw):
        raise BrokenPipeError(32, "simulated EPIPE on the report")
    def flush(self, *a, **kw):
        raise BrokenPipeError(32, "simulated EPIPE on the report flush")
_p3f = len(POSTED)
QUEUE[:] = ["deliver", "deliver"]                # a re-drive would POST a SECOND
_fault_f[0] = True                               # time; the fix leaves it unused
builtins.open = _fail_append_f
_real_err_f = sys.stderr
sys.stderr = _PipeDead()
try:
    with redirect_stdout(io.StringIO()):
        v3f = wf._notify_terminal(r3f, "run.failed", key="gen-report", nodes=NODES)
finally:
    sys.stderr = _real_err_f
    builtins.open = _real_open_f
check("accepted delivery + dead append + dead report: verdict stays delivered,"
      " exactly one POST, no prep row, no tombstone, no deferral",
      v3f == "delivered" and len(POSTED) == _p3f + 1 and len(QUEUE) == 1
      and wake_rows(r3f) == []
      and marker(r3f) == [],
      f"{v3f} {POSTED[_p3f:]} {wake_rows(r3f)} {marker(r3f)}")

# ---- 3g (r5 R6/R7): the never-raises law must survive the CLOSED-stream
# class, and abandonment naming must be isolated per row and channel.
# (a) two deferrals under the one attempted id + a stdout fault on the FIRST
# WORKFLOW_NOTICE_DROP line: the second row's events.jsonl name must survive
# the first row's stdout death (b3e0225 aborts the loop — one event, zero
# lines; the fix reports 2 events, the fault counted, both rows dropped).
# (b) the §3f twin where the report stream is CLOSED, not broken: a closed
# text stream raises ValueError (no OSError relation), so the r4 guard alone
# still escapes into notify's broad handler — accepted wake re-labeled, the
# adapter re-entered, delivered id tombstoned. Red-first at b3e0225. ----
class _OneDropFault(io.StringIO):
    def __init__(self):
        super().__init__()
        self.faults = 0
    def write(self, s):
        if s.startswith("WORKFLOW_NOTICE_DROP") and not self.faults:
            self.faults += 1
            raise BlockingIOError(11, "simulated one-shot stdout fault on a drop line")
        return super().write(s)

class _ClosedErr(io.TextIOBase):
    def write(self, *a):
        raise ValueError("simulated closed stream")
    def flush(self):
        raise ValueError("simulated closed stream")

r3g = mk_run("defer-name-fault")
_p3g = len(POSTED)
_buf3g = _OneDropFault()
_real_deliver_3g = wf._wake_deliver
_att3g = []
def _transport_3g(rec, sid, text, tid, owner=None, run=None):
    _att3g.append(tid)
    if len(_att3g) == 3:
        raise OSError(32, "simulated: final rung never returned a disposition")
    rec["error_class"] = ["native_retry", "transport_error"][len(_att3g) - 1]
    return False
wf._wake_deliver = _transport_3g
try:
    with redirect_stdout(_buf3g):
        v3g = wf._notify_terminal(r3g, "run.failed", key="gen-name",
                                  graph={"nodes": []})
finally:
    wf._wake_deliver = _real_deliver_3g
ev3g = miss_events(r3g)
_mk3g = marker(r3g)
check("3g abandonment survives a stdout fault per row and channel: BOTH rows' "
      "notice.drop events land despite the first drop-line fault; both marker "
      "rows dropped; the fault itself counted (silent-safe miss)",
      len(_mk3g) == 2 and all(r.get("outcome") == "dropped" for r in _mk3g)
      and len([e for e in ev3g if e["event"] == "notice.drop"]) == 2
      and _buf3g.faults == 1
      and len(set(_att3g)) == 1
      and all(r.get("tid") == _att3g[0] for r in _mk3g),
      f"{v3g} {ev3g} {_mk3g} faults={_buf3g.faults}")
check("3g exactly ONE drop line reaches stdout — the faulted first write is "
      "gone, the healthy second row's line lands (pre-fix: zero lines)",
      sum(1 for l in _buf3g.getvalue().splitlines()
          if l.startswith("WORKFLOW_NOTICE_DROP")) == 1, _buf3g.getvalue()[:200])
r3g2 = mk_run("defer-closed-stderr")
_p3g2 = len(POSTED)
QUEUE[:] = ["deliver", "deliver"]
_real_open_g = builtins.open
class _FailAppendG:
    def __init__(self):
        self.armed = True
    def __call__(self, path, mode="r", *a, **kw):
        if self.armed and str(path).endswith("wake.jsonl") and mode == "a":
            self.armed = False
            raise OSError(28, "simulated ENOSPC at the disposition append")
        return _real_open_g(path, mode, *a, **kw)
_gf = _FailAppendG()
builtins.open = _gf
_real_err_g = sys.stderr
sys.stderr = _ClosedErr()
try:
    with redirect_stdout(io.StringIO()):
        v3g2 = wf._notify_terminal(r3g2, "run.failed", key="gen-closed", nodes=NODES)
finally:
    sys.stderr = _real_err_g
    builtins.open = _real_open_g
check("3g closed stderr (ValueError class, not OSError): accepted wake stays "
      "delivered, exactly one POST, zero ledger rows (no tombstone of the "
      "delivered id), no deferral",
      v3g2 == "delivered" and len(POSTED) == _p3g2 + 1 and len(QUEUE) == 1
      and wake_rows(r3g2) == [] and marker(r3g2) == [],
      f"{v3g2} {POSTED[_p3g2:]} {wake_rows(r3g2)} {marker(r3g2)}")

# ---- 3i (r6 R6): the APPEND itself is one layer deeper of the same law.
# Under a non-UTF-8 default locale the ledger's f.write raises UnicodeEncode-
# Error (a ValueError, no OSError relation): the OSError-only append guard let
# it escape into notify's prep handler, re-labeling an ACCEPTED wake — and
# THIS head's carry turns the relabel into a FALSE TOMBSTONE of the delivered
# id (a delta the base never had: base mislabels too, but settles nothing).
# A non-serializable field is the deterministic stand-in for the locale fault:
# the same error class through the same seam, without interpreter env games.
# Red-first at 51bf7cc9 (guard = except OSError); green with the widened
# guard: delivered, ONE POST, zero ledger rows, no deferral, the miss loud on
# stderr. ----
r3i = mk_run("defer-encode-fault")
_p3i = len(POSTED)
_real_open_i = builtins.open
class _FailAppendI:
    def __init__(self):
        self.armed = True
    def __call__(self, path, mode="r", *a, **kw):
        if self.armed and str(path).endswith("wake.jsonl") and mode == "a":
            self.armed = False
            raise UnicodeEncodeError("ascii", "\u2014", 0, 1,
                                     "simulated C-locale ledger fault")
        return _real_open_i(path, mode, *a, **kw)
builtins.open = _FailAppendI()
_real_err_i = sys.stderr
_errbuf_i = io.StringIO()
sys.stderr = _errbuf_i
QUEUE[:] = ["deliver", "deliver"]
try:
    with redirect_stdout(io.StringIO()):
        v3i = wf._notify_terminal(r3i, "run.failed", key="gen-locale", nodes=NODES)
finally:
    sys.stderr = _real_err_i
    builtins.open = _real_open_i
check("3i UnicodeEncodeError at the append (ValueError class): accepted wake "
      "stays delivered, exactly one POST, zero ledger rows (NO false "
      "tombstone of the delivered id), no deferral, and the record failure "
      "is loud on stderr",
      v3i == "delivered" and len(POSTED) == _p3i + 1 and len(QUEUE) == 1
      and wake_rows(r3i) == [] and marker(r3i) == []
      and "WORKFLOW_WAKE_RECORD_FAILED" in _errbuf_i.getvalue(),
      f"{v3i} {POSTED[_p3i:]} {wake_rows(r3i)} {marker(r3i)} {_errbuf_i.getvalue()[:120]}")

# ---------------- 3h (r6): a tid-CHANGING amend mid-ladder strands NOTHING -----
# est-sy342.46 r6 (the deep reconcile at 0c9ac1d): the r3 abandonment named only
# the tid carried in tid_out, so a deferral armed under tid A, followed by an
# amend that recomputes the id to B before the final rung, closed B and left A's
# rows `deferred` forever: the later miss's flip loop keys on B, no boundary of
# the runner can ever name A again, and the marker promises a re-drive the
# dedupe law already forbids — the exact stranding class this PR exists to kill,
# one seam narrower than r3. The law, whole: the terminal settle is the LAST
# boundary for every deferral ITS LADDER carried — whatever tid each rides, it
# flips to `dropped` with the settle, named from its row's own fields (docs/
# notice-ledger.md: a deferral may not outlive the runner). The abandonment
# names exactly the ids that rode `tid_out` at a delivery-RESULT boundary —
# NOT marker-wide, NOT event-wide: a deferral another arm holds (an open
# cascade record, an armed trailing re-check) rides a tid this ladder never
# carried, and the last-boundary drain owns that re-drive — the §8/§8b/§8c
# fixtures. r6 measured the marker-wide read stealing that leg: §8's refused
# and §8b's delivered faces red.
r3h = mk_run("defer-tid-change")
def _amend_r3h(_text=None):
    (r3h / "graph.json").write_text(json.dumps(
        {"name": "defer-tid-change", "nodes": NODES + [{"id": "extra", "type": "echo",
                                                        "output": "y"}]}))
    (r3h / "events.jsonl").open("a").write(
        json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")
_p3h = len(POSTED)
QUEUE[:] = ["retry",                        # neighbour: gate.question defers under
                                            # an armed trailing re-check
            "retry",                        # rung 1 defers under A
            _amend_r3h,                     # rung 2 POSTs A; the amend lands INSIDE
            "retry"]                        # rung 3 rides B, retry_queued=False
with redirect_stdout(io.StringIO()):        # the neighbour's admitted send: one
    wf.notify(r3h, "gate.question", key="q",  # POST, deferred — the DRAIN's property,
              node="g1", retry_queued=True)  # never the settle's
NEIGH = POSTED[_p3h]["tid"]
buf3h = io.StringIO()
with redirect_stdout(buf3h):
    v3h = wf._notify_terminal(r3h, "run.failed", nodes=NODES)
w3h = wake_rows(r3h)
_old3h, _new3h = POSTED[_p3h + 1]["tid"], POSTED[_p3h + 3]["tid"]
check("3h fixture: the mid-ladder amend changed the computed tid (sends A,A,B)",
      v3h == "undelivered" and _old3h != _new3h
      and [p["tid"] for p in POSTED[_p3h + 1:_p3h + 4]] == [_old3h, _old3h, _new3h],
      str(POSTED[_p3h:]))
check("3h the settle still rides the ATTEMPTED id (r6 widens the abandon, "
      "never the ledger stamp)",
      w3h[-1].get("delivered") is None
      and w3h[-1].get("error_class") == "retry_exhausted"
      and w3h[-1].get("id") == _new3h, str(w3h[-1:]))
check("3h the settle ends with ZERO open deferrals for its ladder: the OLD tid's "
      "rows strand no promise — while a deferral another arm holds stands "
      "(the last-boundary drain owns that re-drive)",
      [r.get("outcome") for r in marker(r3h)] ==
      ["deferred", "dropped", "dropped", "dropped"]
      and marker(r3h)[0].get("tid") == NEIGH
      and marker(r3h)[0].get("event") == "gate.question"
      and not any(r.get("outcome") == "deferred" and r.get("event") == "run.failed"
                  for r in marker(r3h)),
      str(marker(r3h)))
_drops3h = [e for e in miss_events(r3h) if e["event"] == "notice.drop"]
check("3h every closed deferral is named where losses are read: the final "
      "rung's drop plus one notice.drop event and one stdout line per flipped "
      "row, from each row's own fields",
      len(_drops3h) == 3 and all(e.get("notice_event") == "run.failed"
                                 and e.get("error_class") == "native_retry"
                                 for e in _drops3h)
      and buf3h.getvalue().count("WORKFLOW_NOTICE_DROP") == 3,
      f"{miss_events(r3h)} {buf3h.getvalue()[:250]}")

# ---- 3j (r7 B1/B2): the closing leg must exist on EVERY terminal exit, and
# the ledger view must not lag the marker. r6's abandonment fired only on the
# EXHAUSTED exit, and its settle row named only the LAST carried id: replay
# the A→(amend)→B shape with B=delivered and B=unavailable — A's deferrals
# stranded `deferred` with unsettled=1 on both, and even on B=retry the
# marker said `dropped` while A's LEDGER row stayed try-later (wake_tally
# unsettled=1, no runner left). Fix: per-id settle rows on the exhausted leg
# and a resolve leg on the other two exits. Reads BOTH views: marker rows AND
# wfcommon.wake_tally. Red-first at e133fb72. ----
def _amend_j(run):
    def _hook(_text=None):
        (run / "graph.json").write_text(json.dumps(
            {"name": run.name, "nodes": NODES + [{"id": "extra", "type": "echo",
                                                  "output": "y"}]}))
        (run / "events.jsonl").open("a").write(
            json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")
    return _hook

for _exit, _tok, _want in (("delivered", "deliver",
                            {"delivered": 1, "missed": 1, "unsettled": 0,
                             "suppressed": 0}),
                           ("nowhere", "unavailable",
                            {"delivered": 0, "missed": 2, "unsettled": 0,
                             "suppressed": 0}),
                           ("exhausted", "retry",
                            {"delivered": 0, "missed": 2, "unsettled": 0,
                             "suppressed": 0})):
    rj = mk_run("defer-exit-" + _exit)
    QUEUE[:] = ["retry", _amend_j(rj), _tok]
    with redirect_stdout(io.StringIO()):
        vj = wf._notify_terminal(rj, "run.failed", nodes=NODES)
    _idA = POSTED[-3]["tid"]
    _idB = POSTED[-1]["tid"]
    _rowsj = [r for r in wake_rows(rj) if r.get("id") == _idA]
    check(f"3j {_exit} exit closes the SUPERSEDED id on BOTH views: A's "
          "marker rows left no deferral, A carries a settle row in the "
          f"ledger, tally {_want}",
          _idA != _idB
          and not any(r.get("outcome") == "deferred"
                      and r.get("event") == "run.failed" for r in marker(rj))
          and _rowsj and _rowsj[-1].get("delivered") is None
          and _rowsj[-1].get("error_class") == "retry_exhausted"
          and wfcommon.wake_tally(rj) == _want,
          f"{vj} {marker(rj)} {_rowsj[-1:]} {wfcommon.wake_tally(rj)}")

# ---- 3k (r9 B1): a NON-MONOTONE id sequence settles by IDENTITY, not position.
# The closing leg picked its exempt instance with `_ids[:-1]`, which assumes the id
# the exit settled rides LAST in carry order. An amend whose events.jsonl read fails
# open (the documented `_wake_rev` degradation: an unreadable ledger reads rev 0)
# recomputes the id BACKWARD, so the delivered generation rides FIRST in dedupe
# order: the slice tombstoned A over its own accepted delivery — the read model then
# reports a wake that DID land as a miss — and left the genuinely superseded B
# `deferred` with no boundary left to name it. The law: exclude `carried["tid"]`,
# never a slice. Red-first at e1210a71 (A's last row delivered:null, tally
# delivered=0/missed=1/unsettled=1).
r3k = mk_run("defer-backslide")
_ORIG3K = (r3k / "graph.json").read_text()


def _amend_k(_text=None):                         # a readable amend: fp AND rev move
    (r3k / "graph.json").write_text(json.dumps(
        {"name": r3k.name, "nodes": NODES + [{"id": "extra", "type": "echo",
                                              "output": "y"}]}))
    (r3k / "events.jsonl").open("a").write(
        json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")


def _revert_blind_k(_text=None):                  # an amend the runner CANNOT read:
    (r3k / "graph.json").write_text(_ORIG3K)      # the definition reverts (A→B→A)
    with (r3k / "events.jsonl").open("ab") as _f:  # and the rev read fails open
        _f.write(b"\xff-blind-amend\n")           # to rev 0 (F3, documented)


os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0,0"   # four rungs
QUEUE[:] = ["retry", _amend_k, _revert_blind_k, "deliver"]
buf3k = io.StringIO()
try:
    with redirect_stdout(buf3k):
        v3k = wf._notify_terminal(r3k, "run.failed", nodes=NODES)
finally:                                          # repair the ledger for readers
    (r3k / "events.jsonl").write_bytes(b"".join(
        ln + b"\n" for ln in (r3k / "events.jsonl").read_bytes().splitlines()
        if b"\xff" not in ln))
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"
_A3K, _B3K = POSTED[-4]["tid"], POSTED[-2]["tid"]
check("3k fixture: the blind amend recomputed the id BACKWARD (sends A,A,B,A "
      "and the exit delivers the FIRST id)",
      v3k == "delivered" and _A3K != _B3K
      and [p["tid"] for p in POSTED[-4:]] == [_A3K, _A3K, _B3K, _A3K],
      str(POSTED[-4:]))
_a3k = [r for r in wake_rows(r3k) if r.get("id") == _A3K]
_b3k = [r for r in wake_rows(r3k) if r.get("id") == _B3K]
check("3k the exit settles its OWN id: A's last row stays delivered:true, B "
      "gains the settle row, and the tally settles B without losing A",
      _a3k[-1].get("delivered") is True
      and _b3k[-1].get("delivered") is None
      and _b3k[-1].get("error_class") == "retry_exhausted"
      and wfcommon.wake_tally(r3k) == {"delivered": 1, "missed": 1,
                                       "unsettled": 0, "suppressed": 0},
      f"{_a3k[-1:]} {_b3k[-1:]} {wfcommon.wake_tally(r3k)}")
_drops3k = [e for e in miss_events(r3k) if e["event"] == "notice.drop"]
check("3k the marker agrees per id and names one loss: A resolves delivered, "
      "the superseded B lands dropped with ONE notice.drop and one stdout line "
      "(the accepted delivery gains no drop)",
      [(r.get("outcome"), r.get("tid")) for r in marker(r3k)]
      == [("delivered", _A3K), ("delivered", _A3K), ("dropped", _B3K)]
      and len(_drops3k) == 1 and _drops3k[0].get("notice_event") == "run.failed"
      and buf3k.getvalue().count("WORKFLOW_NOTICE_DROP") == 1,
      f"{marker(r3k)} {_drops3k} {buf3k.getvalue()[:200]}")

# ---- 3l (r9 B2): a SKIPPED exit attempted nothing, so it exempts nothing.
# Suppression returns before the delivery-RESULT boundary, so the carry holds only
# the earlier rung's id and the exit settled none of it — the slice exempted the one
# id still open and A stranded `deferred` with unsettled=1 at terminal return: §3j's
# class on the one exit §3j did not loop over. Red-first at e1210a71 (the deferred
# run.done row survives; A's ledger row stays try-later).
r3l = mk_run("defer-silent-exit")


def _silent_amend_l(_text=None):                  # the amend SELECTS a committed
    _n = NODES + [{"id": "v", "type": "echo", "output": "x"}]       # [SILENT] verdict
    (r3l / "graph.json").write_text(json.dumps(                     # and moves fp+rev
        {"name": r3l.name, "result": "v", "nodes": _n}))
    _byid = {n["id"]: n for n in _n}
    (r3l / "nodes" / "v.json").write_text(json.dumps(
        {"status": "done", "output": "nothing to report [SILENT]",
         "efp": wfcommon.efp(_byid, _byid["v"]),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    (r3l / "events.jsonl").open("a").write(
        json.dumps({"ts": "amend", "event": "graph.amended"}) + "\n")


_p3l = len(POSTED)
QUEUE[:] = ["retry"]                              # neighbour: the DRAIN's deferral
with redirect_stdout(io.StringIO()):
    wf.notify(r3l, "gate.question", key="q", node="g1", retry_queued=True)
NEIGH3L = POSTED[_p3l]["tid"]
QUEUE[:] = ["retry", _silent_amend_l, "retry"]    # rung 2 POSTs A; the verdict lands
                                                  # INSIDE it; rung 3 suppresses
buf3l = io.StringIO()
with redirect_stdout(buf3l):
    v3l = wf._notify_terminal(r3l, "run.done", nodes=NODES)
_A3L = POSTED[_p3l + 1]["tid"]
_a3l = [r for r in wake_rows(r3l) if r.get("id") == _A3L]
check("3l fixture: the amended successor is suppressed with no transport "
      "call on the suppressed rung (the ladder exits 'skipped' carrying one "
      "rung-1 id)",
      v3l == "skipped" and QUEUE == ["retry"] and _A3L == POSTED[_p3l + 2]["tid"]
      and any(r.get("suppressed") == "silent_marker" for r in wake_rows(r3l)),
      f"{v3l} {QUEUE} {wake_rows(r3l)}")
check("3l the skipped exit closes the id ITS LADDER carried on BOTH views: A "
      "gains the settle row, no run.done marker row stays deferred, and the one "
      "unsettled instance is the neighbour the last-boundary drain owns",
      _a3l[-1].get("delivered") is None
      and _a3l[-1].get("error_class") == "retry_exhausted"
      and not any(r.get("outcome") == "deferred"
                  and r.get("event") == "run.done" for r in marker(r3l))
      and marker(r3l)[0].get("outcome") == "deferred"
      and marker(r3l)[0].get("tid") == NEIGH3L
      and wfcommon.wake_tally(r3l) == {"delivered": 0, "missed": 1,
                                       "unsettled": 1, "suppressed": 1},
      f"{v3l} {_a3l[-1:]} {marker(r3l)} {wfcommon.wake_tally(r3l)}")
check("3l the closed deferral is named where losses are read: one notice.drop "
      "event and one stdout line PER flipped row (both rungs armed a deferral "
      "under A, so both are named)",
      len([e for e in miss_events(r3l) if e["event"] == "notice.drop"
           and e.get("notice_event") == "run.done"]) == 2
      and buf3l.getvalue().count("WORKFLOW_NOTICE_DROP") == 2,
      f"{miss_events(r3l)} {buf3l.getvalue()[:200]}")

# ---- 3m (est-sy342.71, #824 verdict follow-up): a SIBLING WRITER settles the
# previously carried id BETWEEN RUNGS. The fast path the r9 review named:
# notify can return delivered from the settled-ledger dedupe WITHOUT publishing
# a new carry id. Interleave: rung 1 POSTs try-later under id A and arms the
# deferral marker; the exit ladder then sleeps between rungs, and the sibling
# lands its settle fact (a delivered:true ledger row — a sibling whose settle
# leg was killed after the disposition append, the est-sy342.48 pass-2 shape)
# DURING that sleep, i.e. between the two ledger reads `notify` performs. Rung
# 2's dedupe read must then see A settled and return "delivered" BEFORE the
# text/POST leg: zero new POSTs (the scripted re-drive stays unconsumed), zero
# new ledger rows, the delivered close leg tombstones nothing, and the marker
# flip rides that same read's reconcile — so the ledger and the marker agree
# with no second writer ever touching notice_drop.json.
r3m = mk_run("defer-sibling-settle")
_p3m = len(POSTED)
_sib3m = []                          # rung 1's carried id, read at the seam
_real_sleep_3m = wf.time.sleep


def _sibling_between_rungs(_delay):
    if not _sib3m:                   # fires in the ONE sleep between rungs
        _sib3m.append(POSTED[-1]["tid"])
        wf._wake_append(r3m, {"ts": "sibling", "event": "run.failed",
                              "run_id": r3m.name, "id": _sib3m[0],
                              "delivered": True})   # ledger fact ONLY: no
                                                    # _notice_settle call —
                                                    # the flip must come from
                                                    # the dedupe read itself
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"        # bounded, wall-free
QUEUE[:] = ["retry", "deliver", "deliver"]           # rung 1 try-later; the
                                                     # rest guards the fast path
buf3m = io.StringIO()
try:
    wf.time.sleep = _sibling_between_rungs    # type: ignore[assignment]
    with redirect_stdout(buf3m):
        v3m = wf._notify_terminal(r3m, "run.failed", nodes=NODES)
finally:
    wf.time.sleep = _real_sleep_3m
_A3M = _sib3m[0]
check("3m the ladder exits delivered off the sibling's settle: exactly one "
      "POST (the rung-1 attempt), the scripted re-drive never consumed — the "
      "fast path publishes no new carry id and enters the transport not once",
      v3m == "delivered" and len(POSTED) == _p3m + 1
      and QUEUE == ["deliver", "deliver"] and POSTED[_p3m]["tid"] == _A3M,
      f"{v3m} {POSTED[_p3m:]} {QUEUE}")
check("3m the ledger holds exactly rung 1's try-later row plus the sibling's "
      "settle row: the fast-path rung wrote no disposition row and the "
      "delivered close leg appended no tombstone",
      [(r.get("id"), r.get("delivered")) for r in wake_rows(r3m)]
      == [(_A3M, False), (_A3M, True)], str(wake_rows(r3m)))
check("3m the marker agrees with the ledger: the rung-1 deferral resolved "
      "delivered from the dedupe read's reconcile, no loss was named, the "
      "tally counts one delivered instance, and no stale drop suffix rides on",
      [(r.get("outcome"), r.get("tid")) for r in marker(r3m)]
      == [("delivered", _A3M)]
      and [e["event"] for e in miss_events(r3m)] == ["notice.deferred"]
      and "WORKFLOW_NOTICE_DROP" not in buf3m.getvalue()
      and wfcommon.wake_tally(r3m) == {"delivered": 1, "missed": 0,
                                       "unsettled": 0, "suppressed": 0}
      and wf._notice_drop_suffix(r3m) == "",
      f"{marker(r3m)} {miss_events(r3m)} {wfcommon.wake_tally(r3m)}")

# ---------------- 4. once-per-wave straggler miss: a LOSS, not a deferral ------
r4 = mk_run("defer-straggler")
QUEUE[:] = ["retry", "deliver"]
v4, out4 = call(wf.notify, r4, "fanout.stragglers", key="cohort-a", node="g1")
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
_, fout = call(wf.finalize, r4, {"name": "defer-straggler", "nodes": NODES}, "done")
fline = [l for l in fout.splitlines() if l.startswith("WORKFLOW_DONE")]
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
call(wf.notify, r5, "node.action_required", key="k5", node="a1",
     cascade={"root": "a1", "members": []})
check("the scheduler's leading notice (its cascade record stays open) defers",
      marker(r5) and marker(r5)[-1].get("outcome") == "deferred"
      and miss_events(r5)[-1]["event"] == "notice.deferred", str(marker(r5)))
call(wf.notify, r5, "node.action_required", key="k5b", node="a2",
     cascade={"root": "a2", "members": []}, retry_queued=False)
check("the same notice at the runner's last boundary (finalize drain) is a loss",
      marker(r5)[-1].get("outcome") == "dropped"
      and miss_events(r5)[-1]["event"] == "notice.drop"
      and miss_events(r5)[-1].get("notice_event") == "node.action_required",
      str(miss_events(r5)))

# ---------------- 6. a true non-retrying failure remains a DROP -----------------
r6 = mk_run("drop-nowhere")          # native not ready -> legacy -> no endpoint
QUEUE[:] = ["unavailable"]
v6, out6 = call(wf.notify, r6, "gate.held", key="g1:abc", node="g1")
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
call(wf.notify, r7, "gate.held", key="g1:abc", node="g1")
evs7 = miss_events(r7)
check("a busy-owner gate.held with no armed re-drive reports the LOSS (main's "
      "truth): no notice.deferred exists for it",
      len(evs7) == 1 and evs7[0]["event"] == "notice.drop"
      and evs7[0].get("error_class") == "native_retry", str(evs7))

# ---------------- 8. the REAL blocked runner settles its deferrals -------------
# r807 must_fix (a): the rc11-reskin-v2 field shape replayed through wf.main
# itself — a precommitted failed root with an unstartable descendant, so the
# scheduler takes the blocked-by-failed exit and NO finalize runs. The
# actionable cascade notices all miss (they defer: the open record IS an
# armed re-drive for the NEXT pass) and the terminal run.failed misses on a
# disabled ladder (the captured field env). At 1b5fc6ef the runner returned
# with every actionable marker row still `deferred` — a retry promise no
# pass would ever honor while main named those same misses drops. The fix:
# the failed-close exits (aborted/blocked-by-failed/dead end/effect receipt/
# graph stuck) run finalize's last-boundary drain after the `_recheck_or`
# gate — each open deferral re-notify is honored (delivered) or reported as
# the drop, once, and rides the drop-suffix machinery the wake: line reads.
_REAL_ATTRS = {k: getattr(wf, k) for k in
               ("_boot_sweep", "_set_subreaper", "_sweep_orphans", "run_agent_node")}

def _drive_blocked_close(name, queue):
    """Seed the failure notice through the same observer the runner uses,
    then run the ACTUAL scheduler/exit path (wf.main) to the blocked
    verdict. Delays '0' = disabled exit ladder, the captured field shape:
    one terminal send, then the settle row."""
    nodes = [{"id": "root", "type": "agent", "goal": "fail (precommitted)"},
             {"id": "blocked", "type": "agent", "goal": "cannot start",
              "after": ["root"]}]
    byid = {n["id"]: n for n in nodes}
    r = _seed(name, nodes)
    (r / "nodes" / "root.json").write_text(json.dumps(
        {"status": "failed", "error": "fixture failure", "error_class": "timeout",
         "attempts": 1, "fp_rule_version": wfcommon.FP_RULE_VERSION,
         "efp": wfcommon.efp(byid, byid["root"])}))
    QUEUE[:] = list(queue)
    del POSTED[:]
    buf = io.StringIO()
    old = os.environ.get("WF_WAKE_TERMINAL_DELAYS")
    os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0"
    wf._boot_sweep = lambda *a, **k: None
    wf._set_subreaper = lambda *a, **k: False
    wf._sweep_orphans = lambda *a, **k: None
    wf.run_agent_node = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("the blocked fixture must not spawn a node"))
    try:
        with redirect_stdout(buf):
            assert wf._notify_node_failure(r, "root") == "undelivered"
            reason = wf.main(r.name)
    finally:
        if old is None:
            os.environ.pop("WF_WAKE_TERMINAL_DELAYS", None)
        else:
            os.environ["WF_WAKE_TERMINAL_DELAYS"] = old
        for _k, _v in _REAL_ATTRS.items():
            setattr(wf, _k, _v)
    return r, reason, buf.getvalue()

def _script(node_seq, terminal_seq):
    """est-sy342.36 re-vehicle: with the ONE bounded notice drain the NUMBER
    of cascade redrives per pass is bounded (one attempt per open record per
    scan) but coalescing-dependent — the pass-head drain and the states-loop
    handoff observation collapse into one scan or spend two depending on
    thread timing. An event-keyed transport script keeps the leg
    deterministic under both: successive node.action_required sends take
    node_seq (last item repeats), terminal run.failed sends take
    terminal_seq (last item repeats). The marker/tally lines the legs pin are
    the same bytes main produced."""
    cs = {"n": 0, "t": 0}
    def act(text):
        m = re.search(r' event="([^"]+)" ', text)
        evx = m.group(1) if m else "node.action_required"
        if evx == "node.action_required":
            i, seq = cs["n"], node_seq
            cs["n"] += 1
        else:
            i, seq = cs["t"], terminal_seq
            cs["t"] += 1
        a = seq[min(i, len(seq) - 1)]
        return a(text) if callable(a) else a
    return act

r8 = _drive_blocked_close("defer-blocked-drop",
                          [_script(["retry", "retry", "refused", "refused"],
                                    ["refused"])] * 8)
check("the seeded + redriven actionable misses defered and the terminal "
      "close blocked the run", r8[1] == "blocked by failed root", r8[1])
evs8 = miss_events(r8[0])
drops8 = [e for e in evs8 if e["event"] == "notice.drop"
          and e.get("notice_event") == "node.action_required"]
check("the blocked exit REPORTS the actionable loss: notice.drop beside the "
      "terminal close, as main's replay of the same transport did",
      len(drops8) == 1 and drops8[0].get("error_class") == "native_refused",
      str(evs8))
_m8 = marker(r8[0])
_tids8 = {m["tid"] for m in _m8 if m.get("class") == "native_retry"}
check("no deferral outlives the runner: every actionable marker row closed "
      "to dropped, exactly once, none left promised",
      all(m.get("outcome") == "dropped" for m in _m8)
      and len(_tids8) == 1 and sum(1 for m in _m8 if m["tid"] in _tids8) in (3, 4),
      str(_m8))
check("stdout names the actionable drop (a consumer sees the loss, not a "
      "phantom retry)", "WORKFLOW_NOTICE_DROP" in r8[2]
      and any("WORKFLOW_NOTICE_DROP" in l and "node.action_required" in l
              for l in r8[2].splitlines()), r8[2][:400])
_FAILED8 = failed_lines(r8[2])
check("the BLOCKED verdict line states its own wake truth IN THE BYTES the "
      "runner wrote to stdout — one line, prefix intact, the delivered tally "
      "and the drop class computed after the last-boundary drain (r807b: "
      "reading the suffix helper would pass over a runner that never "
      "printed it)",
      _FAILED8 == [f"WORKFLOW_FAILED {r8[0].name} (root)"
                    " wake: 0/2 delivered notice_drop=native_refused"]
      and all(m.get("outcome") != "deferred" for m in _m8)
      and wfcommon.wake_tally(r8[0]).get("missed") == 1,
      f"{_FAILED8} {wfcommon.wake_tally(r8[0])}")
_tid8n = POSTED[0]["tid"]
_p8t = next(p for p in POSTED if p["tid"] != _tid8n)   # the terminal send
check("every redrive rides the SAME instance id, and the re-drive is bounded: "
      "at most one extra attempt per boundary (the drain scan plus the forced "
      "close drain — never a queue per send)",
      4 <= len(POSTED) <= 5
      and all(p["tid"] == _tid8n for p in POSTED if p is not _p8t)
      and _p8t["outcome"] == "refused" and POSTED[-1]["outcome"] == "refused",
      str(POSTED))
check("the dead terminal ladder still stamps its settle row (case 2 stands "
      "inside the real exit; the boundary drain's own attempt row follows it)",
      (lambda rw: rw[-1].get("delivered") is None
       and rw[-1].get("error_class") == "retry_exhausted"
       and rw[-1].get("id") == _p8t["tid"])(rows_for(r8[0], "run.failed")),
      str(rows_for(r8[0], "run.failed")))

# 8b. the promise honored: the blocked-exit drain's re-notify DELIVERS —
# the rows resolve delivered, and no drop is invented for a wake that landed.
r8b = _drive_blocked_close("defer-blocked-honor",
                           [_script(["retry", "retry", "deliver", "deliver"],
                                     ["refused"])] * 8)
check("a blocked-exit deferral that lands on the final re-notify resolves "
      "delivered — no notice.drop for it",
      all(m.get("outcome") == "delivered" for m in marker(r8b[0])
          if m.get("class") == "native_retry")
      and not [e for e in miss_events(r8b[0])
               if e["event"] == "notice.drop"
               and e.get("notice_event") == "node.action_required"],
      str(marker(r8b[0])))
_FAILED8B = failed_lines(r8b[2])
check("a deferral that lands adds nothing to the suffix: the blocked line "
      "names only the terminal refusal that really missed",
      _FAILED8B == [f"WORKFLOW_FAILED {r8b[0].name} (root)"
                    " wake: 1/2 delivered notice_drop=native_refused"],
      str(_FAILED8B))

# 8c. a deferral whose retry IS armed (a reload re-passes the loop, so
# another pass WILL run): the REPASS gate skips the boundary drain and the
# next pass head honors the re-drive — the drop is reported nowhere.
def _restart_mid_send(_text=None):
    (RUNS / "defer-blocked-repass" / "restart.request").write_text("")
    return "refused"
r8c = _drive_blocked_close("defer-blocked-repass",
                           [_script(["retry", "retry", "deliver", "deliver"],
                                     [_restart_mid_send])] * 8)
check("a reload re-pass keeps deferrals armed (no drop at the REPASS exit) "
      "and the next pass head delivers the re-drive",
      r8c[1] == "blocked by failed root"
      and all(m.get("outcome") == "delivered" for m in marker(r8c[0])
              if m.get("class") == "native_retry")
      and not [e for e in miss_events(r8c[0])
               if e["event"] == "notice.drop"
               and e.get("notice_event") == "node.action_required"]
      and 3 < len(POSTED) <= 6, f"{r8c[1]} {marker(r8c[0])} {POSTED}")
_FAILED8C = failed_lines(r8c[2])
check("the re-passed close printed nothing; the run's ONE exit printed the "
      "tally — exactly one failure line per exit",
      _FAILED8C == [f"WORKFLOW_FAILED {r8c[0].name} (root)"
                    " wake: 1/2 delivered notice_drop=native_refused"],
      str(_FAILED8C))

# 8d. a blocked exit that lost NOTHING (the terminal wake delivered, the
# deferral delivered): the line carries the tally and no drop suffix, the
# same rule finalize's done line follows.
r8d = _drive_blocked_close("defer-blocked-clean",
                           [_script(["retry", "deliver"], ["deliver"])] * 8)
_FAILED8D = failed_lines(r8d[2])
check("a blocked exit with no unresolved loss prints the tally without a "
      "drop suffix",
      r8d[1] == "blocked by failed root"
      and _FAILED8D == [f"WORKFLOW_FAILED {r8d[0].name} (root)"
                        " wake: 2/2 delivered"]
      and marker(r8d[0])
      and all(m.get("outcome") == "delivered" for m in marker(r8d[0])),
      str(_FAILED8D) + " " + str(marker(r8d[0])))

# 8e. r807c must_fix: a STOP accepted DURING the failed close outranks the
# failure line. The same blocked-by-failed fixture; every actionable re-drive
# delivers, and the terminal run.failed send carries the stop door's marker
# (the real act_stop writes stop.request while that send is in flight — the
# reviewer's r807c shape), so the close's `_recheck_or` consumes it:
# run.stopped lands, WORKFLOW_STOPPED prints, and the last-boundary drain
# still settles the deferrals. The run did NOT end failed: 9e4cc354 printed
# a stale `WORKFLOW_FAILED ... (root) wake: ...` AFTER the stopped verdict,
# making the last lifecycle line contradict runner_exit.reason. The law:
# WORKFLOW_STOPPED is the last lifecycle line on every close that can
# consume a stop; a stopped exit reports STOPPED only.
_STOP_WRITES = []
def _stop_on_terminal(text):
    m = re.search(r' event="([^"]+)" ', text)
    if m and m.group(1) == "run.failed" and not _STOP_WRITES:
        _STOP_WRITES.append(1)
        (RUNS / "defer-blocked-stop" / "stop.request").write_text("")
    return "deliver"
r8e = _drive_blocked_close("defer-blocked-stop",
                           ["retry"] + [_stop_on_terminal] * 5)
_LIFE8E = [l for l in r8e[2].splitlines()
           if l.startswith(("WORKFLOW_FAILED ", "WORKFLOW_DONE ",
                            "WORKFLOW_STOPPED "))]
check("a stop accepted during the failed close settles the run STOPPED: "
      "the stop marker rode exactly one run.failed send, was consumed "
      "(marker gone, run.stopped logged, runner_exit says stopped) — and "
      "stdout's lifecycle lines are STOPPED ONLY: WORKFLOW_STOPPED is the "
      "LAST lifecycle line, no WORKFLOW_FAILED follows the true verdict",
      r8e[1] == "stopped" and len(_STOP_WRITES) == 1
      and POSTED[0]["outcome"] == "retry"
      and all(p["outcome"] == "deliver" for p in POSTED[1:])
      and not (r8e[0] / "stop.request").exists()
      and any(e["event"] == "run.stopped" for e in events(r8e[0]))
      and json.loads((r8e[0] / "runner_exit.json").read_text())["reason"]
      == "stopped"
      and _LIFE8E == [f"WORKFLOW_STOPPED {r8e[0].name}"],
      f"{r8e[1]} {_LIFE8E}")
check("the stopped close settles every deferral (no marker row is left "
      "promised once the runner returns)",
      marker(r8e[0]) and all(m.get("outcome") == "delivered"
                             for m in marker(r8e[0])),
      str(marker(r8e[0])))

# ---------------- 9. the coalescer promise binds to the EXACT WAKE KEY --------
# est-sy342.45 (r807d carried follow-up): the debounce marker is ONE SLOT PER
# EVENT carrying the latest suppressed key, so an overlapping wave can arm the
# trailing re-check under ITS key while a different wave's miss reads
# `pending:true` and calls itself deferred — a retry promise for an instance
# the re-check will never re-drive (it carries the other key). Controlled
# overlapping wave: cohort-a's send is admitted first, and while that POST is
# IN FLIGHT (the callable below IS the send) cohort-b arrives, is suppressed
# inside the open window, and arms the re-check on cohort-b.
def _wake_tid_of(r, event, key):
    """The instance id a notify() for (event, key) rides — computed the same
    one-recipe way the wake row does, so a POST can be pinned to an id."""
    return wf._wake_tid(r.name, event,
                        wf._wake_identity(r, event, key, {"nodes": NODES}))

def _armed_marker(r, event="fanout.stragglers"):
    return json.loads(wf._wake_marker_path(r, event).read_text())

r9 = mk_run("defer-overlap-wave")
_COALESCED = []
def _wave_b(_text):
    with redirect_stdout(io.StringIO()):
        _COALESCED.append(wf.notify(r9, "fanout.stragglers",
                                    key="cohort-b", node="g1"))
    return "retry"
QUEUE[:] = [_wave_b, "deliver", "deliver"]     # refire, then run.done
n9 = len(POSTED)
buf = io.StringIO()
with redirect_stdout(buf):
    v9 = wf.notify(r9, "fanout.stragglers", key="cohort-a", node="g1")
out9a = buf.getvalue()
evs9 = miss_events(r9)
tid9_wb = _wake_tid_of(r9, "fanout.stragglers", "cohort-b")
check("the overlapping wave cost no send of its own: cohort-b was coalesced "
      "and armed the marker under ITS key",
      _COALESCED == ["coalesced"] and len(POSTED) == n9 + 1
      and _armed_marker(r9).get("pending") is True
      and _armed_marker(r9).get("key") == "cohort-b",
      f"{_COALESCED} {POSTED[n9:]} {_armed_marker(r9)}")
check("cohort-a's miss names the LOSS, not a deferral: the armed re-check "
      "carries cohort-b, so it promises cohort-a nothing (r807d follow-up)",
      v9 == "undelivered" and len(evs9) == 1
      and evs9[0]["event"] == "notice.drop"
      and evs9[0].get("notice_event") == "fanout.stragglers"
      and evs9[0].get("error_class") == "native_retry"
      and "retry_handle" not in evs9[0],
      f"{v9} {evs9}")
check("the marker holds one settled drop and no open promise",
      len(marker(r9)) == 1 and marker(r9)[0].get("outcome") == "dropped"
      and marker(r9)[0].get("class") == "native_retry", str(marker(r9)))
check("stdout reported the drop at the miss",
      "WORKFLOW_NOTICE_DROP" in out9a, out9a[:200])
buf = io.StringIO()
with redirect_stdout(buf):
    wf.finalize(r9, {"name": "defer-overlap-wave", "nodes": NODES}, "done")
out9 = buf.getvalue()
_w9 = [w for w in wake_rows(r9) if w.get("event") == "fanout.stragglers"]
check("the re-check re-drove the key it was armed on: exactly one POST under "
      "cohort-b's id, and the straggler rows are one lost, one delivered",
      POSTED[n9 + 1] == {"tid": tid9_wb, "outcome": "deliver"}
      and sorted(w["delivered"] for w in _w9) == [False, True],
      f"{POSTED[n9:]} {_w9}")
f9 = [l for l in out9.splitlines() if l.startswith("WORKFLOW_DONE")]
check("the terminal line reports the loss the false promise would have hidden",
      f9 == [f"WORKFLOW_DONE {r9.name} wake: 2/3 delivered "
             "notice_drop=native_retry"], str(f9))

# 9b. the promise is REAL when the armed re-check carries this key: a same-key
# duplicate inside the open window arms the re-check on the missed instance, so
# the deferral stands, lands on the drain, and resolves to delivered. Without
# this half the fix would be a mute, not a binding.
r9b = mk_run("defer-samekey-wave")
def _wave_a_again(_text):
    with redirect_stdout(io.StringIO()):
        wf.notify(r9b, "fanout.stragglers", key="cohort-a", node="g1")
    return "retry"
QUEUE[:] = [_wave_a_again, "deliver", "deliver"]
n9b = len(POSTED)
buf = io.StringIO()
with redirect_stdout(buf):
    v9b = wf.notify(r9b, "fanout.stragglers", key="cohort-a", node="g1")
out9ba = buf.getvalue()
evs9b = miss_events(r9b)
tid9b = _wake_tid_of(r9b, "fanout.stragglers", "cohort-a")
check("an armed re-check on the EXACT key still defers: notice.deferred with "
      "the retry handle, no notice.drop",
      v9b == "undelivered" and len(evs9b) == 1
      and evs9b[0]["event"] == "notice.deferred"
      and evs9b[0].get("retry_handle") == tid9b
      and "WORKFLOW_NOTICE_DEFERRED" in out9ba, str(evs9b))
check("the marker row is an OPEN promise while the re-check is armed",
      marker(r9b)[-1].get("outcome") == "deferred"
      and marker(r9b)[-1].get("retry_handle") == tid9b, str(marker(r9b)))
buf = io.StringIO()
with redirect_stdout(buf):
    wf.finalize(r9b, {"name": "defer-samekey-wave", "nodes": NODES}, "done")
out9b = buf.getvalue()
check("the deferral resolves on the drain: the re-check POSTed THIS id, the "
      "marker's final state is delivered, and the terminal line carries no "
      "drop suffix",
      POSTED[n9b + 1] == {"tid": tid9b, "outcome": "deliver"}
      and all(m.get("outcome") == "delivered" for m in marker(r9b))
      and [l for l in out9b.splitlines() if l.startswith("WORKFLOW_DONE")]
      == [f"WORKFLOW_DONE {r9b.name} wake: 2/2 delivered"],
      f"{marker(r9b)} {POSTED[n9b:]} {out9b}")

# ---------------- 10. est-sy342.48: a drop that later delivers RESOLVES --------
# The r807d handoff replay, pinned directly: the last actionable send misses
# at a boundary drain (retry_queued=False) — the marker row is a DROP — but
# its wake row is delivered:false, and try-later does NOT settle the dedupe
# law, so the boot drain after a restart re-drives the SAME instance and
# lands. At 12e4c9b1 the marker then ended every top-to-bottom read with a
# loss the fact of delivery contradicts, and _notice_drop_suffix still rode
# the next verdict line with a stale notice_drop=<class> beside a tally
# counting the instance delivered. The law: a delivery resolves every row
# under its tid — the marker carries the SETTLED state; events.jsonl keeps
# the append-time drop as history. Case 8's runners leave late ladder
# re-drives on the shared QUEUE, so r10 rides its own owner session: strays
# fall through to the shared script and this instance's POSTs are counted
# by its id.
r10 = mk_run("drop-restart-delivered")
(r10 / "run.json").write_text(json.dumps(
    {"owner": {"session_id": "drop-restart-sy342-48", "platform": "local"}}))
PLAN10 = ["retry", "deliver"]
class FN10:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        if sid == "drop-restart-sy342-48" and PLAN10:
            act = PLAN10.pop(0)
        else:
            act = QUEUE.pop(0) if QUEUE else "retry"
        POSTED.append({"tid": tid, "outcome": act})
        if act == "deliver":
            return {"outcome": "delivered", "admission_id": "adm-fake-10",
                    "status": "queued"}
        if act == "unavailable":
            return {"outcome": "unavailable"}
        if act == "refused":
            return {"outcome": "refused", "reason": "fixture_refused"}
        return {"outcome": "retry", "reason": "session_busy"}
wf._native_wake = lambda: FN10()
buf = io.StringIO()
with redirect_stdout(buf):
    wf.notify(r10, "gate.held", key="g1:abc", node="g1", retry_queued=False)
tid10 = wake_rows(r10)[0].get("id")
check("the boundary miss reports the loss now (case-7 law unchanged)",
      marker(r10)[-1].get("outcome") == "dropped"
      and wake_rows(r10)[-1].get("delivered") is False, str(marker(r10)))
check("the reported drop is not a seal: the ledger leaves the instance re-drivable",
      tid10 not in wf._wake_ledger_read(r10)[1], str(wake_rows(r10)[-1:]))
buf = io.StringIO()
with redirect_stdout(buf):
    v10 = wf.notify(r10, "gate.held", key="g1:abc", node="g1", retry_queued=False)
check("the cross-restart re-drive delivers the SAME instance id (its plan "
      "rode exactly retry-then-deliver)",
      v10 == "delivered" and PLAN10 == []
      and [p["outcome"] for p in POSTED if p["tid"] == tid10]
      == ["retry", "deliver"]
      and {x.get("id") for x in wake_rows(r10)} == {tid10},
      f"{v10} {PLAN10} {[p for p in POSTED if p['tid'] == tid10]}")
check("the delivery reconciles the marker: every row under the tid reads delivered",
      marker(r10) and all(m.get("outcome") == "delivered" for m in marker(r10)),
      str(marker(r10)))
check("no stale suffix: a delivered instance leaves no drop on the verdict line",
      wf._notice_drop_suffix(r10) == "", repr(wf._notice_drop_suffix(r10)))
check("the append-time drop stays in the event history (marker state, not memory)",
      [e["event"] for e in miss_events(r10)] == ["notice.drop"], str(miss_events(r10)))
t10 = wfcommon.wake_tally(r10)
check("the tally counts the instance once, delivered — agreeing with the marker",
      t10.get("delivered") == 1 and t10.get("missed") == 0
      and t10.get("unsettled") == 0, str(t10))

# ---------------- 11. est-sy342.48 pass 2: a delivery ON DISK reconciles --------
# The persisted-state face of the same law. The settled-id dedupe returns
# "delivered" BEFORE any settle leg, so a delivered:true row already on disk
# — recorded by a pre-upgrade runner, or by a runner killed between
# _wake_append and _notice_settle — resolved nothing: the replay cost zero
# POSTs (the dedupe law, right) while the marker kept the instance `dropped`
# and every later verdict line rode a stale notice_drop=<class> beside a
# tally counting it delivered. The law: the ledger read that feeds the dedupe
# settles marker rows against the EXPLICIT delivered:true rows it already
# carries (no second scan of the ledger; the same flip _notice_settle
# performs, driven by the ledger fact instead of the POST). A delivered:null
# (nowhere-ever) row flips nothing — its drop is the dead-ladder loss the
# verdict line must keep riding.
wf._native_wake = lambda: FakeNative()          # case 10's own-plan fake ends with its case
def _seed_persisted(name, delivered_value):
    """One boundary-drain miss (retry_queued=False -> reported drop on a
    delivered:false wake row), then the ledger rewritten to carry the settle
    outcome directly: exactly the state a pre-upgrade runner, or a runner
    killed between _wake_append and _notice_settle, leaves on disk."""
    r = mk_run(name)
    QUEUE[:] = ["retry"]
    with redirect_stdout(io.StringIO()):
        wf.notify(r, "gate.held", key="g1:abc", node="g1", retry_queued=False)
    rows = wake_rows(r)
    for w in rows:
        w["delivered"] = delivered_value
    (r / "wake.jsonl").write_text("".join(
        json.dumps(w, ensure_ascii=False) + "\n" for w in rows))
    return r
r11 = _seed_persisted("delivered-on-disk", True)
tid11 = wake_rows(r11)[0].get("id")
check("the seeded state is the hole: marker `dropped` under an EXPLICIT "
      "delivered:true row (case-10's shape with the settle leg absent)",
      marker(r11)[-1].get("outcome") == "dropped"
      and wake_rows(r11)[-1].get("delivered") is True
      and tid11 in wf._wake_ledger_read(r11)[1], str(marker(r11)))
n_post11 = len(POSTED)
with redirect_stdout(io.StringIO()):
    v11 = wf.notify(r11, "gate.held", key="g1:abc", node="g1",
                    retry_queued=False)
check("the replay of a delivered instance stays zero-POST and zero-row "
      "(the dedupe law unchanged)",
      v11 == "delivered" and len(POSTED) == n_post11
      and len(wake_rows(r11)) == 1, f"{v11} {POSTED[n_post11:]}")
check("the ledger fact outranks the persisted report: every marker row "
      "reads delivered",
      marker(r11) and all(m.get("outcome") == "delivered" for m in marker(r11)),
      str(marker(r11)))
check("no stale suffix: a delivered-on-disk instance leaves no drop on any "
      "later verdict line",
      wf._notice_drop_suffix(r11) == "", repr(wf._notice_drop_suffix(r11)))
r11b = _seed_persisted("nowhere-ever-on-disk", None)
n_post11b = len(POSTED)          # the seed's own miss POST is counted in
with redirect_stdout(io.StringIO()):
    v11b = wf.notify(r11b, "gate.held", key="g1:abc", node="g1",
                     retry_queued=False)
check("a delivered:null (nowhere-ever) row flips nothing: the replay is "
      "still settled and zero-POST, the drop stays reported, the verdict "
      "line still rides its class",
      v11b == "delivered" and len(POSTED) == n_post11b
      and marker(r11b)[-1].get("outcome") == "dropped"
      and wf._notice_drop_suffix(r11b) == " notice_drop=native_retry",
      f"{v11b} {str(marker(r11b))}")

# ---------------- 12. est-sy342.73(2): the fake counts a POST at ENTRY -------
# The #823 verdict's follow-up: the empty-script tripwire used to raise BEFORE
# the fake recorded anything, so a fixture bug that over-POSTed showed up as a
# MISSING count rather than an unexpected entry. The fake now appends at entry
# and only then dequeues the scripted result: a POST made with an empty script
# is still counted (outcome "unscripted", naming the id it rode), and notify's
# fail-open still reports the call undelivered with its typed prep row — the
# tripwire no longer erases the POST it is tripping over.
r12 = mk_run("defer-empty-script")
_n12 = len(POSTED)
QUEUE[:] = []                              # every scripted outcome consumed
with redirect_stdout(io.StringIO()):
    v12 = wf.notify(r12, "gate.held", key="g1:abc", node="g1",
                    retry_queued=False)
w12 = wake_rows(r12)
check("12 a POST made with an empty script is still counted at the fake's "
      "entry: exactly one new POSTED row (outcome 'unscripted', carrying an "
      "id), and the call fail-opens to an undelivered notify_prep row",
      v12 == "undelivered" and len(POSTED) == _n12 + 1
      and POSTED[-1].get("outcome") == "unscripted" and POSTED[-1].get("tid")
      and w12[-1].get("error_class") == "notify_prep"
      and "notify-prep: AssertionError" in w12[-1].get("error", ""),
      f"{v12} {POSTED[-1:]} {w12[-1:]}")

# ---------------- 13. est-sy342.90: restart between the durable gate.held
# commit and the queued announce: EXACTLY ONCE — no loss, no double. The
# #890 review's second banked gap: the announce rides the in-process drain
# slot, so a runner killed after the held face commits but before the queued
# announce executes must still get the wake out on the boot pass — under the
# SAME B3 instance id, exactly one POST, exactly one delivered:true row. The
# held face (byte-shape of the pass-head site's commit) is the durable pending
# fact. RESTART DRIVES THE REAL BOOT PASS (est-sy342.99 items 3-4): wf.main
# boots a fresh scheduler over the run dir, the process announce memory is
# empty, the held face is efp-valid, and the product's pass-head announce
# site re-requests the ONE bounded drain — so a product change that stopped
# the boot pass re-announcing reddens THIS leg (the leg used to call
# _notice_drain_request by hand, which no product change could fail).
# WF_SY34290_RESTART=lose|double inverts the claim (no boot re-announce at
# all / the killed send POSTs belatedly, so the ledger settles under the
# ghost's row and the boot re-announce collapses to zero-POST) — the
# acceptance reversal this leg must show.
import threading
import time
_MUT13 = os.environ.get("WF_SY34290_RESTART", "")    # "" | lose | double
r13 = mk_run("hold-restart-once")
(r13 / "run.json").write_text(json.dumps(
    {"owner": {"session_id": "restart-sy342-90", "platform": "local"}}))
_g13 = NODES[0]
_efp13 = wf.efp({"g1": _g13}, _g13)
_key13 = f"g1:{_efp13}"
# The pass-head site's durable commit, byte-for-byte shape. `since` is
# fresh (the incident shape: the runner died right after the commit) — a
# stale epoch value would make the boot pass's park-watchdog settle the
# aged hold as timebox on its first tick, not the wake behaviour on trial.
(r13 / "gates" / "g1.held.json").write_text(json.dumps(
    {"since": time.time(), "_def": _efp13,
     "fp_rule_version": wf.FP_RULE_VERSION}))
tid13 = _wake_tid_of(r13, "gate.held", _key13)
ENTERED13 = threading.Event()
RELEASE13 = threading.Event()
DONE13 = threading.Event()
DELIVERED13 = threading.Event()        # the BOOT PASS's re-announce POSTed
CALLS13 = {"n": 0}
class F13:
    SCHEMA = "fake-native/v1"
    def deliver(self, sid, text, tid, home):
        if sid != "restart-sy342-90":            # never reached: r13-scoped
            act = QUEUE.pop(0) if QUEUE else "retry"
            POSTED.append({"tid": tid, "outcome": act})
            if act == "deliver":
                return {"outcome": "delivered", "admission_id": "adm-fake-13x",
                        "status": "queued"}
            return {"outcome": "retry", "reason": "session_busy"}
        CALLS13["n"] += 1
        if CALLS13["n"] == 1:                    # the announce the kill eats
            ENTERED13.set()
            RELEASE13.wait(8)
            if _MUT13 != "double":
                raise ConnectionError("fixture: SIGKILL before the send settled")
        POSTED.append({"tid": tid, "outcome": "deliver"})
        if CALLS13["n"] == 1:
            DONE13.set()                         # the ghost's POST landed
        else:
            DELIVERED13.set()                    # the boot re-announce POSTed
        return {"outcome": "delivered", "admission_id": "adm-fake-13",
                "status": "queued"}
wf._native_wake = lambda: F13()
with redirect_stdout(io.StringIO()):
    wf._notice_drain_request(r13, graph={"nodes": NODES},
                             announce=(_key13, "g1"))
check("13 the pre-kill announce reached the transport within 5 s (the queued "
      "announce entered the wire — a miss names this leg, it does not crash "
      "the file)",
      ENTERED13.wait(5), "the queued announce never entered the fake")
# KILL: the process dies after the durable commit, send still unsent. The
# in-process slot is the only home of the pending announce — drop it.
wf._NOTICE_DRAINS.pop(str(r13), None)
if _MUT13 != "double":
    RELEASE13.set()                              # wakes the dying send to raise
    _end = time.monotonic() + 5                  # sync on the fail-open row
    while not wake_rows(r13) and time.monotonic() < _end:
        time.sleep(0.02)
_kill_rows = wake_rows(r13)
_kill_posts = [p for p in POSTED if p["tid"] == tid13]
check("13 the kill point is real: the dying attempt left one delivered:false "
      "row and ZERO POSTs the core observed — only the durable held face "
      "survived on disk (no loss was sealed by an in-memory promise)",
      _kill_posts == [] and len(_kill_rows) == 1
      and _kill_rows[0].get("delivered") is False
      and _kill_rows[0].get("event") == "gate.held"
      and (r13 / "gates" / "g1.held.json").exists(),
      str((_kill_rows, POSTED[-2:])))
# RESTART: drive the REAL boot pass (est-sy342.99 item 3). wf.main boots a
# fresh scheduler over the same run dir: announce memory empty, held face
# efp-valid, and the pass-head announce site re-requests the ONE bounded
# drain — the re-announce is now the product's act, so a boot pass that
# stopped re-announcing an efp-valid held face reddens this leg. The stop
# marker ends the drive once the witness is in (a stop close emits no
# terminal wake — the ledger/tally checks below stay single-instance).
# `lose` models that product change at the request seam: announce handoffs
# for this run are ignored for the drive's duration. `double` lets the
# killed send POST belatedly: its claim covers the (run, tid) step until
# it settles, so the boot re-announce collapses to a zero-POST settled
# replay and the row-order/_got legs redden — the ghost outranking the
# boot pass is exactly the double the law forbids.
_OUT13 = io.StringIO()
_MAIN13 = {}
def _boot13():
    try:
        with redirect_stdout(_OUT13):
            _MAIN13["reason"] = wf.main(r13.name)
    except BaseException as exc:
        _MAIN13["error"] = repr(exc)
_REAL13 = {k: getattr(wf, k) for k in
           ("_boot_sweep", "_set_subreaper", "_sweep_orphans")}
wf._boot_sweep = lambda *a, **k: None
wf._set_subreaper = lambda *a, **k: False
wf._sweep_orphans = lambda *a, **k: None
_REAL_DR13 = wf._notice_drain_request
if _MUT13 == "lose":
    def _dr13(run, graph=None, announce=None):
        if announce is not None and Path(run) == r13:
            return
        return _REAL_DR13(run, graph=graph, announce=announce)
    wf._notice_drain_request = _dr13
t13 = threading.Thread(target=_boot13, daemon=True)
t13.start()
if _MUT13 == "double":
    RELEASE13.set()                              # the ghost POSTs only now
_got13 = DELIVERED13.wait(10)                    # the boot re-announce POSTed
_end = time.monotonic() + 5                      # sync on its ledger row
while time.monotonic() < _end and not any(
        w.get("delivered") is True for w in rows_for(r13, "gate.held")):
    time.sleep(0.02)
(r13 / "stop.request").write_text("case-13: boot witness complete")
t13.join(30)
for _k13, _v13 in _REAL13.items():
    setattr(wf, _k13, _v13)
wf._notice_drain_request = _REAL_DR13
check("13 the boot pass re-announced: wf.main's pass-head announce site "
      "re-requested the drain and the re-announce POSTed (RED under a "
      "product change that stops the boot pass re-announcing an efp-valid "
      "held face — the WF_SY34290_RESTART=lose model, and under =double "
      "where the ghost's row settles the instance first)",
      _got13 and t13.is_alive() is False and "error" not in _MAIN13,
      _MAIN13.get("error", "the boot re-announce never reached the wire"))
if _MUT13 == "double":
    DONE13.wait(5)
check("13 restart delivers the announce EXACTLY ONCE: one POST under the "
      "B3 instance id across the kill (no loss), never a second POST with "
      "the same tid (no double)",
      [p["outcome"] for p in POSTED if p["tid"] == tid13] == ["deliver"],
      str([p for p in POSTED if p["tid"] == tid13]))
_rows13 = rows_for(r13, "gate.held")
check("13 the ledger settles on one delivered row under the original id: "
      "first row delivered:false (the killed attempt), last row "
      "delivered:true with id == the pre-restart tid, exactly one true row",
      len(_rows13) >= 2 and _rows13[0].get("delivered") is False
      and _rows13[-1].get("delivered") is True
      and _rows13[-1].get("id") == tid13
      and sum(1 for w in _rows13 if w.get("delivered") is True) == 1,
      str([{k: w.get(k) for k in ("id", "delivered")} for w in _rows13]))
check("13 the delivery leaves no unresolved miss across the restart and the "
      "tally agrees: no marker row outlives the delivery un-delivered (the "
      "notify_prep fail-open books no report row at all), the instance "
      "counted once delivered, no drop suffix on the verdict line",
      (not marker(r13) or all(m.get("outcome") == "delivered" for m in marker(r13)))
      and (lambda t: t.get("delivered") == 1 and t.get("missed") == 0
           and t.get("unsettled") == 0)(wfcommon.wake_tally(r13))
      and wf._notice_drop_suffix(r13) == "",
      str((marker(r13), wfcommon.wake_tally(r13))))
_np13, _nr13 = len(POSTED), len(wake_rows(r13))
with redirect_stdout(io.StringIO()):
    v13 = wf.notify(r13, "gate.held", key=_key13, node="g1")
check("13 a third pass over the settled instance costs ZERO POSTs and zero "
      "rows (the no-double law is the settled-id dedupe, not timing)",
      v13 == "delivered" and len(POSTED) == _np13
      and len(wake_rows(r13)) == _nr13,
      f"{v13} {POSTED[_np13:]}")
wf._native_wake = lambda: FakeNative()

shutil.rmtree(HOME, ignore_errors=True)
print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
