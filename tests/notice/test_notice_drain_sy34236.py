#!/usr/bin/env python3
"""est-sy342.36 — the scheduler pass never waits on notice transport: one
bounded drain worker, no queue, no thread per send, no new ledger.

The measured defect (run 20261206-122549-lap-5, live 2.3.1): `notify` ran the
native ladder synchronously ON THE SCHEDULER THREAD — one admission against a
busy gateway cost 50-94 s and nothing else in the run moved (no reload, no
spawn). The #870 attempt (worker + replay queue) was held on review
(7513634892): the early coalesced return lost the park-watchdog hold strike,
a re-offered key starved an older pending key, and a queued committed failure
could die before its first POST with no replay.

The law pinned here, by what a consumer observes (the cascade store, the wake
ledger, the POSTs the owner's core received, and wall time):
  * A pass-head failure commit persists the durable pending fact — the open
    cascade record `notified:False` — and returns in well under one tick
    while the transport is blocked; the send rides the ONE bounded drain
    worker (RED on main, where the caller returns only after the transport
    releases, and the record opens notified:True BEFORE any POST exists).
  * The handed-off delivery is the synchronous shape field-for-field: same
    instance id, same text, same tri-state row, later wall time only. The one
    normalised field is the inert `run_dir=` pointer's PATH (est-iftr3: the two
    twins sit under different parents); its presence is still compared.
  * Fairness is per-record: each scan attempts every open record once in
    sorted(rid) order, and a re-offered failure cannot move anything — B is
    delivered despite repeated A re-offers, and A gets no attempt inflation.
  * Recovery: a pending fact whose drain died (or whose slot stayed wedged
    past the boundary join) re-presents itself — the next pass head delivers
    it and the forced last-boundary drain delivers it. No new knob, no new
    ledger, no unbounded path.
  * The park_gate hold-entry wake stays synchronous and its undelivered
    verdict still books the watchdog strike into the held record UNDER A
    BLOCKED transport (the reviewer's behavioral gap on #870).
  * An ordinary public amend must not strand an in-flight refusal: the
    exact-key obligation of a refused notice rides the OPEN cascade record
    across the revision (the amended observation redrives silently — no
    re-key), and the original tid is retried and settled across the revision
    and the final failed-close drain — wake.jsonl ends delivered:true for it
    and the notice marker ends delivered (the hold-7526554680 strand).
  * (est-sy342.90) The one-tick pass witness is shown RED on the OLD
    scheduler, not only green on the new: T6 drives the REAL scheduler
    (wf.main) on the pass-head notice seams with the first send held on a
    test-owned gate and asserts pass progress (the ready sibling spawns,
    wake.jsonl still empty). The pre-#890 pin is reached at the scheduler's
    own seams (the verbatim pre-squash call-site behaviour applied by
    monkeypatching the wf module — the test replaces the CALLEES on the
    module, not the call sites: handoff ignored, announce notify inline,
    synchronous pass-head drains), so the stall lands INSIDE the product
    pass; the switch (WF_SY34290_PIN=pre|post) forces both pins through one
    shape and inverts the witness red in each direction, and reverting the
    scheduler call sites in wf.py to their pre-#890 shape reddens the
    shipped legs without any switch.
  * (est-sy342.99) T6 drives THREE pass-head seams, one per notice site the
    scheduler pass head can stall on: the failure observation
    (`_notify_node_failure`, seam "fail"), the gate.held announce (seam
    "announce"), and the pass-head drain over a pending fact ALREADY ON
    DISK at boot — an open cascade record (seam "cascade"). The third seam
    is what pins the pass-head `_notice_drain_request(run, graph=...)`
    call itself: on "fail"/"announce" the boot store is empty, so mutation
    M8 (that call site restored to the synchronous `_wake_refire_pending` +
    `_cascade_drain` pair) sent nothing and every leg stayed green. On
    "cascade" the restored pair sends the boot-open record ON THE
    SCHEDULER THREAD, so the shipped leg reddens (no switch). The witness
    window WITNESS_S is a wall bet with no claim of its own behind it — the
    pre direction needs only the (25 s) block, so the window is widened
    well past one scheduler tick; the cost is test seconds on pre legs.

Run: cd tests && python3 test_notice_drain_sy34236.py
"""
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST",
           "API_SERVER_PORT"):
    os.environ.pop(_k, None)  # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-drain36-home-"))
os.environ["HERMES_HOME"] = str(HOME)          # no config.yaml: no legacy route
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
os.environ["WF_RUNS_ROOT"] = str(RUNS)         # the #71 pin (no door writes here)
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
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"  # further try is the drain, not the ladder.
DN = open(os.devnull, "w")

POSTED = []            # ordered: {"tid": ...} for every wire send the core saw


class Fake:
    """Scriptable native transport. `block` = (Event, seconds) the FIRST send
    waits on before settling; later sends settle immediately. outcome="retry"
    reproduces the busy-session verdict."""
    SCHEMA = "fake-native/v1"

    def __init__(self, block=None, outcome="deliver"):
        self.block = block
        self.outcome = outcome
        self._blocked_once = False

    def deliver(self, sid, text, tid, home):
        POSTED.append({"tid": tid, "text": text})
        if self.block is not None and not self._blocked_once:
            self._blocked_once = True
            self.block[0].wait(self.block[1])
        if self.outcome == "retry":
            return {"outcome": "retry", "reason": "session_busy"}
        return {"outcome": "delivered", "admission_id": "adm-fake-1",
                "status": "queued"}


