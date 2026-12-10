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

Legs and their reversals (receipt shows each reversal run):
  S1 redrive front over a schema-mismatched state.db: refusal preserved,
     ZERO ladder sleeps (RED at origin/main: 24 sleeps).
     Reversal A: `_front_gate_prior_attempt` -> always False (fence deleted):
     S1/S2/S9 die.
  S2 front gate over a chmod-000 (present-but-unreadable) state.db: refusal
     preserved, ZERO sleeps (RED at origin/main: 24 sleeps).
  S3 a genuinely locked db (every read raises `database is locked` /
     `database is busy`) still pays the FULL 12-sleep ladder (pin; reversal:
     an empty lock-shape tuple zeroes it).
  S4 `_end_run_turns`' exit-dial ladder over a schema-mismatched db: ZERO
     sleeps (RED at origin/main: 12 sleeps).
  S5 the old-schema `no such column` FALLBACK (tool_call_count absent,
     api-only select) still answers `ok` with zero sleeps (pin: the
     classifier must stay BEHIND the inner fallback, not replace it).
  S6 pinned-spawn fold: (a) durable corruption answers `unknown` with ZERO
     re-probe sleeps (RED at origin/main: one 0.2 s retry per unreadable
     home); (b) a transient `database is locked` STILL takes the bounded
     re-probe (est-sy342.119 item 5 F3: the lock must stay retryable
     through the same classifier — pin, and reversal B: treat locked as
     final and S6b goes to 0 sleeps); (c) est-sy342.129 HOLD FU-2: the
     fold's OWN read classifies — a `sessions` table without a `title`
     column answers `unknown` with ZERO sleeps (RED at origin/main: the
     second-connect proxy passes and pays the 0.2 s re-probe).
  (S7/S8 — item 3's mirror-consumed proof and dead-write removal — land in
   the next commit on this branch, appended below this file's S9 section.)
  S9 (item 4 pin): carrier-only prior-attempt evidence (a redrive-history
     row, no node record) over a READABLE billing row that accrues across
     the window refuses typed `owner_turn_live` — the pin #931 FU-4 named
     as missing (green at origin/main by design; reversal C: gate the
     owner-turn call on `state != "ok"` only, and S9 goes red while S1/S2
     stay green — the readable half is what this leg owns).
  S10/S11 (est-sy342.129 MERGE FU-2, the review probe's C5a/C5b): a refused
     re-drive whose `node.retry_refused` append raises (events.jsonl is a
     directory / chmod-000) still RETURNS the typed precondition refusal —
     the record is the verdict, the event is evidence. RED at origin/main:
     IsADirectoryError / PermissionError escapes and the ladder caller
     gets an untyped exception (reversal: delete the guard around the
     append and these two legs go red at head).
"""
import json
import os
import shutil
import sqlite3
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
          "(red at origin/main: 24 — the front read plus the gate's own read)",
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
          "(red at origin/main: 24)", sleeps == [], f"sleeps={len(sleeps)}")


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
          "silent degradation unchanged (red at origin/main: 12)",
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
          "re-probe sleeps (red at origin/main: one 0.2 s retry per unreadable "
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
          "unknown (None) with ZERO re-probe sleeps (RED at origin/main: the "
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
          "origin/main: meta carries _wake_native_endpoint)",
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
          "retry_refused append raises IsADirectoryError; RED at origin/"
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
          " RED at origin/main: IsADirectoryError/PermissionError escapes)",
          isinstance(out, dict) and out.get("error_class") == "precondition"
          and out.get("retry_refused") == "evidence_unreadable"
          and out.get("status") == "failed" and "raised" not in out,
          json.dumps(out)[:200])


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
    # (a) classifier half, by MESSAGE (the leg's prescribed shape): the
    # rollback-journal recovery failure a ro reader can raise over a crashed
    # writer's hot journal is DETERMINISTIC. Measured per-shape: this seat's
    # sqlite 3.53.1 recovers a ro hot-journal read WITHOUT raising (the #944
    # review seat measured the raise on its build), so the file shape is
    # version-dependent and the pin is the synthetic message, not a fixture.
    check("S12a classifier: 'attempt to write a readonly database' is FINAL "
          "(reversal: add the shape to _SQLITE_LOCK_SHAPES and this row "
          "reddens)",
          wf._sqlite_error_is_final(sqlite3.OperationalError(
              "attempt to write a readonly database")) is True)
    # (b) ladder half: the wall-kill gate read over that raise pays ZERO
    # sleeps and degrades unreadable — the shape the OLD ladder comment
    # ("a ro reader on a writer's hot journal raises INSTANTLY") wrongly
    # suggested was lock-like. RED at origin/main: the pre-#944 ladder sleeps
    # 12x on ANY sqlite3.Error (this leg is the deterministic-message
    # sibling of S3's lock shapes).
    rows, state = None, None
    sleeps = []
    with patch("sqlite3.connect",
               RaiseConnect("attempt to write a readonly database")), \
         patch.object(wf.time, "sleep", sleeps.append):
        rows, state = wf._lane_turn_rows("wf:s12:n:", home)
    check("S12b wall-kill gate read over the hot-journal shape: 0 retries, "
          "state unreadable (RED at origin/main: 12 sleeps; reversal: "
          "_SQLITE_LOCK_SHAPES gaining the readonly shape reddens this and "
          "S12a)",
          rows is None and state == "unreadable" and sleeps == [],
          f"state={state} sleeps={len(sleeps)}")


def main():
    rows = (row_S1_schema, row_S2_unreadable_file, row_S3_locked_still_retries,
            row_S4_end_run_turns, row_S5_old_schema_fallback, row_S6_strip_fold,
            row_S7_mirror_consumed, row_S8_dead_write,
            row_S10_events_is_dir, row_S11_events_unwritable,
            row_S12_hot_journal,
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
