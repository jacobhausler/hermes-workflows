#!/usr/bin/env python3
"""est-sy342.5 — a wall-killed attempt must not leave its OWNER-SIDE TURN running.

The defect (measured 2026-12-05 on the estate, twice; re-probed 2026-12-08 at
origin/main 2f99f46a): the runner kills the child CLI, banks the corpse, and the
bounded auto-retry spawns attempt 2 into the SAME lane. The dead attempt's turn
lives in the always-on owner (gateway) process, not in the CLI, so it keeps
running: its sessions row stays un-ended, its `api_call_count` keeps climbing,
and it keeps issuing terminal commands in the lane checkout. Two writers, one
checkout, neither aware of the other — both ledgers unusable.

The shipped halves this row consumes: `wake_native.cancel_attempts` (est-orcj9.121,
#874) ends a turn by canonical session id with an idle readback, and the door's
stop path already dials it. What was missing is the RUNNER's own kill sites and
the gate in front of the next attempt:

  * every kill site dials the cancel for the dead attempt's canonical session;
  * the retry's spawn is gated on PROOF the owner-side turn ended — an idle
    readback, or no activity delta across the bound (knob
    `owner_turn_proof_s`; est-sy342.102 H1: the UNSET default derives from
    the core heartbeat cadence, floored at 135 s);
  * the proof rides the retry's spawn record (`node.retry` event + the
    attempts_log entry + the merged record);
  * an unprovable turn REFUSES the re-drive typed instead of putting a second
    writer in the lane (the `lane_wreckage` shape for a dirty tree).

Rows (the fake gateway models the bead's shape: an un-ended sessions row is a
LIVE turn and bills the next observation):
  R1 wall death, dial settles the turn     -> proof=ended_readback, re-drive happens,
                                              proof rides node.retry + attempts_log +
                                              record, and the row stops accruing
  R2 wall death, turn keeps accruing       -> typed refusal, ZERO respawns, death class
                                              rides, budget untouched, delta recorded
  R3 quiet un-ended row against a reachable-but-unsettling owner -> proof=quiet_window after the bound
  R4 no open row at all                    -> re-drive exactly as today, NO claim stamped
  R5 no state.db (no canonical authority)  -> re-drive as today (honest absence, the
                                              #102 neighborhood law), no claim
  R6 db present but unreadable             -> typed refusal naming the evidence gap
  R7 the transient ladder takes the same gate (accruing row refuses; absent row re-drives)
  R8 the dial answers `stale` while the row keeps billing -> NOT proof: typed
                                              refusal, zero respawns (hold B1)
  K1 a tree_kill dialls this lane's open turn and nothing else (both skey forms)
  K3 the #61 completeness gate ITSELF (a live descendant at exit-0) dials and
     records node.turn_cancel — the caller-side teeth hold B3 asked for
  K2 the runner's term kill dials every open turn of the run before it leaves
  E  subprocess e2e: a fake child whose CLI dies at the wall while a detached
     holder keeps the turn billing -> ONE child spawn only, typed refusal, and the
     row is still climbing at the end (the second writer never entered the lane)
  F  subprocess e2e: the same wall death against a quiet turn -> the re-drive happens
     and its node.retry event carries the proof
  G  subprocess e2e (hold B2): a wall death with NO re-drive after it
     (retry.bounded: 0) against a cancel-honouring fake gateway -> the dial
     fires AT THE KILL SITE: node.turn_cancel(why=wall_kill) after
     node.banked and zero accrual past it (the bead's acceptance)
 est-sy342.102 (the carry row) adds, one leg per open item:
  R9 transient-ladder proof rides the attempts_log entry AND the record (F3)
  R6x _end_run_turns range bound: underscore-sibling and case-sibling runs
      keep their open rows (F6)
  K4 the boot/revive reaper's wall kill dials at the adopt site (F8)
  K5 the kill-site verdict mirrors into the re-drive pass: proof ended_at_kill
      on all three carriers (F7)
  R10 absent gateway OVER A FOSSIL ROW passes instantly (gateway_absent);
      absent gateway over a FRESH row still pays the window — leg E survives (F4)
  R11 a stop-truncated window is labelled stopped_before_bound (F5)
  R12 a parked tool call (frozen api, advancing tool counter) is LIVE (F1)
  R13 a heartbeat-only park — the installed core's real shape (api AND tool
      counters frozen, last_activity_at beating) — is LIVE; and the unset-knob
      proof window is max(2x core heartbeat cadence + 15, 135) s, explicit
      knob honoured un-floored (F1, hold 7560026941)
  F2 the re-drive's FIRST spawn is gated: the real _drive_retry_ladders driven
      with the prior attempt's row open (the reviewer's f2_probe shape) takes
      the gate before spawn() — a quiet prior row admits, a billing prior row
      refuses typed with ZERO spawns (F2 re-drive half, hold 7560026941)
  B1 the front gate refuses ONLY on positive evidence of a prior attempt: a
      fresh node and a fresh fan item over an UNREADABLE state.db spawn (red
      at 8da4f100 — the hosted ps8i9/3acn/sched_live-legI face), while a
      re-drive whose run holds the prior attempt still refuses evidence_unreadable
      (hold 7562226810 B1)
  B2 the prior-attempt check gates the WHOLE front gate: a fresh node, a fresh
      fan item and a fresh node with no events.jsonl reach their spawn over a
      legI stub-schema state.db with ZERO _lane_turn_rows calls and ZERO
      sleeps (red at 7fd8fe92: 1 call, 12 sleeps — the legI interleave cost);
      and each prior-attempt CARRIER alone (committed record; redrive-history)
      still reads the authority and refuses evidence_unreadable (hold
      7563712027 B2; pins review follow-up 2's surviving mutations)
  F9 (in row G): the accrual pin is re-anchored from the floored bank stamp
      to the row's own end stamp, margin 2.0 s -> 0.5 s (F9)
  F10 is latency-only by the row's own words; the runner-exit dial keeps its
      live probe in the PR receipt.
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402
# The #762 launch-env helper lives under tests/fixtures/, which the shipped
# package's import path does not carry — spec-load it (the
# test_lane_wreckage_retry_orcj9_383 shape). A top-level
# `from wf_spawn_isolation_762 import …` would ship a test the unpacked ZIP
# cannot import: test_packaging's #105 import-closure leg probes root, tests/
# and dashboard/ only, and the ZIP carries the helper only at its fixtures
# path (the tests/test_*.py glob cannot reach a non-test module name).
_spec = importlib.util.spec_from_file_location(
    "wf_spawn_isolation_762_sy3425", HERE / "fixtures" / "wf_spawn_isolation_762.py")
_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helper)
launch_env = _helper.launch_env

FAILS = []


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        FAILS.append(name)


# ------------------------------------------------------------------ fake state.db
DDL = ("create table if not exists sessions (id text primary key,"
       " title text, model text, billing_provider text,"
       " input_tokens int, output_tokens int, cache_read_tokens int,"
       " reasoning_tokens int, api_call_count int, tool_call_count int,"
       " estimated_cost_usd real, last_activity_at real,"
       " last_activity_description text, ended_at real, started_at real,"
       " runtime_generation int, expired_at real)")


def make_db(home):
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(home / "state.db"))
    c.execute(DDL)
    c.commit()
    c.close()
    return home / "state.db"


def put_row(db, title, api=1, tools=1, ended=None, sid=None):
    c = sqlite3.connect(str(db))
    c.execute("insert or replace into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid or "s-" + title, title, "fake", "fake", 0, 0, 0, 0, api, tools, 0.0,
               time.time(), "", ended, time.time() - 5, 1, None))
    c.commit()
    c.close()


def get_row(db, title):
    c = sqlite3.connect(str(db))
    try:
        r = c.execute("select api_call_count, ended_at, last_activity_at from sessions "
                      "where title=?", (title,)).fetchone()
    finally:
        c.close()
    return r


class FakeOwner:
    """The always-on owner process, as the bead describes it: an UN-ENDED sessions
    row is a live turn, and a live turn bills the next observation. `bump_on_read`
    is the deterministic clock — one api call between two looks at the DB — and
    `reachable` decides whether the cancel RPC gets through at all."""

    SCHEMA = "wake-native-admission/v1"
    CANCEL_SCHEMA = "wake-native-cancel/v1"

    def __init__(self, db, title, settle=True, reachable=True, bump_on_read=True):
        self.db, self.title = Path(db), title
        self.settle, self.reachable = settle, reachable
        self.bump_on_read = bump_on_read
        self.dials, self.budgets = [], []

    # a fake native wake needs SCHEMA + deliver() as well as the cancel seam
    def deliver(self, sid, text, tid, home):
        return {"outcome": "unavailable"}

    def _end(self):
        c = sqlite3.connect(str(self.db))
        c.execute("update sessions set ended_at=? where title=? and ended_at is null",
                  (time.time(), self.title))
        c.commit()
        c.close()

    def bump(self):
        c = sqlite3.connect(str(self.db))
        c.execute("update sessions set api_call_count=api_call_count+1, last_activity_at=? "
                  "where title=? and ended_at is null", (time.time(), self.title))
        c.commit()
        c.close()

    def cancel_attempts(self, entries, home, budget_s=None):
        self.budgets.append(budget_s)
        sess = []
        for e in entries:
            self.dials.append(e.get("session_id"))
            if not self.reachable:
                sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                             "outcome": "unresolved", "reason": "no_endpoint",
                             "cancelled_admissions": []})
                continue
            if self.settle:
                self._end()
                sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                             "outcome": "settled", "reason": "readback_idle",
                             "cancelled_admissions": []})
            else:
                sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                             "outcome": "unresolved", "reason": "budget_exhausted",
                             "cancelled_admissions": []})
        return {"schema": self.CANCEL_SCHEMA, "endpoint": self.reachable, "sessions": sess}


class StaleOwner(FakeOwner):
    """The dial's `stale` outcome (wake-native-cancel/v1): "the turn had already
    moved past the fence — we touched nothing". wake_native's stop path reports
    it APART from settled for exactly this reason: it is a claim about the
    fence, never an idle readback of this row. A row that keeps re-arming turns
    (the bead's process-exit shape) can answer `stale` while still billing."""

    def cancel_attempts(self, entries, home, budget_s=None):
        self.budgets.append(budget_s)
        for e in entries:
            self.dials.append(e.get("session_id"))
        return {"schema": self.CANCEL_SCHEMA, "endpoint": True,
                "sessions": [{"session_id": e.get("session_id"), "title": e.get("title"),
                              "outcome": "stale", "reason": "stale_generation",
                              "cancelled_admissions": [], "interrupted_generations": []}
                             for e in entries]}


def bumping(orig, owner, on):
    """Wrap the row read: an un-ended turn bills the next observation."""
    def wrapped(*a, **kw):
        rows, state = orig(*a, **kw)
        if on:
            owner.bump()
        return rows, state
    return wrapped


# ------------------------------------------------------------------ in-process rows
def run_dir(home, name, meta_over=None):
    r = Path(home) / "runs" / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": []}))
    base = {"concurrency": 1, "node_timeout": 30,
            "owner_turn_proof_s": 0.4, "owner_turn_cancel_s": 0.3}
    base.update(meta_over or {})
    (r / "run.json").write_text(json.dumps(base))
    return r


def meta_for(r, meta_over=None):
    m = json.loads((r / "run.json").read_text())
    m.update({"_run": r, "_stop": threading.Event(), "_procs_lock": threading.Lock(),
              "_retries_left": 5, "_procs": {}})
    m.update(meta_over or {})
    return m


def dead_rec(r, **over):
    rec = {"status": "failed", "error_class": "timeout", "error": "timeout after 2s",
           "raw": "wall", "log_path": "logs/w.a0.log", "spawn": 0,
           "skey": "wf:wt:w:ab12cd34.nonce01", "attempts": 1,
           "profile_home": str(Path(r).parent.parent),
           "banked": str(Path(r) / "nodes" / "w.corpus")}
    rec.update(over)
    return rec


def events(r, kind):
    p = Path(r) / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()
            and json.loads(l)["event"] == kind]