def seed(name, nodes, parent=None):
    """A runner-authored run dir under its own parent: two parents, one leaf
    name, yields byte-identical notice instances for the cross-run shape
    comparison (the B3 identity is run NAME + event + key)."""
    r = (parent or RUNS) / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "drain-sy342-36", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r


def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []


def cascade(r):
    p = r / "notices" / "cascade.json"
    return json.loads(p.read_text()) if p.exists() else {}


def marker(r):
    p = r / "notice_drop.json"
    return json.loads(p.read_text())["rows"] if p.exists() else []


def nodes_of(r):
    return json.loads((r / "graph.json").read_text())["nodes"]


def commit_failed(r, node_id, ecls="agent_failed"):
    # Commit the canonical record DIRECTLY (not via save_node — save_node is a
    # notify seam itself: the lane-worker commit). This file drives the
    # scheduler pass-head observer, whose durable fact is the cascade record.
    byid = {n["id"]: n for n in nodes_of(r)}
    node = byid[node_id]
    (r / "nodes" / f"{node_id}.json").write_text(json.dumps(
        {"status": "failed", "error": "boom", "error_class": ecls,
         "efp": wf.efp(byid, node), "fp_rule_version": wf.FP_RULE_VERSION}))


VOLATILE = {"ts", "admission_id"}
# est-iftr3 (hold 7556693545 B2): the notify tuple change puts an inert
# `run_dir="<dir>"` pointer into node.action_required text. The two twins this
# leg compares live under DIFFERENT parents (sync/ vs handoff/), so the
# pointer's VALUE is per-dir while the row's content stays the contract.
# Normalise the path inside any string field only: the field's presence and its
# position in the protocol segment are still compared, so a payload that ever
# loses the pointer goes red again.
RUN_DIR_PTR = re.compile(r' run_dir="[^"]*"')


def shape(row):
    out = {}
    for k, v in row.items():
        if k in VOLATILE:
            continue
        if isinstance(v, str):
            v = RUN_DIR_PTR.sub(' run_dir="<run>"', v)
        out[k] = v
    return dict(sorted(out.items()))


AG = [{"id": "x", "type": "agent", "goal": "g"}]

# ---------------------------------------------------------------- T1: the pass
# never waits on transport; the record is durable FIRST; the delivered row is
# the synchronous shape field-for-field.
try:
    wf._native_wake = lambda: Fake()
    ref = seed("twin", AG, parent=HOME / "sync")        # synchronous reference twin
    commit_failed(ref, "x")
    v_sync = wf._notify_node_failure(ref, "x")          # default: synchronous
    refd = [w for w in wake_rows(ref) if w.get("event") == "node.action_required"]
    check("the synchronous seam (lane worker default) still delivers inline",
          v_sync == "delivered" and len(refd) == 1
          and refd[0].get("delivered") is True, str(wake_rows(ref)))

    ev = threading.Event()                             # NEVER set until later
    wf._native_wake = lambda: Fake(block=(ev, 30))
    run = seed("twin", AG, parent=HOME / "handoff")     # same leaf: same instance
    commit_failed(run, "x")
    t0 = time.monotonic()
    with redirect_stdout(DN):
        v_h = wf._notify_node_failure(run, "x", handoff=True)
    elapsed = time.monotonic() - t0
    rec = cascade(run).get("x")
    check("the handed-off call site returns in well under one tick while the "
          "transport is blocked (RED on main: it returns only after release)",
          elapsed < 1.0 and v_h is None, f"{elapsed:.3f}s {v_h}")
    check("the durable pending fact is the open cascade record — notified:False "
          "BEFORE any POST exists (RED on main: the record opens True)",
          isinstance(rec, dict) and rec.get("notified") is False,
          str(cascade(run)))
    check("the blocked send has appended no wake row yet",
          wake_rows(run) == [], str(wake_rows(run)))

    ev.set()                                           # the blocked send unblocks
    wf._notice_drain_join(run, timeout=10)
    handed = [w for w in wake_rows(run) if w.get("event") == "node.action_required"]
    check("the drain delivered the notice — delivered:true, one row",
          len(handed) == 1 and handed[0].get("delivered") is True, str(handed))
    check("the notice outcome rows are UNCHANGED IN CONTENT: the handed-off "
          "delivery equals the synchronous shape field-for-field (same "
          "instance id, same text; only ts and the run_dir pointer's path "
          "moved)",
          len(handed) == len(refd) == 1 and shape(handed[0]) == shape(refd[0]),
          f"handed={handed[:1]} ref={refd[:1]}")
    check("a settled verdict closes the record (notified flips True)",
          cascade(run)["x"].get("notified") is True, str(cascade(run)))
except Exception as exc:
    check("T1 blocked-transport witness runs", False, repr(exc))

