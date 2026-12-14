#!/usr/bin/env python3
"""est-sy342.64 — the notice ledgers: atomic final paths, ONE narrow drop
transaction, the documented seen-id cap. Scope is the ledger only: no scheduler,
no notice-delivery behavior change, no new file and no knob.

The defect (docs/notice-ledger.md already stated the law; the code did not meet
it): five sites wrote a notice final path with a direct `write_text` — the four
`notice_drop.json` read-modify-writes (the miss append, the settle flip, the
ledger reconcile, the terminal abandonment) and the `notice_route.json`
admission stamp — and the seen-id ledger held 201 ids, not NOTICE_SEEN_CAP=200.
The runner has several writers of these files inside ONE process already (every
`_sched_ex` lane thread commits a failed node through save_node ->
_notify_node_failure -> notify while the scheduler pass head runs the drains),
so the unguarded fold lost the row another thread had just appended. The
independent baseline measured both faces on origin/main: a reader saw a
truncated document and rows went missing; this file reproduces both.

What is pinned here, through the REAL writers — every assertion reads the files
back, so a `_notice_route_check` that stops stamping or a `_notice_settle` that
stops settling is red, not merely unwitnessed:

  A1  every notice write goes tmp + os.replace, instrumented on the actual
      pathlib.Path.write_text call: the tmp name is written and replaced,
      NOTHING writes a notice final path directly, the rows land with their
      outcomes, no tmp litter;
  A2  the route stamp is an OBSERVED stamp: the file exists and carries the
      probe's answer (reachable true, then reachable false with its class on a
      restamp, which also names the drop risk on stdout);
  A3  miss appends, the REAL settle and the route stamp run concurrently (two
      route stampers) while an independent reader parses both ledgers, woken BY
      each replacement: no half/torn document on either, every
      notice_route.json replacement is followed by a reader pass (the sync is
      keyed to the route-marker replacement, not to wall-clock luck), the
      committed marker parses when the writers are done, the seeded row and
      every settled row read delivered, and every expected row survives inside
      the 200-row bound — with the EXACT missed ids named, not only a count;
  A4  300 distinct state identities leave EXACTLY the newest NOTICE_SEEN_CAP=200,
      newest first (origin/main left 201 — the new id rode outside the slice);
  A5  fail-open is preserved on all five writers (a write fault costs the
      marker, never the call), with each update path seeded BEFORE the fault
      injection so A5 actually exercises settle, reconcile and abandon as
      read-modify-writes and asserts the faulted-write sequence; the tree
      carries ONE narrow drop-file lock, and a faulted write cannot strand it;
  A6  that lock covers the file transaction ONLY: the abandonment's report
      (stdout emit, events.jsonl append) runs outside it, so a stuck transport
      cannot stall an unrelated drop-row writer.

Red on origin/main: A1 (both final paths written directly), A3 (torn reads on
both ledgers; 49 appended rows read back as 2), A4 (201 ids), A5 (the sites do
not route through the helper, and no drop-file lock exists). A6 passes there —
there is no lock that could hold the report. Red at the held head
72e5b38c6c7544e9f5b525762b525ab840267501: A5's lock leg (the lock was named and
scoped for the whole ledger, not for the drop file it needs to guard) and A6 (the
report loop ran INSIDE that lock, so a blocked emit held up every other writer of
the marker).

Run: cd tests && python3 test_notice_ledger_sy34264.py
"""
import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
for _k in ("WF_WAKE_SINK_PORT", "WF_WAKE_SINK_LOG", "API_SERVER_KEY",
           "API_SERVER_HOST", "API_SERVER_PORT", "WF_RUNS_ROOT",
           "WF_OWNER_SESSION_ID", "WF_OWNER_PLATFORM",
           "WF_WAKE_COALESCE_WINDOW_S", "WF_TEST_SCRATCH", "WF_TEST_SUITE"):
    os.environ.pop(_k, None)   # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-ledger-sy34264-"))
