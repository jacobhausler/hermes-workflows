#!/usr/bin/env python3
"""est-sy342.119 item 1 + est-sy342.120 items 3/4 (carries of #931/#934):
deterministic sqlite errors are FINAL at the first read; the state.db
lock-retry ladders run only on real lock contention.

One classifier (`wf._sqlite_error_is_final`) serves every caller of the
12 x 50 ms ladder — `_lane_turn_rows` (the owner-turn gate's and the redrive
front gate's read), the `_end_run_turns` exit-dial copy, and the pinned-spawn
resume-strip fold (whose one bounded re-probe is the same law at a smaller
scale). Before this file's fix, a schema-mismatched or unreadable state.db
paid the full ladder on every refusal (24 sleeps per refused redrive prefix:
`_redrive_front_gate` then `_owner_turn_gate`) and the strip fold re-probed
durable corruption on every pinned spawn. The legs count SLEEPS and probe
calls through patched seams — never elapsed time.

Legs and their reversals (receipt shows each reversal run). Labels name the
base the leg was RED on — never bare "origin/main" for a fix already shipped
(est-sy342.140 FU-D: #944 and #952 are on main, so the old labels read false):
  S1 redrive front over a schema-mismatched state.db: refusal preserved,
     ZERO ladder sleeps (RED at pre-#944 main: 24 sleeps).
     Reversal A: `_front_gate_prior_attempt` -> always False (fence deleted):
     S1/S2/S9 die.
  S2 front gate over a chmod-000 (present-but-unreadable) state.db: refusal
     preserved, ZERO sleeps (RED at pre-#944 main: 24 sleeps).
  S3 a genuinely locked db (every read raises `database is locked` /
     `database is busy`) still pays the FULL 12-sleep ladder (pin; reversal:
     an empty lock-shape tuple zeroes it).
  S4 `_end_run_turns`' exit-dial ladder over a schema-mismatched db: ZERO
     sleeps (RED at pre-#944 main: 12 sleeps).
  S5 the old-schema `no such column` FALLBACK (tool_call_count absent,
     api-only select) still answers `ok` with zero sleeps (pin: the
     classifier must stay BEHIND the inner fallback, not replace it).
  S6 pinned-spawn fold: (a) durable corruption answers `unknown` with ZERO
     re-probe sleeps (RED at pre-#944 main: one 0.2 s retry per unreadable
     home); (b) a transient `database is locked` STILL takes the bounded
     re-probe (est-sy342.119 item 5 F3: the lock must stay retryable
     through the same classifier — pin, and reversal B: treat locked as
     final and S6b goes to 0 sleeps); (c) est-sy342.129 HOLD FU-2: the
     fold's OWN read classifies — a `sessions` table without a `title`
     column answers `unknown` with ZERO sleeps (RED at pre-#952 main: the
     second-connect proxy passes and pays the 0.2 s re-probe).
  (S7/S8 — item 5's mirror-consumed proof and item 7's dead-write removal —
   shipped in the same #944 merge, above this file's S9 section.)
  S9 (item 4 pin): carrier-only prior-attempt evidence (a redrive-history
     row, no node record) over a READABLE billing row that accrues across
     the window refuses typed `owner_turn_live` — the pin #931 FU-4 named
     as missing (green at origin/main by design; reversal C: gate the
     owner-turn call on `state != "ok"` only, and S9 goes red while S1/S2
     stay green — the readable half is what this leg owns).
  S10/S11 (est-sy342.129 MERGE FU-2, the review probe's C5a/C5b): a refused
     re-drive whose `node.retry_refused` append raises (events.jsonl is a
     directory / chmod-000) still RETURNS the typed precondition refusal —
     the record is the verdict, the event is evidence. RED at pre-#952 main:
     IsADirectoryError / PermissionError escapes and the ladder caller
     gets an untyped exception (reversal: delete the guard around the
     append and these two legs go red at head).
  S12 (est-sy342.129 HOLD FU-3): (a) the classifier and (b) the ladder over
     a synthetic `attempt to write a readonly database` raise. Both pins
     are GREEN at origin/main — the classifier they check shipped with
     #944; the 12-sleep cost they defend against was the pre-#944 ladder,
     which slept on ANY sqlite3.Error. Teeth: add `readonly database` to
     `_SQLITE_LOCK_SHAPES` and S12a+S12b redden.
  S12c (est-sy342.129 refix B1 item 3): the REAL hot-journal fixture, no
     patches. A DELETE-journal db whose writer is SIGKILLed mid-transaction
     leaves a journal carrying the header magic (the writer synced it), and
     the wall-kill read answers `unreadable` with ZERO sleeps — the
     SQLITE_READONLY_ROLLBACK shape, final at the first read (the
     documented case, not a per-build coin-flip).
     A journal whose header was never synced is not hot and reads normally.
     Green at origin/main like S12a/S12b (the classifier shipped with
     #944); the M5 shape reversal reddens it. est-sy342.140 FU-C: the
     writer is reaped in a finally on every exit path (the bare assert and
     the bare wall assert used to orphan the 60 s sleeper), and the wall
     is printed, not asserted — the sub-5 s bound was a timing bet that
     never reddened.
  S14/S15 (est-sy342.140 HOLD FU-1/FU-2): S14 raises ValueError from the
     refusal-path append — the pin the bare-Exception guard's stated reason
     lacked (the except-OSError reversal reddens S14 alone). S15 drives the
     PASS path with an unwritable events.jsonl — a passed fence must
     proceed, not escape untyped (RED at origin/main; the reversal is
     removing the guard). S15 also asserts the fence RAN
     (est-sy342.146 FU-β: FakeDialNoEndpoint.calls non-empty — without it
     the `_front_gate_prior_attempt` always-False bypass kept S15 green
     while the fence never ran). S15b (est-sy342.146 FU-α) drives the PASS
     path with a ValueError from wfcommon.append_event: the guard's stated
     bare-Exception breadth had no test — the except-OSError narrowing of
     the pass guard reddens S15b alone).
   S13 (est-sy342.129 refix B1 item 1): both wf.py hot-journal comment blocks
     and this file's S12 comment carry the measured law and refuse the
     retired build-dependence, `3.53.x` and build-universality clauses
     (est-sy342.140 FU-A: "universal across sqlite builds" overclaimed the
     one build it was measured on; cite the documented rescode instead).
     The phrase test is comment-wrap tolerant. A later edit cannot
     re-publish any of them with the behaviour tests green. The
     changelog.d/952.md half is fold-tolerant: a present fragment must be
     clean, an absent one (released) passes with a note.
"""
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        FAILS.append(name)