# ------------------------------------------------- T3: fairness — every open
# record once per scan, in sorted(rid) order; a re-offer moves nothing.
try:
    PA = [{"id": "a1", "type": "agent", "goal": "ga"},
          {"id": "b2", "type": "agent", "goal": "gb"}]
    r = seed("fair", PA)
    evf = threading.Event()
    wf._native_wake = lambda: Fake(block=(evf, 30))     # A's send sticks
    commit_failed(r, "a1", ecls="boom_a")
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "a1", handoff=True)
    commit_failed(r, "b2", ecls="boom_b")
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "b2", handoff=True)
    for _ in range(2):                                 # A re-offered TWICE while stuck
        with redirect_stdout(DN):
            wf._notify_node_failure(r, "a1", handoff=True)
    evf.set()                                          # A's send unblocks
    wf._notice_drain_join(r, timeout=10)
    # The next pass head (the running scan owns this boundary; a re-drive is
    # always the NEXT boundary's single bounded attempt).
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "b2", handoff=True)
    wf._notice_drain_join(r, timeout=10)
    rows = [w for w in wake_rows(r) if w.get("event") == "node.action_required"
            and w.get("delivered") is True]
    ids = {w.get("id") for w in rows}
    per_id_posts = {tid: sum(1 for p in POSTED if p["tid"] == tid) for tid in ids}
    check("B is delivered despite repeated A re-offers (no re-insertion is "
          "possible: the scan attempts every open record once, in rid order)",
          len(rows) == 2 and len(ids) == 2 and all(
              cascade(r).get(n, {}).get("notified") is True for n in ("a1", "b2")),
          f"{rows} {cascade(r)}")
    check("A got no attempt inflation from its two re-offers (the latch "
          "coalesced the triggers; <= one extra scan total)",
          per_id_posts and all(c == 1 for c in per_id_posts.values()),
          str(per_id_posts))
except Exception as exc:
    check("T3 fairness witness runs", False, repr(exc))

# ------------------------------------------- Recovery: the fact is durable,
# the worker is a lossy accelerator — the next pass head lands what a dead
# or failing drain left open.
try:
    r = seed("died", AG)
    wf._native_wake = lambda: Fake(outcome="retry")    # every send comes back busy
    commit_failed(r, "x")
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "x", handoff=True)
    wf._notice_drain_join(r, timeout=10)
    check("an undelivered drain leaves the record OPEN (never flipped)",
          cascade(r)["x"].get("notified") is False, str(cascade(r)))
    check("the miss DEFERS (the open record is the armed re-drive), never drops",
          marker(r) and all(row.get("outcome") == "deferred" for row in marker(r)),
          str(marker(r)))
    wf._native_wake = lambda: Fake()                   # the next pass head, healthy
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "x", handoff=True)
    wf._notice_drain_join(r, timeout=10)
    landed = [w for w in wake_rows(r) if w.get("delivered") is True]
    check("the next pass head re-presents the durable fact and it lands",
          len(landed) == 1 and cascade(r)["x"]["notified"] is True,
          str(wake_rows(r)))
    check("the delivery resolves the marker (deferred -> delivered)",
          all(row.get("outcome") == "delivered" for row in marker(r)),
          str(marker(r)))
except Exception as exc:
    check("drain-death recovery runs", False, repr(exc))

# -------------------------------------- Budget expiry: a wedged slot may not
# hold the close boundary — the join is bounded and the forced inline drain
# lands the notice (same tid; Idempotency-Key law collapses the pair).
try:
    r = seed("wedged", AG)
    evw = threading.Event()
    wf._native_wake = lambda: Fake(block=(evw, 25))    # the worker stays stuck
    commit_failed(r, "x")
    with redirect_stdout(DN):
        wf._notify_node_failure(r, "x", handoff=True)
    old_to = wf._NOTICE_DRAIN_JOIN_TIMEOUT_S
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = 0.2
    wf._native_wake = lambda: Fake()                   # inline sends land
    out = io.StringIO()
    t0 = time.monotonic()
    with redirect_stdout(out):
        wf._notice_last_boundary_drain(r, {"nodes": nodes_of(r)},
                                       close_detail="", close_verdict=None)
    boundary = time.monotonic() - t0
    evw.set()
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = old_to
    lines = out.getvalue().splitlines()
    check("the boundary join is bounded: the close line prints while the "
          "worker is still stuck", boundary < 5.0, f"{boundary:.3f}s")
    check("the forced inline drain delivers the open record and the close "
          "line rides the settled truth (WORKFLOW_FAILED after the drain)",
          any(l.startswith("WORKFLOW_FAILED wedged") or
              l.startswith("WORKFLOW_FAILED ") for l in lines)
          and any(w.get("delivered") is True for w in wake_rows(r))
          and cascade(r)["x"].get("notified") is True,
          f"{lines} {wake_rows(r)}")
    wf._notice_drain_join(r, timeout=10)
except Exception as exc:
    check("budget-expiry witness runs", False, repr(exc))

