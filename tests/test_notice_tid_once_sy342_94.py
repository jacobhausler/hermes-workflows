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

Synchronisation shape (why the legs are deterministic, not lucky): the second
caller's thread is JOINED BEFORE the blocked first send is released. On the
unguarded code the second caller finishes (POST + row) while the first send is
still blocked — a small timed join returns True and the double-POST is visible
by construction, not by timing luck. Under the per-tid guard the second caller
cannot finish at all until the first releases (the timed join returns False),
which is itself the guard holding; the release then settles the pair.

Legs:
  1  THE DEFECT (RED on origin/main: two POSTs, two delivered rows): while
     the synchronous send is blocked, a second caller for the SAME tid waits,
     re-reads the ledger, and answers the settled-instance verdict — exactly
     ONE POST and ONE delivered row, and the cascade record ends notified=True.
  2  control (green on main and at head): two DIFFERENT tids in flight at
     once both POST without waiting on each other — the second POST lands
     while the first send is still blocked.
  3  control (green on main and at head): the first attempt ends UNDELIVERED
     (the tri-state retry line stays open), and the waiting second caller
     then sends and settles the id — two POSTs, one false row, one true row.

Run: cd tests && python3 test_notice_tid_once_sy342_94.py
"""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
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
    tb = threading.Thread(target=lambda: box1.update(
        d=wf._cascade_drain(r1, graph={"nodes": nodes_of(r1)})), name="caller-b", daemon=True)
    tb.start()
    caller_b_finished_early = tb.join(5)      # unguarded: True while caller-a is
    # still blocked (the double send completes); guarded: False (caller-b waits).
    rel1.set()                               # caller-a's send completes
    tb.join(30)
    ta.join(30)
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
    tb = threading.Thread(target=lambda: box3.update(b=wf.notify(
        r3, "node.action_required", key=key3, node="x",
        graph={"nodes": nodes_of(r3)})), name="caller-b", daemon=True)
    tb.start()
    tb.join(5)              # unguarded: caller-b completes here; guarded: it waits
    rel3.set()              # caller-a's send fails try-later
    tb.join(30)
    ta.join(30)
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
except Exception as exc:
    check("LEG 3 undelivered-retry control runs", False, repr(exc))

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