DDL = ("create table sessions (id text primary key,"
       " title text, model text, billing_provider text,"
       " input_tokens int, output_tokens int, cache_read_tokens int,"
       " reasoning_tokens int, api_call_count int, tool_call_count int,"
       " estimated_cost_usd real, last_activity_at real,"
       " last_activity_description text, ended_at real, started_at real,"
       " runtime_generation int, expired_at real)")


def make_db(home, ddl=DDL):
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(home / "state.db"))
    c.execute(ddl)
    c.commit()
    c.close()
    return home / "state.db"


def put_row(db, title, api=1, tools=1, ended=None, la=None):
    c = sqlite3.connect(str(db))
    la = time.time() if la is None else la
    c.execute("insert or replace into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("s-" + title, title, "fake", "fake", 0, 0, 0, 0, api, tools, 0.0,
               la, "", ended, la - 5, 1, None))
    c.commit()
    c.close()


def run_dir(home, name):
    r = Path(home) / "runs" / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": []}))
    (r / "run.json").write_text(json.dumps(
        {"concurrency": 1, "node_timeout": 30,
         "owner_turn_proof_s": 0.4, "owner_turn_cancel_s": 0.3}))
    return r


def meta_for(r):
    m = json.loads((r / "run.json").read_text())
    m.update({"_run": r, "_stop": threading.Event(), "_procs_lock": threading.Lock(),
              "_retries_left": 5, "_procs": {}})
    return m


def events(r, kind):
    p = Path(r) / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()
            and json.loads(l)["event"] == kind]


class RaiseConnect:
    """Patch over sqlite3.connect: every connection attempt raises an
    OperationalError carrying the named message (the locked/busy shapes a
    real contended read raises verbatim)."""

    def __init__(self, msg):
        self.msg = msg

    def __call__(self, *a, **kw):
        raise sqlite3.OperationalError(self.msg)


def no_wake_native():
    """Context: the cancel dial has no adapter — reports come back None, so
    the gate's verdicts below never depend on a gateway."""
    return (patch.object(wf, "_WAKE_NATIVE", None),
            patch.object(wf, "_WAKE_NATIVE_TRIED", True))


# ------------------------------------------------------------------ S1/S2: front gate finality
def _front_over_broken_db(home, tag, seed):
    """Drive `_redrive_front_gate` over a deterministically broken authority
    with positive prior-attempt evidence; return (refusal, sleeps, events).
    The carrier is the redrive-history archive — run-local evidence, no
    node record (the F2 fixture's two-started shape needs an events file
    that this leg deliberately keeps out of the picture)."""
    r = run_dir(home, "rs1" if tag == "schema" else "rs2")
    (r / "nodes" / "n.redrive-history.jsonl").write_text("{}\n")
    seed(Path(home))
    nw1, nw2 = no_wake_native()
    sleeps = []
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf, "_node_route_home", lambda node: str(home)), \
         nw1, nw2, patch.object(wf.time, "sleep", sleeps.append):
        out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
    return out, sleeps, r


def row_S1_schema(home):
    def seed(h):
        c = sqlite3.connect(str(h / "state.db"))
        c.execute("create table sessions (title text, api_call_count int)")
        c.commit(); c.close()
    out, sleeps, r = _front_over_broken_db(home, "schema", seed)
    check("S1 schema-mismatched state.db: the re-drive refusal is preserved "
          "(precondition / evidence_unreadable, node.retry_refused logged)",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and len(events(r, "node.retry_refused")) == 1, json.dumps(out)[:200])
    check("S1 ZERO ladder sleeps over a schema-mismatched db "
          "(red at pre-#944 main: 24 — the front read plus the gate's own read)",
          sleeps == [], f"sleeps={len(sleeps)}")