# ------------------------------------ The hold-entry strike is untouched:
# synchronous under a blocked transport, it still books into the held record
# (behavioral close of the #870 reviewer's source-only-test gap).
try:
    r = seed("strike", [{"id": "g1", "type": "gate", "question": "q?",
                         "options": ["y"]}])
    evs = threading.Event()
    threading.Timer(0.3, evs.set).start()
    wf._native_wake = lambda: Fake(block=(evs, 5), outcome="retry")
    gate = nodes_of(r)[0]
    t0 = time.monotonic()
    with redirect_stdout(io.StringIO()):
        res = wf.park_gate(r, gate, {"g1": gate}, lambda: None, kind="hold")
    entry = time.monotonic() - t0
    held = json.loads((r / "gates" / "g1.held.json").read_text())
    watch = held.get("watch") or {}
    check("the park_gate hold-entry wake stays synchronous (the entry rode the "
          "blocked transport by design — the quiescent path)",
          entry >= 0.25 and res == "held", f"{entry:.3f}s {res}")
    check("the blocked-transport hold entry still books the watchdog strike "
          "into the gate's held record",
          int(watch.get("strikes", 0)) >= 1, str(held))
except Exception as exc:
    check("hold-entry strike witness runs", False, repr(exc))

# -------------------------------------- The scheduler announce rides the same
# one bounded drain (its verdict is the one main throws away).
try:
    r = seed("announce", [{"id": "g1", "type": "gate", "question": "q?",
                           "options": ["y"]}])
    wf._native_wake = lambda: Fake()
    g = nodes_of(r)[0]
    key = f"g1:{wf.efp({'g1': g}, g)}"
    wf._notice_drain_request(r, graph={"nodes": nodes_of(r)},
                             announce=(key, "g1"))
    wf._notice_drain_join(r, timeout=10)
    rows = [w for w in wake_rows(r) if w.get("event") == "gate.held"]
    check("a handed-off gate.held announce lands with the full payload",
          len(rows) == 1 and rows[0].get("delivered") is True
          and rows[0].get("gate") == "g1", str(rows))
except Exception as exc:
    check("announce-handoff witness runs", False, repr(exc))

