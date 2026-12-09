#!/usr/bin/env python3
"""est-sy342.94 — one committed node failure wakes the owner ONCE even when
the synchronous lane-worker seam and the bounded drain worker race.

The regression (field: GitHub CI 48201372217 attempt 1 at b76c8329): est-sy342.36
made a leading cascade record open notified=False so the drain worker is a real
re-drive net for a kill mid-first-attempt. That also made the drain a SECOND
sender of one instance: the synchronous send (save_node -> _notify_node_failure)
holds the record open for the whole duration of its own POST, and the drain can
scan it mid-send. notify()'s dedupe was a check-then-send with no lock — both
read the ledger before either appended, both POSTed, both wrote delivered:true
rows, and the owner was woken twice for one committed failure. Repro was 1/6
serial (the window is the whole send), so the proof here is a FORCED interleave,
not a stress loop.

The law pinned here, by what a consumer observes (the POSTs the core saw, the
wake ledger, the cascade store, the wall):
  * T1 — sync send parked mid-POST, drain re-presents the same open record:
    the owner sees EXACTLY ONE wake — one POST, one delivered:true row, record
    closed (RED on main: two POSTs, two rows under one tid).
  * T2 — the section is PER IDENTITY: while one instance's transport is parked,
    a different instance still sends inline (a parked send must not serialize
    the run — the whole point of the drain worker).
  * T3 — the section does not close the retry path: a parked send that comes
    back UNDELIVERED makes the racing drain WAIT (RED on main: it posts
    alongside, two POSTs for one undelivered instance), then re-drives it
    under the same tid — delivered:false is not settled (tri-state law).
  * T4 — the lock table is self-cleaning: no send in flight, no entry left.

Run: cd tests && python3 test_notify_identity_race_sy34294.py
"""
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST",
           "API_SERVER_PORT"):
    os.environ.pop(_k, None)  # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-idrace-home-"))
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

os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"    # one in-call attempt: every
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0,0"  # further try is the drain, not the ladder.
DN = open(os.devnull, "w")

POSTED = []            # ordered: {"tid": ...} for every wire send the core saw


class Fake:
    """Scriptable native transport. `park` = (Event, seconds): the FIRST send
    waits on it before answering — the forced interleave window. `retry_first`
    = the first send answers retry (try-later); later sends deliver."""
    SCHEMA = "fake-native/v1"

    def __init__(self, park=None, retry_first=False):
        self.park = park
        self.retry_first = retry_first

    def deliver(self, sid, text, tid, home):
        first = not POSTED
        POSTED.append({"tid": tid, "text": text})
        if first and self.park is not None:
            self.park[0].wait(self.park[1])
        if first and self.retry_first:
            return {"outcome": "retry", "reason": "session_busy"}
        return {"outcome": "delivered", "admission_id": "adm-fake-1",
                "status": "queued"}


def seed(name, nodes, parent=None):
    r = (parent or RUNS) / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"owner": {"session_id": "idrace-sy342-94", "platform": "local"}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r


def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] \
        if p.exists() else []


def cascade(r):
    p = r / "notices" / "cascade.json"
    return json.loads(p.read_text()) if p.exists() else {}


def commit_failed(r, node_id):
    # Commit the canonical record DIRECTLY (not via save_node — save_node is
    # itself the notify seam). The seams under test are the synchronous
    # _notify_node_failure and the drain's _cascade_drain.
    byid = {n["id"]: n for n in json.loads((r / "graph.json").read_text())["nodes"]}
    node = byid[node_id]
    (r / "nodes" / f"{node_id}.json").write_text(json.dumps(
        {"status": "failed", "error": "boom", "error_class": "agent_failed",
         "efp": wf.efp(byid, node), "fp_rule_version": wf.FP_RULE_VERSION}))


AG = [{"id": "x", "type": "agent", "goal": "g"}]


class _ThreadStdout:
    """Route writes by thread: a worker carrying `_mute` is silenced. The
    stdlib redirect_stdout is PROCESS-wide, so a parked worker wrapped in it
    would swallow the main thread's own report lines (and this file parks
    mid-POST by design)."""

    def __init__(self, real):
        self._real = real

    def write(self, s):
        if threading.get_ident() in MUTED:
            return len(s)
        return self._real.write(s)

    def flush(self):
        self._real.flush()

    def __getattr__(self, k):
        return getattr(self._real, k)


MUTED = set()                              # thread idents whose prints are silenced
sys.stdout = _ThreadStdout(sys.stdout)


def start_parked_sync(run, park):
    """Park the synchronous lane-worker send mid-POST: durable record open,
    ledger still empty, the transport the only state between check and row."""
    commit_failed(run, "x")
    wf._native_wake = lambda: Fake(park=(park, 30))
    sync = {}

    def _sync():
        sync["v"] = wf._notify_node_failure(run, "x")   # handoff=False (lane default)
    ta = threading.Thread(target=_sync)
    ta.start()
    MUTED.add(ta.ident)
    t1 = time.monotonic() + 5.0
    while time.monotonic() < t1 and (len(POSTED) == 0
                                     or cascade(run).get("x") is None):
        time.sleep(0.02)
    assert len(POSTED) == 1 and cascade(run)["x"]["notified"] is False \
        and wake_rows(run) == [], f"parked witness: {POSTED} {cascade(run)}"
    return ta, sync


def wait_flip(run, timeout=20.0):
    t1 = time.monotonic() + timeout
    while time.monotonic() < t1 and cascade(run)["x"]["notified"] is not True:
        time.sleep(0.05)