os.environ["HERMES_HOME"] = str(HOME)          # no config.yaml: no legacy route
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0"
sys.path.insert(0, str(BUILD))
import wf        # noqa: E402
import wfcommon  # noqa: E402

# The writers report on stdout and append to events.jsonl. Silence the stdout
# channel for the whole file by swapping the ONE emitter — never redirect_stdout
# from several threads: the restores interleave and can leave sys.stdout pointing
# at the scratch buffer, swallowing the report. wf.log stays REAL: the events
# append is part of what the ledger legs exercise.
EMITTED = []
wf.emit = lambda line: EMITTED.append(str(line))   # type: ignore[assignment]

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

RUNS = HOME / "workflows"
RUNS.mkdir(parents=True, exist_ok=True)

def new_run(name):
    r = RUNS / name
    (r / "notices").mkdir(parents=True, exist_ok=True)
    (r / "run.json").write_text(json.dumps(
        {"run_id": name,
         "owner": {"session_id": "sess-ledger", "platform": "api_server"}}),
        encoding="utf-8")
    return r

def load_doc(p):
    """Read a notice ledger the way status does: torn or unparsable bytes are a
    FINDING (the leg goes red), never a traceback out of this file."""
    try:
        return json.loads(p.read_text(encoding="utf-8")), None
    except Exception as exc:
        return None, type(exc).__name__

def marker_rows(run):
    doc, _err = load_doc(run / "notice_drop.json")
    return (doc or {}).get("rows") or []

def seed_deferred(run, tid, event="gate.held"):
    wf._notice_miss(run, event, {"id": tid, "error_class": "transport"},
                    deferred=True)

# ---------------------------------------------------------------- A1: the writes
# Instrument the REAL writer: every Path.write_text target is recorded, and a
# notice final path must never appear among them — the tmp name must.
_real_write_text = pathlib.Path.write_text
FINAL = ("notice_drop.json", "notice_route.json")
WRITTEN, TMPS = [], []
TMP_CALLS = [0]
def _spy(self, *a, **kw):
    WRITTEN.append(self.name)
    if self.name.startswith(FINAL) and ".tmp" in self.name:
        TMPS.append(self.name)
        TMP_CALLS[0] += 1
    return _real_write_text(self, *a, **kw)
pathlib.Path.write_text = _spy
try:
    r1 = new_run("ledger-a1")
    seed_deferred(r1, "tid-a1-miss")                             # the miss append
    wf._notice_settle(r1, "tid-a1-miss")                         # the REAL settle
    seed_deferred(r1, "tid-a1-reconcile")
    wf._notice_reconcile_ledger(r1, [{"id": "tid-a1-reconcile",   # the reconcile
                                      "delivered": True}])
    seed_deferred(r1, "tid-a1-abandon")
    wf._notice_abandon(r1, {"tid-a1-abandon"})                    # the abandonment
    wf._notice_route_check(r1)                                    # the route stamp
finally:
    pathlib.Path.write_text = _real_write_text

direct = sorted({n for n in WRITTEN if n in FINAL})
check("A1 no direct write_text on a notice final path (the real writer was "
      "instrumented)", not direct, f"direct={direct}")
check("A1 all five notice write sites reached the final path through a tmp name "
      "(tmp + os.replace; 3 miss appends + settle + reconcile + abandon + route)",
      TMP_CALLS[0] == 7 and any(n.startswith("notice_drop.json.") for n in TMPS)
      and any(n.startswith("notice_route.json.") for n in TMPS),
      f"tmp_calls={TMP_CALLS[0]} tmps={sorted(set(TMPS))}")
check("A1 the marker rows landed and parse (settle + reconcile delivered, "
      "abandonment dropped)",
      len(marker_rows(r1)) == 3
      and sorted(r["outcome"] for r in marker_rows(r1))
          == ["delivered", "delivered", "dropped"],
      f"rows={marker_rows(r1)}")