# -------------------------------------- T5 (hold 7526554680, item 1): a real
# amend must not strand an in-flight refusal. The vehicle is the reviewer's
# incident replayed as a test: the real scheduler (wf.main), the public door's
# amend action, and a fake native transport that REFUSES the first
# node.action_required admission and accepts every later one. The blocked first
# admission is released only after the reload has been consumed, so the
# post-amend observation is in the seat the hold recorded it in.
try:
    import importlib
    # `wf_test_isolation` rides tests/ — this family's own directory now that
    # it lives one level down (hwsep-awr); `wf/` (the door) rides BUILD above.
    if str(HERE.parent) not in sys.path:
        sys.path.insert(0, str(HERE.parent))
    door = importlib.import_module("__init__")
    import wf_test_isolation
    wf_test_isolation.install(door)
    door._ping_route_once = lambda p, m: {"liveness": "unknown"}
    os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0"    # the watch is OURS here

    SENT5 = []                    # ordered (tid, kind) for every wire send
    NAR5 = []                     # node.action_required tids, in send order
    ENTERED5 = threading.Event()
    LEAVE5 = threading.Event()
    GO5 = threading.Event()

    class RefuseOnce:
        """Refuses the FIRST node.action_required admission — the refusal
        lands only after the amend's reload was consumed (LEAVE5), so the
        amended observation re-drives against the still-open record while the
        send is in flight, exactly as in the field incident."""
        SCHEMA = "fake-native/v1"

        def deliver(self, sid, text, tid, home):
            kind = ("node.action_required" if "node.action_required" in text
                    else "run.failed" if "run.failed" in text else "other")
            SENT5.append((tid, kind))
            if kind == "node.action_required":
                NAR5.append(tid)
                if len(NAR5) == 1:
                    ENTERED5.set()
                    LEAVE5.wait(8)
                    return {"outcome": "refused", "reason": "fixture_busy"}
            return {"outcome": "delivered", "status": "queued", "admission_id": tid}

    def events5():
        p = r5 / "events.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
            if p.exists() else []

    def fake_child(r, meta, byid, n, outs, steering):
        wf.log(r, "node.started", node=n["id"])
        if n["id"] == "anchor":
            GO5.wait(10)
        wf.save_node(r, n, byid, {"status": "done", "output": {"ok": True}})

    def drive5():
        resp = {"error": "fixture: the first admission never arrived"}
        try:
            if ENTERED5.wait(8):
                resp = door.act_amend({"run_id": r5.name,
                                       "graph": {"name": r5.name,
                                                 "nodes": [A5, B5, C5]}})
                end = time.monotonic() + 8
                while time.monotonic() < end and not any(
                        e.get("event") == "graph.reloaded" for e in events5()):
                    time.sleep(0.01)
                time.sleep(0.05)      # let the reload pass's observation fold
            AMEND5.append(resp)
        finally:
            LEAVE5.set()
            GO5.set()

    A5 = {"id": "failed", "type": "agent", "goal": "fixture failure"}
    B5 = {"id": "anchor", "type": "agent", "goal": "fixture anchor"}
    C5 = {"id": "late", "type": "agent", "goal": "fixture late",
          "after": ["anchor"]}
    r5 = seed("amend-strand", [A5, B5])
    AMEND5 = []
    _byid5 = {n["id"]: n for n in (A5, B5)}
    (r5 / "nodes" / "failed.json").write_text(json.dumps(
        {"status": "failed", "error": "fixture", "error_class": "declared_failure",
         "skey": "wf:failed:a0", "attempts": 1,
         "efp": wf.efp(_byid5, A5), "fp_rule_version": wf.FP_RULE_VERSION}))
    _REAL5 = {k: getattr(wf, k) for k in
              ("_boot_sweep", "_set_subreaper", "_sweep_orphans", "run_agent_node")}
    wf._native_wake = lambda: RefuseOnce()
    wf._boot_sweep = lambda *a, **k: None
    wf._set_subreaper = lambda *a, **k: False
    wf._sweep_orphans = lambda *a, **k: None
    wf.run_agent_node = fake_child
    t5 = threading.Thread(target=drive5, daemon=True)
    t5.start()
    out5 = io.StringIO()
    try:
        with redirect_stdout(out5):
            wf.main(r5.name)
    finally:
        t5.join(10)
        for _k, _v in _REAL5.items():
            setattr(wf, _k, _v)
        os.environ.pop("WORKFLOW_AMEND_RELOAD_WAIT_S", None)
    check("T5 fixture: the public amend was accepted and reloaded while the "
          "first admission was blocked",
          len(AMEND5) == 1 and not AMEND5[0].get("error")
          and any(e.get("event") == "graph.reloaded" for e in events5()),
          str(AMEND5))
    _tid0 = NAR5[0] if NAR5 else None
    _rows0 = [w for w in wake_rows(r5)
              if w.get("event") == "node.action_required" and w.get("id") == _tid0]
    check("T5 the refused exact-key obligation is retried and settled across "
          "the revision and the final failed-close drain: wake.jsonl ends "
          "delivered:true for the ORIGINAL tid (RED at 1bf5ca2c: the amended "
          "observation re-keyed the open record and the original tid never "
          "gets a second row)",
          _tid0 is not None and len(_rows0) >= 2
          and _rows0[0].get("delivered") is False
          and _rows0[-1].get("delivered") is True,
          str([{k: w.get(k) for k in ("id", "delivered", "error_class")}
               for w in wake_rows(r5)
               if w.get("event") == "node.action_required"]))
    _mk5 = marker(r5)
    check("T5 the notice marker ends delivered: no deferral outlives the "
          "runner (RED at 1bf5ca2c: the original tid's row stays `deferred` "
          "with no arm left to re-drive it)",
          bool(_mk5) and all(m.get("outcome") == "delivered" for m in _mk5)
          and any(m.get("tid") == _tid0 for m in _mk5), str(_mk5))
    check("T5 the run still closed failed with its terminal wake delivered "
          "(the unchanged-outcome clause rides main's close order)",
          any(w.get("event") == "run.failed" and w.get("delivered") is True
              for w in wake_rows(r5))
          and any(l.startswith("WORKFLOW_FAILED")
                  for l in out5.getvalue().splitlines()),
          f"{out5.getvalue()[:200]}")
except Exception as exc:
    check("T5 live-amend strand witness runs", False, repr(exc))

