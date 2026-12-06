#!/usr/bin/env python3
"""est-sy342.34 — the fan refill hold and the create-aware admission signal.

Field incident (live v2.3.1, 2026-12-06 14:06Z-14:14Z): a 5-item fan at
item_concurrency 2 dead-lettered 4 of 5 items to session_create_failed, one
item every ~34 s, each dying at attempts=1 under a node that carried
retry {transient: 2}; neighbours' runs lost creates in the same window; and
`status seats:true` 90 s after seven create failures across three runs still
read door {signal: green}. The trigger (row comment 14:16Z): three or more
creates arriving inside ~30 s while each takes 15-40 s under one lock — and
the fan's INSTANT REFILL supplies the next arrival.

The law this file pins:

  (1) SAME-ITEM RETRY — a fan item whose child exits session_create_failed is
      re-driven by the node's transient ladder (a stubbed create that fails
      twice then succeeds turns the item DONE at attempts=3; the retry events
      and attempts_log carry the class verbatim);
  (2) REFILL HOLD — a create death sets the RUN's backoff deadline, and the
      ONE gate point starts no new spawn of this run inside it: the QUEUED
      items (index >= item_concurrency) park at door.park signal=create_hold;
      the hold fires at the verdict seam, so it paces refills even when the
      author opted the item out of the ladder (retry.transient=0);
  (3) NON-GREEN ADMISSION ON CREATE FAILURES — a create death stamps the door
      ledger `create_failed`; the estimator arms the storm signal on it
      (>=1 amber, >=3 red alongside convoy); a ledger fixture holding two
      create failures reads amber through door_view AND pauses the next
      spawn's gate (door.park signal=amber) before the create even starts.

Run: cd tests && python3 test_fan_create_retry_scf34.py
"""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_scf34"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"), flush=True)
    ok = ok and bool(cond)

def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 60}; m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wf_run(run_id, extra_env=None, timeout=180):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"), **(extra_env or {}))
    try:
        return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                              env=env, capture_output=True, text=True,
                              timeout=timeout).stdout.strip()
    except subprocess.TimeoutExpired as e:
        _out = e.stdout
        if isinstance(_out, bytes):
            _out = _out.decode("utf-8", errors="replace")
        return (_out or "").strip() + "\nLEG_TIMEOUT"

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def spawns_of(run_id):
    return len(list((RUNS / run_id / "logs").glob("*.log")))

def events(r):
    try:
        return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def door_rows(seats_dir, run_id):
    p = Path(seats_dir) / wfcommon.DOOR_FILE_NAME
    if not p.exists():
        return []
    return [r0 for r0 in (json.loads(l) for l in p.read_text().splitlines())
            if r0.get("runner") == run_id]


SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}

# ================= (0) PURE LEDGER FIXTURES — door_estimate / door_view =====
NOW = 1_000_000.0
def row(ts, outcome):
    return json.dumps({"ts": ts, "runner": "fixture", "outcome": outcome})

est = wfcommon.door_estimate([row(NOW - 10, "create_failed"),
                              row(NOW - 40, "accepted"),
                              row(NOW - 50, "accepted")], NOW)
check("fixture: ONE create failure in the window reads NON-GREEN (amber), "
      "create_recent=1, convoy_recent untouched at 0",
      est["signal"] == "amber" and est["create_recent"] == 1
      and est["convoy_recent"] == 0, str(est))

est = wfcommon.door_estimate([row(NOW - 10, "create_failed"),
                              row(NOW - 20, "create_failed"),
                              row(NOW - 30, "create_failed"),
                              row(NOW - 40, "accepted")], NOW)
check("fixture: a create-failure burst (>=3, thin-data rule met) reads RED",
      est["signal"] == "red" and est["create_recent"] == 3, str(est))

est = wfcommon.door_estimate([row(NOW - 10, "convoy"),
                              row(NOW - 20, "create_failed"),
                              row(NOW - 30, "create_failed")], NOW)
check("fixture: convoy and create failures ARM TOGETHER (2+1 >= 3 -> red)",
      est["signal"] == "red" and est["convoy_recent"] == 1
      and est["create_recent"] == 2, str(est))

