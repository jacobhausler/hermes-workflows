#!/usr/bin/env python3
"""est-pz7hm: the turn-cancel follow-up uses cheap state and the right home.

Live proof 2026-12-25 (24-worker stop runs): stop itself ends every worker
within seconds, but the watchdog follow-up left 24 settled sessions in
turn_cancel_follow.json for 15 minutes and status kept naming them:
  A  runner_watchdog.TURN_CANCEL_FOLLOW_BUDGET_S=5.0: one serial gateway read
     per session (~1 s each) needs 24.7 s for 24 finished sessions; budget 12 s
     returned 24 unresolved budget_exhausted and dropped what was read early;
  B  the tick is also armed in named-profile crons whose settings.runs_root
     points at the shared runs root; there the client minted the session ticket
     under its own HERMES_HOME and every session ended
     transport_error:FileNotFoundError on a profile gateway.sock.path although
     the record names the right home.

This file pins the smallest repairs:
  1  24 finished sessions (terminal admission/worker row in state.db) settle
     without a slow gateway call each, and every settled session is written to
     the persisted report at once;
  2  one turn still running among 23 finished: only that one is dialled, and
     within two ticks after it ends status names no running turn;
  3  a session whose generation moved is stale and never dialled;
  4  a tick of another profile leaves the record to the home it names.

Run: cd tests && python3 test_est_pz7hm_follow_state.py
"""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("WF_TEST_BUILD") or HERE).resolve()
if ROOT.name == "tests":
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

_SCRATCH = Path(tempfile.mkdtemp(prefix="wf-pz7hm-follow-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "home")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "runs")
os.environ["WF_TICK_SCHEDULE"] = "every 1m"
os.environ["WF_ARGV_STABLE_ROOTS"] = str(ROOT)

import wfcommon  # noqa: E402

failures = 0


def check(label, ok, detail=""):
    global failures
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else "  ::  " + str(detail)[:700]))
    failures += not ok


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_wd = _load("_pz7hm_follow_wd", ROOT / "runner_watchdog.py")
_wd.bind(wfcommon)


def _db_path(home):
    return Path(home) / "state.db"