check("A1 the route stamp landed", (r1 / "notice_route.json").is_file())
litter = sorted(p.name for p in r1.iterdir() if p.name.endswith(".tmp"))
check("A1 no tmp litter", not litter, f"litter={litter}")

# ------------------------------------------- A2: route as an OBSERVED stamp
r2 = new_run("ledger-a2")
wf._notice_route_check(r2)
stamp1, stamp1_err = load_doc(r2 / "notice_route.json")
check("A2 the stamp parses and states the reachable probe answer",
      stamp1_err is None and stamp1.get("reachable") is True
      and "error_class" in stamp1 and stamp1.get("at"),
      f"stamp={stamp1} err={stamp1_err}")
_real_probe = wf._notice_route_probe
wf._notice_route_probe = lambda owner: (False, "missing_endpoint")  # type: ignore[assignment]
try:
    EMITTED.clear()
    wf._notice_route_check(r2)
finally:
    wf._notice_route_probe = _real_probe
stamp2, stamp2_err = load_doc(r2 / "notice_route.json")
check("A2 the restamp carries the unreachable face (what the probe answered is "
      "what rides the file)",
      stamp2_err is None and stamp2.get("reachable") is False
      and stamp2.get("error_class") == "missing_endpoint"
      and stamp2.get("at") >= stamp1.get("at"), f"stamp={stamp2} err={stamp2_err}")
check("A2 the unreachable face names the drop risk on stdout",
      any(l.startswith("WORKFLOW_NOTICE_ROUTE") for l in EMITTED),
      f"emitted={EMITTED[:3]}")

# --------------------------- A3: concurrent miss + real settle + route, one reader
# est-sy342.85: the reader is SYNCHRONIZED TO THE REPLACEMENTS, not to wall-clock
# luck. Every tmp -> final os.replace of a notice ledger (the route marker
# included) wakes it, each pass records the replacement sequence it read behind,
# and the leg asserts the reader covered EVERY notice_route.json replacement —
# an idle reader that happened to parse between two writes used to end green
# while never witnessing the swap at all. And the survival claim names the
# EXACT missed ids, not a count: a lost row is identified, not merely noticed.
# Two writers now stamp the route in the race, so the per-thread tmp name is
# exercised by concurrent stampers too.
r3 = new_run("ledger-race")
WRITERS, ROUNDS = 8, 6
seed_deferred(r3, "tid-seed")                       # the seeded row
STOP = threading.Event()
bad_reads, bad_route = [], []
COUNTS = {"reads": 0, "route_reads": 0}
SLOCK = threading.Lock()
SEQ = [0]                 # replacements of notice final paths, in order
REPLACED = []             # (final name, seq) per replacement
PASS_SEQS = []            # seq value each reader pass observed (covered)
WAKE = threading.Event()
_real_replace = os.replace
def _spy_replace(src, dst, *a, **kw):
    rv = _real_replace(src, dst, *a, **kw)
    name = os.path.basename(str(dst))
    if name in FINAL:                     # a notice fact just swapped
        with SLOCK:
            SEQ[0] += 1
            REPLACED.append((name, SEQ[0]))
        WAKE.set()                        # the reader reads BECAUSE of this
    return rv
def _reader_pass():
    try:
        doc = json.loads((r3 / "notice_drop.json").read_text(encoding="utf-8"))
        COUNTS["reads"] += 1
        if not isinstance(doc.get("rows"), list):
            bad_reads.append("no rows key")
        elif doc["rows"] and any(not isinstance(x, dict) or not x.get("tid")
                                 for x in doc["rows"]):
            bad_reads.append(str(doc)[:80])         # a half-written document
    except FileNotFoundError:
        pass
    except Exception as exc:                        # torn / truncated document
        bad_reads.append(type(exc).__name__)
    try:
        json.loads((r3 / "notice_route.json").read_text(encoding="utf-8"))
        COUNTS["route_reads"] += 1
    except FileNotFoundError:
        pass
    except Exception as exc:
        bad_route.append(type(exc).__name__)
    with SLOCK:
        PASS_SEQS.append(SEQ[0])          # this pass read behind seq SEQ[0]