def row_S2_unreadable_file(home):
    if os.geteuid() == 0:
        print("SKIP S2 (chmod-000 unreadable file is not unreadable to root)")
        return

    def seed(h):
        make_db(h)
        (h / "state.db").chmod(0)
    out, sleeps, r = _front_over_broken_db(home, "unreadable", seed)
    check("S2 unreadable state.db: refusal preserved (precondition / "
          "evidence_unreadable, never 'absent')",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and len(events(r, "node.retry_refused")) == 1, json.dumps(out)[:200])
    check("S2 ZERO ladder sleeps over an unreadable file "
          "(red at pre-#944 main: 24)", sleeps == [], f"sleeps={len(sleeps)}")


# ------------------------------------------------------------------ S3: contention still ladders
def row_S3_locked_still_retries(home):
    for msg in ("database is locked", "database is busy"):
        sub = Path(home) / msg.replace(" ", "_")
        make_db(sub)   # the file exists — the ladder, not the probe, decides
        rows, state = None, None
        sleeps = []
        with patch("sqlite3.connect", RaiseConnect(msg)), \
             patch.object(wf.time, "sleep", sleeps.append):
            rows, state = wf._lane_turn_rows("wf:s3:n:", sub)
        check(f"S3 contention '{msg}': the full 12 x 50 ms ladder is still "
              "paid and the authority still degrades to 'unreadable' (reversal: "
              "an empty lock-shape tuple zeroes this to 1 attempt)",
              state == "unreadable" and rows is None and len(sleeps) == 12,
              f"state={state} sleeps={len(sleeps)}")


# ------------------------------------------------------------------ S4: exit dial ladder
def row_S4_end_run_turns(home):
    make_db(home, "create table sessions (title text)")   # no id at all
    r = run_dir(home, "rs4")
    sleeps = []
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf.time, "sleep", sleeps.append):
        wf._end_run_turns(meta_for(r), why="S4")
    check("S4 the exit-dial ladder over a schema-mismatched db: ZERO sleeps, "
          "silent degradation unchanged (red at pre-#944 main: 12)",
          sleeps == [], f"sleeps={len(sleeps)}")


# ------------------------------------------------------------------ S5: fallback stays
def row_S5_old_schema_fallback(home):
    db = make_db(home, "create table sessions (id text primary key, title text,"
                       " api_call_count int, ended_at real)")
    put_row_min = sqlite3.connect(str(db))
    put_row_min.execute("insert into sessions values ('s1','wf:s5:n:x#a0',7,null)")
    put_row_min.commit(); put_row_min.close()
    sleeps = []
    with patch.object(wf.time, "sleep", sleeps.append):
        rows, state = wf._lane_turn_rows("wf:s5:n:", Path(home))
    check("S5 the old-schema 'no such column' FALLBACK still answers ok "
          "(tool_calls None) with zero sleeps — the classifier sits behind "
          "the inner fallback, it does not replace it",
          state == "ok" and len(rows) == 1 and rows[0]["tool_calls"] is None
          and rows[0]["api_calls"] == 7 and sleeps == [],
          f"state={state} rows={rows} sleeps={len(sleeps)}")


# ------------------------------------------------------------------ S6: pinned-spawn fold
def row_S6_strip_fold(home):
    # (a) durable corruption: garbage bytes at a profile home, schema-mismatch
    # at the runner home — `unknown` must come back WITHOUT a re-probe sleep.
    prof = Path(home) / "profiles" / "p"
    prof.mkdir(parents=True)
    (prof / "state.db").write_bytes(b"not a sqlite file at all")
    run_h = Path(home) / "profiles" / "r"
    run_h.mkdir(parents=True)
    sqlite3.connect(str(run_h / "state.db")).close()   # empty file, no table
    sleeps = []
    with patch.object(wf.time, "sleep", sleeps.append):
        ev = wf._resume_face_strip_evidence("wf:x:gone#a0", prof, runner_home=run_h)
    check("S6a durable corruption: the fold answers unknown (None) with ZERO "
          "re-probe sleeps (red at pre-#944 main: one 0.2 s retry per unreadable "
          "home — the pinned-spawn ladder tax, est-sy342.119 item 1 / F1)",
          ev is None and sleeps == [], f"ev={ev} sleeps={len(sleeps)}")

    # (b) transient lock: BOTH attempts land inside the hold, so every read
    # raises the contention message — the fold must still take its bounded
    # re-probe (F3: a transient lock stays retryable through the classifier).
    lk = Path(home) / "profiles" / "lk"
    lk.mkdir(parents=True)
    make_db(lk)
    sleeps = []
    with patch("sqlite3.connect", RaiseConnect("database is locked")), \
         patch.object(wf.time, "sleep", sleeps.append):
        ev = wf._resume_face_strip_evidence("wf:x:locked#a0", lk, runner_home=lk)
    check("S6b transient lock: the fold still sleeps and re-probes once "
          "(reversal: classifier calling locked final zeroes this to 0)",
          ev is None and len(sleeps) == 1, f"ev={ev} sleeps={len(sleeps)}")

    # (c) est-sy342.129 HOLD FU-2: the failing shape is the fold's OWN read —
    # a `sessions` table WITHOUT a `title` column. The old second-connect
    # proxy (`select 1 from sessions limit 0`) passed on this db, called the
    # deterministic error transient, and paid the 0.2 s re-probe; one-read
    # classification (the read's own exception into `_sqlite_error_is_final`)
    # must answer `unknown` with ZERO sleeps. (An install that supports
    # `--continue <title>` cannot reach this shape; the leg pins the
    # classifier's coverage, not a common file.)
    nc = Path(home) / "profiles" / "nc"
    nc.mkdir(parents=True)
    c = sqlite3.connect(str(nc / "state.db"))
    c.execute("create table sessions (id text primary key, ended_at real)")
    c.commit(); c.close()
    sleeps = []
    with patch.object(wf.time, "sleep", sleeps.append):
        ev = wf._resume_face_strip_evidence("wf:x:notitle#a0", nc, runner_home=nc)
    check("S6c sessions table without a title column: the fold answers "
          "unknown (None) with ZERO re-probe sleeps (RED at pre-#952 main: the "
          "proxy query sees the table, calls the deterministic `no such "
          "column` transient, and pays one 0.2 s re-probe; reversal: "
          "reintroduce the second-connect proxy and this row goes red)",
          ev is None and sleeps == [], f"ev={ev} sleeps={len(sleeps)}")


