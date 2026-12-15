#!/usr/bin/env python3
"""est-sy342.94 — one committed node failure wakes the owner ONCE.

The regression #890 shipped: since the lane-worker commit
(save_node -> _notify_node_failure, handoff=False) opens its cascade record
`notified=False` and sends synchronously, the run's ONE drain worker can scan
that same open record WHILE the send is in flight. notify's dedupe is
check-then-send with no lock, so both callers read "not settled", both POST,
and both append a delivered row — two owner wakes under one transition id.
Pre-#890 the record opened notified=True and the drain never saw it. A low-
rate race in the field (1/6 serial at b76c8329; 0/12 at three other pins), so
repetition cannot prove it: the proof here is a FORCED interleave — the fake
transport blocks the first POST on an Event while the drain is driven for the
same open record from another thread, and NOTHING synchronises on a sleep.

Synchronisation shape (why the legs are deterministic, not lucky — rewritten
by est-sy342.95 #3): caller-b signals PROGRESS instead of being timed. Its
Event fires the moment caller-b has provably PARKED on a held claim (observed
from the guard wrapper, before the blocking wait) or FINISHED its own send
(the body's finally). The blocked first send is released only after that
signal, so on the guarded world caller-b has demonstrably reached the wait
(park), and on a guard-stripped world it has demonstrably completed the whole
double send (finish) — the RED needs no wall-clock assumption either way. The
old tb.join(5) waited a fixed 5 idle seconds instead: the unguarded RED held
only while caller-b finished inside them, and a slow host pushed its ledger
read past the forced release, so it saw the settled row and the leg
false-greened — the teeth rode the clock. Every timed join left below is a
dead-man cap, never a decision. TID_CALLER_B_DELAY=SECONDS is the witness
knob: it delays caller-b past the old 5 s window to re-run that exact shape.

Legs:
  1  THE DEFECT (RED on a guard-stripped tree: two POSTs, two delivered rows;
     the guard shipped in #898, so the red is re-witnessed by removing it —
     and it stays red at TID_CALLER_B_DELAY=7, the false-green the old
     tb.join(5) had on a slow host): while the synchronous send is blocked, a
     second caller for the SAME tid waits, re-reads the ledger, and answers
     the settled-instance verdict — exactly ONE POST and ONE delivered row,
     and the cascade record ends notified=True.
  2  control (green on main and at head): two DIFFERENT tids in flight at
     once both POST without waiting on each other — the second POST lands
     while the first send is still blocked.
  3  control (green on main and at head): the first attempt ends UNDELIVERED
     (the tri-state retry line stays open), and the waiting second caller
     then sends and settles the id — two POSTs, one false row, one true row.
     Same park-or-finish Event as leg 1 (est-sy342.95 #3).
  4  fail-open (est-sy342.95 #2): wf._NOTICE_DRAIN_JOIN_TIMEOUT_S is shrunk
     around the leg; the waiter PARKS on the held claim, its bounded wait
     expires, and it then POSTS while the first send is still blocked — two
     delivered rows under one idempotency key, and the cascade record still
     settles. On a guard-stripped tree the waiter never parked (the direct
     send has no claim), which is what separates this leg from leg 1's red.
  R3 pin (est-sy342.95 #2): after EVERY leg, len(wf._NOTICE_TID_CLAIMS) == 0 —
     the claim table is self-cleaning, bounded by in-flight sends, never by
     notices sent.

Run: cd tests && python3 test_notice_tid_once_sy342_94.py
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST",
           "API_SERVER_PORT"):
    os.environ.pop(_k, None)  # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-tidonce94-home-"))
os.environ["HERMES_HOME"] = str(HOME)          # no config.yaml: no legacy route
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
os.environ["WF_RUNS_ROOT"] = str(RUNS)         # the #71 pin (no door writes here)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"    # one in-call attempt: the
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"  # second caller is the other thread, not the ladder.

POSTS = []               # ordered: the tid of every wire send the core saw


# ---- est-sy342.95 #3: park-or-finish signal --------------------------------
# The wrapper observes the ONE production seam where a second caller blocks:
# _notice_tid_guard parks on the claim entry's Event AFTER this wrapper has
# seen the table hold a foreign owner for this (run, tid). The entry cannot
# vanish between the check and the wait without the owner releasing — the
# owner's send is Latch-blocked until the test releases it — so "foreign
# entry at entry" means "this call parks". A guard-stripped tree never
# populates the table: no park exists, and caller-b's own finish carries the
# signal instead. LEG_SIG carries the current leg's pair; legs run serially.
_guard_real = wf._notice_tid_guard
LEG_SIG = {"sig": None, "parked": None}


def _guard_spy(run, tid):
    ent = wf._NOTICE_TID_CLAIMS.get((run.name, tid))
    sig, parked = LEG_SIG["sig"], LEG_SIG["parked"]
    if (ent is not None and ent["owner"] != threading.get_ident()
            and sig is not None and parked is not None):
        parked.set()
        sig.set()
    return _guard_real(run, tid)


wf._notice_tid_guard = _guard_spy


def _caller_b(target, sig):
    """caller-b body: optional witness delay, then the call, then FINISH."""
    delay = float(os.environ.get("TID_CALLER_B_DELAY") or 0)

    def _run():
        if delay:
            time.sleep(delay)
        try:
            target()
        finally:
            sig.set()
    return _run


def _r3_drained(label):
    check(label + " R3: the per-tid claim table is EMPTY after the leg "
          "(self-cleaning — bounded by in-flight sends, never by notices "
          "sent; est-sy342.95 #2)",
          len(wf._NOTICE_TID_CLAIMS) == 0, repr(wf._NOTICE_TID_CLAIMS))


class Latch:
    """Fake native transport. The FIRST deliver() records its POST, signals
    `entered_first`, and blocks until `release` is set; it then answers
    `blocked_outcome`. Every later call records its POST and delivers."""
    SCHEMA = "fake-native/v1"

    def __init__(self, release, blocked_outcome="deliver"):
        self.release = release
        self.blocked_outcome = blocked_outcome
        self.entered_first = threading.Event()
        self.n = 0

    def deliver(self, sid, text, tid, home):
        self.n += 1
        POSTS.append(tid)
        if self.n == 1:
            self.entered_first.set()
            self.release.wait(60)
            if self.blocked_outcome == "retry":
                return {"outcome": "retry", "reason": "fixture_busy"}
            return {"outcome": "delivered", "admission_id": "adm-fake-1",
                    "status": "queued"}
        return {"outcome": "delivered", "admission_id": "adm-fake-2",
                "status": "queued"}


def seed(name, nodes):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "tid-once-sy342-94", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r


def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []


def cascade(r):
    p = r / "notices" / "cascade.json"
    return json.loads(p.read_text()) if p.exists() else {}


def nodes_of(r):
    return json.loads((r / "graph.json").read_text())["nodes"]


def commit_failed(r, node_id, ecls="agent_failed"):
    byid = {n["id"]: n for n in nodes_of(r)}
    node = byid[node_id]
    (r / "nodes" / f"{node_id}.json").write_text(json.dumps(
        {"status": "failed", "error": "boom", "error_class": ecls,
         "efp": wf.efp(byid, node), "fp_rule_version": wf.FP_RULE_VERSION}))


def commit_key(r, node_id):
    """The exact key _notify_node_failure derives for this committed record."""
    byid = {n["id"]: n for n in nodes_of(r)}
    rec = json.loads((r / "nodes" / f"{node_id}.json").read_text())
    graph = json.loads((r / "graph.json").read_text())
    return json.dumps({"node": node_id, "efp": rec.get("efp"),
                       "skey": rec.get("skey"), "attempts": rec.get("attempts", 0),
                       "graph": wf.graph_fingerprint(graph), "rev": wf._wake_rev(r)},
                      sort_keys=True, separators=(",", ":"))


X = [{"id": "x", "type": "agent", "goal": "g"}]

# --------------------------------------------------------------- LEG 1: the defect
# A synchronous lane-worker commit (handoff=False default, as save_node calls
# it) blocks mid-POST; the drain is driven for the same open record from
# another thread while that send is in flight. One tid, one step.
try:
    r1 = seed("tid-once", X)
    commit_failed(r1, "x")
    rel1 = threading.Event()
    fake1 = Latch(rel1)
    wf._native_wake = lambda: fake1
    box1 = {}
    ta = threading.Thread(target=lambda: box1.update(
        v=wf._notify_node_failure(r1, "x")), name="caller-a", daemon=True)
    ta.start()
    assert fake1.entered_first.wait(30), "caller-a never entered the transport"
    sig1, parked1 = threading.Event(), threading.Event()
    LEG_SIG.update(sig=sig1, parked=parked1)
    tb = threading.Thread(target=_caller_b(lambda: box1.update(
        d=wf._cascade_drain(r1, graph={"nodes": nodes_of(r1)})), sig1),
        name="caller-b", daemon=True)
    tb.start()
    # est-sy342.95 #3 (replaces tb.join(5)): sig1 fires when caller-b has
    # PARKED on caller-a's claim (guarded world — the guard holding) or has
    # FINISHED its own send (guard-stripped world — the double send already
    # on the wire and the ledger). The release is decided by that signal, so
    # leg 1's RED on a guard-stripped tree no longer depends on caller-b
    # finishing inside 5 idle seconds: TID_CALLER_B_DELAY=7 keeps it red.
    assert sig1.wait(30), "caller-b neither parked nor finished (dead-man cap)"
    rel1.set()                               # caller-a's send completes
    tb.join(30)
    ta.join(30)
    LEG_SIG.update(sig=None, parked=None)
    print("  info: leg1 caller-b signal carried by "
          + ("PARK on caller-a's claim (guard holding)" if parked1.is_set()
             else "FINISH of an unguarded send (guard-stripped world)"))
    nar1 = [w for w in wake_rows(r1) if w.get("event") == "node.action_required"]
    tids1 = {w.get("id") for w in nar1}
    tid1 = POSTS[0] if POSTS else None
    check("LEG 1 premise: every wire send and every row carry the ONE "
          "transition id (both callers resolved the same instance)",
          tid1 is not None and len(set(POSTS)) == 1 and tids1 == {tid1},
          f"posts={POSTS} ids={tids1}")
    check("LEG 1: that tid was POSTed EXACTLY ONCE (RED on origin/main: two "
          "POSTs — the drain re-sent while the synchronous send was in flight)",
          POSTS.count(tid1) == 1 if tid1 else False, f"posts={POSTS}")
    check("LEG 1: EXACTLY ONE delivered ledger row for that tid, and it "
          "settles (RED on origin/main: two delivered:true rows for one "
          "id — the double owner wake)",
          tid1 is not None and len(nar1) == 1 and nar1[0].get("delivered") is True,
          str([(w.get("id"), w.get("delivered")) for w in nar1]))
    check("LEG 1: the cascade record ends notified=True (the drain's own "
          "settled-flip rule is untouched)",
          cascade(r1).get("x", {}).get("notified") is True, str(cascade(r1)))
    check("LEG 1: the synchronous caller still reports its own delivery",
          box1.get("v") == "delivered", str(box1))
    _r3_drained("LEG 1")
except Exception as exc:
    check("LEG 1 forced-interleave witness runs", False, repr(exc))

POSTS.clear()

# ---------------------------------------- LEG 2 (control): different tids never
# wait on each other — the second POST lands while the first send is blocked.
try:
    PAIR = [{"id": "a1", "type": "agent", "goal": "ga"},
            {"id": "b2", "type": "agent", "goal": "gb"}]
    r2 = seed("diff-tid", PAIR)
    commit_failed(r2, "a1", ecls="boom_a")       # distinct classes: no fold
    commit_failed(r2, "b2", ecls="boom_b")
    rel2 = threading.Event()
    fake2 = Latch(rel2)
    wf._native_wake = lambda: fake2
    box2 = {}
    ta = threading.Thread(target=lambda: box2.update(
        a=wf._notify_node_failure(r2, "a1")), name="caller-a", daemon=True)
    ta.start()
    assert fake2.entered_first.wait(30), "caller-a never entered the transport"
    tb = threading.Thread(target=lambda: box2.update(
        b=wf._notify_node_failure(r2, "b2")), name="caller-b", daemon=True)
    tb.start()
    tb.join(30)                                  # must finish WITHOUT waiting
    posted_mid = list(POSTS)                     # while caller-a is still blocked
    still_blocked = not rel2.is_set()
    rel2.set()
    ta.join(30)
    nar2 = [w for w in wake_rows(r2) if w.get("event") == "node.action_required"]
    ids2 = {w.get("id") for w in nar2}
    check("LEG 2: two different tids both POSTED before the first send "
          "released — neither waited on the other (green on origin/main and "
          "at head)",
          len(posted_mid) == 2 and len(set(posted_mid)) == 2 and still_blocked,
          f"mid={posted_mid} blocked={still_blocked}")
    check("LEG 2: each tid settled with exactly one delivered row",
          len(nar2) == 2 and len(ids2) == 2
          and all(w.get("delivered") is True for w in nar2)
          and all(POSTS.count(i) == 1 for i in ids2),
          f"{[(w.get('id'), w.get('delivered')) for w in nar2]} {POSTS}")
    check("LEG 2: both cascade records end notified=True",
          all(cascade(r2).get(n, {}).get("notified") is True for n in ("a1", "b2")),
          str(cascade(r2)))
    _r3_drained("LEG 2")
except Exception as exc:
    check("LEG 2 different-tid control runs", False, repr(exc))

POSTS.clear()

# ---------------------------------------- LEG 3 (control): an UNDELIVERED first
# attempt keeps the tri-state line open — the second caller sends and settles.
try:
    r3 = seed("tid-retry", X)
    commit_failed(r3, "x")
    key3 = commit_key(r3, "x")
    rel3 = threading.Event()
    fake3 = Latch(rel3, blocked_outcome="retry")  # the blocked send comes back busy
    wf._native_wake = lambda: fake3
    box3 = {}
    ta = threading.Thread(target=lambda: box3.update(
        a=wf._notify_node_failure(r3, "x")), name="caller-a", daemon=True)
    ta.start()
    assert fake3.entered_first.wait(30), "caller-a never entered the transport"
    sig3, parked3 = threading.Event(), threading.Event()
    LEG_SIG.update(sig=sig3, parked=parked3)
    tb = threading.Thread(target=_caller_b(lambda: box3.update(b=wf.notify(
        r3, "node.action_required", key=key3, node="x",
        graph={"nodes": nodes_of(r3)})), sig3), name="caller-b", daemon=True)
    tb.start()
    # est-sy342.95 #3 (replaces tb.join(5)): guarded, caller-b parks behind
    # caller-a's still-blocked send; guard-stripped, it finishes its own
    # delivered send first. The signal decides the release in both worlds;
    # no verdict here waits on a fixed idle window.
    assert sig3.wait(30), "caller-b neither parked nor finished (dead-man cap)"
    rel3.set()              # caller-a's send fails try-later
    tb.join(30)
    ta.join(30)
    LEG_SIG.update(sig=None, parked=None)
    print("  info: leg3 caller-b signal carried by "
          + ("PARK on caller-a's claim (guard holding)" if parked3.is_set()
             else "FINISH of an unguarded send (guard-stripped world)"))
    nar3 = [w for w in wake_rows(r3) if w.get("event") == "node.action_required"]
    tids3 = {w.get("id") for w in nar3}
    tid3 = POSTS[0] if POSTS else None
    check("LEG 3: the undelivered line stayed OPEN — the second caller "
          "re-driven after it still sent and settled the id (green on "
          "origin/main and at head)",
          tid3 is not None and tids3 == {tid3} and POSTS.count(tid3) == 2
          and box3.get("b") == "delivered",
          f"posts={POSTS} verdicts={box3}")
    check("LEG 3: the tid ends with exactly one try-later row and exactly "
          "one delivered row (the tri-state law unchanged)",
          tid3 is not None
          and sorted(w.get("delivered") for w in nar3) == [False, True],
          str([(w.get("id"), w.get("delivered")) for w in nar3]))
    _r3_drained("LEG 3")
except Exception as exc:
    check("LEG 3 undelivered-retry control runs", False, repr(exc))

POSTS.clear()

# ---------------------------------------- LEG 4 (est-sy342.95 #2): fail-open.
# Shrink wf._NOTICE_DRAIN_JOIN_TIMEOUT_S (the guard reads it at call time)
# and the waiter's park EXPIRES: it then POSTS while the first send is still
# blocked — the wait is bounded by the shipped ceiling, never forever, and
# the collapse to one owner turn is the Idempotency-Key law's job, not this
# leg's. The PARKED-first assertion is what separates the guard's own
# timeout path from a guard-stripped direct send (RED on a guard-stripped
# tree: no claim table, so no park). The shipped default is restored in a
# finally so no later leg inherits the shrunken bound.
_old_join_s = wf._NOTICE_DRAIN_JOIN_TIMEOUT_S
try:
    r4 = seed("tid-failopen", X)
    commit_failed(r4, "x")
    key4 = commit_key(r4, "x")
    rel4 = threading.Event()
    fake4 = Latch(rel4)
    wf._native_wake = lambda: fake4
    box4 = {}
    sig4, parked4 = threading.Event(), threading.Event()
    LEG_SIG.update(sig=sig4, parked=parked4)
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = 0.5
    ta = threading.Thread(target=lambda: box4.update(
        a=wf._notify_node_failure(r4, "x")), name="caller-a", daemon=True)
    ta.start()
    assert fake4.entered_first.wait(30), "caller-a never entered the transport"
    tb = threading.Thread(target=_caller_b(lambda: box4.update(b=wf.notify(
        r4, "node.action_required", key=key4, node="x",
        graph={"nodes": nodes_of(r4)})), sig4), name="caller-b", daemon=True)
    tb.start()
    assert sig4.wait(30), "caller-b neither parked nor finished (dead-man cap)"
    t_end4 = time.time() + 30
    while len(POSTS) < 2 and time.time() < t_end4:
        time.sleep(0.02)
    posted_mid4 = list(POSTS)                # sampled BEFORE any release
    still_blocked4 = not rel4.is_set()       # the test never set rel4 yet
    rel4.set()
    tb.join(30)
    ta.join(30)
    nar4 = [w for w in wake_rows(r4) if w.get("event") == "node.action_required"]
    tid4 = POSTS[0] if POSTS else None
    check("LEG 4 premise: the waiter reached the claim wait (PARKED) before "
          "it sent — the fail-open is the guard's bounded-park timeout, not "
          "an unguarded direct send (RED on a guard-stripped tree: no park "
          "exists)",
          parked4.is_set() and tid4 is not None and len(set(posted_mid4)) == 1,
          f"parked={parked4.is_set()} mid={posted_mid4}")
    check("LEG 4 fail-open: the waiter POSTED while the first send was still "
          "blocked (shrunken _NOTICE_DRAIN_JOIN_TIMEOUT_S expired its park)",
          len(posted_mid4) == 2 and still_blocked4,
          f"mid={posted_mid4} blocked={still_blocked4}")
    check("LEG 4: the fail-open pair settles as TWO delivered rows under the "
          "ONE id (the Idempotency-Key law owns the owner-side collapse) "
          "and the cascade record still ends notified=True",
          tid4 is not None and len(nar4) == 2
          and all(w.get("delivered") is True and w.get("id") == tid4
                  for w in nar4)
          and cascade(r4).get("x", {}).get("notified") is True
          and box4.get("a") == "delivered" and box4.get("b") == "delivered",
          f"{[(w.get('id'), w.get('delivered')) for w in nar4]} box={box4}")
    _r3_drained("LEG 4")
except Exception as exc:
    check("LEG 4 fail-open leg runs", False, repr(exc))
finally:
    wf._NOTICE_DRAIN_JOIN_TIMEOUT_S = _old_join_s
    LEG_SIG.update(sig=None, parked=None)
    POSTS.clear()

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
