#!/usr/bin/env python3
"""Regression pin (settle-metrics lane): a node/item settle reads ONE child's
usage without scanning the whole shared session database.

Pre-fix, EVERY settle (_stamp_served) opened the profile state.db and ran the
run-wide `title LIKE 'wf:<run>:%'` fold — a full-table SCAN linear in EVERY
run's rows on the estate db shared by all runs (recon D4: 1.0 / 9.1 / 128.5 ms
at 1k / 10k / 100k rows; a width-8 fan-out paid it 8x). The settle path now
passes the exiting child's skey, narrowing the query to a case-SENSITIVE title
range [skey, skey#b) that SEEKS idx_sessions_title_unique (the core's existing
unique title index) instead of scanning.

Provably identical for the settle read, and why this test can assert it:
  * the fold keys a row by title.split("#a", 1)[0]; "#a" < "#b" puts EVERY
    attempt suffix of skey S inside [S, S#b) and every other key outside it;
  * a case-variant or wildcard title folds under a DIFFERENT key that the
    settle's .get(S) never reads, so dropping it cannot change the committed
    metrics / served_model / route verdict;
  * the run-prefix LIKE is kept as a guard so an S from ANOTHER run still reads
    {} exactly as the run-wide fold would;
  * the run-wide path (skey=None) keeps the case-insensitive LIKE untouched —
    its consumers (_budget_refusal, run_child_metrics) iterate EVERY key.

Standalone script (NOT pytest):
  env -u HERMES_HOME -u WF_RUNS_ROOT <py> tests/test_settle_skey_seek.py
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory()
# #71 law: pin the runs root beside every home sandbox — the shelf is live production.
os.environ["HERMES_HOME"] = str(Path(_tmp.name) / "home")
os.environ["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "home" / "workflows")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import wfcommon as C  # noqa: E402

RUN = "20261207-000000-settle-metrics-pin"
SKEY = f"wf:{RUN}:nodeA:abcd1234.ef1234"
# a case variant of the SAME node: folds under a DIFFERENT key, never under SKEY
CASE_SKEY = f"WF:{RUN}:nodeA:abcd1234.ef1234"

SESSION_COLS = ("title TEXT, model TEXT, billing_provider TEXT, input_tokens INTEGER, "
                "output_tokens INTEGER, cache_read_tokens INTEGER, reasoning_tokens INTEGER, "
                "api_call_count INTEGER, tool_call_count INTEGER, estimated_cost_usd REAL, "
                "last_activity_at TEXT, last_activity_description TEXT, ended_at TEXT, "
                "started_at TEXT")


def seed_db(home: Path, skey_rows, n_noise=1000):
    """A real-shaped sessions table WITH the core's unique title index, the
    target skey's attempts, one case-variant sibling, and other-run noise so the
    table is far larger than the skey's own rows."""
    home.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(home / "state.db")
    c.execute(f"CREATE TABLE sessions ({SESSION_COLS})")
    # the ONE index the narrowing seeks (core persistence/sqlite/_schema.py)
    c.execute("CREATE UNIQUE INDEX idx_sessions_title_unique ON sessions(title) "
              "WHERE title IS NOT NULL")
    for title, api, ti in skey_rows:
        c.execute("INSERT INTO sessions (title, model, billing_provider, api_call_count, "
                  "input_tokens, started_at, last_activity_at) "
                  "VALUES (?, 'm', 'p', ?, ?, '2026-09-30T14:00:00', '2026-09-30T15:00:00')",
                  (title, api, ti))
    # case-variant sibling row (must NOT land under SKEY)
    c.execute("INSERT INTO sessions (title, model, billing_provider, api_call_count, "
              "input_tokens, started_at, last_activity_at) "
              "VALUES (?, 'case', 'p', 99, 999, '2026-09-30T14:00:00', '2026-09-30T15:00:00')",
              (f"{CASE_SKEY}#a1",))
    for k in range(n_noise):
        c.execute("INSERT INTO sessions (title, model, api_call_count, started_at) "
                  "VALUES (?, 'n', 0, '2026-09-30T14:00:00')", (f"other-run-{k}:noise",))
    c.commit()
    c.close()