# ------------------------------------------------------------------ S7: F7 mirror consumed
def row_S7_mirror_consumed(home):
    db = make_db(home)     # readable authority, NO open row
    meta = {"_stop": threading.Event(), "owner_turn_proof_s": 0.4}
    wf._stamp_kill_mirror(meta, {"sessions": [
        {"title": "wf:m:s7:n:cafe0001#a0", "outcome": "settled"}]}, "S7")
    ot = wf._owner_turn_gate(meta, {"skey": "wf:m:s7:n:cafe0001",
                                    "profile_home": str(home)})
    check("S7 the F7 mirror IS consumed: a kill-site stamp turns the later "
          "evidence-free pass into proof ended_at_kill (est-sy342.120 item 5: "
          "no deletion owed; see row K5 in test_wallkill_owner_turn_sy3425.py)",
          ot.get("pass") and (ot.get("proof") or {}).get("proof") == "ended_at_kill",
          json.dumps(ot)[:200])


# ------------------------------------------------------------------ S8: dead write gone
class FakeDialNoEndpoint:
    SCHEMA = "wake-native-admission/v1"

    def __init__(self, res):
        self.res = res
        self.calls = []

    def cancel_attempts(self, rows, home, budget_s=None):
        self.calls.append([r["title"] for r in rows])
        return self.res


def row_S8_dead_write(home):
    db = make_db(home)
    put_row(db, "wf:m:s8:n:f00d0001#a0", api=3, ended=None, la=time.time() - 999)
    fake = FakeDialNoEndpoint({"endpoint": False,
                               "sessions": [{"title": "wf:m:s8:n:f00d0001#a0",
                                             "outcome": "refused",
                                             "reason": "no_endpoint"}]})
    meta = {"_stop": threading.Event(), "owner_turn_proof_s": 0.4}
    with patch.object(wf, "_WAKE_NATIVE", fake), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        ot = wf._owner_turn_gate(meta, {"skey": "wf:m:s8:n:f00d0001",
                                        "profile_home": str(home)})
    check("S8 the endpoint-absent dial still short-circuits the fossil row to "
          "proof gateway_absent WITHOUT the dead meta stamp (red at "
          "pre-#944 main: meta carried _wake_native_endpoint)",
          ot.get("pass") and (ot.get("proof") or {}).get("proof") == "gateway_absent"
          and "_wake_native_endpoint" not in meta,
          f"meta_keys={sorted(k for k in meta if k.startswith('_wake'))}")


# ------------------------------------------------- S10/S11: refusal survives a hostile events.jsonl
def _front_events_unwritable(home, tag, seed_events):
    """Drive the front gate with positive prior-attempt evidence (the events
    read itself raises -> `except OSError: return True`), an unreadable
    (schema-mismatch) authority, and an events.jsonl that RAISES on append:
    the typed refusal must still come back (est-sy342.129 MERGE FU-2 — the
    record is the verdict, the event is evidence; the review probe's C5a/C5b
    shapes). Returns the record, or {"raised": <ExcName>} when the append
    failure escapes the gate."""
    r = run_dir(home, "rs10" if tag == "dir" else "rs11")
    seed_events(r)
    c = sqlite3.connect(str(Path(home) / "state.db"))
    c.execute("create table sessions (title text)")   # present, no id/ended_at
    c.commit(); c.close()
    nw1, nw2 = no_wake_native()
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf, "_node_route_home", lambda node: str(home)), \
         nw1, nw2, patch.object(wf.time, "sleep", lambda s: None):
        try:
            out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
        except Exception as e:                        # record, do not hide
            out = {"raised": type(e).__name__}
    return out