def drive_bounded(home, rec, owner, node=None, bump=True, meta_over=None, tag="bounded"):
    """One pass of the bounded ladder with every OTHER guard pinned open, so the
    owner-turn gate is the only variable (the est-orcj9.383 probe shape)."""
    r = run_dir(home, f"runs-{tag}", meta_over)
    calls = []

    def respawn(**kw):
        calls.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                "skey": rec.get("skey"), "attempts": 2}

    meta = meta_for(r)
    orig = wf._lane_turn_rows
    with patch.object(wf, "_tool_progress", return_value=True), \
         patch.object(wf, "_BOUNDED_RETRY_BACKOFF", 0), \
         patch.object(wf, "_isolate_prior", return_value=None), \
         patch.object(wf, "_attempt_counts", return_value={}), \
         patch.object(wf, "_lane_turn_rows", bumping(orig, owner, bump)), \
         patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        out = wf._bounded_retry(meta, rec, respawn, "node",
                                {"node": "w", "index": None}, node=node or {"id": "w"})
    return out, calls, meta, r


def row_R1_settled(home):
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7)
    owner = FakeOwner(db, title, settle=True, bump_on_read=True)
    t0 = time.monotonic()
    out, calls, meta, r = drive_bounded(home, dead_rec(home / "runs" / "runs-r1"), owner, tag="r1")
    waited = time.monotonic() - t0
    check("R1 the dead attempt's turn was dialled through the merged cancel",
          owner.dials == ["s-" + title], repr(owner.dials))
    check("R1 the dial stayed inside the cancel bound",
          all(isinstance(b, (int, float)) and b <= 0.3 for b in owner.budgets),
          repr(owner.budgets))
    check("R1 the re-drive still happens", len(calls) == 1 and out.get("status") == "done")
    evs = events(r, "node.retry")
    proof = (evs[0].get("owner_turn") or {}) if evs else {}
    # The claim is the deterministic marker, not a wall proxy: the settled
    # readback pays ZERO patience window (proof.waited_s 0.0). Wall bounds
    # redden under CI co-residency while waited_s stays 0.0 (measured 10.77 s
    # against a 5 s bound), so no wall bound is asserted here.
    check("R1 the settled readback cost no patience window",
          proof.get("waited_s") == 0.0,
          f"waited_s={proof.get('waited_s')} wall={waited:.2f}s")
    check("R1 the retry's spawn record carries the ended-turn proof",
          len(evs) == 1 and proof.get("proof") == "ended_readback", json.dumps(evs[:1]))
    check("R1 the proof names the session it fenced",
          [s.get("title") for s in proof.get("sessions") or []] == [title],
          json.dumps(proof))
    check("R1 the attempts_log entry carries the same proof",
          ((out.get("attempts_log") or [{}])[0].get("owner_turn") or {}).get("proof")
          == "ended_readback", json.dumps(out.get("attempts_log")))
    check("R1 the merged record carries it too",
          (out.get("owner_turn") or {}).get("proof") == "ended_readback")
    row = get_row(db, title)
    check("R1 no api_call_count increase after the bank (the bead's acceptance)",
          row[0] == 8 and row[1] is not None, repr(row))
    check("R1 the ended turn accrues nothing across a second look",
          get_row(db, title) == row, repr(get_row(db, title)))


def row_R2_live_turn(home):
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7)
    owner = FakeOwner(db, title, settle=False)
    out, calls, meta, r = drive_bounded(home, dead_rec(home / "runs" / "runs-r2"), owner, tag="r2")
    check("R2 a live owner-side turn admits NO second writer", calls == [], repr(calls))
    check("R2 the refusal keeps the wall death's class",
          out.get("error_class") == "timeout" and out.get("status") == "failed")
    check("R2 the refusal is typed and names the live turn",
          out.get("retry_refused") == "owner_turn_live"
          and "owner" in out.get("error", "").lower(), json.dumps(out)[:300])
    entry = (out.get("attempts_log") or [{}])[-1]
    check("R2 the ledger carries the typed refusal",
          entry.get("retry_refused") == "owner_turn_live" and entry.get("error_class")
          == "timeout", json.dumps(out.get("attempts_log")))
    check("R2 the corpse pointer still rides the refusal",
          entry.get("banked") == out.get("banked"))
    evs = events(r, "node.retry_refused")
    check("R2 node.retry_refused logged with the observed delta",
          len(evs) == 1 and (evs[0].get("owner_turn") or {}).get("refused")
          == "owner_turn_live", json.dumps(evs[:1]))
    check("R2 the refusal happens BEFORE the budget draw", meta["_retries_left"] == 5)
    check("R2 no re-drive event (the rung was never taken)", events(r, "node.retry") == [])
    row = get_row(db, title)
    check("R2 the turn is still un-ended and still billing",
          row[0] > 7 and row[1] is None, repr(row))


def row_R3_quiet(home):
    # est-sy342.102 F4 reshaped this row: the unreachable-dial case it used
    # to cover is now proven-absent and passes instantly (row R10), so the
    # full-window quiet_window claim is reserved for what it honestly tests:
    # a REACHABLE owner that could not end the turn inside the cancel budget.
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7)
    owner = FakeOwner(db, title, settle=False, reachable=True)
    t0 = time.monotonic()
    out, calls, _meta, r = drive_bounded(home, dead_rec(home / "runs" / "runs-r3"), owner,
                                         bump=False, tag="r3")
    waited = time.monotonic() - t0
    check("R3 a quiet un-ended row still re-drives", len(calls) == 1
          and out.get("status") == "done")
    evs = events(r, "node.retry")
    proof = (evs[0].get("owner_turn") or {}) if evs else {}
    check("R3 the proof is the no-delta window", proof.get("proof") == "quiet_window",
          json.dumps(evs[:1]))
    check("R3 the window is the bound, and bounded",
          0.4 <= proof.get("waited_s", 0) <= 3.0, repr(proof.get("waited_s")))
    # No wall bound here: the driver wall includes process/harness overhead and
    # reds under CI co-residency (measured 9.18 s against 5 s while the
    # engine's own recorded proof window stayed 0.401 s). The rule is that the
    # bounded window was paid ONCE: one retry event and one respawn call.
    check("R3 the wall paid the window once",
          len(evs) == 1 and len(calls) == 1,
          f"retry_events={len(evs)} respawn_calls={len(calls)} wall={waited:.2f}s")


def row_R4_no_open_row(home):
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7, ended=time.time() - 1)
    owner = FakeOwner(db, title)
    out, calls, _meta, r = drive_bounded(home, dead_rec(home / "runs" / "runs-r4"), owner, tag="r4")
    check("R4 an already-ended turn re-drives untouched", len(calls) == 1
          and out.get("status") == "done")
    check("R4 nothing was dialled (no open turn to fence)", owner.dials == [])
    evs = events(r, "node.retry")
    check("R4 no proof claim is stamped where there was nothing to prove",
          len(evs) == 1 and "owner_turn" not in evs[0], json.dumps(evs[:1]))


def row_R5_no_db(home):
    home = Path(home) / "nodefault"
    make_db(home / "sibling")           # a DB elsewhere proves the read is home-scoped
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    owner = FakeOwner(home / "state.db", title)
    rec = dead_rec(home / "runs" / "runs-r5")
    rec["profile_home"] = str(home)
    out, calls, _meta, r = drive_bounded(home, rec, owner, bump=False, tag="r5")
    check("R5 no state.db = no canonical authority: the re-drive rides today's path",
          len(calls) == 1 and out.get("status") == "done")
    check("R5 no dial was attempted against an absent authority", owner.dials == [])
    evs = events(r, "node.retry")
    check("R5 honest absence stamps no claim",
          len(evs) == 1 and "owner_turn" not in evs[0])


def row_R6_unreadable(home):
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7)
    owner = FakeOwner(db, title, settle=False)
    orig = wf._lane_turn_rows

    def broken(*a, **kw):
        return None, "unreadable"

    r = run_dir(home, "runs-r6")
    calls = []

    def respawn(**kw):
        calls.append(kw)
        return {"status": "done", "output": {}, "spawn": 1}

    meta = meta_for(r)
    with patch.object(wf, "_tool_progress", return_value=True), \
         patch.object(wf, "_BOUNDED_RETRY_BACKOFF", 0), \
         patch.object(wf, "_isolate_prior", return_value=None), \
         patch.object(wf, "_attempt_counts", return_value={}), \
         patch.object(wf, "_lane_turn_rows", broken), \
         patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        out = wf._bounded_retry(meta, dead_rec(r), respawn, "node", {"node": "w"},
                                node={"id": "w"})
    check("R6 an unreadable authority never buys a second writer", calls == [])
    check("R6 the refusal names the evidence gap",
          out.get("retry_refused") == "evidence_unreadable", json.dumps(out)[:300])
    check("R6 no dial was claimed as a proof",
          (events(r, "node.retry_refused")[0].get("owner_turn") or {}).get("refused")
          == "evidence_unreadable", json.dumps(events(r, "node.retry_refused")))
    del orig