est = wfcommon.door_estimate([row(NOW - 200, "create_failed"),
                              row(NOW - 210, "create_failed"),
                              row(NOW - 220, "create_failed"),
                              row(NOW - 40, "accepted")], NOW)
check("fixture: create failures aged out of the storm window read GREEN",
      est["signal"] == "green" and est["create_recent"] == 0, str(est))

est_old = wfcommon.door_estimate([row(NOW - 10, "convoy"),
                                  row(NOW - 20, "accepted"),
                                  row(NOW - 30, "other")], NOW)
check("fixture: a pre-34 ledger (no create_failed rows) estimates exactly as "
      "before — amber on one convoy, create_recent 0",
      est_old["signal"] == "amber" and est_old["create_recent"] == 0
      and est_old["convoy_recent"] == 1, str(est_old))

led = HOME / "fixture-door"
led.mkdir(parents=True, exist_ok=True)
(led / "door.jsonl").write_text(
    row(NOW, "create_failed") + "\n" + row(NOW - 5, "create_failed") + "\n")
view = wfcommon.door_view(led / "door.jsonl", now=NOW + 1)
check("door_view: seats:true payload carries signal amber + create_recent 2 "
      "from a retained-ledger fixture (the field read of that 14:10Z instant "
      "was green with seven create deaths behind it)",
      view["signal"] == "amber" and view["create_recent"] == 2
      and view["convoy_recent"] == 0, str(view))

# ================= (1) SAME-ITEM RETRY in a fan — the bead's exact stub ======
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
(HOME / "fake.log").write_text("")

SEATS_L = str(HOME / "seats-ledger")  # per-leg ledgers: one burst's rows must
SEATS_H = str(HOME / "seats-hold")    # not poison the next leg's door reading
SEATS_H0 = str(HOME / "seats-hold0")
SEATS_D = str(HOME / "seats-door")

r_a = mk("scf34-retry", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": SCHEMA,
    "fanout": {"items": [{"q": f"alpha{i}"} for i in range(2)],
               "goal": "REVIEW scf34 {q}"},
    "retry": {"transient": 2, "bounded": 0},
}], item_concurrency=1, retry_budget=12)
wf_run("scf34-retry", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                       "FAKE_ATTEMPT_DIR": str(HOME / "att-retry"),
                       "WORKFLOW_DOOR": "off",
                       "FAKE_ARGV_LOG": str(HOME / "argv-retry.log")},
         timeout=150)
rec_a = rec_of(r_a, "f")
items_a = rec_a.get("output", {}).get("all_results") or []
evs_a = events(r_a)
check("ACCEPT(1) retry: the SAME fan item survives a create that fails twice "
      "then answers — status done, attempts=3, attempts_log carries the class "
      "verbatim, item.retrying events loud (main commits this item FAILED at "
      "attempts=1 with an empty log)",
      rec_a["status"] == "done" and len(items_a) == 2
      and all(x["status"] == "done" and x.get("attempts") == 3
              and sum(1 for l in (x.get("attempts_log") or [])
                      if l.get("error_class") == "session_create_failed") == 2
              for x in items_a)
      and spawns_of("scf34-retry") == 6
      and any(str(e.get("event")) == "item.retrying"
              and e.get("error_class") == "session_create_failed"
              and e.get("index") in (0, 1) for e in evs_a),
      str(rec_a)[:400])

# ---- (1b) LEDGER SHAPE with the door ON (isolated seats): the same dies-twice-
# succeeds create rides a 2× create_failed + 1× accepted ledger; the run's two
# own deaths arm AMBER (create_recent=2 < the red bar) and the third spawn rode
# the bounded amber pause — create visibility end to end without a red lock.
r_lg = mk("scf34-ledger", [{"id": "a", "type": "agent",
                            "goal": "REVIEW scf34 ledger leg", "schema": SCHEMA}],
          node_timeout=90)
wf_run("scf34-ledger", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                        "FAKE_ATTEMPT_DIR": str(HOME / "att-ledger"),
                        "WF_SEATS_DIR": SEATS_L},
         timeout=150)