CHECKS = []
FAILS = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label +
          ((("  -- " + str(detail)[:200]) if not cond else "")))
    CHECKS.append(label)
    if not cond:
        FAILS.append(label)


with tempfile.TemporaryDirectory() as t:
    home = Path(t)
    seed_db(home, [(f"{SKEY}#a1", 5, 100), (f"{SKEY}#a2", 7, 200)])

    # (1) the settle narrowing exists: child_metrics accepts skey.
    #     On base this raises TypeError (signature is (run_id, home=None)) -> FAIL.
    tgt_fold = {}
    supported = False
    err = None
    try:
        tgt_fold = C.child_metrics(RUN, home, skey=SKEY)
        supported = True
    except TypeError as e:
        err = e
    check("settle passes skey: child_metrics(run, home, skey=S) is callable",
          supported, "" if supported else f"base has no skey param ({err}); every settle full-scans")

    if supported:
        entry_tgt = tgt_fold.get(SKEY, {})
        entry_wide = C.child_metrics(RUN, home).get(SKEY, {})

        # (2) correctness: the narrowed read == the run-wide fold's .get(skey).
        check("targeted .get(skey) == run-wide .get(skey) (and non-empty)",
              entry_tgt == entry_wide and entry_tgt.get("api_calls") == 12,
              (entry_tgt, entry_wide))

        # (3) the case variant folds under its OWN key, never under SKEY — the
        #     reason dropping it from the narrowed scan cannot change the settle.
        wide_fold = C.child_metrics(RUN, home)
        check("case-variant title is a DIFFERENT fold key (run-wide sees it)",
              CASE_SKEY in wide_fold and CASE_SKEY not in tgt_fold,
              sorted(k for k in wide_fold if "nodeA" in k))

        # (4) the SAVING: capture the sessions query the skey path runs and assert
        #     it SEEKS the title index instead of SCANning the table.
        captured = []
        orig_ro = C._sessions_ro_conn

        class _Rec:
            def __init__(self, r):
                self._r = r

            def execute(self, sql, params=()):
                captured.append((sql, params))
                return self._r.execute(sql, params)

            def close(self):
                return self._r.close()

            def __getattr__(self, name):
                return getattr(self._r, name)

        def _spy(db):
            conn, cols, exp = orig_ro(db)
            return _Rec(conn), cols, exp

        C._sessions_ro_conn = _spy
        try:
            C.child_metrics(RUN, home, skey=SKEY)
        finally:
            C._sessions_ro_conn = orig_ro

        sess = [(s, p) for (s, p) in captured if "from sessions" in s]
        check("the skey path ran a sessions query", len(sess) == 1, [s for s, _ in captured])
        if sess:
            sql, params = sess[0]
            cc = sqlite3.connect(f"file:{home / 'state.db'}?mode=ro", uri=True)
            try:
                plan = "\n".join(r[-1] for r in cc.execute("EXPLAIN QUERY PLAN " + sql, params))
            finally:
                cc.close()
            check("settle query SEEKS idx_sessions_title_unique (no full-table SCAN)",
                  "idx_sessions_title_unique" in plan and "SCAN sessions" not in plan, plan)

    # (5) the run-wide path is unchanged: no skey still returns EVERY key (LIKE).
    wide = C.child_metrics(RUN, home)
    check("run-wide fold (no skey) still returns every key incl. the case variant",
          SKEY in wide and CASE_SKEY in wide and len(wide) >= 2, sorted(wide))

print()
if FAILS:
    print(f"FAILED {len(FAILS)}/{len(CHECKS)}: {FAILS}")
    sys.exit(1)
print(f"OK {len(CHECKS)}/{len(CHECKS)} passed")
sys.exit(0)