def row_R7_transient(home):
    """The transient ladder takes the SAME gate: a wall of transport deaths whose
    session row is still billing must not put attempt 2 into the lane."""
    def drive(rec, owner, bump):
        r = run_dir(home, f"runs-r7-{tag}")
        calls = []

        def respawn(**kw):
            calls.append(kw)
            return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                    "skey": rec.get("skey"), "attempts": 2}

        meta = meta_for(r)
        orig = wf._lane_turn_rows
        with patch.object(wf, "_attempt_api_calls", return_value=0), \
             patch.object(wf, "_retry_sleep", lambda *a, **kw: 0), \
             patch.object(wf, "_isolate_prior", return_value=None), \
             patch.object(wf, "_attempt_counts", return_value={}), \
             patch.object(wf, "_lane_turn_rows", bumping(orig, owner, bump)), \
             patch.object(wf, "_WAKE_NATIVE", owner), \
             patch.object(wf, "_WAKE_NATIVE_TRIED", True):
            out = wf._transient_retry(meta, rec, respawn, "node", {"node": "w"},
                                      node={"id": "w", "retry": {"transient": 2}})
        return out, calls, r

    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=0, tools=0)
    owner = FakeOwner(db, title, settle=False)
    rec = dead_rec(home / "runs" / "runs-r7a", error_class="transport", raw="")
    tag = "live"
    out, calls, r = drive(rec, owner, True)
    check("R7 the transient ladder refuses onto a live owner-side turn", calls == [])
    check("R7 the refusal keeps the transport death (no demotion invented)",
          out.get("error_class") == "transport"
          and (out.get("attempts_log") or [{}])[-1].get("retry_refused")
          == "owner_turn_live", json.dumps(out)[:400])
    check("R7 the cancel was still dialled — the turn is ended, not ignored",
          owner.dials == ["s-" + title], repr(owner.dials))
    check("R7 the refusal event is pinned", bool(events(r, "node.retry_refused")))

    put_row(db, title, api=0, tools=0, ended=time.time())
    owner2 = FakeOwner(db, title)
    tag = "ended"
    out2, calls2, r2 = drive(dead_rec(home / "runs" / "runs-r7b", error_class="transport", raw=""),
                             owner2, False)
    check("R7 an ended turn re-drives byte-identically (no claim stamped)",
          len(calls2) == 1 and "owner_turn" not in (events(r2, "node.retrying") or [{}])[0],
          json.dumps(events(r2, "node.retrying")))
    check("R7 no dial for a turn the authority already ended", owner2.dials == [])


def row_R8_stale_billing(home):
    """B1 (hold 7542353791): a `stale` dial verdict is NOT proof the turn ended.
    The row keeps billing (api rises, ended_at null) — the gate must fall
    through to the quiet window, observe the delta, and refuse."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=7)
    owner = StaleOwner(db, title, settle=False, bump_on_read=True)
    out, calls, meta, r = drive_bounded(home, dead_rec(home / "runs" / "runs-r8"), owner, tag="r8")
    check("R8 a `stale` dial admits NO second writer — zero respawns", calls == [], repr(calls))
    check("R8 the gate refuses owner_turn_live, keeping the wall death's class",
          out.get("retry_refused") == "owner_turn_live"
          and out.get("error_class") == "timeout" and out.get("status") == "failed",
          json.dumps(out)[:300])
    evs = events(r, "node.retry_refused")
    check("R8 the refusal carries the dial's stale verdict as the rejected claim",
          len(evs) == 1
          and [s.get("outcome") for s in (evs[0].get("owner_turn") or {}).get(
              "cancel", {}).get("sessions", [])] == ["stale"],
          json.dumps(evs[:1]))
    check("R8 the refusal happens BEFORE the budget draw", meta["_retries_left"] == 5)
    check("R8 no re-drive event (the rung was never taken)", events(r, "node.retry") == [])
    row = get_row(db, title)
    check("R8 the row is still un-ended and still billing",
          row[0] > 7 and row[1] is None, repr(row))


def row_R9_transient_proof(home):
    """F3 (hold 7542353791): the transient ladder's owner-turn proof must
    ride all three places the bounded ladder carries it — the node.retrying
    event (already true), the attempts_log entry, and the merged record.
    A settled dial on an open row passes the gate; the ladder's ledger and
    the winner's record must both show WHY attempt 2 was admissible."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=0, tools=0)
    owner = FakeOwner(db, title, settle=True, bump_on_read=False)
    r = run_dir(home, "runs-r9")
    calls = []

    def respawn(**kw):
        calls.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                "skey": "wf:wt:w:ab12cd34.nonce01", "attempts": 2}

    rec = {"status": "failed", "error_class": "transport", "error": "transport",
           "raw": "", "log_path": "logs/w.a0.log", "spawn": 0,
           "skey": "wf:wt:w:ab12cd34.nonce01", "attempts": 1,
           "profile_home": str(Path(r).parent.parent)}
    meta = meta_for(r)
    orig = wf._lane_turn_rows
    with patch.object(wf, "_attempt_api_calls", return_value=0), \
         patch.object(wf, "_retry_sleep", lambda *a, **kw: 0), \
         patch.object(wf, "_isolate_prior", return_value=None), \
         patch.object(wf, "_attempt_counts", return_value={}), \
         patch.object(wf, "_lane_turn_rows", bumping(orig, owner, False)), \
         patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        out = wf._transient_retry(meta, rec, respawn, "node", {"node": "w"},
                                  node={"id": "w", "retry": {"transient": 2}})
    evs = events(r, "node.retrying")
    check("R9 the retrying event carries the ended-turn proof",
          bool(evs) and (evs[0].get("owner_turn") or {}).get("proof")
          == "ended_readback", json.dumps(evs[:1]))
    entry = (out.get("attempts_log") or [{}])[0]
    check("R9 the attempts_log entry carries the proof (red at origin/main)",
          (entry.get("owner_turn") or {}).get("proof") == "ended_readback",
          json.dumps(out.get("attempts_log")))
    check("R9 the merged record carries the proof (red at origin/main)",
          (out.get("owner_turn") or {}).get("proof") == "ended_readback",
          json.dumps({k: out.get(k) for k in ("status", "error_class")}))
    check("R9 the re-drive happened", len(calls) == 1 and out.get("status") == "done")


def row_R10_gateway_absent(home):
    """F4 (carry of hold 7542353791): when the dial PROVES the owner process
    is not there — wake_native's `endpoint: False`, the discover()-found-
    nothing shape (wake_native.py:533) — AND the open row is FRESHER-STALE
    (last written further back than the window we would pay), the row is a
    fossil and the gate passes without paying owner_turn_proof_s. Absence
    alone must NOT skip: leg E bills its row with no discoverable endpoint,
    and that refusal is est-sy342.5's acceptance. origin/main has no skip at
    all — the default 60 s bound drove the 150 s / 78 s walls (hold F4)."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=5, tools=2)
    c = sqlite3.connect(str(db))
    c.execute("update sessions set last_activity_at=? where title=?",
              (time.time() - 3600, title))       # a full hour old
    c.commit()
    c.close()
    owner = FakeOwner(db, title, settle=False, reachable=False)
    r = run_dir(home, "runs-r10")
    meta = meta_for(r)
    t0 = time.monotonic()
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._owner_turn_gate(meta, dead_rec(r))
    waited = time.monotonic() - t0
    check("R10 a proven-absent gateway over a fossil row short-circuits the gate"
          " (red at origin/main)",
          out.get("pass") is True and (out.get("proof") or {}).get("proof") == "gateway_absent",
          json.dumps(out))
    check("R10 the absence pass did not pay the proof window",
          waited < wf._owner_turn_proof_s(meta_for(r)) * 0.5, f"waited={waited:.2f}")
    check("R10 the pass names the no-endpoint verdicts it passed on",
          all(s.get("reason") == "no_endpoint"
              for s in (out.get("proof") or {}).get("sessions") or [{}]),
          json.dumps(out.get("proof")))
    # The soundness half: an ABSENT gateway over a FRESH row is leg E's shape
    # — someone is writing. The window is paid, and a no-delta window still
    # passes as quiet_window, never as the absence skip.
    fresh_at = time.time()
    c = sqlite3.connect(str(db))
    c.execute("update sessions set last_activity_at=? where title=?",
              (fresh_at, title))
    c.commit()
    c.close()
    r2 = run_dir(home, "runs-r10b")
    # Slow commits or fixture setup can age the row past the 0.4 s window.
    # Fix only the runner's wall clock; the observation deadline stays monotonic.
    t1 = time.monotonic()
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r2).parent.parent), \
         patch.object(wf, "time", wraps=time) as clock:
        clock.time.return_value = fresh_at
        out2 = wf._owner_turn_gate(meta_for(r2), dead_rec(r2))
    paid = time.monotonic() - t1
    check("R10 an absent gateway over a FRESH row still pays the window"
          " (leg E preserved)",
          out2.get("pass") is True and (out2.get("proof") or {}).get("proof")
          == "quiet_window" and paid >= wf._owner_turn_proof_s(meta_for(r2)),
          json.dumps({"proof": (out2.get("proof") or {}).get("proof"),
                      "paid": round(paid, 2)}))


def row_R11_stop_label(home):
    """F5 (carry of hold 7542353791): the observation loop's stop-break leaves
    the window UNOBSERVED, yet the fall-through labelled the pass
    `quiet_window` — a full-observation claim the run never made. The honest
    label is `stopped_before_bound`. origin/main ships the lie."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=5)
    owner = FakeOwner(db, title, settle=False)   # reachable, never settles
    r = run_dir(home, "runs-r11")
    meta = meta_for(r)
    meta["_stop"].set()
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._owner_turn_gate(meta, dead_rec(r))
    check("R11 a stop-truncated window is labelled for what it was (red at origin/main)",
          out.get("pass") is True and (out.get("proof") or {}).get("proof")
          == "stopped_before_bound", json.dumps(out))