rec_lg = rec_of(r_lg, "a")
rows_lg = door_rows(SEATS_L, "scf34-ledger")
check("(1b) ledger: two create deaths stamp create_failed and the surviving "
      "answer stamps accepted (2+1 rows, none convoy); the run still DONE at "
      "attempts=3",
      rec_lg["status"] == "done" and rec_lg.get("attempts") == 3
      and sum(1 for x in rows_lg if x.get("outcome") == "create_failed") == 2
      and sum(1 for x in rows_lg if x.get("outcome") == "accepted") == 1
      and len(rows_lg) == 3,
      str(rows_lg)[:300] + " " + str(rec_lg)[:200])

# ================= (2) REFILL HOLD — queued items wait at the gate ==========
r_h = mk("scf34-hold", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": SCHEMA,
    "fanout": {"items": [{"q": f"hold{i}"} for i in range(4)],
               "goal": "REVIEW scf34 {q}", "quorum": 4},
    "retry": {"transient": 1, "bounded": 0},
}], item_concurrency=2, retry_backoff={"base": 2.0, "ceiling": 8},
   retry_budget=8, node_timeout=90)
wf_run("scf34-hold", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                      "FAKE_CREATE_SHARED": "1",
                      "FAKE_ATTEMPT_DIR": str(HOME / "att-hold"),
                      "WORKFLOW_DOOR": "on", "WF_SEATS_DIR": SEATS_H,
                      "FAKE_ARGV_LOG": str(HOME / "argv-hold.log")},
         timeout=170)
rec_h = rec_of(r_h, "f")
by_i = {}
for x in rec_h.get("output", {}).get("all_results") or []:
    q = (x.get("item") or {}).get("q") or ""
    if q.startswith("hold"):
        by_i[int(q[4:])] = x
evs_h = events(r_h)
parks = [e for e in evs_h
         if str(e.get("event")) == "door.park" and e.get("signal") == "create_hold"]
queued_parks = [e for e in parks if e.get("index") in (2, 3)]
# The shape under the create-aware signal, from an EMPTY seats ledger:
#   item0/1 die -> hold + ladder backoff -> retries re-drive (or meet red);
#   queued item2/3 enter the slot at a commit, where the hold a death just
#   set parks them (door.park signal=create_hold — THE acceptance event),
#   and they then meet the run's own RED (>=3 create rows): arrivals stop
#   feeding the burst. Which items end cap-burned (transport_exhausted with
#   the class logged) versus door-wait-cancelled (the red park stopped the
#   attempt before Popen) shifts with spawn timing, so every item's verdict
#   is asserted bounded — no item over its cap, every class legible — and
#   the ramp law itself rides the spawn/row counts and the park events below.
_ALLOWED_CLS = {"session_create_failed", "transport_exhausted",
                "door_wait", "cancelled"}
items_ok = len(by_i) == 4 and all(
    x.get("status") == "failed" and 1 <= x.get("attempts", 9) <= 2
    and x.get("error_class") in _ALLOWED_CLS
    and all(l.get("error_class") in _ALLOWED_CLS
            for l in (x.get("attempts_log") or []))
    for x in by_i.values())
rows_h = door_rows(SEATS_H, "scf34-hold")
n_sp = spawns_of("scf34-hold")
check("ACCEPT(2) hold: the burst stops feeding — every item failed inside its "
      "cap (attempts <= 2, class legible), spawn count in [4, 6] (cap burn "
      "plus at most the two queued first-spawns; door-wait-cancelled attempts "
      "never reached Popen), and every spawn died stamped exactly one "
      "create_failed row (rows == spawns: a lost shared-counter draw would "
      "mis-stamp an accepted)",
      items_ok and 4 <= n_sp <= 6
      and len(rows_h) == n_sp > 0 and all(x.get("outcome") == "create_failed"
                                          for x in rows_h),
      str(rec_h)[:300] + f" spawns={n_sp} rows={len(rows_h)}")
check("ACCEPT(2) hold: the QUEUED items (index 2 and 3 — the refills past the "
      "item_concurrency cap) PARKED at the gate on the create-failure backoff "
      "(door.park signal=create_hold, park_s >= 1.0 — a real backoff, not "
      "noise; red-on-main: no such event exists, main refills the slot at once)",
      len(queued_parks) >= 2 and all(e.get("park_s", 0) >= 1.0
                                     for e in queued_parks),
      str(parks)[:400])

