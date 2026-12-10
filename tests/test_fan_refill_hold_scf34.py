#!/usr/bin/env python3
"""est-sy342.34 — laws (2) and (2b): the refill hold.

A create death sets the RUN's backoff deadline and the ONE gate point starts no
new spawn of that run inside it, so the fan's instant refill is what the hold
exists to pace. (2b) pins that the pacing is not the ladder's private debt:
with retry.transient=0 the death is terminal and the refill still parks.

The incident, the other laws, and why this case is separate:
tests/fan_door_lib.py.

Run: cd tests && python3 test_fan_refill_hold_scf34.py
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "home_scf34b"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins hold/park law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py
sys.path.insert(0, str(HERE))
import fan_door_lib as lib  # noqa: E402  (the home pins above come first: import order is the law)

h = lib.Harness(HOME)
h.fresh()

SEATS_H = str(HOME / "seats-hold")
SEATS_H0 = str(HOME / "seats-hold0")

# ================= (2) REFILL HOLD — queued items wait at the gate ==========
# Deterministic by design: exactly TWO create deaths (the shared counter's
# first two draws), so the run's own rows can never reach the red threshold
# (3) and what the queued refills meet at the gate is ONLY the hold. Every
# item still lands; the law pinned is that a refill crossed no Popen inside
# the backoff window (main: it crosses instantly, no door.park anywhere).
r_h = h.mk("scf34-hold", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": lib.SCHEMA,
    "fanout": {"items": [{"q": f"hold{i}"} for i in range(4)],
               "goal": "REVIEW scf34 {q}", "quorum": 4},
    "retry": {"transient": 1, "bounded": 0},
}], item_concurrency=2, retry_backoff={"base": 3.0, "ceiling": 8},
   retry_budget=8, node_timeout=90)
h.wf_run("scf34-hold", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                        "FAKE_CREATE_SHARED": "1",
                        "FAKE_ATTEMPT_DIR": str(HOME / "att-hold"),
                        "WORKFLOW_DOOR": "on", "WF_SEATS_DIR": SEATS_H,
                        "FAKE_ARGV_LOG": str(HOME / "argv-hold.log")},
         timeout=170)
rec_h = h.rec_of(r_h, "f")
by_i = {}
for x in rec_h.get("output", {}).get("all_results") or []:
    q = (x.get("item") or {}).get("q") or ""
    if q.startswith("hold"):
        by_i[int(q[4:])] = x
evs_h = h.events(r_h)
parks = [e for e in evs_h
         if str(e.get("event")) == "door.park" and e.get("signal") == "create_hold"]
queued_parks = [e for e in parks if e.get("index") in (2, 3)]
rows_h = h.door_rows(SEATS_H, "scf34-hold")
n_sp = h.spawns_of("scf34-hold")
h.check("ACCEPT(2) hold: with exactly two create deaths the fan still completes — "
        "<=6 spawns, 4 done items (two at attempts=2 after the re-drive), "
        "every spawn stamped, exactly 2 create_failed + the rest accepted — the storm arm "
        "never fired for the run's own rows (2 < 3)",
        rec_h["status"] == "done" and len(by_i) == 4
        and all(x.get("status") == "done" and x.get("attempts", 9) <= 2
                for x in by_i.values())
        and sum(1 for x in by_i.values() if x.get("attempts") == 2) == 2
        and 4 <= n_sp <= 6 and len(rows_h) == n_sp
        and sum(1 for x in rows_h if x.get("outcome") == "create_failed") == 2
        and sum(1 for x in rows_h if x.get("outcome") == "accepted") == n_sp - 2,
        str(rec_h)[:250] + f" spawns={n_sp} rows={rows_h}"[:250] + str(sorted(by_i))[:120])
# (Under the ladder the hold and the re-drive sleep are the SAME rung, so
# whether a door.park signal=create_hold is observable in this leg is pure
# queue interleaving — observed both ways. The deterministic hold crossing is
# pinned at (2b), where the terminal verdict frees the slot while the hold is
# young. This leg carries the completion + ledger-classification claims,
# which are themselves red-on-main: main stamps create deaths `other`.)
if parks:
    print("OBSERVE (2): create_hold parks this interleaving: "
          + str([(e.get("index"), e.get("park_s")) for e in parks])[:200])

# ---- (2b) hold WITHOUT the ladder: retry.transient=0 keeps the #787 verdict
# (terminal at attempts=1) but the bead's law is verdict-independent: a fresh
# create death still paces the run's refill. Two deaths, two terminal items,
# two refills parked then done — quorum 2 so the node itself reports done.
#
# THE park_s >= 1.5 FLOOR IS A JITTER BUDGET, and this is its arithmetic: the
# leg's schedule is base 3.0 / ceiling 8, so the hold deadline sits 6 s after
# the SECOND death (the rung doubles, _hold_delay). park_s is min(hold_left,
# child_wall * 0.85) and child_wall here is 90 s, so park_s reads hold_left
# straight through — the floor therefore permits the refill to arrive up to
# 4.5 s after the last death. That is the whole margin, and est-qz107 measured
# it live: 8 reps at 2x CPU oversubscription and 6 at 3x went 14/14 green, so
# arrival stays inside ~1.5 s of the verdict on a loaded box. A red here on a
# loaded runner means the arrival was late, NOT that the door failed to pace:
# raise the base (which widens the window, not the claim) rather than the
# floor (which would void it). est-qz107's one recorded park at 0.071 s was
# exactly this shape, from before the retry-window aging that est-3p1ax shipped.
r_h0 = h.mk("scf34-hold0", [{
    "id": "f", "type": "agent", "goal": "REVIEW scf34 base",
    "schema": lib.SCHEMA,
    "fanout": {"items": [{"q": f"z{i}"} for i in range(4)],
               "goal": "REVIEW scf34 {q}", "quorum": 2},
    "retry": {"transient": 0},
}], item_concurrency=2, retry_backoff={"base": 3.0, "ceiling": 8},
   retry_budget=8, node_timeout=90)
h.wf_run("scf34-hold0", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                         "FAKE_CREATE_SHARED": "1",
                         "FAKE_ATTEMPT_DIR": str(HOME / "att-hold0"),
                         "WORKFLOW_DOOR": "on", "WF_SEATS_DIR": SEATS_H0,
                         "FAKE_ARGV_LOG": str(HOME / "argv-hold0.log")},
         timeout=170)
rec_h0 = h.rec_of(r_h0, "f")
by_i0 = {}
for x in rec_h0.get("output", {}).get("all_results") or []:
    q = (x.get("item") or {}).get("q") or ""
    if q.startswith("z"):
        by_i0[int(q[1:])] = x
parks0 = [e for e in h.events(r_h0)
          if str(e.get("event")) == "door.park" and e.get("signal") == "create_hold"]
h.check("(2b) hold without ladder: retry.transient=0 keeps the create-failed "
        "items terminal at attempts=1 (class verbatim) yet the queued refills "
        "STILL park on the hold (>=2 create_hold events, park_s >= 1.5) and the "
        "two survivors complete (quorum 2) — pacing is not the ladder's private "
        "debt",
        len(by_i0) == 4
        and all(x["status"] == "failed" and x.get("attempts") == 1
                and x.get("error_class") == "session_create_failed"
                for x in by_i0.values() if x["status"] == "failed")
        and sum(1 for x in by_i0.values() if x["status"] == "done") == 2
        and len(parks0) >= 2 and all(e.get("park_s", 0) >= 1.5 for e in parks0),
        str(rec_h0)[:250] + " " + str(parks0)[:250])

h.finish()