def row_R12_tool_park(home):
    """F1 (carry of hold 7542353791): the window observed api_call_count
    ONLY — a turn parked in one long tool call shows no api delta and read
    quiet while it was demonstrably still RUNNING. The fake parks exactly
    that way: the api counter frozen, the tool counter advancing mid-window.
    A row whose tool counter moved is LIVE, not quiet. origin/main passes it
    as quiet_window and admits the second writer."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=5, tools=3)
    owner = FakeOwner(db, title, settle=False, bump_on_read=False)

    def park():
        time.sleep(0.1)                       # inside the observation window
        c = sqlite3.connect(str(db), timeout=2.0)
        c.execute("update sessions set tool_call_count=9, last_activity_at=? "
                  "where title=?", (time.time(), title))
        c.commit()
        c.close()

    th = threading.Thread(target=park)
    th.start()
    r = run_dir(home, "runs-r12")
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._owner_turn_gate(meta_for(r), dead_rec(r))
    th.join()
    ob = (out.get("payload") or {}).get("observed") or {}
    check("R12 a parked tool call is not quiet (red at origin/main: pass + quiet_window)",
          out.get("pass") is False and out.get("refused") == "owner_turn_live",
          json.dumps({k: out.get(k) for k in ("pass", "refused")}))
    check("R12 the refusal names the tool-counter delta it saw",
          ob.get("tool_calls_at_dial") == 3 and ob.get("tool_calls_after") == 9,
          json.dumps(ob))


def row_R13_heartbeat_park(home):
    """H1 (est-sy342.102, hold 7560026941): the installed core moves NEITHER
    counter during one tool call — api_call_count and tool_call_count both
    move only when a message is inserted
    (persistence/sqlite/conversation/_store/messages.py::_bump_session_counters).
    The only witness that moves while a tool runs is the sessions.last_activity_at
    heartbeat (agent/session_activity.py, SESSION_ACTIVITY_HEARTBEAT_MIN_INTERVAL_SECONDS,
    contract >= 30 s, measured 60.5–64.5 s gaps on a live served turn). The
    fake parks exactly that way: both counters frozen the whole window, ONE
    heartbeat beat mid-window. origin/main and c703c8ad both pass it as
    quiet_window and admit the second writer — the bead's own incident (spawn 0
    inside a full local suite). The window must also exceed the cadence: the
    unset-knob default is max(2x cadence + margin, 135) s; an explicit
    owner_turn_proof_s knob — every other row in this file — is honoured
    un-floored, so the observation stays testable and operator-shortenable."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    put_row(db, title, api=13, tools=16)      # the reviewer's measured counters
    owner = FakeOwner(db, title, settle=False, bump_on_read=False)

    def beat():
        time.sleep(0.15)                      # inside the 0.4 s window
        c = sqlite3.connect(str(db), timeout=2.0)
        c.execute("update sessions set last_activity_at=? where title=?",
                  (time.time(), title))
        c.commit()
        c.close()

    th = threading.Thread(target=beat)
    th.start()
    r = run_dir(home, "runs-r13")
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._owner_turn_gate(meta_for(r), dead_rec(r))
    th.join()
    ob = (out.get("payload") or {}).get("observed") or {}
    check("R13 a heartbeat-only park (the core's real shape) is not quiet "
          "(red at c703c8ad: pass + quiet_window)",
          out.get("pass") is False and out.get("refused") == "owner_turn_live",
          json.dumps({k: out.get(k) for k in ("pass", "refused")}))
    check("R13 the refusal names the heartbeat stamps around the beat",
          isinstance(ob.get("heartbeat_at_dial"), (int, float))
          and isinstance(ob.get("heartbeat_after"), (int, float))
          and ob["heartbeat_after"] > ob["heartbeat_at_dial"], json.dumps(ob))
    check("R13 the frozen counters still ride the observation",
          ob.get("api_calls_at_dial") == 13 and ob.get("tool_calls_after") == 16,
          json.dumps(ob))
    cad = getattr(wf, "_heartbeat_cadence_s", lambda: 60.0)()
    w = wf._owner_turn_proof_s({})
    check("R13 the unset-knob window is at least twice the heartbeat cadence "
          "plus margin, floored at 135 s (red at c703c8ad: 60 s)",
          w == max(2.0 * cad + 15.0, 135.0) and w >= 135.0,
          f"window={w} cadence={cad}")
    check("R13 an explicit owner_turn_proof_s knob is honoured un-floored",
          wf._owner_turn_proof_s({"owner_turn_proof_s": 0.4}) == 0.4)


def row_F2_redrive_front(home):
    """H2 (est-sy342.102, hold 7560026941): boot, wait and amend re-drives all
    enter _drive_retry_ladders, which called spawn() BEFORE any ladder — the
    gate inside the ladders fences only a LADDER respawn, so a re-drive's FIRST
    spawn entered the lane ungated beside the prior attempt's still-open
    owner-side row (the reviewer's f2_probe: one spawn, gate_calls [], cancel
    dials []). These rows drive the REAL _drive_retry_ladders with the prior
    attempt's row open: a quiet prior row admits the spawn WITH the gate
    consulted and the row dialled; a prior row that bills across the window
    refuses typed with ZERO spawns and no budget drawn."""
    db = make_db(home)
    r = run_dir(home, "rv2")                  # run name feeds the skey family
    meta = meta_for(r)
    sk = "wf:rv2:n:feedf00d.rv2"              # the prior attempt's spawn key
    title = sk + "#a0"                        # the launch wrote --continue <sk>
    put_row(db, title, api=40, tools=30)
    # B2 (hold 7563712027): the prior-attempt check now gates the whole front
    # gate, so the fixture carries the evidence a production re-drive always
    # has on the run's own surface — the prior generation's node.started and
    # this drive's own (logged at the head of the node pass, before the
    # ladder chain).
    wf.log(r, "node.started", node="n", skey=sk)
    wf.log(r, "node.started", node="n", skey="wf:rv2:n:feedf111.rv2")
    owner = FakeOwner(db, title, settle=False, bump_on_read=False)
    gate_calls, spawns = [], []
    orig_gate = wf._owner_turn_gate

    def spy(m, rec):
        gate_calls.append(rec.get("skey"))
        return orig_gate(m, rec)

    def spawn(**kw):
        spawns.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                "skey": sk, "attempts": 2}

    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent), \
         patch.object(wf, "_owner_turn_gate", spy), \
         patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr):
        out = wf._drive_retry_ladders(meta, spawn, "node", {"node": "n"}, {"id": "n"})
    check("F2 the re-drive's first spawn passes the owner-turn gate "
          "(red at c703c8ad: gate_calls [], zero dials)",
          len(gate_calls) == 1 and gate_calls[0] == "wf:rv2:n:", repr(gate_calls))
    check("F2 the gate dialled the prior attempt's open row",
          owner.dials == ["s-" + title], repr(owner.dials))
    check("F2 a quiet prior row still admits the re-drive",
          len(spawns) == 1 and out.get("status") == "done")

    # The billing half: the prior row accrues across the window (the bead's
    # spawn-0-in-a-suite shape) -> typed refusal, the spawn NEVER happens,
    # the rung was never taken.
    r3 = run_dir(home, "rv3")
    meta3 = meta_for(r3)
    sk3 = "wf:rv3:n:cafe0001.rv3"
    title3 = sk3 + "#a0"
    put_row(db, title3, api=40, tools=30)
    wf.log(r3, "node.started", node="n", skey=sk3)         # prior generation (B2)
    wf.log(r3, "node.started", node="n", skey="wf:rv3:n:cafe0222.rv3")
    owner3 = FakeOwner(db, title3, settle=False)      # bills the next look
    gate_calls3, spawns3 = [], []
    orig_rows = wf._lane_turn_rows

    def spawn3(**kw):
        spawns3.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                "skey": sk3, "attempts": 2}

    def spy3(m, rec):
        gate_calls3.append(rec.get("skey"))
        return orig_gate(m, rec)

    with patch.object(wf, "_WAKE_NATIVE", owner3), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r3).parent.parent), \
         patch.object(wf, "_lane_turn_rows", bumping(orig_rows, owner3, True)), \
         patch.object(wf, "_owner_turn_gate", spy3), \
         patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr):
        out3 = wf._drive_retry_ladders(meta3, spawn3, "node", {"node": "n"}, {"id": "n"})
    check("F2 a prior row that bills across the window admits NO spawn",
          spawns3 == [] and gate_calls3 == ["wf:rv3:n:"], repr(gate_calls3))
    check("F2 the refusal is typed: class precondition, refusal owner_turn_live, "
          "payload on record",
          out3.get("status") == "failed" and out3.get("error_class") == "precondition"
          and out3.get("retry_refused") == "owner_turn_live"
          and (out3.get("owner_turn") or {}).get("refused") == "owner_turn_live",
          json.dumps(out3)[:300])
    check("F2 the refusal happens BEFORE any budget draw",
          meta3["_retries_left"] == 5, repr(meta3.get("_retries_left")))
    evs = events(r3, "node.retry_refused")
    check("F2 node.retry_refused logged with the observed delta",
          len(evs) == 1 and (evs[0].get("owner_turn") or {}).get("refused")
          == "owner_turn_live", json.dumps(evs[:1]))
    entry = (out3.get("attempts_log") or [{}])[0]
    check("F2 the refusal ledger entry carries the owner_turn payload",
          entry.get("retry_refused") == "owner_turn_live"
          and (entry.get("owner_turn") or {}).get("refused") == "owner_turn_live",
          json.dumps(out3.get("attempts_log")))


