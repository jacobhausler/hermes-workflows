#!/usr/bin/env python3
"""est-sy342.36 + est-sy342.64 — the scheduler pass must never WAIT on owner
notice transport, and the notice files must survive a second writer.

Field evidence (est-sy342.36): with the owner mid-turn and the gateway busy,
each pass-head notice took 50-94 s on the scheduler thread and the run did
nothing else meanwhile — an admitted amend was not reloaded and a ready node
did not start for 3 min 7 s. The fix hands the lock-free tail (the notify()
call plus its verdict handling, the same code in the same order) to ONE
worker thread per runner through a bounded FIFO of NOTICE_HANDOFF_MAX (16)
entries keyed by (event, key); terminal wakes, forced drains and park_gate's
hold-entry notice stay synchronous on the calling thread; finalize joins the
worker inside _notice_last_boundary_drain so the terminal wake remains the
LAST notice.

est-sy342.64 A1: five sites wrote notice_drop.json / notice_route.json with
write_text directly on the final path (a reader can see a torn file) — every
write now goes through _notice_write (tmp + os.replace) and every
read-modify-write of the drop marker and the notices/ files holds one module
lock (the notice worker and the scheduler thread are two writers).
est-sy342.64 A2: the seen-id ledger documented at NOTICE_SEEN_CAP=200 stored
201 — the new id was prepended OUTSIDE the slice; the whole list is capped
now, newest first.

Red on origin/main: S0 (no seams), (a) the call site returns only after the
release, (e) every pass-head re-offer POSTs again while in flight, (b/h) the
pass starts nothing while a notice is in flight, (g) finalize returns while
the notice is in flight and the terminal row lands FIRST, K stores 201, J1
direct write_text on the two final paths. (c)/(d)/(f)/(i) are the R2/R3/R7
guards.

Run: cd tests && python3 test_notice_handoff_sy34236.py
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from contextlib import redirect_stdout

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
for _k in ("WF_WAKE_SINK_PORT", "WF_WAKE_SINK_LOG", "API_SERVER_KEY",
           "API_SERVER_HOST", "API_SERVER_PORT", "WF_RUNS_ROOT",
           "WF_OWNER_SESSION_ID", "WF_OWNER_PLATFORM",
           "WF_WAKE_COALESCE_WINDOW_S"):
    os.environ.pop(_k, None)   # hermetic: no inherited endpoint may steer the wake
HOME = Path(tempfile.mkdtemp(prefix="wf-handoff-home-"))
os.environ["HERMES_HOME"] = str(HOME)    # no config.yaml: no legacy route
sys.path.insert(0, str(BUILD))
import wf        # noqa: E402
import wfcommon  # noqa: E402

os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"    # no in-call ladder: every further
os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0"    # try is the QUEUED re-drive

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

RUNS = HOME / "workflows"
RUNS.mkdir(parents=True, exist_ok=True)

# ---------------- the gate: a deliver that blocks until the test releases ----
HOLD = threading.Event(); HOLD.set()      # cleared = deliver parks mid-send
ARRIV = threading.Event()                 # set when a POST reaches deliver
POSTS = []                                # {"tid":, "thread":} per reached deliver
SCRIPT = []                               # scripted outcome per POST (FIFO)
class GateNative:
    SCHEMA = "gate-native/v1"
    def deliver(self, sid, text, tid, home):
        POSTS.append({"tid": tid, "thread": threading.current_thread().name,
                      "text": text[:400]})
        if not HOLD.is_set():
            ARRIV.set()
            assert HOLD.wait(30), "the gate was never released"
        act = SCRIPT.pop(0) if SCRIPT else "deliver"
        if act == "deliver":
            return {"outcome": "delivered", "admission_id": "adm-gate-1",
                    "status": "queued"}
        if act == "refused":
            return {"outcome": "refused", "reason": "fixture_refused"}
        return {"outcome": "retry", "reason": "session_busy"}
wf._native_wake = lambda: GateNative()    # type: ignore[assignment]

HAS_SEAM = hasattr(wf, "_notice_handoff_arm")
check("S0 the handoff seams exist (_notice_handoff_arm/join)",
      HAS_SEAM and hasattr(wf, "_notice_handoff_join"),
      "RED est-sy342.36: origin/main has no notice handoff")
CLOCK_KEYS = {"ts", "at", "first_at", "last_at"}

def _seed(name, nodes, owner=True, extra=None):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    meta = {"hermes_bin": sys.executable, "concurrency": 4}
    if owner:
        meta["owner"] = {"session_id": f"handoff-{name}", "platform": "local"}
    (r / "run.json").write_text(json.dumps(meta))
    (r / "wake_protocol").write_text("runner-authored/v1")
    if extra:
        extra(r)
    return r

def _fail_graph(nid):
    return [{"id": nid, "type": "agent", "goal": "boom"}]

def _byid_of(nodes):
    return {n["id"]: n for n in nodes}

def _failed_rec(msg, cls="agent_error", node=None, byid=None):
    rec = {"status": "failed", "error": msg, "error_class": cls,
           "attempts": 1, "ms": 1}
    if node is not None:
        rec["efp"] = wfcommon.efp(byid or {node["id"]: node}, node)
        rec["fp_rule_version"] = wfcommon.FP_RULE_VERSION
    return rec

def _commit_fail(r, nodes, nid, msg, cls="agent_error"):
    byid = _byid_of(nodes)
    (r / "nodes" / f"{nid}.json").write_text(
        json.dumps(_failed_rec(msg, cls=cls, node=byid[nid], byid=byid)))

def _reclean():
    HOLD.set(); ARRIV.clear(); del POSTS[:]; del SCRIPT[:]
    if HAS_SEAM:
        wf._notice_handoff_disarm()
        wf._notice_handoff_join()
        wf._notice_handoff_arm()

def _rows(p):
    return [json.loads(ln) for ln in p.read_text().splitlines() if ln.strip()] \
        if p.exists() else []

def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k not in CLOCK_KEYS}
    if isinstance(o, list):
        return [_strip(v) for v in o]
    return o

# ================ (i) owner-null: nothing written, no thread started ========
r0 = _seed("handoff-null", _fail_graph("root"), owner=False)
_commit_fail(r0, _fail_graph("root"), "root", "boom null")
_before = sum(1 for t in threading.enumerate() if t.name == "wf-notice-worker")
HOLD.clear()
t0 = time.monotonic()
wf._notify_node_failure(r0, "root")
el = time.monotonic() - t0
HOLD.set()
_after = sum(1 for t in threading.enumerate() if t.name == "wf-notice-worker")
check("(i) owner-null: nothing is written and the notice worker never starts",
      el < 1.0 and not (r0 / "wake.jsonl").exists()
      and not (r0 / "notice_drop.json").exists() and _before == _after == 0,
      f"elapsed={el:.2f} threads={_before}->{_after}")

# ============ (a) the committed-failure call returns while deliver blocks ====
r1 = _seed("handoff-return", _fail_graph("root"))
_commit_fail(r1, _fail_graph("root"), "root", "boom a")
if HAS_SEAM:
    wf._notice_handoff_arm()
HOLD.clear(); ARRIV.clear(); SCRIPT[:] = ["deliver"]
t0 = time.monotonic()
va = wf._notify_node_failure(r1, "root")
el = time.monotonic() - t0
ARRIV.wait(5)              # the worker's POST reaching deliver (the point of the leg)
check("(a) RED on origin/main: the call site returns in well under a second "
      "while deliver blocks, carrying the re-drive verdict (R7); origin/main "
      f"returned {va!r} only after {el:.1f}s of waiting on the transport",
      HAS_SEAM and el < 1.0 and va == "coalesced" and ARRIV.is_set())
HOLD.set()
if HAS_SEAM:
    wf._notice_handoff_join()
wa = _rows(r1 / "wake.jsonl")
check("(a) the worker completed the send after the release",
      bool(wa) and wa[-1].get("delivered") is True
      and wa[-1].get("event") == "node.action_required", str(wa[-2:]))
_cas = json.loads((r1 / "notices" / "cascade.json").read_text())
check("(a) the cascade record closed on the delivered verdict",
      all(v.get("notified") for v in _cas.values() if isinstance(v, dict)),
      str(_cas))
_reclean()

# ============ (e) the same key re-offered while in flight: ONE deliver ======
r5nodes = _fail_graph("d") + [{"id": "z", "type": "agent", "goal": "sibling"}]
r5 = _seed("handoff-dedupe", r5nodes)
_commit_fail(r5, r5nodes, "d", "boom e")
(r5 / "notices").mkdir(exist_ok=True)
(r5 / "notices" / "cascade.json").write_text(json.dumps({
    "d": {"root": "d", "error_class": "agent_error", "first_at": time.time(),
          "members": [], "notified": False, "key": "dedupe-key"}}))
HOLD.clear(); SCRIPT[:] = ["deliver"] * 3
_drains = [threading.Thread(target=lambda: wf._cascade_drain(r5, graph=None),
                            name=f"drain{i}") for i in range(3)]
for th in _drains:
    th.start(); time.sleep(0.15)          # the pass head re-offers every pass
HOLD.set()
for th in _drains:
    th.join(30)
if HAS_SEAM:
    wf._notice_handoff_join()
check("(e) RED on origin/main: the same key offered on three passes while "
      "the send is in flight makes ONE deliver call (R3 dedupe; origin/main "
      "POSTs once per offer because every send stalls its own thread)",
      len(POSTS) == 1,
      f"posts={len(POSTS)} (origin/main: 3 — no in-flight window exists to "
      "dedupe because each drain stalled on its transport)")
_c5 = json.loads((r5 / "notices" / "cascade.json").read_text())
check("(e) the record closed exactly once", _c5["d"].get("notified") is True,
      str(_c5))
_reclean()

# ====== (e2) R3 nothing-dropped: a coalesced duplicate re-drives on failure ==
# The dedupe must not swallow the pass head's re-offer. Two offers of one key
# while the first send is on the wire, and that send does NOT land: the second
# offer is honored the moment the first fails (the tail runs again) instead of
# waiting for the next pass. The re-run costs zero POSTs and zero rows when the
# first send delivered (the (e) leg), which is what keeps this one attempt and
# not a loop.
r5b = _seed("handoff-redrive", r5nodes)
_commit_fail(r5b, r5nodes, "d", "boom e2")
(r5b / "notices").mkdir(exist_ok=True)
(r5b / "notices" / "cascade.json").write_text(json.dumps({
    "d": {"root": "d", "error_class": "agent_error", "first_at": time.time(),
          "members": [], "notified": False, "key": "redrive-key"}}))
HOLD.clear(); SCRIPT[:] = ["retry", "retry"]
_d2 = [threading.Thread(target=lambda: wf._cascade_drain(r5b, graph=None),
                        name=f"redrive{i}") for i in range(2)]
for th in _d2:
    th.start(); time.sleep(0.15)          # in flight: the re-offer coalesces
HOLD.set()
for th in _d2:
    th.join(30)
if HAS_SEAM:
    wf._notice_handoff_join()
check("(e2) R3 (nothing dropped): the coalesced duplicate of a FAILED send "
      "re-drives the tail at once — exactly two attempts, both on the worker "
      "(origin/main pays the same two sends, but the second one stalls a "
      "scheduler thread)",
      len(POSTS) == 2 and len({p["tid"] for p in POSTS}) == 1
      and all(p["thread"] == "wf-notice-worker" for p in POSTS),
      f"posts={[(p['tid'][:8], p['thread']) for p in POSTS]}")
_c5b = json.loads((r5b / "notices" / "cascade.json").read_text())
check("(e2) the failed re-drive leaves the record OPEN for the next boundary "
      "(tri-state retry line unchanged)",
      _c5b["d"].get("notified") is False, str(_c5b))
_reclean()

# ============ (d) undelivered verdict ON the worker: reopened, re-offered ===
r4 = _seed("handoff-reopen", _fail_graph("root"))
_commit_fail(r4, _fail_graph("root"), "root", "boom d")
if HAS_SEAM:
    wf._notice_handoff_arm()
    SCRIPT[:] = ["retry"]
    v4 = wf._notify_node_failure(r4, "root")
    wf._notice_handoff_join()
    _c4 = json.loads((r4 / "notices" / "cascade.json").read_text())
    check("(d) an undelivered verdict on the worker reopens the cascade "
          "record and the next offer re-notices it (as today)",
          v4 == "coalesced" and _c4.get("root", {}).get("notified") is False,
          str(_c4))
    SCRIPT[:] = ["deliver"]
    wf._cascade_drain(r4)
    wf._notice_handoff_join()
    _c4b = json.loads((r4 / "notices" / "cascade.json").read_text())
    check("(d) the drain's re-notify settles and closes the record",
          _c4b.get("root", {}).get("notified") is True, str(_c4b))
else:
    check("(d) handoff seams missing on origin/main", False)
_reclean()

# ============ (f) map full: the next notice runs inline at the call site ====
r6 = _seed("handoff-cap", _fail_graph("root"))
if HAS_SEAM:
    wf._notice_handoff_arm()
    HOLD.clear(); SCRIPT[:] = ["deliver"]
    INLINED = []
    def _tail(k):
        return lambda: INLINED.append((k, threading.current_thread().name))
    first = wf._notice_handoff(
        r6, ("node.action_required", "cap0"),
        lambda: wf.notify(r6, "node.action_required", key="cap0", node="root"))
    time.sleep(0.05)                       # cap0 reaches deliver and parks
    filled = [wf._notice_handoff(r6, ("node.action_required", f"cap{k}"),
                                 _tail(k)) for k in range(1, 16)]
    overflow = wf._notice_handoff(r6, ("node.action_required", "cap17"),
                                  _tail(17))
    if overflow is False:
        _tail(17)()      # R3: a False return means the CALL SITE runs its tail
    check("(f) with the pending map full (cap NOTICE_HANDOFF_MAX=16), the "
          "next notice runs its tail inline at the call site (R3)",
          first is True and all(filled) and overflow is False
          and INLINED and INLINED[0][0] == 17
          and INLINED[0][1] == threading.current_thread().name,
          f"first={first} filled={filled} overflow={overflow} "
          f"inlined={INLINED}")
    HOLD.set(); wf._notice_handoff_join()
    check("(f) every queued tail ran after the release, FIFO, nothing "
          "dropped by the handoff",
          [k for k, _ in INLINED] == [17] + list(range(1, 16)), str(INLINED))
else:
    check("(f) handoff seams missing on origin/main", False)
_reclean()

# ================== item 3 (est-sy342.64 A2): the cap is the CAP ============
r7nodes = [{"id": f"n{i}", "type": "agent", "goal": "x"} for i in range(301)]
r7 = _seed("seen-cap-300", r7nodes)
if HAS_SEAM:
    wf._notice_handoff_disarm()
for i in range(300):
    _commit_fail(r7, r7nodes, f"n{i}", f"boom {i}", cls=f"cls_{i}")
    wf._notify_node_failure(r7, f"n{i}")
_ids_before = json.loads((r7 / "notices" / "state_seen.json").read_text())["ids"]
_commit_fail(r7, r7nodes, "n300", "boom 300", cls="cls_300")
wf._notify_node_failure(r7, "n300")
_ids = json.loads((r7 / "notices" / "state_seen.json").read_text())["ids"]
check("K item3 RED on origin/main: after 300 distinct ids the ledger holds "
      "EXACTLY NOTICE_SEEN_CAP=200, newest first (origin/main stores 201 — "
      "the new id rode outside the slice)",
      len(_ids) == 200 and _ids[1:] == _ids_before[:199],
      f"len={len(_ids)}")

# ============ item 2 (est-sy342.64 A1): tmp+replace, no lost rows ===========
J1 = _seed("atomic-j1", _fail_graph("root"))
_real_wt = Path.write_text
DIRECT = []
def _audit_wt(self, *a, **k):
    if self.name in ("notice_drop.json", "notice_route.json"):
        DIRECT.append(str(self))
    return _real_wt(self, *a, **k)
Path.write_text = _audit_wt
try:
    SCRIPT[:] = ["unavailable"]
    wf.notify(J1, "gate.held", key="g1:efp", node="g1")         # settled miss
    check("J1 item2 RED on origin/main: the drop marker is not a direct "
          "write_text on the final path (it goes tmp + os.replace)",
          not any(p.endswith("notice_drop.json") for p in DIRECT),
          f"direct: {[p for p in DIRECT if p.endswith('notice_drop.json')]}")
    SCRIPT[:] = ["deliver"]
    wf._notice_route_check(J1)
    check("J1 item2 RED on origin/main: the route stamp is not a direct "
          "write_text on the final path",
          not any(p.endswith("notice_route.json") for p in DIRECT),
          f"direct: {[p for p in DIRECT if p.endswith('notice_route.json')]}")
finally:
    Path.write_text = _real_wt
check("J1 the marker rows still landed", (J1 / "notice_drop.json").exists())

# two threads miss and settle concurrently: no lost rows, no torn reads,
# no temp files left behind
J2 = _seed("atomic-j2", _fail_graph("root"))
STOP = threading.Event()
TORN = []
def _reader():
    while not STOP.is_set():
        p = J2 / "notice_drop.json"
        if p.exists():
            try:
                json.loads(p.read_text())
            except Exception as exc:
                TORN.append(repr(exc))
def _miss(i):
    for j in range(20):
        wf._notice_miss(J2, "gate.held",
                        {"id": f"tid-m{i}-{j}", "error_class": "transport_error",
                         "error": "fixture"}, j % 3 == 0)
rd = threading.Thread(target=_reader); rd.start()
ws = [threading.Thread(target=_miss, args=(i,)) for i in range(8)]
for t in ws: t.start()
for t in ws: t.join(60)
STOP.set(); rd.join(10)
_rows2 = json.loads((J2 / "notice_drop.json").read_text())["rows"]
_miss_rows = [r for r in _rows2 if r.get("tid", "").startswith("tid-m")]
check("item2 concurrent misses lose no row (one module lock around every "
      "read-modify-write of notice_drop.json)",
      len(_miss_rows) == 8 * 20, f"rows={len(_miss_rows)} expected={8 * 20}")
check("item2 a reader never saw a torn or empty final file", not TORN,
      str(TORN[:3]))
check("item2 no temp file is left behind", not list(J2.rglob("*.tmp")),
      str(list(J2.rglob("*.tmp"))[:4]))

# ============ (c) content parity with the synchronous (inline) send =========
if HAS_SEAM:
    wf._notice_handoff_disarm()            # control: the inline path
    r2 = _seed("handoff-sync-control", _fail_graph("root"))
    _commit_fail(r2, _fail_graph("root"), "root", "boom c")
    vc = wf._notify_node_failure(r2, "root")
    check("(c) control: the un-armed call sends synchronously",
          vc == "delivered", vc)
    wf._notice_handoff_arm()
    r3 = _seed("handoff-async", _fail_graph("root"))
    _commit_fail(r3, _fail_graph("root"), "root", "boom c")
    vd = wf._notify_node_failure(r3, "root")
    wf._notice_handoff_join()
    def _snap(r):
        return {
            "wake": _strip(_rows(r / "wake.jsonl")),
            "drop": _strip(json.loads((r / "notice_drop.json").read_text())
                           ["rows"]) if (r / "notice_drop.json").exists()
                    else None,
            "cascade": _strip(json.loads(
                (r / "notices" / "cascade.json").read_text()))
                if (r / "notices" / "cascade.json").exists() else None,
            "events": _strip([e for e in _rows(r / "events.jsonl")
                              if str(e.get("event", "")).startswith("notice.")]),
        }
    def _norm(s, name):      # instance ids and the run name ride every row:
        tids = {rw["id"] for rw in s["wake"] if isinstance(rw, dict) and "id" in rw}
        def _m(v):           # map them out (control and async runs differ here)
            if isinstance(v, str):
                if v in tids:
                    return "<TID>"
                return v.replace(name, "<RUN>")
            if isinstance(v, dict):
                return {k: _m(x) for k, x in v.items()}
            if isinstance(v, list):
                return [_m(x) for x in v]
            return v
        return {k: _m(x) for k, x in s.items()}
    sc, sa = _norm(_snap(r2), "handoff-sync-control"), _norm(_snap(r3), "handoff-async")
    check("(c) the handed-off tail writes, field for field apart from clock "
          "fields, what the synchronous send writes", sa == sc,
          f"async={sa}\nsync={sc}")
    _reclean()
else:
    check("(c) handoff seams missing on origin/main", False)

# ============ (b)+(h) the real runner: the pass does not wait ===============
def _drive_main(name, nodes, pre=None, results=None):
    r = _seed(name, nodes, extra=pre)
    buf = io.StringIO()
    holder = {}
    def _run_agent(run, meta, byid, node, outputs, steering):
        (run / f"started_{node['id']}").write_text(str(time.time()))
        res = (results or {}).get(node["id"],
                                  {"status": "done", "output": "ok", "ms": 1})
        wf.save_node(run, node, byid, dict(res))
    wf.run_agent_node = _run_agent
    def _go():
        try:
            with redirect_stdout(buf):
                holder["reason"] = wf.main(r.name)
        except BaseException as exc:       # surface runner faults in detail
            holder["error"] = repr(exc)
    th = threading.Thread(target=_go, name="main-driver")
    old = {k: getattr(wf, k) for k in
           ("_boot_sweep", "_set_subreaper", "_sweep_orphans")}
    wf._boot_sweep = lambda *a, **k: None
    wf._set_subreaper = lambda *a, **k: False
    wf._sweep_orphans = lambda *a, **k: None
    return r, th, buf, holder, old

def _restore(old):
    for k, v in old.items():
        setattr(wf, k, v)

r8nodes = [{"id": "d", "type": "agent", "goal": "seeded failed"},
           {"id": "g", "type": "gate", "question": "q?", "options": ["y"]},
           {"id": "e", "type": "echo", "output": "x"},
           {"id": "n", "type": "agent", "goal": "ready", "after": ["e"]}]
def _seed_cascade(r):
    _commit_fail(r, r8nodes, "d", "seeded")
    (r / "notices").mkdir(exist_ok=True)
    (r / "notices" / "cascade.json").write_text(json.dumps({
        "d": {"root": "d", "error_class": "agent_error",
              "first_at": time.time(), "members": [], "notified": False,
              "key": "pass-head-offer"}}))
r8, th8, buf8, hold8, old8 = _drive_main(
    "handoff-pass", r8nodes, pre=_seed_cascade,
    results={"d": _failed_rec("seeded"),
             "n": {"status": "done", "output": "ok", "ms": 1}})
HOLD.clear()
th8.start()
deadline = time.monotonic() + 25
while time.monotonic() < deadline and len(POSTS) < 1:
    time.sleep(0.02)
started_now = False
deadline = time.monotonic() + 4          # one pass of slack: 25x the tick
while time.monotonic() < deadline:
    if (r8 / "started_n").exists():
        started_now = True
        break
    time.sleep(0.02)
posts_during_hold = len(POSTS)
HOLD.set()
th8.join(60)
_restore(old8)
_w8 = _rows(r8 / "wake.jsonl")
_threads8 = [p["thread"] for p in POSTS]   # captured BEFORE the reclean wipe
_held8 = [p for p in POSTS if ' event="gate.held" ' in p.get("text", "")]
_reclean()
# >= 1, not >= 2: the pass-head re-drive POST may still be waiting on the
# held transport when this is sampled (the re-drive law runs it the moment
# the send lands — pinned exactly by the (d)/(e) legs); what THIS leg owns is
# the field claim: the ready node started while a notice was in flight.
check("(b)+(h) RED on origin/main: while the pass-head notice sat in flight "
      "the scheduler STARTED the ready node inside the hold window "
      f"(started_n during hold={started_now}; origin/main starts it only "
      "after the release — the field stall of est-sy342.36)",
      started_now and posts_during_hold >= 1)
check("(h) the hold ANNOUNCE ran on the notice worker; the hold-ENTRY "
      "notice (park_gate, unedited) cost no second POST: the in-flight "
      "announce of the same (event, key) coalesces it, exactly as the "
      "settled-ledger net coalesced it on origin/main (one notice per hold, "
      "R3/R4)",
      "wf-notice-worker" in _threads8 and len(_held8) == 1
      and _held8[0]["thread"] == "wf-notice-worker"
      and sum(1 for w in _w8 if w.get("event") == "gate.held") == 1,
      f"threads={_threads8} held_posts={_held8} "
      f"wake={[w.get('event') for w in _w8]}")
check("(h) the run closed as held with the drain and announce rows landed",
      str(hold8.get("reason", "")).startswith("held")
      and any(w.get("event") == "gate.held" for w in _w8)
      and any(w.get("event") == "node.action_required" for w in _w8),
      f"{hold8} wake={[w.get('event') for w in _w8]}")
# park_gate's hold-entry notice stays synchronous (R4/R8): its call site
# (gate.held keyed by the hold face's efp) is not wrapped in a handoff —
# a source pin, so no park-timing race rides the check.
_src = (BUILD / "wf.py").read_text()
_i = _src.index('def park_gate(')
_park_body = _src[_i:_src.index("\ndef ", _i + 1)]
check("(h) park_gate is unedited: its hold-entry notify() sits on the calling "
      "thread (no handoff inside the function, R4/R8)",
      "_notice_handoff" not in _park_body
      and 'notify(run, "gate.held", key=f"{gate[\'id\']}:{hdef}"' in _park_body,
      "park_gate body scanned for handoff seams")

# ==================== (g) finalize: join, then the terminal wake ============
# The run closes DONE while the pass-head cascade notice is still in flight
# on the worker. finalize's boundary drain JOINS first (R5): the handed-off
# row lands before the terminal wake, the terminal wake stays the LAST
# notice, and no lifecycle line escapes while the send blocks. The closed
# root `d` is deliberately NOT in the graph — the drain re-notifies the open
# record, the echo node closes the run in the same pass.
r9nodes = [{"id": "n", "type": "echo", "output": "x"}]
def _seed_open(r):
    _commit_fail(r, [{"id": "d", "type": "agent", "goal": "seeded failed"}],
                 "d", "seeded g")
    (r / "notices").mkdir(exist_ok=True)
    (r / "notices" / "cascade.json").write_text(json.dumps({
        "d": {"root": "d", "error_class": "agent_error",
              "first_at": time.time(), "members": [], "notified": False,
              "key": "g-offer"}}))
r9, th9, buf9, hold9, old9 = _drive_main(
    "handoff-final", r9nodes, pre=_seed_open,
    results={"n": {"status": "done", "output": "x", "ms": 1}})
HOLD.clear()
th9.start()
deadline = time.monotonic() + 25
while time.monotonic() < deadline and len(POSTS) < 1:
    time.sleep(0.02)
time.sleep(1.0)                          # give every exit every chance to leak
mid = {"alive": th9.is_alive(), "posts": len(POSTS),
       "life": [ln for ln in buf9.getvalue().splitlines()
                if ln.startswith("WORKFLOW_")]}
_w9_mid = _rows(r9 / "wake.jsonl")
HOLD.set()
th9.join(60)
_restore(old9)
life9 = [ln for ln in buf9.getvalue().splitlines()
         if ln.startswith(("WORKFLOW_DONE", "WORKFLOW_FAILED"))]
_w9 = _rows(r9 / "wake.jsonl")
_c9 = json.loads((r9 / "notices" / "cascade.json").read_text())
check("(g) R5 guard: with the handed-off notice blocked, finalize released "
      "NOTHING early — no lifecycle line reached stdout and main still ran",
      mid["alive"] and not mid["life"] and not _w9_mid,
      f"alive={mid['alive']} lines={mid['life']} rows={len(_w9_mid)}")
check("(g) R5: after the release the handed-off row lands BEFORE the "
      "terminal wake, the terminal wake is the LAST notice, the record "
      "closed on ONE POST, and the verdict line follows both rows — the "
      "handed-off POST rode the worker thread, the terminal POST the "
      "calling thread",
      len(POSTS) == 2 and POSTS[0]["thread"] == "wf-notice-worker"
      and POSTS[-1]["thread"] != "wf-notice-worker"
      and _c9["d"]["notified"] is True
      and _w9[0].get("event") == "node.action_required"
      and _w9[-1].get("event") == "run.done"
      and life9 and life9[0].startswith("WORKFLOW_DONE"),
      f"posts={POSTS} wake={[w.get('event') for w in _w9]} lines={life9}")
_reclean()

# ================= one worker per runner (R3) ================================
_workers = sum(1 for t in threading.enumerate() if t.name == "wf-notice-worker")
check("R3 exactly ONE notice worker thread per runner", _workers == 1,
      f"workers={_workers}")

print("OK" if ok else "FAILURES")
sys.exit(0 if ok else 1)