def _seed_db(home, rows):
    """rows: [{sid, rg, status, outcome, ended}] with real table names."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(_db_path(home)))
    c.execute("create table sessions (id text primary key, title text, ended_at real, "
              "runtime_generation integer)")
    c.execute("create table session_admissions (seq integer primary key autoincrement, "
              "admission_id text, target_session_id text, status text, outcome text, "
              "generation integer)")
    c.execute("create table worker_executions (execution_id text primary key, session_id text, "
              "generation integer, status text)")
    for r in rows:
        sid = r["sid"]
        c.execute("insert into sessions (id, title, ended_at, runtime_generation) values (?,?,?,?)",
                  (sid, f"wf:r:{sid}#a0", r.get("ended"), r.get("rg", 1)))
        st = r.get("status")
        if st:
            c.execute("insert into session_admissions (admission_id, target_session_id, status, "
                      "outcome, generation) values (?,?,?,?,?)",
                      (f"adm-{sid}", sid, st, r.get("outcome"), r.get("rg", 1)))
            c.execute("insert into worker_executions (execution_id, session_id, generation, status) "
                      "values (?,?,?,?)",
                      (f"we-{sid}", sid, r.get("rg", 1),
                       "terminal" if st == "terminal" else "running"))
    c.commit()
    c.close()


def _mark_done(home, sid):
    c = sqlite3.connect(str(_db_path(home)))
    c.execute("update session_admissions set status='terminal', outcome='interrupted' "
              "where target_session_id=?", (sid,))
    c.execute("update worker_executions set status='terminal' where session_id=?", (sid,))
    c.commit()
    c.close()


def _make_run(name, home, entries, why="stop"):
    r = Path(os.environ["WF_RUNS_ROOT"]) / name
    r.mkdir(parents=True, exist_ok=True)
    reports = {"endpoint": True, "sessions": [
        {"session_id": sid, "title": f"wf:r:{sid}#a0", "node": sid,
         "outcome": "unresolved", "reason": "budget_exhausted",
         "generation_seen": gen, "interrupted_generations": [gen]}
        for sid, gen in entries]}
    wfcommon.record_turn_cancel(r, why, reports)
    wfcommon.record_turn_cancel_follow(r, why, reports, home=home)
    return r


def _events(run):
    p = Path(run) / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


_real_cancel = _wd._WAKE.cancel_attempts


@contextmanager
def _tick_home(home):
    orig = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(home)
    try:
        yield
    finally:
        if orig is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = orig


try:
    # -- 1. 24 finished sessions behind a slow fake gateway -------------------
    home_a = _SCRATCH / "home-a"
    _seed_db(home_a, [{"sid": f"s{i}", "rg": 1, "status": "terminal",
                       "outcome": "interrupted"} for i in range(24)])
    run_a = _make_run("a24", home_a, [(f"s{i}", 1) for i in range(24)])
    calls_a = []

    def _slow(entries, home, budget_s=None):
        calls_a.append(len(entries))
        time.sleep(1.5)
        return {"endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"],
             "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}

    _wd._WAKE.cancel_attempts = _slow
    t0 = time.monotonic()
    with _tick_home(home_a):
        out_a = _wd._follow_turn_cancels(run_a)
    took_a = time.monotonic() - t0
    _ev_a = [e for e in _events(run_a) if e.get("event") == "watchdog.turn_cancel_follow"]
    check("1 24 finished sessions settled from state.db with no slow gateway call",
          not calls_a and out_a and out_a.get("remaining") == 0 and took_a < 1.0,
          (calls_a, out_a, took_a))
    check("1 every settled session written down at once: status report empty, record dropped",
          wfcommon.turn_cancel_active(run_a) == []
          and wfcommon.turn_cancel_follow(run_a) is None
          and len(_ev_a) == 24
          and all(e.get("outcome") == "settled" and e.get("reason") == "state_db_idle"
                  for e in _ev_a), (_ev_a[:2], wfcommon.turn_cancel_active(run_a)))

    # -- 2. one turn still running among 23 finished (two ticks to empty) -----
    home_b = _SCRATCH / "home-b"
    rows_b = [{"sid": f"b{i}", "rg": 1, "status": "terminal", "outcome": "interrupted"}
              for i in range(23)]
    rows_b.append({"sid": "blive", "rg": 1, "status": "started"})
    _seed_db(home_b, rows_b)
    run_b = _make_run("b24", home_b, [(f"b{i}", 1) for i in range(23)] + [("blive", 1)])
    calls_b = []

    def _one_unresolved(entries, home, budget_s=None):
        calls_b.append([e["session_id"] for e in entries])
        return {"endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"],
             "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}

    _wd._WAKE.cancel_attempts = _one_unresolved
    with _tick_home(home_b):
        _wd._follow_turn_cancels(run_b)
    active_b = wfcommon.turn_cancel_active(run_b)
    doc_b = wfcommon.turn_cancel_follow(run_b) or {}
    check("2 only the one live turn is dialled; the 23 finished are settled from state.db",
          calls_b == [["blive"]]
          and [t.get("session_id") for t in active_b] == ["blive"]
          and [s.get("session_id") for s in doc_b.get("sessions") or []] == ["blive"],
          (calls_b, active_b, doc_b))
    _mark_done(home_b, "blive")
    calls_b2 = []

    def _no_dial(entries, home, budget_s=None):
        calls_b2.append([e["session_id"] for e in entries])
        return {"endpoint": True, "sessions": []}

    _wd._WAKE.cancel_attempts = _no_dial
    with _tick_home(home_b):
        _wd._follow_turn_cancels(run_b)
    check("2 within two ticks after the last turn ended status names nothing running",
          not calls_b2 and wfcommon.turn_cancel_active(run_b) == []
          and wfcommon.turn_cancel_follow(run_b) is None,
          (calls_b2, wfcommon.turn_cancel_active(run_b),
           wfcommon.turn_cancel_follow(run_b)))

    # -- 3. a moved generation is stale, never dialled ------------------------
    home_c = _SCRATCH / "home-c"
    _seed_db(home_c, [{"sid": "cmoved", "rg": 2, "status": "terminal",
                       "outcome": "interrupted"}])
    run_c = _make_run("cmoved", home_c, [("cmoved", 1)])
    calls_c = []

    def _should_not_dial(entries, home, budget_s=None):
        calls_c.append([e["session_id"] for e in entries])
        return {"endpoint": True, "sessions": []}

    _wd._WAKE.cancel_attempts = _should_not_dial
    with _tick_home(home_c):
        out_c = _wd._follow_turn_cancels(run_c)
    _ev_c = [e for e in _events(run_c) if e.get("event") == "watchdog.turn_cancel_follow"]
    check("3 a session whose generation moved is stale and never dialled",
          not calls_c and any(e.get("session_id") == "cmoved" and e.get("outcome") == "stale"
                              and e.get("reason") == "generation_moved" for e in _ev_c)
          and wfcommon.turn_cancel_active(run_c) == []
          and wfcommon.turn_cancel_follow(run_c) is None,
          (calls_c, _ev_c, out_c))

    # -- 4. a tick of another profile leaves the record to the right one ------
    home_d = _SCRATCH / "home-d"
    _seed_db(home_d, [{"sid": "d0", "rg": 1, "status": "terminal",
                       "outcome": "interrupted"}])
    run_d = _make_run("dforeign", home_d, [("d0", 1)])
    foreign = _SCRATCH / "profiles" / "zap"
    foreign.mkdir(parents=True, exist_ok=True)
    calls_d = []

    def _foreign(entries, home, budget_s=None):
        calls_d.append([e["session_id"] for e in entries])
        return {"endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"], "outcome": "unresolved",
             "reason": "transport_error:FileNotFoundError"} for e in entries]}

    _wd._WAKE.cancel_attempts = _foreign
    before_doc = (run_d / "turn_cancel_follow.json").read_bytes()
    before_ev = ((run_d / "events.jsonl").read_bytes()
                 if (run_d / "events.jsonl").exists() else b"")
    with _tick_home(foreign):
        out_d = _wd._follow_turn_cancels(run_d)
    after_ev = ((run_d / "events.jsonl").read_bytes()
                if (run_d / "events.jsonl").exists() else b"")
    check("4 a tick of another profile leaves the record untouched to its own home",
          out_d is None and not calls_d
          and (run_d / "turn_cancel_follow.json").read_bytes() == before_doc
          and after_ev == before_ev,
          (calls_d, out_d, after_ev[:300]))
finally:
    _wd._WAKE.cancel_attempts = _real_cancel

print("RESULT:", "FAILURES" if failures else "ALL PASS")
sys.exit(1 if failures else 0)