def row_B1_corrupt_fresh_front(home):
    """B1 (est-sy342.102, hold 7562226810): the front gate refuses at the front
    ONLY on positive evidence of a PRIOR attempt. Over an UNREADABLE state.db
    (garbage bytes: the ro open raises and _lane_turn_rows answers `unreadable`)
    a FRESH node and a FRESH fan item hold no prior attempt in this run, so
    they take today's path and SPAWN. Red at 8da4f100: spawns [], precondition
    / evidence_unreadable — the face of the hosted ps8i9, 3acn and
    sched-live-legI reds (their stubs' sessions table lacks the `id` column,
    the other face of the same honest `unreadable`). The re-drive halves keep
    the ladder law: the same unreadable authority over a run that DOES hold a
    prior attempt for that (node, index) still refuses typed."""
    Path(home).mkdir(parents=True, exist_ok=True)
    (Path(home) / "state.db").write_bytes(b"not a sqlite file, no header at all")
    seat = patch.object(wf, "hermes_home", lambda: Path(home))
    quiesce = patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr)

    def done_spawn(bucket, sk):
        def spawn(**kw):
            bucket.append(kw)
            return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                    "skey": sk, "attempts": 1}
        return spawn

    # Fresh solo node: the current attempt's node.started is already on the
    # event stream (_run_node logs it before the ladder chain) — one row, and
    # no prior generation's row beside it.
    r1 = run_dir(home, "rb1")
    wf.log(r1, "node.started", node="n", skey="wf:rb1:n:fresh0001.rb1")
    spawns1 = []
    with seat, quiesce:
        out1 = wf._drive_retry_ladders(meta_for(r1), done_spawn(spawns1, "wf:rb1:n:fresh0001.rb1"),
                                       "node", {"node": "n"}, {"id": "n"})
    check("B1 a fresh node over an unreadable authority SPAWNS "
          "(red at 8da4f100: precondition/evidence_unreadable)",
          len(spawns1) == 1 and out1.get("status") == "done", json.dumps(out1)[:300])
    check("B1 the fresh spawn logged no front refusal",
          events(r1, "node.retry_refused") == [], json.dumps(events(r1, "node.retry_refused")))

    # Fresh fan item: the fan node's own node.started rides the stream (14511's
    # shape, skey None); item.started is logged INSIDE spawn(), after the gate,
    # so this (fan, 1) has no prior attempt.
    r2 = run_dir(home, "rb2")
    wf.log(r2, "node.started", node="fan", skey=None)
    spawns2 = []
    with seat, quiesce:
        out2 = wf._drive_retry_ladders(meta_for(r2), done_spawn(spawns2, "wf:rb2:fan:1:beef0002.rb2"),
                                       "item", {"node": "fan", "index": 1}, {"id": "fan"})
    check("B1 a fresh fan item over the unreadable authority SPAWNS",
          len(spawns2) == 1 and out2.get("status") == "done", json.dumps(out2)[:300])

    # Re-drive half (solo): this run HOLDS the prior attempt — two node.started
    # rows, the prior generation's and this re-drive's own (logged before the
    # gate at 14511) — so the unreadable authority stays fail-closed.
    r3 = run_dir(home, "rb3")
    wf.log(r3, "node.started", node="n", skey="wf:rb3:n:old00003.rb3")
    wf.log(r3, "node.started", node="n", skey="wf:rb3:n:new00004.rb3")
    spawns3 = []
    with seat, quiesce:
        out3 = wf._drive_retry_ladders(meta_for(r3), done_spawn(spawns3, "wf:rb3:n:new00004.rb3"),
                                       "node", {"node": "n"}, {"id": "n"})
    check("B1 a re-drive over the same unreadable authority still refuses typed",
          spawns3 == [] and out3.get("error_class") == "precondition"
          and out3.get("retry_refused") == "evidence_unreadable", json.dumps(out3)[:300])
    check("B1 the re-drive refusal is logged",
          len(events(r3, "node.retry_refused")) == 1, json.dumps(events(r3, "node.retry_refused")))

    # Re-drive half (item): the prior attempt's item.started rides the stream;
    # a SIBLING item never started stays fresh and spawns.
    r4 = run_dir(home, "rb4")
    meta4 = meta_for(r4)
    wf.log(r4, "node.started", node="fan", skey=None)
    wf.log(r4, "item.started", node="fan", index=1, skey="wf:rb4:fan:1:cafe0005.rb4")
    spawns4 = []
    with seat, quiesce:
        out4 = wf._drive_retry_ladders(meta4, done_spawn(spawns4, "wf:rb4:fan:1:cafe0005.rb4"),
                                       "item", {"node": "fan", "index": 1}, {"id": "fan"})
    check("B1 a fan-item re-drive over the unreadable authority still refuses",
          spawns4 == [] and out4.get("error_class") == "precondition"
          and out4.get("retry_refused") == "evidence_unreadable", json.dumps(out4)[:300])
    spawns5 = []
    with seat, quiesce:
        out5 = wf._drive_retry_ladders(meta4, done_spawn(spawns5, "wf:rb4:fan:2:cafe0006.rb4"),
                                       "item", {"node": "fan", "index": 2}, {"id": "fan"})
    check("B1 the sibling item with no prior attempt still spawns",
          len(spawns5) == 1 and out5.get("status") == "done", json.dumps(out5)[:300])


def row_B2_fresh_never_opens_db(home):
    """B2 (est-sy342.102, hold 7563712027): the prior-attempt check gates the
    WHOLE front gate, so a FRESH node or fan item never opens state.db. Red at
    7fd8fe92 over the legI stub schema (sessions with no `id` column — the
    sched_live shape): both SELECTs raise a deterministic OperationalError and
    the 12 x 50 ms lock-retry ladder burns ~0.6 s on every first spawn (the
    legI interleave red). The probe counts CALLS and sleeps, never elapsed
    time: zero of each, and the spawn still happens. The no-events.jsonl face
    doubles as the pin that a missing event stream is fresh, never
    fail-closed."""
    Path(home).mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(Path(home) / "state.db"))
    c.execute("create table sessions (title text, api_call_count int)")
    c.commit()
    c.close()
    seat = patch.object(wf, "hermes_home", lambda: Path(home))
    quiesce = patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr)
    orig_rows = wf._lane_turn_rows

    def probe(tag, r, kind, ident, node, sk):
        calls, sleeps, bucket = [], [], []

        def counter(*a, **kw):
            calls.append(a[0])
            return orig_rows(*a, **kw)

        def spawn(**kw):
            bucket.append(kw)
            return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                    "skey": sk, "attempts": 1}

        with seat, quiesce, patch.object(wf, "_lane_turn_rows", counter), \
             patch.object(wf.time, "sleep", sleeps.append):
            out = wf._drive_retry_ladders(meta_for(r), spawn, kind, ident, node)
        check(f"B2 {tag}: spawn reached with ZERO _lane_turn_rows calls and "
              f"ZERO time.sleeps (red at 7fd8fe92: 1 call, 12 sleeps)",
              len(bucket) == 1 and out.get("status") == "done"
              and calls == [] and sleeps == [],
              f"calls={calls} sleeps={sleeps} {json.dumps(out)[:160]}")
        return r

    r1 = run_dir(home, "rb6")
    wf.log(r1, "node.started", node="n", skey="wf:rb6:n:fresh0001.rb6")
    probe("fresh solo node (one node.started)", r1, "node",
          {"node": "n"}, {"id": "n"}, "wf:rb6:n:fresh0001.rb6")
    check("B2 the fresh spawn logged no front refusal",
          events(r1, "node.retry_refused") == [],
          json.dumps(events(r1, "node.retry_refused")))

    r2 = run_dir(home, "rb7")
    wf.log(r2, "node.started", node="fan", skey=None)
    probe("fresh fan item (no item.started)", r2, "item",
          {"node": "fan", "index": 1}, {"id": "fan"},
          "wf:rb7:fan:1:beef0002.rb7")

    r3 = run_dir(home, "rb8")        # no events.jsonl at all: fresh, not closed
    probe("fresh solo node with no events.jsonl", r3, "node",
          {"node": "n"}, {"id": "n"}, "wf:rb8:n:dead0003.rb8")


def row_B2_carriers_pin(home):
    """B2 (hold 7563712027, review follow-up 2): the two prior-attempt
    carriers that survived the review's mutation table — the committed record
    `nodes/<stem>.json` and the archive `<stem>.redrive-history.jsonl` — now
    gate the WHOLE front gate, so each is pinned on its own: with NO started
    events on the stream and an unreadable (stub-schema) state.db, a re-drive
    evidenced ONLY by the carrier still reads the authority and refuses
    `evidence_unreadable`. Removing either carrier branch from
    _front_gate_prior_attempt reddens its row (mutator: mut_carriers.py)."""
    Path(home).mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(Path(home) / "state.db"))
    c.execute("create table sessions (title text, api_call_count int)")
    c.commit()
    c.close()
    seat = patch.object(wf, "hermes_home", lambda: Path(home))
    quiesce = patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr)
    orig_rows = wf._lane_turn_rows

    def probe(tag, r, sk):
        calls, bucket = [], []

        def counter(*a, **kw):
            calls.append(a[0])
            return orig_rows(*a, **kw)

        def spawn(**kw):
            bucket.append(kw)
            return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                    "skey": sk, "attempts": 2}

        with seat, quiesce, patch.object(wf, "_lane_turn_rows", counter):
            out = wf._drive_retry_ladders(meta_for(r), spawn, "node",
                                          {"node": "n"}, {"id": "n"})
        check(f"B2 {tag}: re-drive reads the authority and refuses "
              f"evidence_unreadable",
              bucket == [] and out.get("error_class") == "precondition"
              and out.get("retry_refused") == "evidence_unreadable"
              and len(calls) >= 1,
              f"calls={len(calls)} {json.dumps(out)[:200]}")
        check(f"B2 {tag}: refusal logged once",
              len(events(r, "node.retry_refused")) == 1,
              json.dumps(events(r, "node.retry_refused"))[:200])

    r4 = run_dir(home, "rb9")        # committed record, ZERO started events
    (r4 / "nodes" / "n.json").write_text(json.dumps(
        {"status": "failed", "error_class": "timeout", "attempts": 1}))
    wf.log(r4, "run.blocked", reason="carrier-only face")   # stream exists, no started
    probe("committed nodes/n.json carrier", r4, "wf:rb9:n:old0004.rb9")

    r5 = run_dir(home, "rb10")       # redrive-history only, ZERO started events
    (r5 / "nodes" / "n.redrive-history.jsonl").write_text(
        json.dumps({"status": "failed", "error_class": "timeout"}) + "\n")
    wf.log(r5, "run.blocked", reason="carrier-only face")
    probe("redrive-history carrier", r5, "wf:rb10:n:old0005.rb10")