def _reader():
    while not STOP.is_set():
        if WAKE.wait(0.05):             # replacement-driven...
            WAKE.clear()
        _reader_pass()                  # ...plus a tight heartbeat, so a
                                        # non-atomic writer is still caught
                                        # mid-write (A3's torn leg predates
                                        # the swap being atomic at all)

def _writer(t):
    for i in range(ROUNDS):
        tid = f"tid-w{t}-{i}"
        wf._notice_miss(r3, "node.action_required",
                        {"id": tid, "error_class": "transport"}, deferred=True)
        if i % 2:
            wf._notice_settle(r3, tid)                  # the REAL settle path
    if t in (0, 1):
        wf._notice_route_check(r3)    # the route stamp, in the race (est-sy342.85:
                                      # a second stamper exercises per-thread tmp
                                      # names on the route file and syncs the
                                      # reader to more than one replacement)

BAR = threading.Barrier(WRITERS + 1)
def _writer_wrapped(t):
    BAR.wait(30)
    _writer(t)
os.replace = _spy_replace                # type: ignore[assignment]
rt = threading.Thread(target=_reader, daemon=True)
rts = [threading.Thread(target=_writer_wrapped, args=(t,), daemon=True)
       for t in range(WRITERS)]
rt.start()
for th in rts:
    th.start()
try:
    BAR.wait(30)
except threading.BrokenBarrierError:
    check("A3 every writer reached the start line", False, "broken barrier")
try:
    for th in rts:
        th.join(60)
    # drain: every recorded replacement must be covered, then ONE quiet pass
    # so each replacement (the last one included) has a clean after-read.
    _deadline = time.monotonic() + 10
    while time.monotonic() < _deadline:
        with SLOCK:
            _target, _covered = SEQ[0], (PASS_SEQS[-1] if PASS_SEQS else -1)
            _n = len(PASS_SEQS)
        if _covered >= _target:
            WAKE.set()
            while len(PASS_SEQS) <= _n and time.monotonic() < _deadline:
                time.sleep(0.01)
            break
        WAKE.set()
        time.sleep(0.01)
finally:
    STOP.set()
    rt.join(30)
    os.replace = _real_replace           # type: ignore[assignment]
with SLOCK:
    route_seqs = [s for n, s in REPLACED if n == "notice_route.json"]
    covered_seqs = list(PASS_SEQS)
final_doc, final_err = load_doc(r3 / "notice_drop.json")
check("A3 the committed marker parses when the writers are done (a direct "
      "final-path write leaves a torn document behind)", final_err is None,
      f"parse_error={final_err}")
wf._notice_settle(r3, "tid-seed")                       # the seeded row settles too
rows = marker_rows(r3)
tids = {r.get("tid") for r in rows}
expected = 1 + WRITERS * ROUNDS                         # seed + every append, < 200
expected_tids = {"tid-seed"} | {f"tid-w{t}-{i}" for t in range(WRITERS)
                                for i in range(ROUNDS)}
missed = sorted(expected_tids - tids)
extra = sorted(tids - expected_tids)
settled = {r["tid"] for r in rows if r.get("outcome") == "delivered"}
check("A3 the reader saw no half/torn document on either ledger (it was woken "
      "by the replacements, so it parsed the swap instants)",
      COUNTS["reads"] > 0 and not bad_reads and not bad_route,
      f"reads={COUNTS['reads']} bad={sorted(set(bad_reads))[:3]} "
      f"route_reads={COUNTS['route_reads']} bad_route={sorted(set(bad_route))[:3]}")
