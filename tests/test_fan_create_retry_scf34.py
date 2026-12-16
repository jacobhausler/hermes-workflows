#!/usr/bin/env python3
"""est-sy342.34 — laws (0), (1), (1b): the estimator's ledger fixtures, the
same-item retry ladder under a fan, and the create-death ledger shape.

The field incident and the map of which case pins which law:
tests/fan_door_lib.py. The refill hold is
tests/test_fan_refill_hold_scf34.py; the amber pause and the bounded recovery
are tests/test_fan_storm_recovery_scf34.py.

Run: cd tests && python3 test_fan_create_retry_scf34.py
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "home_scf34a"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
sys.path.insert(0, str(HERE))
import fan_door_lib as lib  # noqa: E402  (the home pins above come first: import order is the law)

h = lib.Harness(HOME)
wfc = lib.wfcommon
row = lib.row

# ================= (0) PURE LEDGER FIXTURES — admission_broker_estimate / admission_broker_view =====
NOW = 1_000_000.0

est = wfc.admission_broker_estimate([row(NOW - 10, "create_failed"),
                         row(NOW - 40, "accepted"),
                         row(NOW - 50, "accepted")], NOW)
h.check("fixture: ONE create failure in the window reads NON-GREEN (amber), "
        "create_recent=1, convoy_recent untouched at 0",
        est["signal"] == "amber" and est["create_recent"] == 1
        and est["convoy_recent"] == 0, str(est))

est = wfc.admission_broker_estimate([row(NOW - 10, "create_failed"),
                         row(NOW - 20, "create_failed"),
                         row(NOW - 30, "create_failed"),
                         row(NOW - 40, "accepted")], NOW)
h.check("fixture: a create-failure burst (>=3, thin-data rule met) reads RED",
        est["signal"] == "red" and est["create_recent"] == 3, str(est))

est = wfc.admission_broker_estimate([row(NOW - 10, "convoy"),
                         row(NOW - 20, "create_failed"),
                         row(NOW - 30, "create_failed")], NOW)
h.check("fixture: convoy and create failures ARM TOGETHER (2+1 >= 3 -> red)",
        est["signal"] == "red" and est["convoy_recent"] == 1
        and est["create_recent"] == 2, str(est))

est = wfc.admission_broker_estimate([row(NOW - 200, "create_failed"),
                         row(NOW - 210, "create_failed"),
                         row(NOW - 220, "create_failed"),
                         row(NOW - 40, "accepted")], NOW)
h.check("fixture: create failures aged out of the storm window read GREEN",
        est["signal"] == "green" and est["create_recent"] == 0, str(est))

est_old = wfc.admission_broker_estimate([row(NOW - 10, "convoy"),
                             row(NOW - 20, "accepted"),
                             row(NOW - 30, "other")], NOW)
h.check("fixture: a pre-34 ledger (no create_failed rows) estimates exactly as "
        "before — amber on one convoy, create_recent 0",
        est_old["signal"] == "amber" and est_old["create_recent"] == 0
        and est_old["convoy_recent"] == 1, str(est_old))

led = HOME / "fixture-door"
led.mkdir(parents=True, exist_ok=True)
(led / "door.jsonl").write_text(
    row(NOW, "create_failed") + "\n" + row(NOW - 5, "create_failed") + "\n")
view = wfc.admission_broker_view(led / "door.jsonl", now=NOW + 1)
h.check("admission_broker_view: seats:true payload carries signal amber + create_recent 2 "
        "from a retained-ledger fixture (the field read of that 14:10Z instant "
        "was green with seven create deaths behind it)",
        view["signal"] == "amber" and view["create_recent"] == 2
        and view["convoy_recent"] == 0, str(view))

# ================= (1) SAME-ITEM RETRY in a fan — the bead's exact stub ======
h.fresh()

SEATS_L = str(HOME / "seats-ledger")  # per-leg ledgers: one burst's rows must
                                      # not poison the next leg's door reading

r_a = h.mk("scf34-retry", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": lib.SCHEMA,
    "fanout": {"items": [{"q": f"alpha{i}"} for i in range(2)],
               "goal": "REVIEW scf34 {q}"},
    "retry": {"transient": 2, "bounded": 0},
}], item_concurrency=1, retry_budget=12)
h.wf_run("scf34-retry", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                         "FAKE_ATTEMPT_DIR": str(HOME / "att-retry"),
                         "WORKFLOW_DOOR": "off",
                         "FAKE_ARGV_LOG": str(HOME / "argv-retry.log")},
         timeout=150)
rec_a = h.rec_of(r_a, "f")
items_a = rec_a.get("output", {}).get("all_results") or []
evs_a = h.events(r_a)
h.check("ACCEPT(1) retry: the SAME fan item survives a create that fails twice "
        "then answers — status done, attempts=3, attempts_log carries the class "
        "verbatim, item.retrying events loud (main commits this item FAILED at "
        "attempts=1 with an empty log)",
        rec_a["status"] == "done" and len(items_a) == 2
        and all(x["status"] == "done" and x.get("attempts") == 3
                and sum(1 for l in (x.get("attempts_log") or [])
                        if l.get("error_class") == "session_create_failed") == 2
                for x in items_a)
        and h.spawns_of("scf34-retry") == 6
        and any(str(e.get("event")) == "item.retrying"
                and e.get("error_class") == "session_create_failed"
                and e.get("index") in (0, 1) for e in evs_a),
        str(rec_a)[:400])

# ---- (1b) LEDGER SHAPE with the door ON (isolated seats): the same dies-twice-
# succeeds create rides a 2× create_failed + 1× accepted ledger; the run's two
# own deaths arm AMBER (create_recent=2 < the red bar) and the third spawn rode
# the bounded amber pause — create visibility end to end without a red lock.
r_lg = h.mk("scf34-ledger", [{"id": "a", "type": "agent",
                              "goal": "REVIEW scf34 ledger leg",
                              "schema": lib.SCHEMA}],
            node_timeout=90)
h.wf_run("scf34-ledger", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                          "FAKE_ATTEMPT_DIR": str(HOME / "att-ledger"),
                          "WF_SEATS_DIR": SEATS_L},
         timeout=150)
rec_lg = h.rec_of(r_lg, "a")
rows_lg = h.door_rows(SEATS_L, "scf34-ledger")
h.check("(1b) ledger: two create deaths stamp create_failed and the surviving "
        "answer stamps accepted (2+1 rows, none convoy); the run still DONE at "
        "attempts=3",
        rec_lg["status"] == "done" and rec_lg.get("attempts") == 3
        and sum(1 for x in rows_lg if x.get("outcome") == "create_failed") == 2
        and sum(1 for x in rows_lg if x.get("outcome") == "accepted") == 1
        and len(rows_lg) == 3,
        str(rows_lg)[:300] + " " + str(rec_lg)[:200])

h.finish()