def row_S10_events_is_dir(home):
    def seed(r):
        (r / "events.jsonl").mkdir()                  # read AND append raise
    out = _front_events_unwritable(home, "dir", seed)
    check("S10 refused re-drive returns the typed precondition/evidence_"
          "unreadable record when events.jsonl is a directory (C5a: the "
          "retry_refused append raises IsADirectoryError; RED at pre-#952 "
          "main: the exception escapes and the verdict reaches the caller "
          "untyped)",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and out.get("status") == "failed" and "raised" not in out,
          json.dumps(out)[:200])


def row_S11_events_unwritable(home):
    if os.geteuid() == 0:
        print("SKIP S11 (chmod-000 events.jsonl is not unreadable to root)")
        return

    def seed(r):
        (r / "events.jsonl").write_text(
            json.dumps({"event": "node.started", "node": "n"}) + "\n")
        (r / "events.jsonl").chmod(0)                 # read AND append raise
    out = _front_events_unwritable(home, "perm", seed)
    check("S11 refused re-drive returns the typed refusal when events.jsonl "
          "is chmod-000 (C5b: the retry_refused append raises PermissionError;"
          " RED at pre-#952 main: IsADirectoryError/PermissionError escapes)",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and out.get("status") == "failed" and "raised" not in out,
          json.dumps(out)[:200])


# ------------------------------------------------- S14 (est-sy342.140 FU-1): ValueError append
def row_S14_valueerror_append(home):
    # The HOLD's FU-1: the refusal-path guard names its reason (a closed
    # stream raises ValueError, not OSError) and S10/S11 only exercise the
    # OSError shapes — the hold's M1b mutation (guard -> `except OSError`)
    # stayed green. This leg raises ValueError from the append itself; the
    # typed refusal must still come back. Reversal (receipt): the guard ->
    # except-OSError mutation reddens THIS row while S10/S11 stay green.
    r = run_dir(home, "rs14")
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "nodes" / "n.redrive-history.jsonl").write_text("{}\n")
    c = sqlite3.connect(str(Path(home) / "state.db"))
    c.execute("create table sessions (title text)")   # present, no id/ended_at
    c.commit(); c.close()
    nw1, nw2 = no_wake_native()

    def boom(*a, **k):
        raise ValueError("I/O operation on closed file")
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf, "_node_route_home", lambda node: str(home)), \
         nw1, nw2, patch.object(wf.time, "sleep", lambda s: None), \
         patch.object(wf.wfcommon, "append_event", boom):
        try:
            out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
        except Exception as e:                        # record, do not hide
            out = {"raised": type(e).__name__}
    check("S14 refused re-drive survives an event append that raises "
          "ValueError (est-sy342.140 FU-1: pins the refusal-path guard's "
          "stated reason — the fault need not be an OSError; the "
          "guard-to-except-OSError reversal reddens THIS row while S10/S11 "
          "stay green)",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and "raised" not in out,
          json.dumps(out)[:200])


# ------------------------------------- S15 (est-sy342.140 FU-2): PASS-path append never-raises
def row_S15_pass_path_events_unwritable(home):
    # The HOLD's FU-2: the pass-path redrive_gated append was unguarded — a
    # fence that PASSED escaped as an untyped exception when the evidence
    # append raises (events.jsonl directory shape, chmod-000 too). Same law
    # as the refusal path: the verdict stands, the event is evidence. RED
    # at origin/main: IsADirectoryError escapes the gate.
    db = make_db(home)
    put_row(db, "wf:rs15:n:f00d0002#a0", api=3, ended=None,
            la=time.time() - 999)                    # fossil open row
    r = run_dir(home, "rs15")
    (r / "events.jsonl").mkdir()                     # append raises IsADirectoryError
    fake = FakeDialNoEndpoint({"endpoint": False,
                               "sessions": [{"title": "wf:rs15:n:f00d0002#a0",
                                             "outcome": "refused",
                                             "reason": "no_endpoint"}]})
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf, "_node_route_home", lambda node: str(home)), \
         patch.object(wf, "_WAKE_NATIVE", fake), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf.time, "sleep", lambda s: None):
        try:
            out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
            raised = None
        except Exception as e:
            out, raised = None, type(e).__name__
    check("S15 a PASSED fence proceeds when the redrive_gated append raises "
          "(est-sy342.140 FU-2: the pass path carries the same never-raises "
          "law — the gate returns None so the ladder runs; RED at "
          "origin/main: IsADirectoryError escapes untyped). The "
          "fence-ran assert (est-sy342.146 FU-β): the dial must have "
          "happened — without it the `always-False` bypass of "
          "_front_gate_prior_attempt kept this row green while the "
          "fence never ran at all",
          out is None and raised is None and bool(fake.calls),
          f"raised={raised} fence_calls={fake.calls}")


