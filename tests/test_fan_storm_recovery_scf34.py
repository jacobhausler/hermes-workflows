#!/usr/bin/env python3
"""est-sy342.34 — laws (3) and (4): the create-aware admission gate, and the
bounded recovery from the storm it arms.

(3) pins that create failures are visible to admission end to end: a ledger
fixture holding two of them reads amber through admission_broker_view and the next spawn
rides a bounded pause before the create even starts, then runs to done (the
fail-open amber law — pause once, spawn anyway). (4) pins the other half: the
arm is a lapse, not a latch, so a run that ended storm-held re-drives and
completes once its own rows age out of the window.

The incident, the other laws, and why this case is separate:
tests/fan_door_lib.py.

TIMING (est-sy342.82 item 3): the amber leg's drive (`DRIVE scf34-door`)
measures wall = 15.9 s on an idle runner (five replays, 15.8-15.9 s,
2026-12-08; SCF34_TIMING=1 prints live figures) and the whole file runs
~56 s. The #865 review hit this leg inside the pre-split monolith, where a
110 s test-process cap cut the file off and only the uncapped replay passed
— do not cap this file short of its measured walls and report a false red.

Run: cd tests && python3 test_fan_storm_recovery_scf34.py
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / "home_scf34c"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
sys.path.insert(0, str(HERE))
import fan_door_lib as lib  # noqa: E402  (the home pins above come first: import order is the law)

h = lib.Harness(HOME)
wfc = lib.wfcommon
h.fresh()

SEATS_D = str(HOME / "seats-door")

# ================= (3) FIXTURE-ARMED AMBER PAUSES THE NEXT CREATE ============
# Seed this leg's own ledger with two create deaths (no convoy), then launch a
# HEALTHY run: the gate must read amber through admission_broker_view (create_recent=2)
# and park the spawn once (the bounded amber pause) BEFORE the create — the
# admission door now sees create failures end to end.
seats = Path(SEATS_D)
seats.mkdir(parents=True, exist_ok=True)
_now = time.time()
(seats / "door.jsonl").write_text(
    "".join(json.dumps({"ts": _now - off, "runner": "scf34-prior",
                        "outcome": "create_failed", "ms": 30_000}) + "\n"
            for off in (5, 15)))
r_d = h.mk("scf34-door", [{"id": "a", "type": "agent",
                           "goal": "REVIEW scf34 door ok",
                           "schema": lib.SCHEMA}])
h.wf_run("scf34-door", {"WF_SEATS_DIR": SEATS_D}, timeout=90)  # healthy fake, door ON
evs_d = h.events(r_d)
ambers = [e for e in evs_d if str(e.get("event")) == "door.park"
          and e.get("signal") == "amber"]
h.check("ACCEPT(3) door: a ledger fixture holding two create failures reads "
        "non-green through the gate — the spawn rode a bounded amber pause "
        "(door.park signal=amber) and the node still ran to done (fail-open "
        "amber law: pause once, spawn anyway)",
        h.rec_of(r_d, "a")["status"] == "done"
        and len(ambers) >= 1 and all(0 < e.get("park_s", 0) <= 15.5
                                     for e in ambers),
        str(h.rec_of(r_d, "a"))[:200] + " " + str(ambers)[:200])

# ---- (4) two-phase recovery e2e (review M2 required change): the RED arm is
# proven with REAL create deaths arming the window inside one run (Phase A),
# and the recovery is a genuine REDRIVE of that same run after the rows lapse
# out of the storm window (Phase B = `run.py --resume` of the run id). The
# claim pinned is the fan completing on the far side of its own storm — the
# arm is a lapse, not a latch, and the door_wait shape is re-driveable. ----
SEATS_B = str(HOME / "two")
seats_b = Path(SEATS_B)
seats_b.mkdir(parents=True, exist_ok=True)
r_t = h.mk("scf34-two", [{"id": "a", "type": "agent",
                          "goal": "REVIEW scf34 two-phase ok",
                          "schema": lib.SCHEMA}],
           extra_env={"WF_SEATS_DIR": SEATS_B, "FAKE_MODE": "create_fail",
                      "FAKE_CREATE_FAILS": "99",
                      "FAKE_ATTEMPT_DIR": str(HOME / "att-two")})
h.wf_run("scf34-two", {"WF_SEATS_DIR": SEATS_B, "FAKE_MODE": "create_fail",
                       "FAKE_CREATE_FAILS": "99",
                       "FAKE_ATTEMPT_DIR": str(HOME / "att-two")}, timeout=120)
rowsA = [r0 for r0 in h.door_rows(SEATS_B, "scf34-two")]
recA = h.rec_of(r_t, "a")
h.check("ACCEPT(4a) recovery is E2E, phase A: this run's three REAL create deaths "
        "arm the window (>=3 live create_failed rows) and the first drive ends "
        "with the node held at the door or cap (door_wait / transport_exhausted / "
        "session_create_failed — the honest storm shapes; no silent success)",
        sum(1 for r0 in rowsA if r0.get("outcome") == "create_failed") >= 3
        and recA["status"] == "failed"
        and recA.get("error_class") in ("door_wait", "transport_exhausted",
                                        "session_create_failed"),
        str(recA)[:200] + " rows=" + str(len(rowsA)))
# age THIS ledger's own rows (JSON-level: epoch ts reads like any other; a
# regex would miss ISO-ts lines — the fake stamps ISO), then REDRIVE the same
# run and drive it again on the lapsed window.
_lp = Path(SEATS_B) / "door.jsonl"
try:
    _lines = [json.loads(_x) for _x in _lp.read_text().splitlines() if _x.strip()]
except ValueError:
    _lines = []
for _L in _lines:
    _L["ts"] = _now - 200
_lp.write_text("".join(json.dumps(_L) + "\n" for _L in _lines))
# The storm lives in TWO files, and this leg must lapse BOTH. The seats ledger
# makes the gate read green; the run's own retry-window.json carries the
# per-node backoff deadline the boot waits out BEFORE its first spawn (wf.py
# _retry_window_load, est-9ceqc), so a live deadline there costs the drive a
# wait this leg never asked for. On a quiet runner the wait hid inside the drive
# budget; on a loaded CI lane it pushed the drive past its settle bound and the
# record came back `status: running` (run 47987066340, lane 0, est-3p1ax). Age
# it with the same premise: the storm lapsed, so lapse all of it.
_wp = r_t / wfc.RETRY_WINDOW_FILE
if _wp.exists():
    try:
        _w = json.loads(_wp.read_text())
    except ValueError:
        _w = {}
    for _k, _v in (list(_w.items()) if isinstance(_w, dict) else []):
        if isinstance(_v, dict) and "deadline" in _v:
            if os.environ.get("SCF34_TIMING"):
                print(f"WINDOW {_k} deadline was {_v['deadline'] - _now:+.1f}s "
                      f"from now — that much boot wait this leg removes")
            _v["deadline"] = float(_now - 200)
    _wp.write_text(json.dumps(_w))
_envB = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(HOME / "workflows"),
             FAKE_LOG=str(HOME / "fake.log"), WF_SEATS_DIR=SEATS_B,
             FAKE_MODE="create_fail", FAKE_CREATE_FAILS="0",
             FAKE_ATTEMPT_DIR=str(HOME / "att-two"))
_rd = subprocess.run([sys.executable, str(lib.BUILD / "wf.py"), "redrive",
                      "scf34-two", "--mode=same-fingerprint-resume"],
                     env=_envB, capture_output=True, text=True, timeout=60)
h.check("ACCEPT(4b) recovery is E2E, phase B(i): the storm-ended run is REDRIVABLE — "
        "`wf.py redrive` accepts it (the door_wait shape re-drives, it is not a "
        "dead roster)",
        _rd.returncode == 0, (_rd.stdout + _rd.stderr)[:200])
h.wf_run("scf34-two", {"WF_SEATS_DIR": SEATS_B, "FAKE_MODE": "create_fail",
                       "FAKE_CREATE_FAILS": "0",
                       "FAKE_ATTEMPT_DIR": str(HOME / "att-two")}, timeout=120)
# The record is the drive's LAST committed bytes, and a loaded host can make
# the first read after the drive return land before it settles (the #865
# review saw `status: running` at exactly this line on a CI lane). Wait for
# the terminal record with a bounded deadline — the spawn-ledger witness
# shape the T13 leg of test_amend_reload_observed_sy34250.py uses (deadline,
# re-read, short sleep) — and assert once on what actually settled.
_endB = time.time() + 30
while True:
    recB = h.rec_of(r_t, "a")
    if (recB.get("status") in ("done", "failed", "partial", "skipped")
            or time.time() >= _endB):
        break
    time.sleep(0.05)
h.check("ACCEPT(4c) recovery is E2E, phase B(ii): driving THAT SAME RUN after the "
        "storm window lapsed re-gates green and the fan node COMPLETES (the "
        "re-drive of a create-stormed run converges once the arm ages out — "
        "bounded recovery, no new knob)",
        recB["status"] == "done", str(recB)[:200])

h.finish()
