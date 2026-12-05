#!/usr/bin/env python3
"""est-40zxg.17: the runner's per-item poll storm — state.db reads are bounded
PER TICK, not per item thread.

Field shape (measured 2026-12-05, width-20 fan on a 3.2 GB state.db): every
capped item's budget-cue watch leg folded the run's sessions rows through
wfcommon.child_metrics once per second PER ITEM — 20 concurrent readers each
paying a fresh sqlite open + schema read + fold on the same DB the gateway
lives on. ~9000 read syscalls/s, and the gateway starved: 31 unanswered
session.create, 28/43 item turnovers died session_create_failed.

The law this test pins:
  1. An opt-in snapshot cache (child_metrics(..., cache=ttl)) serves every
     caller inside the window from ONE fetch; the snapshot is value-identical
     to a fresh uncached fold (identical read-model truth).
  2. Fetch volume is bounded per tick, not per caller: 20 threads hammering
     for >2 windows never exceed one fetch per window (+ single-flight edges).
  3. Staleness is bounded absolutely: an expired snapshot older than the age
     cap is refetched, never served (a watch leg must never steer off a
     minute-old counter); a snapshot inside the TTL is never re-fetched.
  4. cache=False (the default) never consults the cache — the pre-dispatch
     meter's no-staleness law is byte-identical to the pre-fix path.
  5. The budget-cue watch leg opts IN (cache kwarg at the call site) — the
     single producer of the storm.
"""
import importlib.util
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wfc = load("storm_wfcommon", ROOT / "wfcommon.py")

# Canonical fold schema (tests/test_amended_roster_race_cj2.py shape): the
# fold SELECTs id,title,model,input_tokens,output_tokens,cache_read,reasoning,
# api,tool,cost,last_activity_at,last_desc,started_at,expiry,rowid — column
# ORDER matters, the fold unpacks positionally.
SCHEMA = ('create table sessions (id text primary key, title text, model text, billing_provider text, '
          'input_tokens int, '
          'output_tokens int, cache_read_tokens int, reasoning_tokens int, '
          'api_call_count int, tool_call_count int, estimated_cost_usd real, started_at real, '
          'last_activity_at real, last_activity_description text, ended_at real, expiry_finalized int)')