# ---- (2b) the HOLD IS NOT LADDER-BOUND: the author opted this roster out of
# retries (retry.transient=0), every item still dies terminal at ONE spawn —
# and the QUEUED items still wait: the bead's law is "no new item while a
# create failure is fresh", independent of whether a retry is coming. From a
# clean ledger the run never reaches red (two deaths, then the queued pair
# pauses once on amber and dies) — four spawns, class verbatim.
r_h0 = mk("scf34-hold0", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": SCHEMA,
    "fanout": {"items": [{"q": f"zero{i}"} for i in range(4)],
               "goal": "REVIEW scf34 {q}", "quorum": 4},
    "retry": {"transient": 0, "bounded": 0},
}], item_concurrency=2, retry_backoff={"base": 2.0, "ceiling": 8},
   node_timeout=90)
wf_run("scf34-hold0", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                       "FAKE_CREATE_SHARED": "1",
                       "FAKE_ATTEMPT_DIR": str(HOME / "att-hold0"),
                       "WORKFLOW_DOOR": "on", "WF_SEATS_DIR": SEATS_H0,
                       "FAKE_ARGV_LOG": str(HOME / "argv-hold0.log")},
         timeout=170)
evs_h0 = events(r_h0)
parks0 = [e for e in evs_h0
          if str(e.get("event")) == "door.park" and e.get("signal") == "create_hold"
          and e.get("index") in (2, 3)]
rec_h0 = rec_of(r_h0, "f")
items_h0 = rec_h0.get("output", {}).get("all_results") or []
check("(2b) hold without ladder: retry.transient=0 keeps items terminal at "
      "attempts=1 (class verbatim, 4 spawns) yet the queued refills STILL park "
      "on the hold (>=2 create_hold events, park_s >= 1.0)",
      all(x["status"] == "failed" and x.get("attempts") == 1
          and x.get("error_class") == "session_create_failed"
          for x in items_h0)
      and spawns_of("scf34-hold0") == 4
      and len(parks0) >= 2 and all(e.get("park_s", 0) >= 1.0 for e in parks0),
      str(rec_h0)[:300] + f" parks={str(parks0)[:200]}")

# ================= (3) FIXTURE-ARMED AMBER PAUSES THE NEXT CREATE ============
# Seed this leg's own ledger with two create deaths (no convoy), then launch a
# HEALTHY run: the gate must read amber through door_view (create_recent=2)
# and park the spawn once (the bounded amber pause) BEFORE the create — the
# admission door now sees create failures end to end.
seats = Path(SEATS_D)
seats.mkdir(parents=True, exist_ok=True)
_now = time.time()
(seats / "door.jsonl").write_text(
    "".join(json.dumps({"ts": _now - off, "runner": "scf34-prior",
                        "outcome": "create_failed", "ms": 30_000}) + "\n"
            for off in (5, 15)))
r_d = mk("scf34-door", [{"id": "a", "type": "agent", "goal": "REVIEW scf34 door ok",
                         "schema": SCHEMA}])
wf_run("scf34-door", {"WF_SEATS_DIR": SEATS_D}, timeout=90)  # healthy fake, door ON
evs_d = events(r_d)
ambers = [e for e in evs_d if str(e.get("event")) == "door.park"
          and e.get("signal") == "amber"]
check("ACCEPT(3) door: a ledger fixture holding two create failures reads "
      "non-green through the gate — the spawn rode a bounded amber pause "
      "(door.park signal=amber) and the node still ran to done (fail-open "
      "amber law: pause once, spawn anyway)",
      rec_of(r_d, "a")["status"] == "done"
      and len(ambers) >= 1 and all(0 < e.get("park_s", 0) <= 15.5
                                   for e in ambers),
      str(rec_of(r_d, "a"))[:200] + " " + str(ambers)[:200])

print(f"TOTAL {'PASS' if ok else 'FAIL'}")
raise SystemExit(0 if ok else 1)