def row_B3_spawn_ledger_drive_compat(home):
    """The v1 drive marker lives outside the frozen run.json shape. New runs
    must ignore duplicate legacy started telemetry when the sidecar is present;
    old runs without it keep the started-event fallback, and pre-fix runs with
    the legacy run.json marker remain readable."""
    Path(home).mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(Path(home) / "state.db"))
    c.execute("create table sessions (title text, api_call_count int)")
    c.commit()
    c.close()

    def probe(tag, *, sidecar=False, legacy_marker=False, expect_prior):
        r = run_dir(home, tag, {"spawn_ledger_drive": 1} if legacy_marker else None)
        if sidecar:
            (r / "spawn-ledger.drive").write_text("spawn-ledger-drive/v1\n")
        wf.log(r, "node.started", node="n", skey=f"wf:{tag}:n:first")
        wf.log(r, "node.started", node="n", skey=f"wf:{tag}:n:second")
        calls = []

        def spawn(**kw):
            calls.append(kw)
            return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                    "skey": f"wf:{tag}:n:new", "attempts": 1}

        with patch.object(wf, "hermes_home", lambda: Path(home)), \
             patch.object(wf, "_final_quiesce", lambda m, rr, k, i: rr):
            out = wf._drive_retry_ladders(meta_for(r), spawn, "node",
                                          {"node": "n"}, {"id": "n"})
        if expect_prior:
            check(f"B3 {tag}: legacy event evidence still enters the prior-attempt fence",
                  calls == [] and out.get("retry_refused") == "evidence_unreadable",
                  json.dumps(out)[:220])
        else:
            check(f"B3 {tag}: drive marker prevents legacy telemetry from fencing a fresh spawn",
                  len(calls) == 1 and out.get("status") == "done",
                  json.dumps(out)[:220])

    probe("rb11-sidecar", sidecar=True, expect_prior=False)
    probe("rb12-legacy-events", expect_prior=True)
    probe("rb13-legacy-marker", legacy_marker=True, expect_prior=False)


def row_K5_kill_mirror(home):
    """F7 (carry of hold 7542353791): when the KILL SITE's dial has already
    ended the row, the re-drive gate finds no open row and passed
    `proof: None` — so node.retry and the attempts_log entry carried no
    owner_turn at all, and the settled verdict lived only on the earlier
    node.turn_cancel. The gate now mirrors the kill-site verdict into its
    own pass (proof `ended_at_kill`), and every carrier of a pass proof
    rides it. No such mirror exists at origin/main."""
    db = make_db(home)
    title = "wf:wt:w:ab12cd34.nonce01#a0"
    skey = title.rsplit("#a", 1)[0]
    put_row(db, title, api=7)
    r = run_dir(home, "runs-k5")
    (r / "nodes" / "w.json").write_text(json.dumps({
        "status": "failed", "skey": skey,
        "profile_home": str(Path(r).parent.parent)}))
    meta = meta_for(r)
    owner = FakeOwner(db, title, settle=True)
    calls = []

    def respawn(**kw):
        calls.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": 1,
                "skey": skey, "attempts": 2}

    rec = dead_rec(r)
    with patch.object(wf, "_tool_progress", return_value=True), \
         patch.object(wf, "_BOUNDED_RETRY_BACKOFF", 0), \
         patch.object(wf, "_isolate_prior", return_value=None), \
         patch.object(wf, "_attempt_counts", return_value={}), \
         patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        wf._end_lane_turns(meta, node={"id": "w"}, index=None, why="wall_kill")
        out = wf._bounded_retry(meta, rec, respawn, "node", {"node": "w"},
                                node={"id": "w"})
    check("K5 the kill-site dial ended the row", get_row(db, title)[1] is not None,
          repr(get_row(db, title)))
    check("K5 the gate re-dials nothing a dead attempt already settled",
          len(owner.dials) == 1, repr(owner.dials))
    evs = events(r, "node.retry")
    proof = (evs[0].get("owner_turn") or {}) if evs else {}
    check("K5 the retry event carries the mirrored kill-site proof (red at origin/main)",
          len(evs) == 1 and proof.get("proof") == "ended_at_kill"
          and proof.get("dialed") == [title] and proof.get("why") == "wall_kill",
          json.dumps(evs[:1]))
    check("K5 the attempts_log entry carries it (red at origin/main)",
          ((out.get("attempts_log") or [{}])[0].get("owner_turn") or {}).get("proof")
          == "ended_at_kill", json.dumps(out.get("attempts_log")))
    check("K5 the winner record carries it (red at origin/main)",
          (out.get("owner_turn") or {}).get("proof") == "ended_at_kill",
          json.dumps({k: out.get(k) for k in ("status",)}))


def row_K1_tree_kill(home):
    """The tree-kill leg: a spawn whose process tree outlived its turn gets the
    OWNER-SIDE half too, and only for its own lane."""
    db = make_db(home)
    r = run_dir(home, "runs-k1")
    meta = meta_for(r)
    mine = "wf:wt:w:ab12cd34.nonce01#a0"
    sibling = "wf:wt:w:99aa11bb.nonce02#a0"
    other = "wf:wt:other:ab12cd34.nonce03#a0"
    for t, e in ((mine, None), (sibling, None), (other, None)):
        put_row(db, t, api=3, ended=e)
    put_row(db, "wf:wt:done:ab12cd34.nonce04#a0", api=3, ended=time.time())
    owner = FakeOwner(db, mine)
    meta["_run"] = r
    rec = r / "nodes" / "w.json"
    rec.write_text(json.dumps({"status": "running", "skey": mine.rsplit("#a", 1)[0]}))
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._end_lane_turns(meta, node={"id": "w"}, index=None, why="tree_kill")
    check("K1 the tree kill dials the dead attempt's canonical session",
          owner.dials == ["s-" + mine], repr(owner.dials))
    check("K1 the dial is bounded by the configured cancel budget",
          owner.budgets and max(owner.budgets) <= 0.3, repr(owner.budgets))
    check("K1 the kill-site dial reports what it fenced",
          isinstance(out, dict) and out.get("dialed") == [mine], json.dumps(out))
    evs = events(r, "node.turn_cancel")
    check("K1 the dial is on the record", len(evs) == 1
          and evs[0].get("why") == "tree_kill", json.dumps(evs[:1]))
    check("K1 a sibling lane's open turn is untouched (attribution by the spawn record)",
          get_row(db, sibling)[1] is None and sibling not in (out or {}).get("dialed", []))
    check("K1 another node's open turn is untouched", get_row(db, other)[1] is None)
    check("K1 an ended turn is never dialled",
          "s-wf:wt:done:ab12cd34.nonce04#a0" not in owner.dials)


def row_K3_account_tree(home):
    """B3 (hold 7542353791): the _account_tree kill-site dial needs a CALLER-side
    check. K1 drives the dial seam directly and E/F never reach the exit-0
    live-descendant legs, so deleting both `tree_kill` dials left the whole PR
    test green (the hold's mutation M1). This row drives the #61 completeness
    gate itself — a live descendant must produce the dial AND the record event."""
    db = make_db(home)
    r = run_dir(home, "runs-k3")
    meta = meta_for(r)
    meta["proctree_hold_s"] = 0.05        # fail fast on the drain hold
    meta["proctree_kill_proof_s"] = 1.0
    mine = "wf:wt:w:ab12cd34.nonce01#a0"
    sibling = "wf:wt:s:99aa11bb.nonce02#a0"
    put_row(db, mine, api=3)
    put_row(db, sibling, api=3)
    (r / "nodes" / "w.json").write_text(json.dumps({
        "status": "running", "skey": mine.rsplit("#a", 1)[0],
        "profile_home": str(Path(r).parent.parent)}))
    owner = FakeOwner(db, mine)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                         start_new_session=True)      # its own group, like a spawn
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        verdict = wf._account_tree(meta, {"id": "w"}, None, 0, p.pid, set(), False)
    try:
        os.kill(p.pid, 0)
        state = Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        alive_after = state != "Z"
    except (ProcessLookupError, FileNotFoundError, IndexError):
        alive_after = False
    check("K3 a live descendant at the exit-0 gate still fails typed (verdict untouched)",
          verdict is not None and verdict[0] == "failed"
          and p.pid in (verdict[1].get("tree_descendants") or []),
          json.dumps(verdict)[:300])
    check("K3 the completeness gate's kill dials this lane's open turn",
          owner.dials == ["s-" + mine], repr(owner.dials))
    evs = events(r, "node.turn_cancel")
    check("K3 the dial is on the record with why=tree_kill",
          len(evs) == 1 and evs[0].get("why") == "tree_kill", json.dumps(evs[:1]))
    check("K3 a sibling lane's open turn is untouched",
          get_row(db, sibling)[1] is None and ("s-" + sibling) not in owner.dials)
    check("K3 the descendant was proven dead", not alive_after, f"pid={p.pid}")
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()
        p.wait()


def row_R6x_range_bound(home):
    """F6 (carry of hold 7542353791): `_end_run_turns` must dial THIS run's
    open rows only. The old `title LIKE 'wf:<run>:%'` scan let LIKE's `_`
    match any byte — a sibling run whose segment differs exactly at the
    underscore position (`aaXbb` under run `aa_bb`) — and LIKE is
    case-insensitive, so an upper-case sibling matched too. The >= / < prefix
    range (the shape _lane_turn_rows already used) is exact on both counts."""
    db = make_db(home)
    own = "wf:aa_bb:w:11223344.nonce01#a0"
    sibling_us = "wf:aaXbb:w:55667788.nonce02#a0"    # differs at the `_` slot
    sibling_uc = "wf:AA_BB:w:99aabbcc.nonce03#a0"    # case-only sibling
    for t in (own, sibling_us, sibling_uc):
        put_row(db, t, api=3)
    r = run_dir(home, "aa_bb")                       # run segment == dir name
    owner = FakeOwner(db, own, settle=True)
    meta = meta_for(r)
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        wf._end_run_turns(meta, "test")
    check("R6x the run-exit dial names only THIS run's open row",
          owner.dials == ["s-" + own], repr(owner.dials))
    check("R6x the underscore sibling run keeps its open row",
          get_row(db, sibling_us)[1] is None and ("s-" + sibling_us) not in owner.dials,
          repr(owner.dials))
    check("R6x the case-only sibling run keeps its open row",
          get_row(db, sibling_uc)[1] is None and ("s-" + sibling_uc) not in owner.dials,
          repr(owner.dials))