# ------------------------------------ T6 (est-sy342.90, hold 7540417043;
# third seam + widened window est-sy342.99):
# ALL-PINS negative control ON THE PRODUCT SCHEDULER — the one-tick pass
# witness shown RED on the old scheduler, not only green on the new. Each
# leg drives the REAL scheduler (wf.main, as T5 above does) over a graph
# with one ready sibling and ONE notice due at the pass head, and holds the
# first wake send on a test-owned gate. Three seams, one per pass-head
# notice site:
#   * "fail"     — the pass-head failure observation (`_notify_node_failure`
#                  handoff of a freshly committed failed record);
#   * "cascade"  — the pass-head drain over a pending fact ALREADY ON DISK
#                  at boot (an open cascade record, the shape a runner
#                  killed between the handoff commit and its send leaves):
#                  this is the leg M8 reddens — restoring the pass-head
#                  `_notice_drain_request(run, graph=rs.graph)` to the
#                  synchronous `_wake_refire_pending` + `_cascade_drain`
#                  pair sends the open record on the scheduler thread; the
#                  other two seams have an EMPTY boot store, so the same
#                  mutation sends nothing there and every leg stayed green
#                  (the unpinned seam this item closed);
#   * "announce" — the gate.held announce handoff.
# On every seam:
#   * shipped pin: the pass SPAWNS the sibling while that send is still in
#     flight — at the witness point the sibling has logged node.started and
#     wake.jsonl is still EMPTY (zero deliveries);
#   * pre-#890 pin: the pass STALLS — no spawn, no row — until the gate
#     releases, then the same delivery truth.
# The pre pin reaches PRODUCT code, not a test-local copy: the scheduler
# call sites #890 changed are monkeypatched ON THE wf MODULE (the CALLEES
# are replaced; the call sites stay the product's) to the verbatim
# pre-squash behaviour (1a74c969^: the states loop called
# `_notify_node_failure(run, n["id"])` synchronously, the gate.held announce
# ran `notify(...)` inline, and the pass-head drain was the synchronous
# `_wake_refire_pending` + `_cascade_drain` pair). The scheduler resolves
# these names through the module, so the patch stalls the pass itself — and
# the reviewer's mutations (the call sites restored to that shape inside
# wf.py) redden the shipped legs with NO switch at all: M5 (the notify and
# announce sites) reddens "fail"/"announce", M8 (the pass-head drain site)
# reddens "cascade".
# The switch (WF_SY34290_PIN=pre|post) forces both pins through one shape
# and inverts the witness red in each direction — the acceptance the #890
# review (comment 7529068233) banked.
try:
    FORCE6 = os.environ.get("WF_SY34290_PIN", "")          # "" | "pre" | "post"
    # est-sy342.99 item 2: the shipped-direction witness is a wall bet on
    # the scheduler reaching its launch step while a worker-thread send is
    # parked; 1.0 s false-reds on a loaded runner and buys nothing the pre
    # direction needs (the block itself is 25 s). Widened to 5 s — test
    # seconds on pre legs are the only cost.
    WITNESS_S = 5.0

    _REAL6 = {"nf": wf._notify_node_failure, "dr": wf._notice_drain_request}

    def _pin6(pre_default):
        return {"pre": True, "post": False}.get(FORCE6, pre_default)

    def _drive6(seam, pin):
        """One real scheduler run (wf.main) whose FIRST wake send is held on
        a test gate; returns (witness, run dir, stdout). `seam` picks which
        pass-head notice site produces that send."""
        nodes6 = ([{"id": "x", "type": "agent", "goal": "g"},
                   {"id": "sib", "type": "agent", "goal": "g"}]
                  if seam in ("fail", "cascade") else
                  [{"id": "g1", "type": "gate", "question": "q?",
                    "options": ["y"]},
                   {"id": "sib", "type": "agent", "goal": "g"}])
        r6 = seed(f"prodpin-{seam}-{pin}", nodes6)
        if seam in ("fail", "cascade"):
            _byid6 = {n["id"]: n for n in nodes6}
            (r6 / "nodes" / "x.json").write_text(json.dumps(
                {"status": "failed", "error": "fixture",
                 "error_class": "declared_failure", "skey": "wf:failed:a0",
                 "attempts": 1, "efp": wf.efp(_byid6, nodes6[0]),
                 "fp_rule_version": wf.FP_RULE_VERSION}))
        if seam == "cascade":
            # The durable pending fact ALREADY on disk at boot: an open
            # cascade record under the exact key the pass-head observation
            # will re-derive (so the states-loop `_notify_node_failure`
            # re-drive folds silent and the ONE send in flight is the
            # pass-head drain's). This is what makes the pass-head
            # `_notice_drain_request` call the seam: the send its worker
            # starts is the blocked one.
            _k6 = json.dumps(
                {"node": "x", "efp": wf.efp(_byid6, nodes6[0]),
                 "skey": "wf:failed:a0", "attempts": 1,
                 "graph": wf.graph_fingerprint(
                     json.loads((r6 / "graph.json").read_text())),
                 "rev": wf._wake_rev(r6)},
                sort_keys=True, separators=(",", ":"))
            (r6 / "notices").mkdir(exist_ok=True)
            (r6 / "notices" / "cascade.json").write_text(json.dumps(
                {"x": {"root": "x", "error_class": "declared_failure",
                       "first_at": time.time(), "members": [],
                       "notified": False, "key": _k6}}))
        ENTERED6, GATE6, GO6 = (threading.Event(), threading.Event(),
                                threading.Event())

        class Gate6:
            """The transport: the first send reports in, then waits on the
            test gate; every later send settles immediately."""
            SCHEMA = "fake-native/v1"
            _first = True

            def deliver(self, sid, text, tid, home):
                POSTED.append({"tid": tid, "text": text})
                if self._first:
                    self._first = False
                    ENTERED6.set()
                    GATE6.wait(25)
                return {"outcome": "delivered", "admission_id": "adm-fake-6",
                        "status": "queued"}

        def child6(r, meta, byid, n, outs, steering):
            wf.log(r, "node.started", node=n["id"])
            if n["id"] == "sib":
                GO6.wait(10)    # the run may not close/park on its own
                                # while the transport is held
            wf.save_node(r, n, byid, {"status": "done", "output": {"ok": True}})

        def _started6(rr):
            p = rr / "events.jsonl"
            return p.exists() and any(
                json.loads(l).get("event") == "node.started"
                and json.loads(l).get("node") == "sib"
                for l in p.read_text().splitlines() if l.strip())

        WIT6 = {"entered": False, "got": False, "rows_during": None}

        def watch6():
            WIT6["entered"] = ENTERED6.wait(8)
            t0 = time.monotonic()
            while time.monotonic() - t0 < WITNESS_S:
                if WIT6["entered"] and _started6(r6):
                    WIT6["got"] = True
                    break
                time.sleep(0.01)
            WIT6["rows_during"] = wake_rows(r6)   # the whole block so far
            GATE6.set()
            GO6.set()

        use_pre = _pin6(pin == "pre")
        if use_pre:
            def _nf6(r, nid, handoff=False):                # handoff ignored
                return _REAL6["nf"](r, nid)

            def _dr6(r, graph=None, announce=None):         # verbatim pre pair
                if announce is not None:                    # inline announce
                    wf.notify(r, "gate.held", key=str(announce[0]),
                              node=announce[1])
                    return
                wf._wake_refire_pending(r, graph=graph)
                wf._cascade_drain(r, graph=graph)

            wf._notify_node_failure, wf._notice_drain_request = _nf6, _dr6
        _REAL_S6 = {k: getattr(wf, k) for k in
                    ("_boot_sweep", "_set_subreaper", "_sweep_orphans",
                     "run_agent_node")}
        wf._boot_sweep = lambda *a, **k: None
        wf._set_subreaper = lambda *a, **k: False
        wf._sweep_orphans = lambda *a, **k: None
        wf.run_agent_node = child6
        wf._native_wake = lambda: Gate6()
        tw = threading.Thread(target=watch6, daemon=True)
        tw.start()
        out6 = io.StringIO()
        try:
            with redirect_stdout(out6):
                wf.main(r6.name)
            tw.join(10)
        finally:
            if use_pre:
                wf._notify_node_failure = _REAL6["nf"]
                wf._notice_drain_request = _REAL6["dr"]
            for _k, _v in _REAL_S6.items():
                setattr(wf, _k, _v)
        return WIT6, r6, out6.getvalue(), _started6(r6)

    W6 = {}
    for _seam6 in ("fail", "cascade", "announce"):
        W6[(_seam6, "pre")] = _drive6(_seam6, "pre")      # the OLD scheduler
        W6[(_seam6, "post")] = _drive6(_seam6, "post")    # the shipped one

    for _seam6, _evt6, _lbl6 in (
            ("fail", "node.action_required", "pass-head failure observation"),
            ("cascade", "node.action_required",
             "pass-head drain, boot-open record"),
            ("announce", "gate.held", "gate.held announce")):
        _wpre, _rpre, _opre, _spre = W6[(_seam6, "pre")]
        check(f"T6 NEGATIVE CONTROL ({_lbl6}): pre-#890 behaviour REACHED "
              "PRODUCT CODE — on the real scheduler the pass head stalls at "
              "the blocked send: the send entered the wire, the ready "
              "sibling did NOT spawn and NOTHING was delivered while the "
              "transport was still blocked",
              _wpre["entered"] and not _wpre["got"]
              and _wpre["rows_during"] == [], str(_wpre))
        _wpo, _rpo, _opo, _spo = W6[(_seam6, "post")]
        check(f"T6 ({_lbl6}): the identical witness on the shipped "
              "scheduler — the ready sibling SPAWNED while the same send "
              "was still blocked and wake.jsonl was still empty",
              _wpo["entered"] and _wpo["got"]
              and _wpo["rows_during"] == [], str(_wpo))
        for _tag6, _w6, _r6_, _o6, _sp6 in (
                ("pre pin", _wpre, _rpre, _opre, _spre),
                ("post pin", _wpo, _rpo, _opo, _spo)):
            _rows6 = [w for w in wake_rows(_r6_) if w.get("event") == _evt6]
            _dlv6 = [w for w in _rows6 if w.get("delivered") is True]
            _extra6 = (_r6_ / "gates" / "g1.held.json").exists() \
                if _seam6 == "announce" else \
                (cascade(_r6_).get("x", {}).get("notified") is True
                 and any(l.startswith("WORKFLOW_FAILED")
                         for l in _o6.splitlines()))
            check(f"T6 ({_lbl6}, {_tag6}): delivery truth invariant — after "
                  "release exactly one delivered:true "
                  f"{_evt6} row, the sibling spawned, the run reached its "
                  "own face (the control varies TIMING, never delivery)",
                  len(_dlv6) == 1 and len(_rows6) == 1 and _sp6
                  and bool(_extra6), str(wake_rows(_r6_)))