class Storm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="storm-40zxg-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.db = self.home / "state.db"
        c = sqlite3.connect(self.db)
        c.execute(SCHEMA)
        c.execute("insert into sessions (id,title,model,api_call_count,tool_call_count,"
                  "last_activity_at,started_at) values ('s1','wf:storm:a.0:deadbeef#a0','m',"
                  "3,1,?,?)", (time.time(), 1.0))
        c.commit()
        c.close()
        self.fetches = []
        self._orig = wfc._fetch_child_metrics
        wfc._fetch_child_metrics = self._counting_fetch
        self.addCleanup(setattr, wfc, "_fetch_child_metrics", self._orig)
        wfc.clear_metrics_cache()
        self.addCleanup(wfc.clear_metrics_cache)

    def _counting_fetch(self, run_id, home, have_cache):
        self.fetches.append((run_id, have_cache))
        return self._orig(run_id, home, False)

    def test_uncached_default_untouched(self):
        # Law 4: the default path still fetches every call (pre-dispatch meter)
        # and never consults the cache machinery.
        before = wfc.metrics_cache_reads()
        for _ in range(3):
            wfc.child_metrics("storm", self.home)
        self.assertEqual(len(self.fetches), 3)
        self.assertEqual(self.fetches, [("storm", False)] * 3)
        self.assertEqual(wfc.metrics_cache_reads(), before + 3)   # every call folds the DB (witness rides the real fold)

    def test_snapshot_is_value_identical(self):
        fresh = wfc.child_metrics("storm", self.home)
        wfc.clear_metrics_cache()
        cached = wfc.child_metrics("storm", self.home, cache=1.0)
        self.assertEqual(json.dumps(fresh, sort_keys=True),
                         json.dumps(cached, sort_keys=True))
        self.assertEqual(len(self.fetches), 2)           # one per mode, no double read
        again = wfc.child_metrics("storm", self.home, cache=1.0)
        self.assertEqual(len(self.fetches), 2)           # served from the window
        self.assertEqual(again["wf:storm:a.0:deadbeef"]["api_calls"], 3)

    def test_bounded_per_tick_not_per_item(self):
        # Law 2: 20 threads hammering across >2 windows share the fetch.
        errors = []

        def leg():
            try:
                end = time.time() + 0.35
                while time.time() < end:
                    m = wfc.child_metrics("storm", self.home, cache=0.1)
                    if m.get("wf:storm:a.0:deadbeef", {}).get("api_calls") != 3:
                        errors.append(m)
                    time.sleep(0.005)
            except Exception as e:                       # noqa: BLE001
                errors.append(repr(e))

        # Warm the snapshot first: a COLD stampede (no snapshot to share yet)
        # self-fetches at most one read per racing caller — bounded, never a
        # queue. The per-tick law is about steady state, measured from here.
        wfc.child_metrics("storm", self.home, cache=0.1)
        self.fetches.clear()
        threads = [threading.Thread(target=leg) for _ in range(20)]
        t0 = time.time()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        windows = max(1, int((time.time() - t0) / 0.1) + 1)
        self.assertFalse(errors, errors)
        # 20 threads x ~70 calls over >2 windows: one fetch per window, plus
        # at most one single-flight race boundary per window edge.
        self.assertLessEqual(len(self.fetches), windows * 2 + 1)
        self.assertGreaterEqual(len(self.fetches), 1)

    def test_fresh_window_never_refetches_and_stale_age_is_capped(self):
        # Law 3: inside the TTL nothing refetches...
        wfc.child_metrics("storm", self.home, cache=600.0)
        wfc.child_metrics("storm", self.home, cache=600.0)
        self.assertEqual(len(self.fetches), 1)
        # ...but an entry OLDER than the absolute age cap is never served:
        # freeze the stamp at "now - 31 s" and the next call must refetch.
        key = next(iter(wfc._METRICS_CACHE))
        snap = wfc._METRICS_CACHE[key]
        snap["took"] = time.monotonic() - 31.0
        snap["fresh_until"] = 0.0
        wfc.child_metrics("storm", self.home, cache=600.0)
        self.assertEqual(len(self.fetches), 2)

    def test_db_witness_counts_real_folds_only(self):
        # The _METRICS_READS witness counts DB folds: uncached every call,
        # cached only the window refills (real fold, no hook).
        wfc._fetch_child_metrics = self._orig
        before = wfc.metrics_cache_reads()
        wfc.child_metrics("storm", self.home)
        wfc.child_metrics("storm", self.home)
        self.assertEqual(wfc.metrics_cache_reads(), before + 2)
        before = wfc.metrics_cache_reads()
        for _ in range(5):
            wfc.child_metrics("storm", self.home, cache=30.0)
        self.assertEqual(wfc.metrics_cache_reads(), before + 1)

    def test_budget_cue_leg_opts_in(self):
        # Law 5: the storm's producer passes the cache kwarg at the call site.
        wf = load("storm_wf", ROOT / "wf.py")
        captured = {}

        def fake_cm(run_id, home=None, **kw):
            captured.update(kw, run_id=run_id)
            return {"s9": {"api_calls_known": True, "api_calls": 0}}

        with unittest.mock.patch.object(wf, "child_metrics", fake_cm):
            run = Path(tempfile.mkdtemp()) / "cuerun"
            run.mkdir()
            wf._budget_cue_inject(run, {"id": "a"}, 0, "s9", self.home, 10, 5)
        self.assertIn("cache", captured, captured)
        self.assertNotEqual(captured["cache"], False)
        self.assertEqual(captured["run_id"], "cuerun")


if __name__ == "__main__":
    unittest.main()