def row_K4_adopt_wall_kill(home):
    """F8 (est-sy342.102): the boot/revive reaper's wall-kill bank site in
    `_adopt_child` must dial the owner-side half like every other kill site.
    An adopted child that dies at its re-armed wall with no re-drive left its
    turn billing until the runner leaves (and the runner-exit dial is F2's
    unverified path). Drives the real `_adopt_child` wait: the child is live,
    its re-armed wall is already past, and both extend witnesses are quiet —
    so the adoption dies `timed_out` and the bank site runs."""
    db = make_db(home)
    r = run_dir(home, "runs-k4")
    meta = meta_for(r)
    mine = "wf:wt:w:ab12cd34.nonce01#a0"
    sibling = "wf:wt:s:99aa11bb.nonce02#a0"
    put_row(db, mine, api=3)
    put_row(db, sibling, api=3)
    # quiet extend witnesses: the row's last activity long past, no log file
    c = sqlite3.connect(str(db))
    c.execute("update sessions set last_activity_at=? where title=?",
              (time.time() - 100, mine))
    c.commit()
    c.close()
    (r / "nodes" / "w.json").write_text(json.dumps({
        "status": "running", "skey": mine.rsplit("#a", 1)[0],
        "profile_home": str(Path(r).parent.parent)}))
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                         start_new_session=True)          # its own group, like a spawn
    child = {"pid": p.pid, "skey": mine, "attempt": 0,
             "started": datetime.fromtimestamp(time.time() - 60).isoformat(),
             "log_path": str(r / "logs" / "w.a0.log")}    # absent: no extend witness
    owner = FakeOwner(db, mine, settle=True)
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        out = wf._adopt_child(meta, {"id": "w", "timeout": 2}, None, child, None)
    check("K4 the adopted wall death stands (failed/timeout)",
          out.get("status") == "failed" and out.get("error_class") == "timeout",
          json.dumps({k: out.get(k) for k in ("status", "error_class")}))
    evs = events(r, "node.turn_cancel")
    check("K4 the adopt-site wall kill dials the owner-side turn",
          len(evs) == 1 and evs[0].get("why") == "adopt_wall_kill"
          and evs[0].get("dialed") == [mine], json.dumps(evs[:1]))
    check("K4 the dial settled this attempt's row", get_row(db, mine)[1] is not None,
          repr(get_row(db, mine)))
    check("K4 a sibling lane's open turn is untouched",
          get_row(db, sibling)[1] is None and ("s-" + sibling) not in owner.dials,
          repr(owner.dials))
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()
        p.wait()


def row_K2_term_kill(home):
    """The runner-leaving leg: `_kill_registered_children` SIGKILLs the CLIs; the
    turns those CLIs owned must be ended in the same pass, or they outlive the run."""
    db = make_db(home)
    r = run_dir(home, "wt")                       # run segment of the titles == run id
    a = "wf:wt:w:ab12cd34.nonce01#a0"
    b = "wf:wt:item:ab12cd34.nonce02#a1"
    c = "wf:elsewhere:w:ab12cd34.nonce09#a0"      # another run's live lane
    for t in (a, b, c):
        put_row(db, t, api=3)
    owner = FakeOwner(db, a)
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                            start_new_session=True)
    meta = meta_for(r)
    meta["_procs"] = {"w:0": proc}
    with patch.object(wf, "_WAKE_NATIVE", owner), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "hermes_home", lambda: Path(r).parent.parent):
        wf._kill_registered_children(meta, "test")
    alive = proc.poll() is None
    check("K2 the registered child was killed", not alive)
    check("K2 every open turn of the run was dialled before the runner left",
          sorted(owner.dials) == sorted(["s-" + a, "s-" + b]), repr(owner.dials))
    check("K2 another run's open lane was not touched",
          get_row(db, c)[1] is None and ("s-" + c) not in owner.dials, repr(owner.dials))


# ------------------------------------------------------------------ subprocess e2e
HOLD = r'''
import os, sqlite3, sys, time
db, title, hold_s, step_s, ready = (sys.argv[1], sys.argv[2], float(sys.argv[3]),
                                    float(sys.argv[4]), sys.argv[5])
DDL = ("create table if not exists sessions (id text primary key, title text, model text,"
       " billing_provider text, input_tokens int, output_tokens int, cache_read_tokens int,"
       " reasoning_tokens int, api_call_count int, tool_call_count int,"
       " estimated_cost_usd real, last_activity_at real, last_activity_description text,"
       " ended_at real, started_at real, runtime_generation int, expired_at real)")
for _ in range(80):
    try:
        c = sqlite3.connect(db, timeout=0.25)
        c.execute(DDL)
        c.execute("insert or replace into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("s-" + title, title, "fake", "fake", 0, 0, 0, 0, 1, 1, 0.0,
                   time.time(), "", None, time.time() - 5, 1, None))
        c.commit(); c.close()
        break
    except sqlite3.OperationalError:
        time.sleep(0.05)
open(ready, "w").write("ready")
t0 = time.time()
while time.time() - t0 < hold_s:
    try:
        c = sqlite3.connect(db, timeout=0.25)
        c.execute("update sessions set api_call_count=api_call_count+1, last_activity_at=?"
                  " where title=? and ended_at is null", (time.time(), title))
        c.commit(); c.close()
    except sqlite3.OperationalError:
        pass
    time.sleep(step_s)
'''

STUB = r'''
import json, os, subprocess, sys, time
a = sys.argv[1:]
q = open(a[a.index("--query-file") + 1]).read()
home = os.environ["HERMES_HOME"]
title = a[a.index("--continue") + 1] if "--continue" in a else None
cnt_dir = os.environ["FAKE_CNT"]
os.makedirs(cnt_dir, exist_ok=True)
p = os.path.join(cnt_dir, "attempts")
n = int(open(p).read()) if os.path.exists(p) else 0
open(p, "w").write(str(n + 1))
if n == 0 and title:
    holder = os.path.join(home, "holder.py")
    ready = os.path.join(cnt_dir, "holder.ready")
    hold = float(os.environ.get("FAKE_HOLD_S", "12"))
    step = float(os.environ.get("FAKE_STEP_S", "0.02"))
    env = {"PATH": os.environ.get("PATH", ""), "HERMES_HOME": home}
    kw = {"env": env, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
          "stderr": subprocess.DEVNULL, "start_new_session": True}
    if os.environ.get("FAKE_DETACH") == "1":
        # double-fork so the holder's parent dies before any watch sample: the
        # fake owner-side turn is NOT this spawn's descendant (a real gateway
        # turn is not either — that is the whole defect).
        code = ("import os,sys;pid=os.fork()\n"
                "if pid==0:\n"
                "    os.setsid();pid2=os.fork()\n"
                "    if pid2>0: os._exit(0)\n"
                "    os.execv(sys.executable,[sys.executable]+sys.argv[1:])\n"
                "os._exit(0)\n")
        subprocess.run([sys.executable, "-c", code, holder, os.environ["WF_DB"], title,
                        str(hold), str(step), ready], check=True, **kw)
    else:
        subprocess.Popen([sys.executable, holder, os.environ["WF_DB"], title,
                          str(hold), str(step), ready], **kw)
    for _ in range(200):
        if os.path.exists(ready):
            break
        time.sleep(0.02)
    print("TURN-HELD past my CLI's death", flush=True)
    time.sleep(60)                       # the wall lands while the turn keeps billing
print("```json\n" + json.dumps({"result": "answered after the wall-death"}) + "\n```")
'''


def stub_run(home, runs_root, run_id, nodes, cnt, env_extra):
    (runs_root / run_id / "nodes").mkdir(parents=True)
    (runs_root / run_id / "gates").mkdir()
    (runs_root / run_id / "graph.json").write_text(json.dumps({"name": run_id,
                                                               "nodes": nodes}))
    (runs_root / run_id / "run.json").write_text(json.dumps({
        "hermes_bin": str(home / "stub_sy3425.py"),
        "concurrency": 1, "node_timeout": 30,
        "owner_turn_proof_s": 2.0, "owner_turn_cancel_s": 1.0,
        "retry": {"bounded": 1}}))
    env = launch_env(home, runs_root, extra=dict({"FAKE_CNT": str(cnt)}, **env_extra))
    return subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                          env=env, capture_output=True, text=True, timeout=240,
                          cwd=str(ROOT))


# ------------------------------------------------- G-row: wall kill, NO re-drive
# A cancel-HONOURING fake gateway (nr_probe's shape): a scratch copy of the
# repo root whose wake_native.py is replaced by a module whose cancel_attempts
# really ends the row in the shared state.db. The copy is needed because
# wf._load_sibling resolves the runner's own `__file__` dir — a symlinked
# wf.py would resolve back to the real root and find the REAL wake_native.
FAKE_GW = r'''
import os, sqlite3, time
SCHEMA = "wake-native-admission/v1"
CANCEL_SCHEMA = "wake-native-cancel/v1"

def deliver(sid, text, tid, home):
    return {"outcome": "unavailable"}

def cancel_attempts(entries, home, budget_s=None):
    sess = []
    for e in entries:
        try:
            c = sqlite3.connect(os.environ["WF_DB"], timeout=2.0)
            c.execute("update sessions set ended_at=? where id=? and ended_at is null",
                      (time.time(), e.get("session_id")))
            c.commit(); c.close()
        except Exception:
            pass
        sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                     "outcome": "settled", "reason": "readback_idle",
                     "cancelled_admissions": []})
    return {"schema": CANCEL_SCHEMA, "endpoint": True, "sessions": sess}
'''

STUB_G = r'''
import json, os, subprocess, sys, time
a = sys.argv[1:]
q = open(a[a.index("--query-file") + 1]).read()
home = os.environ["HERMES_HOME"]
title = a[a.index("--continue") + 1] if "--continue" in a else None
if "G-HOLD" in q:
    holder = os.path.join(home, "holder.py")
    ready = os.path.join(home, "holder_g.ready")
    code = ("import os,sys;pid=os.fork()\n"
            "if pid==0:\n"
            "    os.setsid();pid2=os.fork()\n"
            "    if pid2>0: os._exit(0)\n"
            "    os.execv(sys.executable,[sys.executable]+sys.argv[1:])\n"
            "os._exit(0)\n")
    subprocess.run([sys.executable, "-c", code, holder, os.environ["WF_DB"], title,
                    "40", "0.05", ready], check=True,
                   env={"PATH": os.environ.get("PATH", ""), "HERMES_HOME": home},
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(400):
        if os.path.exists(ready): break
        time.sleep(0.02)
    print("TURN-HELD past my CLI's death", flush=True)
    time.sleep(120)                       # the wall lands while the turn keeps billing
if "G-SIBLING" in q:
    time.sleep(float(os.environ.get("G_SIB_S", "6")))
print("```json\n" + json.dumps({"result": "ok"}) + "\n```")
'''


