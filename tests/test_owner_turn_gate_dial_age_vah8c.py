#!/usr/bin/env python3
"""est-vah8c — _owner_turn_gate reads the lane rows AFTER _turn_dial.

The absent-endpoint fossil skip ("gateway_absent") is sound only when the row
it measures was stale when the age was read. The gate read `rows` before
`_turn_dial` ran and computed the age from them AFTER the dial: with a dial
that takes seconds, a row the holder kept billing during the dial read as a
fossil, the skip passed, and a second writer entered the lane
(est-sy342.5 leg E, hosted run 2789 shard 0: row_age_s 5.7, api_calls 203).

Legs (no sleeps in the test: the fake owner's cancel_attempts IS the dial
seam — it bills the open row while the dial runs and answers endpoint False):
  1  a live row that bills during an absent-endpoint dial is NOT a fossil:
     the gate reads the post-dial row, pays the proof window and refuses
     owner_turn_live (red before the rows-after-dial read: the pre-dial rows
     answered gateway_absent).
  2  control: the same absent-endpoint dial that leaves a stale row untouched
     still passes gateway_absent without paying the window (the fossil skip
     survives).

Standalone script: python3 tests/test_owner_turn_gate_dial_age_vah8c.py
"""
import json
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


def put_row(db, title, api=5):
    c = sqlite3.connect(str(db))
    c.execute("insert or replace into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("s-" + title, title, "fake", "fake", 0, 0, 0, 0, api, 1, 0.0,
               time.time(), "", None, time.time() - 5, 1, None))
    c.commit()
    c.close()


def age_row(db, title, at):
    c = sqlite3.connect(str(db))
    c.execute("update sessions set last_activity_at=? where title=?", (at, title))
    c.commit()
    c.close()


class SlowDialOwner:
    """The dial seam, no wall time and no sleep: cancel_attempts writes the
    row the way a slow dial lets a live holder keep billing, then answers the
    discover()-found-nothing shape (endpoint False)."""

    SCHEMA = "wake-native-admission/v1"
    CANCEL_SCHEMA = "wake-native-cancel/v1"

    def __init__(self, db, title, bills=True):
        self.db, self.title, self.bills = Path(db), title, bills

    def deliver(self, sid, text, tid, home):
        return {"outcome": "unavailable"}

    def cancel_attempts(self, entries, home, budget_s=None):
        if self.bills:
            c = sqlite3.connect(str(self.db))
            c.execute("update sessions set api_call_count=api_call_count+1,"
                      " last_activity_at=? where title=? and ended_at is null",
                      (time.time(), self.title))
            c.commit()
            c.close()
        return {"schema": self.CANCEL_SCHEMA, "endpoint": False,
                "sessions": [{"session_id": e.get("session_id"), "title": e.get("title"),
                              "outcome": "unresolved", "reason": "no_endpoint",
                              "cancelled_admissions": []} for e in entries]}


def run_dir(home, name):
    r = Path(home) / "runs" / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": []}))
    (r / "run.json").write_text(json.dumps(
        {"concurrency": 1, "node_timeout": 30,
         "owner_turn_proof_s": 1.0, "owner_turn_cancel_s": 0.3}))
    return r


def meta_for(r):
    m = json.loads((r / "run.json").read_text())
    m.update({"_run": r, "_stop": threading.Event(), "_procs_lock": threading.Lock(),
              "_retries_left": 5, "_procs": {}})
    return m


def dead_rec(r, skey):
    return {"status": "failed", "error_class": "timeout", "error": "timeout after 2s",
            "raw": "wall", "log_path": "logs/w.a0.log", "spawn": 0,
            "skey": skey, "attempts": 1, "profile_home": str(Path(r).parent.parent)}


def main():
    home = Path(tempfile.mkdtemp(prefix="wf-vah8c-"))
    try:
        db = make_db(home)
        skey = "wf:vt:w:ab12cd34.nonce01"
        title = skey + "#a0"
        put_row(db, title, api=5)

        # leg 1: the holder bills DURING the dial; the dial then proves no
        # endpoint answers. The pre-dial rows are fossil-stale; the row as the
        # dial leaves it is fresh. The gate must read the post-dial row.
        age_row(db, title, time.time() - 60)
        r1 = run_dir(home, "r1")
        meta1 = meta_for(r1)
        t0 = time.monotonic()
        with patch.object(wf, "_WAKE_NATIVE", SlowDialOwner(db, title, bills=True)), \
             patch.object(wf, "_WAKE_NATIVE_TRIED", True):
            out1 = wf._owner_turn_gate(meta1, dead_rec(r1, skey))
        dt1 = time.monotonic() - t0
        proof1 = (out1.get("proof") or {}).get("proof")
        check("leg1 a row billed during an absent-endpoint dial is not read as a fossil"
              " (red on the pre-dial read: gateway_absent)",
              out1.get("pass") is False and out1.get("refused") == "owner_turn_live"
              and proof1 != "gateway_absent",
              json.dumps({"pass": out1.get("pass"), "refused": out1.get("refused"),
                          "proof": proof1}) + " " + json.dumps(
                  (out1.get("payload") or {}).get("observed")))
        check("leg1 the gate paid the proof window instead of the skip",
              dt1 >= wf._owner_turn_proof_s(meta1) * 0.5, f"dt={dt1:.2f}")

        # leg 2: control — the same absent-endpoint dial over a row nobody
        # touched stays the fossil skip (the est-sy342.102 F4 shortcut).
        age_row(db, title, time.time() - 60)
        r2 = run_dir(home, "r2")
        meta2 = meta_for(r2)
        t1 = time.monotonic()
        with patch.object(wf, "_WAKE_NATIVE", SlowDialOwner(db, title, bills=False)), \
             patch.object(wf, "_WAKE_NATIVE_TRIED", True):
            out2 = wf._owner_turn_gate(meta2, dead_rec(r2, skey))
        dt2 = time.monotonic() - t1
        check("leg2 an untouched stale row over an absent endpoint still takes the fossil skip",
              out2.get("pass") is True
              and (out2.get("proof") or {}).get("proof") == "gateway_absent",
              json.dumps(out2))
        check("leg2 the fossil skip paid no proof window",
              dt2 < wf._owner_turn_proof_s(meta2) * 0.5, f"dt={dt2:.2f}")
    finally:
        shutil.rmtree(home, ignore_errors=True)
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS else
                  "est-vah8c: all rows green"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