# ---------------------------- S15b (est-sy342.146 FU-α): PASS-path ValueError
def row_S15b_pass_path_valueerror(home):
    # est-sy342.146 FU-α (same shape as #952 HOLD FU-1): the pass guard's
    # comment names its bare-Exception reason (a stream fault raises
    # ValueError, not OSError), but S15 drives only the directory
    # (IsADirectoryError) face — the `except OSError` narrowing of the PASS
    # guard stayed green at #961's head. This leg raises ValueError from
    # wfcommon.append_event on the PASS path; the passed fence must still
    # return None. Reversal (receipt): narrowing the pass guard to
    # `except OSError` reddens THIS row alone. The chmod-000 face is
    # probe-proven at head and left unpinned (the bead's optional half).
    db = make_db(home)
    put_row(db, "wf:rs15b:n:f00d0003#a0", api=3, ended=None,
            la=time.time() - 999)                    # fossil open row
    r = run_dir(home, "rs15b")
    (r / "nodes" / "n.redrive-history.jsonl").write_text("{}\n")
    fake = FakeDialNoEndpoint({"endpoint": False,
                               "sessions": [{"title": "wf:rs15b:n:f00d0003#a0",
                                             "outcome": "refused",
                                             "reason": "no_endpoint"}]})

    def boom(*a, **k):
        raise ValueError("I/O operation on closed file")
    with patch.object(wf, "hermes_home", lambda: Path(home)), \
         patch.object(wf, "_node_route_home", lambda node: str(home)), \
         patch.object(wf, "_WAKE_NATIVE", fake), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf.time, "sleep", lambda s: None), \
         patch.object(wf.wfcommon, "append_event", boom):
        try:
            out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
            raised = None
        except Exception as e:                        # record, do not hide
            out, raised = None, type(e).__name__
    check("S15b a PASSED fence proceeds when the redrive_gated append raises "
          "ValueError (est-sy342.146 FU-α: pins the pass guard's stated "
          "bare-Exception breadth — the except-OSError narrowing reddens "
          "THIS row while S10/S11/S14/S15 stay green; FU-β: the fence RAN, "
          "so the pass is not a bypass)",
          out is None and raised is None and bool(fake.calls),
          f"raised={raised} fence_calls={fake.calls}")


# ------------------------------------------------------------------ S9: carrier over readable row
def row_S9_carrier_readable(home):
    db = make_db(home)
    title = "wf:rs9:n:beef0001.rs9#a0"
    put_row(db, title, api=5, tools=3)          # OPEN billing row, readable
    r = run_dir(home, "rs9")
    (r / "nodes" / "n.redrive-history.jsonl").write_text("{}\n")
    nw1, nw2 = no_wake_native()
    real_sleep = time.sleep
    sleeps = []

    def counting_sleep(s):
        real_sleep(s)                            # the observe window is real wall
        sleeps.append(s)

    def bump():
        c = sqlite3.connect(str(db))
        c.execute("update sessions set api_call_count = 9 where title = ?", (title,))
        c.commit()
        c.close()

    t = threading.Timer(0.15, bump)
    t.start()
    try:
        with patch.object(wf, "hermes_home", lambda: Path(home)), \
             patch.object(wf, "_node_route_home", lambda node: str(home)), \
             nw1, nw2, patch.object(wf.time, "sleep", counting_sleep):
            out = wf._redrive_front_gate(meta_for(r), "node", {"node": "n"}, {"id": "n"})
    finally:
        t.cancel()
    ev = events(r, "node.retry_refused")
    check("S9 carrier-only prior-attempt evidence over a READABLE billing row "
          "refuses typed owner_turn_live (est-sy342.120 item 4: the pin gap; "
          "reversal C: dropping `or rows` reddens THIS leg only)",
          isinstance(out, dict) and out.get("retry_refused") == "owner_turn_live"
          and out.get("error_class") == "precondition"
          and len(ev) == 1 and ev[0]["owner_turn"]["refused"] == "owner_turn_live",
          json.dumps(out)[:240])


def row_S12_hot_journal(home):
    import sqlite3
    make_db(home)
    # (a) classifier half, by MESSAGE: the rollback-journal recovery failure
    # a ro reader raises over a HOT journal (header magic present — the
    # writer synced it) is DETERMINISTIC, final at the first read — the
    # documented SQLITE_READONLY_ROLLBACK case (errorcode 776): recovery
    # must write and a ro connection cannot. A journal whose header was
    # never synced is NOT hot, invisible to every reader, and reads
    # normally: that cold shape (not a build difference) is what the lane's
    # earlier zero-header fixture read clean. The pin stays the synthetic
    # message (no interpreter patching); the real shape — hot magic on disk,
    # no patches at all — is S12c.
    check("S12a classifier: 'attempt to write a readonly database' is FINAL "
          "(green at origin/main: #944's classifier is there; teeth: add the "
          "shape to _SQLITE_LOCK_SHAPES and this row reddens)",
          wf._sqlite_error_is_final(sqlite3.OperationalError(
              "attempt to write a readonly database")) is True)
    # (b) ladder half: the wall-kill gate read over that raise pays ZERO
    # sleeps and degrades unreadable — the shape the OLD ladder comment
    # ("a ro reader on a writer's hot journal raises INSTANTLY") wrongly
    # suggested was lock-like. Green at origin/main (the classifier shipped
    # with #944); the 12 sleeps belonged to the pre-#944 ladder, which
    # slept on ANY sqlite3.Error (this leg is the deterministic-message
    # sibling of S3's lock shapes).
    rows, state = None, None
    sleeps = []
    with patch("sqlite3.connect",
               RaiseConnect("attempt to write a readonly database")), \
         patch.object(wf.time, "sleep", sleeps.append):
        rows, state = wf._lane_turn_rows("wf:s12:n:", home)
    check("S12b wall-kill gate read over the hot-journal shape: 0 retries, "
          "state unreadable (green at origin/main; teeth: _SQLITE_LOCK_SHAPES "
          "gaining the readonly shape reddens this and S12a)",
          rows is None and state == "unreadable" and sleeps == [],
          f"state={state} sleeps={len(sleeps)}")


JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")


def row_S12c_real_hot_journal(home):
    # The reviewer's measured recipe, no patches: a DELETE-journal db; the
    # writer sets cache_size=1 (forces pages to spill to the journal while
    # the txn is open), runs `begin immediate` plus an UPDATE, and is
    # SIGKILLed once at least one full page record has passed the 512-byte
    # header — that leaves a HOT journal (magic present). The first read
    # must attempt rollback recovery, a ro connection cannot write, and the
    # read raises `attempt to write a readonly database`
    # (SQLITE_READONLY_ROLLBACK, errorcode 776) — the documented case, so
    # the ladder pays ZERO sleeps and the fold answers `unreadable`.
    t0 = time.monotonic()
    Path(home).mkdir(parents=True, exist_ok=True)
    db = Path(home) / "state.db"
    c = sqlite3.connect(str(db))
    c.execute("pragma journal_mode=delete")
    c.execute(DDL)
    for i in range(60):
        c.execute("insert into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (f"s{i}", f"wf:r:n:{i}#a0", "fake", "fake", 0, 0, 0, 0, 1, 1,
                   0.0, time.time(), "", None, time.time() - 5, 1, None))
    c.commit()
    c.close()
    child = subprocess.Popen(
        [sys.executable, "-c", f"""
import sqlite3, sys, time
c = sqlite3.connect({str(db)!r}, isolation_level=None)
c.execute('pragma cache_size=1')
c.execute('begin immediate')
c.execute('update sessions set last_activity_description = randomblob(1024)')
print('ready', flush=True)
time.sleep(60)
"""], stdout=subprocess.PIPE, text=True)
    # est-sy342.140 FU-C: the writer is reaped on EVERY exit path. The bare
    # assert below used to leave a 60 s sleeper holding the db, the hot
    # journal and an orphan process behind a crash — and the crash hid S9.
    try:
        ready = child.stdout.readline().strip() == "ready"
        check("S12c fixture writer reported ready (FU-C reversal: break the "
              "ready line and THIS row FAILs, the finally reaps the writer, "
              "and the file still reaches S9)", ready)
        if not ready:
            return
        jr = Path(str(db) + "-journal")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            try:
                # 512-byte header + one full 4096-byte page record + 28-byte
                # rollrecord: the spill is real, the journal is master-hot.
                if jr.exists() and jr.stat().st_size >= 512 + 4096 + 28:
                    break
            except OSError:
                pass
            time.sleep(0.005)
        os.kill(child.pid, signal.SIGKILL)
        child.wait()
        head = jr.read_bytes()[:8] if jr.exists() else b""
        check("S12c fixture: the SIGKILLed writer left a HOT journal "
              "(header magic d9d505f9 present — a zero-header journal is COLD "
              "and reads normally, which is what the earlier lane fixture was)",
              head == JOURNAL_MAGIC,
              f"journal_head={head.hex()} size={jr.stat().st_size if jr.exists() else 'absent'}")
        # The raise itself, unpached: the fold's own select over mode=ro.
        code = None
        try:
            r = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=0.5)
            r.execute("select id, title, api_call_count, tool_call_count,"
                      " last_activity_at from sessions"
                      " where ended_at is null and title >= ? and title < ?",
                      ("wf:s12c:n:", "wf:s12c:n;")).fetchall()
            check("S12c ro read over the hot journal raises", False, "read returned rows")
        except sqlite3.Error as e:
            code = getattr(e, "sqlite_errorcode", None)
            check("S12c ro read over the hot journal raises SQLITE_READONLY_ROLLBACK "
                  "(errorcode 776) — the documented case, not a build coin-flip",
                  "attempt to write a readonly database" in str(e).lower()
                  and code == 776,
                  f"exc={type(e).__name__} errcode={code} msg={e}")
        sleeps = []
        with patch.object(wf.time, "sleep", sleeps.append):
            rows, state = wf._lane_turn_rows("wf:s12c:n:", home)
        check("S12c wall-kill gate read over the REAL hot journal: state "
              "unreadable, ZERO sleeps (green at origin/main — #944's classifier "
              "is there; teeth: the M5 shape reversal reddens this with S12a/S12b)",
              rows is None and state == "unreadable" and sleeps == [],
              f"state={state} sleeps={len(sleeps)}")
    finally:
        # Idempotent with the mid-body kill; covers the early-return and any
        # exception path (the orphan the review named).
        try:
            child.kill()
        except OSError:
            pass
        child.wait()
    wall = time.monotonic() - t0
    # est-sy342.140 FU-C: the wall is REPORTED, not asserted. The old
    # `wall < 5.0` leg was a timing bet measured at 0.17-0.80 s — it never
    # reddened, so it was decor, and a loaded CI box could have reddened a
    # hermetic-fixture claim it cannot actually defend. The leg's real
    # bounds are the 3.0 s journal-poll deadline and the finally reap.
    print(f"note: S12c real-fixture wall={wall:.2f}s")