def fake_root(home):
    """Scratch repo root: wf.py is a REAL copy (its __file__ must stay inside
    the scratch dir), every other top-level entry a symlink, and
    wake_native.py the cancel-honouring fake."""
    root = Path(home) / "fakeroot"
    root.mkdir(exist_ok=True)
    for entry in ROOT.iterdir():
        if entry.name in ("wake_native.py", "wf.py", "__pycache__", ".git"):
            continue
        os.symlink(str(entry), str(root / entry.name))
    shutil.copyfile(str(ROOT / "wf.py"), str(root / "wf.py"))
    (root / "wake_native.py").write_text(FAKE_GW)
    return root


def row_G_wall_kill_no_retry(home):
    """B2 (hold 7542353791): a wall death with NOTHING re-driving it after
    (retry.bounded: 0) must still dial the owner-side turn AT THE KILL SITE.
    A sibling keeps the runner alive past the death so the runner-exit dial
    cannot be the thing that ends the row: the bead's acceptance is accrual
    stopping at node.banked, not at `wf.py run` exiting."""
    home = Path(home)
    (home / "stub_g.py").write_text("#!" + sys.executable + "\n" + STUB_G)
    (home / "stub_g.py").chmod(0o755)
    root = fake_root(home)
    rid = "sy3425-nowall"
    r = home / "runs" / rid
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": [
        {"id": "w", "type": "agent", "goal": "G-HOLD",
         "timeout": 3, "retry": {"transient": 3, "bounded": 0}},
        {"id": "s", "type": "agent", "goal": "G-SIBLING", "timeout": 60}]}))
    (r / "run.json").write_text(json.dumps({
        "hermes_bin": str(home / "stub_g.py"), "concurrency": 2, "node_timeout": 30,
        "owner_turn_proof_s": 2.0, "owner_turn_cancel_s": 1.0,
        "retry": {"bounded": 0}}))
    env = launch_env(home, home / "runs",
                     extra={"WF_DB": str(home / "state.db"), "G_SIB_S": "6"})
    p = subprocess.run([sys.executable, str(root / "wf.py"), "run", rid],
                       env=env, capture_output=True, text=True, timeout=240,
                       cwd=str(root))
    evs = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines() if l.strip()]
    def ts(e):
        return datetime.fromisoformat(e["ts"].replace("Z", "+00:00")).timestamp()
    banked = [ts(e) for e in evs if e["event"] == "node.banked"]
    cancels = [e for e in evs if e["event"] == "node.turn_cancel"]
    logs = sorted(x.name for x in (r / "logs").glob("w.a*.log"))
    rec = json.loads((r / "nodes" / "w.json").read_text())
    title = (rec.get("skey") or "") + "#a0"
    row = get_row(home / "state.db", title)
    check("G the wall death stands: one spawn, timeout class, no re-drive (bounded 0)",
          logs == ["w.a0.log"] and rec.get("error_class") == "timeout"
          and rec.get("status") == "failed" and not events(r, "node.retry"),
          repr(logs) + " " + json.dumps({k: rec.get(k) for k in ("status", "error_class")}))
    check("G the wall kill dials the owner-side turn at the kill site "
          "(node.turn_cancel why=wall_kill after node.banked)",
          bool(banked) and len(cancels) == 1 and cancels[0].get("why") == "wall_kill"
          and ts(cancels[0]) >= banked[0],
          json.dumps({"banked": [round(b, 2) for b in banked],
                      "cancels": [{k: e.get(k) for k in ("why", "dialed")}
                                  for e in cancels]}))
    check("G the dial names this attempt's row",
          bool(cancels) and cancels[0].get("dialed") == [title],
          json.dumps(cancels[:1]))
    check("G no api accrual after the bank (the bead's acceptance)",
          bool(banked) and row is not None and row[1] is not None
          # F9 (est-sy342.102): re-pinned from `banked + 2.0`. The bank stamp
          # is a FLOOR (the dial runs after it and may take the whole cancel
          # budget) AND second-truncated (int(now())), so the blunt 2 s margin
          # hid up to 100 holder writes at the 20 ms step. The honest anchor
          # is the row's OWN end stamp — written with sub-second precision by
          # the same update the ended read returns: the holder only writes
          # un-ended rows, so the last accrual must precede the settle the
          # dial attested, by at most one commit race (0.5 s = 25 steps).
          and bool(cancels) and row[2] <= row[1] + 0.5,
          json.dumps({"banked_t": banked[:1], "row": row,
                      "run_rc": p.returncode, "out": p.stdout[-200:]}))
    check("G the sibling finished — the runner was alive long after the bank",
          json.loads((r / "nodes" / "s.json").read_text()).get("status") == "done")


def rows_e2e(home):
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    runs = home / "runs"
    runs.mkdir(exist_ok=True)
    (home / "holder.py").write_text(HOLD)
    (home / "stub_sy3425.py").write_text("#!" + sys.executable + "\n" + STUB)
    (home / "stub_sy3425.py").chmod(0o755)
    make_db(home)

    # E: a wall death whose owner-side turn keeps billing -> no second writer
    r = runs / "sy3425-live"
    p = stub_run(home, runs, "sy3425-live", [
        {"id": "w", "type": "agent", "goal": "wall-die here",
         "timeout": 3, "retry": {"transient": 3, "bounded": 1}},
        {"id": "verify", "type": "agent", "after": ["w"], "goal": "must never run"}],
        home / "cntE", {"WF_DB": str(home / "state.db"), "FAKE_DETACH": "1",
                  "FAKE_HOLD_S": "20"})
    logs = sorted(x.name for x in (r / "logs").glob("w.a*.log"))
    rec = json.loads((r / "nodes" / "w.json").read_text())
    title = (rec.get("skey") or "") + "#a0"
    check("E exactly ONE child spawn — the retry never entered a lane with a live writer",
          logs == ["w.a0.log"], repr(logs))
    check("E the node fails typed on the live turn",
          rec.get("retry_refused") == "owner_turn_live" and rec.get("status") == "failed",
          json.dumps({k: rec.get(k) for k in ("error_class", "retry_refused", "status")}))
    ent = (rec.get("attempts_log") or [{}])[-1]
    check("E the ledger carries the refusal and the observed delta",
          ent.get("retry_refused") == "owner_turn_live"
          and (ent.get("owner_turn") or {}).get("observed", {}).get("api_calls_after", 0)
          > (ent.get("owner_turn") or {}).get("observed", {}).get("api_calls_at_dial", 99),
          json.dumps(ent))
    evs = [e for e in events(r, "node.retry_refused")]
    check("E the refusal event names the dial verdict",
          len(evs) == 1 and evs[0].get("owner_turn", {}).get("cancel", {}).get("sessions"),
          json.dumps(evs[:1]))
    check("E no re-drive event", events(r, "node.retry") == [])
    row = get_row(home / "state.db", title)
    check("E the dead attempt's turn was STILL BILLING when the run finished",
          row is not None and row[0] > 1, repr(row))
    check("E the run verdict is failed", "WORKFLOW_FAILED" in p.stdout,
          p.stdout[-400:] + p.stderr[-400:])

    # F: the same wall death against a turn that stops on its own -> the re-drive
    #    happens and its spawn record carries the no-delta proof
    (home / "cntF").mkdir(exist_ok=True)
    r2 = runs / "sy3425-quiet"
    p2 = stub_run(home, runs, "sy3425-quiet", [
        {"id": "l", "type": "agent", "goal": "wall-die here",
         "timeout": 3, "retry": {"transient": 3, "bounded": 1}},
        {"id": "verify2", "type": "agent", "after": ["l"], "goal": "verify"}],
        home / "cntF",
        {"WF_DB": str(home / "state.db"), "FAKE_HOLD_S": "0.1", "FAKE_STEP_S": "0.02"})
    logs2 = sorted(x.name for x in (r2 / "logs").glob("l.a*.log"))
    rec2 = json.loads((r2 / "nodes" / "l.json").read_text())
    check("F a turn that stopped by itself still gets its one re-drive",
          logs2 == ["l.a0.log", "l.a1.log"] and rec2.get("status") == "done",
          repr(logs2) + " " + p2.stdout[-300:])
    evs2 = events(r2, "node.retry")
    check("F the retry's spawn record carries the ended-turn proof",
          len(evs2) == 1 and (evs2[0].get("owner_turn") or {}).get("proof")
          in ("quiet_window", "ended_readback", "gateway_absent"), json.dumps(evs2[:1]))
    # est-sy342.102 F4: with no gateway discoverable and this row last written
    # a full proof-window ago, the fossil skip is the honest (cheapest) pass —
    # the label rode the record from the moment the skip shipped.
    check("F the proof rides the committed record",
          (rec2.get("owner_turn") or {}).get("proof")
          in ("quiet_window", "ended_readback", "gateway_absent"), json.dumps(rec2)[:300])
    check("F the downstream runs and the run completes",
          json.loads((r2 / "nodes" / "verify2.json").read_text()).get("status") == "done"
          and "WORKFLOW_DONE" in p2.stdout)

    # G: B2 — a wall death with NO re-drive after it (retry.bounded: 0) must
    # still dial the owner-side turn at the kill site. Red at the held head:
    # the dial existed only inside the re-drive gate and the runner-exit pass.
    row_G_wall_kill_no_retry(home)


def main():
    for fn in (row_R1_settled, row_R2_live_turn, row_R3_quiet, row_R4_no_open_row,
               row_R5_no_db, row_R6_unreadable, row_R7_transient,
               row_R8_stale_billing, row_R9_transient_proof, row_R6x_range_bound,
               row_K1_tree_kill, row_K5_kill_mirror, row_K3_account_tree,
               row_K4_adopt_wall_kill, row_K2_term_kill,
               row_R10_gateway_absent, row_R11_stop_label, row_R12_tool_park,
               row_R13_heartbeat_park, row_F2_redrive_front,
               row_B1_corrupt_fresh_front,
               row_B2_fresh_never_opens_db, row_B2_carriers_pin,
               row_B3_spawn_ledger_drive_compat):
        home = Path(tempfile.mkdtemp(prefix="wf-sy3425-"))
        try:
            fn(home / "seat")
        finally:
            shutil.rmtree(home, ignore_errors=True)
    home = Path(tempfile.mkdtemp(prefix="wf-sy3425-e2e-"))
    try:
        rows_e2e(home / "seat")
    finally:
        shutil.rmtree(home, ignore_errors=True)
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS else
                  "est-sy342.5: all rows green"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