except Exception as exc:
    check("T6 both-pins product-scheduler negative control runs", False,
          repr(exc))

# --------------------------- FU-B (est-sy342.132): live JOIN across an in-flight FOLD
# The wedged witness above blocks the drain worker on the NATIVE leg. FU-B: the
# other legitimate in-flight seat for a worker — the spool's OFFER-seam fold
# (est-sy342.96: the sweep folds an older pending entry for the same owner
# inside the same attempt, bounded by OFFER_FOLD_DEADLINE_S) — had no live
# probe at all. A close boundary joining while that fold sits on the spool's
# wake lane must return on the JOIN's own bound (bounded, fail-open: it may
# not wait the fold out, and it must not kill the fold), the forced inline
# drain must pass through the in-flight fold without stranding or duplicating
# anything (the instance identity is the tid; the offer's `_tid_present` check
# collapses the worker's later write into the inline drain's), and after the
# release every instance must hold exactly one delivered row.
try:
    sp7 = wf._notice_spool()
    assert sp7 is not None, "spool loader returned None"
    owner7 = "drain-sy342-36"
    r7h = seed("foldjoin-holder", [{"id": "g1", "type": "gate", "question": "q?",
                                    "options": ["y"]}])
    r7w = seed("foldjoin-worker", [{"id": "x", "type": "agent", "goal": "g"}])
    ev7 = threading.Event()

    class _Fold7:                        # the spool's own fold-wake lane
        SCHEMA = "fold7/v0"

        def __init__(self):
            self.calls = []

        def deliver(self, sid, text, tid, home):
            self.calls.append(tid)
            if len(self.calls) == 1:
                ev7.wait(15)             # the first fold blocks: the probe's in-flight
            return {"outcome": "delivered", "status": "queued", "admission_id": "fold7"}

    fold7 = _Fold7()
    _prev_nw7 = getattr(sp7, "_NW", None)
    sp7._NW = fold7
    sp7.stamp_busy(owner7)                            # H3: owner mid-turn
    with redirect_stdout(DN):
        v7 = wf.notify(r7h, "gate.held", key="g1:h", node="g1")
    check("FU-B setup: a busy owner spools an entry; its fold lane has not been touched",
          v7 == "spooled" and fold7.calls == [], f"verdict={v7}")
    # The offer-seam sweep folds what the coalescing laws make ready: an entry
    # past ENTRY_MAX_AGE_S (a stale-marker fold needs the marker gone). Age the
    # holder so the worker's own attempt legitimately sits inside its fold.
    _root7 = sp7._roots_for()[0]
    _key7 = sp7._safe(owner7)
    _e7 = sorted((_root7 / "o" / _key7 / "e").glob("*.json"))
    assert len(_e7) == 1, f"holder entry setup: {_e7}"
    _d7 = json.loads(_e7[0].read_text())
    _d7["ts"] = time.time() - (sp7.ENTRY_MAX_AGE_S + 30)
    _e7[0].write_text(json.dumps(_d7))
    commit_failed(r7w, "x")
    _pw7 = wf._native_wake
    wf._native_wake = lambda: Fake()                  # the runner legs land fast; only the fold blocks
    with redirect_stdout(DN):
        wf._notify_node_failure(r7w, "x", handoff=True)   # the worker now sits in the fold
    _old_to7 = wf._NOTICE_DRAIN_JOIN_TIMEOUT_S
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = 0.2
    t0 = time.monotonic()
    wf._notice_drain_join(r7w)
    el7 = time.monotonic() - t0
    _st7 = wf._NOTICE_DRAINS.get(str(r7w))
    _alive7 = bool(_st7 and _st7.get("thread") and _st7["thread"].is_alive())
    check(f"FU-B: the join across an in-flight offer-seam fold returns on the join bound ({el7:.2f}s), "
          "NOT on the fold — and the worker is still alive at the return (the non-vacuity witness: "
          "if the fold had already landed, the thread would have exited; RED under an unbounded-join "
          "reversal, which waits the fold out)",
          el7 < 2.0 and _alive7, f"elapsed={el7:.3f} alive={_alive7}")
    out7 = io.StringIO()
    t1 = time.monotonic()
    with redirect_stdout(out7):
        wf._notice_last_boundary_drain(r7w, {"nodes": nodes_of(r7w)},
                                       close_detail="", close_verdict=None)
    el7b = time.monotonic() - t1
    check("FU-B: the forced inline drain passes through the in-flight fold — it neither "
          "re-folds the claimed entry nor waits the fold's deadline (the claim took it out of "
          "pending; a fold-deadline wait here would put the fold's own window on the close path)",
          el7b < 3.0, f"{el7b:.3f}s")
    ev7.set()
    wf._notice_drain_join(r7w, timeout=15)
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = _old_to7
    with redirect_stdout(DN):
        sp7.turn_end(session_id=owner7, platform="local")   # the next owner seam digests the spooled x
    _dl7h = [w for w in wake_rows(r7h) if w.get("delivered") is True]
    _dl7w = [w for w in wake_rows(r7w) if w.get("delivered") is True]
    check("FU-B: after the release, the folded holder notice settled EXACTLY ONCE (one "
          "delivered row, one POST for its tid — the worker's fold landed; nothing re-folded it)",
          len(_dl7h) == 1 and len(set(fold7.calls)) == 2,
          f"holder={_dl7h} posts={fold7.calls}")
    check("FU-B: the worker's instance and the inline drain's re-send collapsed to ONE entry and "
          "ONE delivered row (tid identity + _tid_present; no duplicate owner turn out of the "
          "forced interleave) — and the spool drains empty, nothing stranded",
          len(_dl7w) == 1 and len(fold7.calls) == 2
          and sum(sp7._pending_count(_r7, sp7._safe(owner7))
                  for _r7 in sp7._roots_for()) == 0
          and all(sp7._list_names(_r7, sp7._safe(owner7), "c") == []
                  for _r7 in sp7._roots_for()),
          f"worker={_dl7w} posts={len(fold7.calls)}")
    wf._native_wake = _pw7
    sp7._NW = _prev_nw7
except Exception as exc:
    check("FU-B live fold-join probe runs", False, repr(exc))


print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