def _slice_between(src, start_tok, end_tok, where):
    # est-sy342.140 FU-B: a missing anchor is a check(...) FAIL, not a
    # ValueError traceback. The raw `str.index` form made a later reword of
    # any pinned sentence crash the whole file at S13 — and S9 trails S13
    # in main()'s order, so the crash hid the remaining legs.
    try:
        i = src.index(start_tok)
        j = src.index(end_tok, i)
    except ValueError as e:
        check(f"S13 slice of the {where}: anchors present ({e})", False)
        return None
    assert j > i, where
    return src[i:j]


def row_S13_comment_law(home):
    # B1 item 1: the two wf.py hot-journal comment blocks state the
    # measured law and refuse the retired clauses (build-dependence of the
    # raise; `sqlite 3.53.1 recovers ro without raising`). Red at the held
    # head 19752539, which carried both claims.
    src = (ROOT / "wf.py").read_text()
    clf = _slice_between(src, "# The DECIDER is the message",
                         "# every other error", "classifier block")
    lad = None
    try:
        ladder_start = src.index("def _lane_turn_rows")
    except ValueError:
        check("S13 slice of the ladder block: anchor `def _lane_turn_rows` "
              "present in wf.py", False)
    else:
        lad = _slice_between(src[ladder_start:],
                             "# Only the LOCKED shapes are retryable below",
                             "# momentary lock is NOT", "ladder block")
    tsrc = Path(__file__).resolve().read_text()
    s12 = _slice_between(tsrc, "def row_S12_hot_journal",
                         "JOURNAL_MAGIC = ", "S12 comment")
    banned = ("3.53", "build-dependent", "build dependence",
              # est-sy342.140 FU-A: the build-UNIVERSALITY claims go the same
              # way — measured on one build, but true by the pager design the
              # SQLITE_READONLY_ROLLBACK rescode records. Cite the documented
              # case; do not overclaim past the citation.
              "universal across", "every sqlite build", "any sqlite version",
              "on every build")
    required = ("SQLITE_READONLY_ROLLBACK", "never synced")
    ok = True
    detail = []

    def fold(region):
        # comment-wrap-tolerant: a banned phrase split across comment lines
        # is still the phrase ("on every\n# sqlite build").
        return re.sub(r"\s+", " ", re.sub(r"#\s*", " ", region)).lower()

    for label, region in (("classifier", clf), ("ladder", lad), ("s12-comment", s12)):
        if region is None:
            continue        # the missing slice already printed its FAIL row
        low = fold(region)
        hits = [b for b in banned if b in low]
        miss = [r for r in required if r.lower() not in low]
        if hits or miss:
            ok = False
            detail.append(f"{label}: forbidden={hits} missing={miss}")
    check("S13 hot-journal comment law: both wf.py blocks and the S12 "
          "comment refuse the build-dependence, 3.53.x and build-universality "
          "clauses (est-sy342.140 FU-A) and state SQLITE_READONLY_ROLLBACK + "
          "the never-synced cold shape (RED at held head 19752539; RED at "
          "pre-FU-A main on the universality half)", ok, "; ".join(detail))
    frag = ROOT / "changelog.d" / "952.md"
    if frag.exists():
        flow = fold(frag.read_text())
        fhits = [b for b in banned if b in flow]
        check("S13 changelog half: the fragment carries the same law (fold-"
              "tolerant: absent after release = pass; RED at held head "
              "19752539)", not fhits, f"forbidden={fhits}")
    else:
        print("PASS S13 changelog half fragment folded away (note: not "
              "re-checkable post-release)")


def main():
    rows = (row_S1_schema, row_S2_unreadable_file, row_S3_locked_still_retries,
            row_S4_end_run_turns, row_S5_old_schema_fallback, row_S6_strip_fold,
            row_S7_mirror_consumed, row_S8_dead_write,
            row_S10_events_is_dir, row_S11_events_unwritable,
            row_S14_valueerror_append, row_S15_pass_path_events_unwritable,
            row_S15b_pass_path_valueerror,
            row_S12_hot_journal, row_S12c_real_hot_journal, row_S13_comment_law,
            row_S9_carrier_readable)
    for fn in rows:
        home = Path(tempfile.mkdtemp(prefix="wf-sy342120-"))
        try:
            fn(home / "seat")
        finally:
            shutil.rmtree(home, ignore_errors=True)
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS else
                  "est-sy342.119/120: all rows green"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