check("A3 the reader is synchronized to the route-marker replacement: every "
      "notice_route.json replacement (>= 2, concurrent stampers) was followed "
      "by a reader pass that read behind it",
      len(route_seqs) >= 2
      and all(any(ps >= s for ps in covered_seqs) for s in route_seqs)
      and covered_seqs and covered_seqs[-1] >= len(REPLACED),
      f"route_seqs={route_seqs} replays={len(REPLACED)} passes={len(covered_seqs)} "
      f"last_covered={covered_seqs[-1:]}")
check("A3 every appended row survived the concurrent fold — the EXACT missed "
      "ids, not a count — inside the 200-row bound",
      not missed and not extra and len(rows) == expected,
      f"missed={missed} extra={extra} rows={len(rows)} expected={expected}")
check("A3 the seeded row and every settled row read delivered",
      len(settled) == 1 + WRITERS * (ROUNDS // 2)
      and all(f"tid-w{t}-{i}" in settled for t in range(WRITERS)
              for i in range(ROUNDS) if i % 2)
      and "tid-seed" in settled, f"settled={len(settled)}")
_r3doc, _r3err = load_doc(r3 / "notice_route.json")
check("A3 the route stamp exists and parses after the race",
      _r3err is None and (_r3doc or {}).get("reachable") is True, f"err={_r3err}")
check("A3 no tmp litter in the run dir",
      not [p.name for p in r3.iterdir() if p.name.endswith(".tmp")])

# ------------------------------------------------------ A4: the documented 200 cap
r4 = new_run("ledger-cap")
ids_in = [f"ident-{i:04d}" for i in range(300)]
for ident in ids_in:
    wf._notice_funnel_after_deliver(r4, "node.action_required",
                                    {"__state_identity": ident})
seen_doc, seen_err = load_doc(r4 / "notices" / "state_seen.json")
seen = (seen_doc or {}).get("ids") or []
check("A4 the seen ledger parses and NOTICE_SEEN_CAP is 200",
      seen_err is None and wf.NOTICE_SEEN_CAP == 200, f"parse_error={seen_err}")
check("A4 300 distinct identities leave EXACTLY NOTICE_SEEN_CAP ids",
      len(seen) == wf.NOTICE_SEEN_CAP, f"len={len(seen)}")
check("A4 what survives is the newest 200, newest first",
      seen == list(reversed(ids_in))[:wf.NOTICE_SEEN_CAP],
      f"first={seen[:3]} last={seen[-3:]}")

# --------------------------------------------------------- A5: fail-open, no leak
# est-sy342.85: each update path gets a REAL seeded row BEFORE the fault is
# injected, and the faulted writer RECORDS every attempt. An update path seeded
# under the same fault has no row to flip, skips the writer as a no-op, and the
# old leg passed vacuously — a settle that never writes is indistinguishable
# from a settle that fail-opens. Now A5 exercises settle, reconcile and abandon
# as read-modify-writes on live rows, and asserts the faulted-write sequence.
r5 = new_run("ledger-failopen")
seed_deferred(r5, "tid-settle")
seed_deferred(r5, "tid-reconcile")
seed_deferred(r5, "tid-abandon")
FAULTED = []                        # every write the fault blocked, in call order
def _boom(p, doc):
    FAULTED.append(p.name)
    raise OSError("fixture: the marker write failed")
_real_write = wf._notice_write
wf._notice_write = _boom                               # type: ignore[assignment]
try:
    raised = None
    try:
        wf._notice_settle(r5, "tid-settle")
        wf._notice_reconcile_ledger(r5, [{"id": "tid-reconcile",
                                          "delivered": True}])
        wf._notice_abandon(r5, {"tid-abandon"})
        wf._notice_route_check(r5)
    except Exception as exc:
        raised = exc
finally:
    wf._notice_write = _real_write
check("A5 every update path reached the faulted writer — settle, reconcile "
      "and abandon each had a seeded live row (three marker writes) and the "
      "route stamp is the fifth site — in call order",
      FAULTED == ["notice_drop.json"] * 3 + ["notice_route.json"],
      f"faulted={FAULTED}")
check("A5 the fault costs the marker flip, never the call (fail-open on all "
      "five sites, which route through the helper): no raise, the seeded rows "
      "stay deferred (no flip landed), no route stamp landed, and the "
      "abandonment named no drop it did not commit",
      raised is None
      and sorted((r["tid"], r["outcome"]) for r in marker_rows(r5))
          == [("tid-abandon", "deferred"), ("tid-reconcile", "deferred"),
              ("tid-settle", "deferred")]
      and not (r5 / "notice_route.json").exists()
      and not any(l.startswith("WORKFLOW_NOTICE_DROP") for l in EMITTED),
      f"raised={raised!r} rows={marker_rows(r5)} emitted={EMITTED[:3]}")
LOCK = getattr(wf, "_NOTICE_DROP_LOCK", None)
check("A5 the tree carries ONE narrow drop-file lock (a ledger-wide lock is "
      "wider than its writers need)", isinstance(LOCK, type(threading.Lock())),
      f"got={LOCK!r}")
if LOCK is not None:
    got = LOCK.acquire(timeout=5)               # a faulted write must not strand it
    check("A5 a faulted write did not strand the drop lock", got)
    if got:
        LOCK.release()
seed_deferred(r5, "tid-after-fault")
check("A5 the marker still writes after the fault, on top of the intact "
      "seeds (the faulted updates neither reordered nor relabeled them)",
      [r["tid"] for r in marker_rows(r5)]
          == ["tid-settle", "tid-reconcile", "tid-abandon", "tid-after-fault"]
      and all(r["outcome"] == "deferred" for r in marker_rows(r5)),
      f"rows={marker_rows(r5)}")

# --------------------------------- A6: the lock covers the transaction, not the report
r6 = new_run("ledger-lockscope")
seed_deferred(r6, "tid-report", event="node.action_required")
ENTERED, RELEASE = threading.Event(), threading.Event()
def _blocking_emit(msg):
    if str(msg).startswith("WORKFLOW_NOTICE_DROP"):
        ENTERED.set()
        RELEASE.wait(30)                     # the stdout transport is stuck
_real_sink = wf.emit
t1 = threading.Thread(target=lambda: wf._notice_abandon(r6, {"tid-report"}),
                      daemon=True)
t2, slow = None, threading.Event()
wf.emit = _blocking_emit                     # type: ignore[assignment]
try:
    t1.start()
    check("A6 the abandonment still names its closed rows on stdout",
          ENTERED.wait(10))
    def _other_writer():
        wf._notice_miss(r6, "gate.held", {"id": "tid-unrelated",
                                          "error_class": "transport"},
                        deferred=True)
        slow.set()
    t2 = threading.Thread(target=_other_writer, daemon=True)
    t0 = time.monotonic()
    t2.start()
    t2.join(5)                               # bounded: an unrelated writer waits
    check("A6 an unrelated drop-row transaction is NOT queued behind the report "
          "(the lock covers the file transaction only: no emit, no event "
          "append, no transport)", slow.is_set(),
          f"still blocked after {time.monotonic() - t0:.1f}s")
finally:
    RELEASE.set()
    t1.join(30)
    if t2 is not None:
        t2.join(30)
    wf.emit = _real_sink
litter6 = sorted(p.name for p in r6.iterdir() if p.name.endswith(".tmp"))
check("A6 no tmp litter and both rows are durable (the flip and the unrelated "
      "append)", not litter6
      and sorted(r["tid"] for r in marker_rows(r6))
          == ["tid-report", "tid-unrelated"],
      f"litter={litter6} rows={marker_rows(r6)}")

print(("ALL PASS" if ok else "FAILURES") + " notice_ledger_sy34264")
shutil.rmtree(HOME, ignore_errors=True)
sys.exit(0 if ok else 1)