# ---- T1 the field shape: sync send parked, the drain re-presents the same
# open record beside it (the CI 48201372217 double wake).
try:
    POSTED.clear()
    park = threading.Event()
    run = seed("race", AG, parent=HOME / "t1")
    ta, sync = start_parked_sync(run, park)
    wf._notice_drain_request(run)                    # the real handoff seam
    time.sleep(0.4)                                  # B decides here: main posts, fix waits
    park.set()                                       # release the parked send
    ta.join(20.0)
    wf._notice_drain_join(run, timeout=30.0)
    wait_flip(run)
    rows = [w for w in wake_rows(run) if w.get("event") == "node.action_required"]
    same = [p for p in POSTED if rows and p["tid"] == rows[0].get("id")]
    check("T1 ONE committed failure produced ONE POST for its instance — the "
          "drain that raced the parked send found the settled row instead of "
          "posting (RED on main: two POSTs under one tid)",
          len(rows) == 1 and len(same) == 1 and len(POSTED) == 1,
          f"POSTED={[p['tid'][:8] for p in POSTED]} "
          f"rows={[(w.get('id') or '')[:8] for w in rows]}")
    check("T1 ONE delivered:true wake row, the sync seam reports delivered, "
          "the record closed (RED on main: two rows)",
          len(rows) == 1 and rows[0].get("delivered") is True
          and sync.get("v") == "delivered"
          and cascade(run)["x"].get("notified") is True,
          f"{sync} {cascade(run)}")
except Exception as exc:
    check("T1 forced-interleave witness runs", False, repr(exc))

# ---- T2 control: the section is PER IDENTITY — a different instance sends
# inline through the same seam while the first instance's transport is parked.
try:
    POSTED.clear()
    park = threading.Event()
    runA = seed("race", AG, parent=HOME / "t2a")
    ta, syncA = start_parked_sync(runA, park)
    tidA = POSTED[0]["tid"]
    wf._native_wake = lambda: Fake()                 # inline transport for the control
    runB = seed("other", AG, parent=HOME / "t2b")    # different run name: different tid
    commit_failed(runB, "x")
    t0 = time.monotonic()
    with redirect_stdout(DN):
        vB = wf._notify_node_failure(runB, "x")
    inline_s = time.monotonic() - t0
    check("T2 a DIFFERENT instance sends inline in well under one tick while "
          "the first instance is parked (a parked send must not serialize "
          "other identities)",
          vB == "delivered" and inline_s < 1.0 and len(POSTED) == 2
          and POSTED[1]["tid"] != tidA,
          f"{vB} {inline_s:.3f}s POSTED={[p['tid'][:8] for p in POSTED]}")
    park.set()
    ta.join(20.0)
    check("T2 after release the parked instance settles once: its own single "
          "POST and a single delivered:true row",
          syncA.get("v") == "delivered"
          and len([w for w in wake_rows(runA)
                   if w.get("event") == "node.action_required"]) == 1
          and sum(1 for p in POSTED if p["tid"] == tidA) == 1
          and cascade(runA)["x"].get("notified") is True,
          f"{syncA} {POSTED} {wake_rows(runA)}")
except Exception as exc:
    check("T2 per-identity control runs", False, repr(exc))

# ---- T3 control: the section does not close the retry path. A parked send
# that comes back UNDELIVERED (try-later): the racing drain WAITS at the
# identity, then re-drives under the same tid and settles it.
try:
    POSTED.clear()
    park = threading.Event()
    run3 = seed("retry", AG, parent=HOME / "t3")
    commit_failed(run3, "x")
    fake3 = Fake(park=(park, 30), retry_first=True)  # the parked send answers retry
    wf._native_wake = lambda: fake3
    sync3 = {}

    def _sync3():
        sync3["v"] = wf._notify_node_failure(run3, "x")
    ta = threading.Thread(target=_sync3)
    ta.start()
    MUTED.add(ta.ident)
    t1 = time.monotonic() + 5.0
    while time.monotonic() < t1 and len(POSTED) == 0:
        time.sleep(0.02)
    tb = threading.Thread(target=wf._cascade_drain, args=(run3,))
    tb.start()
    MUTED.add(tb.ident)
    time.sleep(0.4)                                  # the drain decides here
    mid = list(POSTED)
    park.set()
    ta.join(20.0)
    tb.join(20.0)
    wait_flip(run3)
    rows3 = [w for w in wake_rows(run3) if w.get("event") == "node.action_required"]
    check("T3 the drain WAITS at the identity while the retry send is parked "
          "(RED on main: it posts alongside — two POSTs for one undelivered "
          "instance and no ordering)",
          len(mid) == 1 and len(POSTED) == 2
          and POSTED[0]["tid"] == POSTED[1]["tid"],
          f"mid={len(mid)} POSTED={[p['tid'][:8] for p in POSTED]}")
    check("T3 the parked UNDELIVERED answer did not settle the instance: the "
          "drain's re-drive delivered it — False row then True row under one "
          "tid, sync seam reports undelivered (tri-state law)",
          sync3.get("v") == "undelivered" and len(rows3) == 2
          and rows3[0].get("delivered") is False
          and rows3[1].get("delivered") is True,
          f"{sync3} rows={[(w.get('id') or '')[:8] for w in rows3]}")
    check("T3 after the delivered re-drive the record closes",
          cascade(run3)["x"].get("notified") is True, str(cascade(run3)))
except Exception as exc:
    check("T3 undelivered-retry control runs", False, repr(exc))

# ---- T4 the table is self-cleaning: every send settled, nothing left.
check("T4 the send-lock table is empty after every send settled "
      "(self-cleaning, bounded at any scale)",
      getattr(wf, "_WAKE_SEND_LOCKS", None) == {}, str(getattr(wf, "_WAKE_SEND_LOCKS", None)))

print("OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
