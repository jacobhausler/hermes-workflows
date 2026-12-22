#!/usr/bin/env python3
"""est-sy342.59 — the red admission door must not launder its own stale arm
into a terminal death for every retried create.

Defect shape (field runs 20990101-000079-fixturexxxxxxxxxx and
20990101-000078-fixturexxxxxxxxxxx): three nodes of one run died
session_create_failed in the same second; each retry parked the full
_ADMISSION_BROKER_PARK_MAX_S (120 s), re-read the door once, and died `door_wait` —
because the park is shorter than ADMISSION_BROKER_STORM_WINDOW_S (180 s) and the rows
that arm the red are the parked nodes' OWN, seconds old. A parked broker
records nothing new, so while the parked nodes are the only ones trying the
door can never turn green inside the park: the refusal was deterministic
whatever the retry budget. The amber branch already reasons this way; the
red branch now acts on it.

The law this file pins (operator ruling R1/R2):

  (A) after a red park, a re-read that is still red decides by whether a NEW
      storm outcome landed DURING the park — by comparing the LEDGER with
      ITSELF: the (newest storm stamp, rows carrying it) pair read before the
      park against the same pair at the re-read (`admission_broker_view` gains that pair,
      `storm_newest_ts` + `storm_newest_count`). A whole-second ledger stamp
      is never compared against a fractional wall clock — `admission_broker_stamp` int()s
      its ts, so a stamp-vs-clock cut misses a landing inside the park's
      first fractional second. Aging only ever LOWERS the pair; a rise is
      always a landing;
  (B) no new outcome: the red is only the old outcomes aging, so the spawn
      passes as a PROBE (one `door.probe` event beside the `door.park`
      fields, same keys) instead of a typed refusal — and consecutive probe
      passes of one runner process are spaced so a run's retried creates
      never share a start second; the PASS commits the spacing slot (a
      probe refused for lack of wall does not move it), and fit is judged
      against the wall ELAPSED since the gate call began, never the
      scheduled park;
  (C) a storm outcome that lands during the park (the gateway IS still
      failing) keeps the typed `door_wait` refusal, verbatim as before;
  (D) a probe whose spacing cannot fit inside the remaining node wall (same
      15 % respawn reserve the park check keeps) gets the honest typed
      refusal now, never an open-ended wait;
  (E) everything else is untouched bytes: the wall-too-short refusal fires
      before any park, and amber is still ONE bounded pause then
      spawn-anyway;
  (F) END TO END against the fake child: three simultaneous create deaths
      with default retries, then an answering gateway — every item gets a
      real second create (6 spawns, 3 create_failed + 3 accepted ledger
      rows), the three second creates start in different seconds, and no
      node ends `door_wait`;
  (G) a gateway that keeps failing still ends each node in a TYPED death
      once its ladder is spent — bounded spawns, bounded attempts, bounded
      wall, never an endless probe loop.

Legs A-E drive the real `_admission_broker_gate_wait` in-process on short injected
parks (`_ADMISSION_BROKER_PARK_MAX_S` patched down — the park law recomputes from it
verbatim); legs F-G are real runner launches against `tests/fake` with a
short backoff schedule. The file runs in seconds; nothing sleeps a real
120 s park.

Run: python3 tests/test_admission_broker_red_probe_sy34259.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_dp59"
RUNS = HOME / "workflows"
SEATS_GATE = HOME / "seats-gate"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS_GATE)
os.environ.pop("WORKFLOW_DOOR", None)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins probe/park law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py
sys.path.insert(0, str(BUILD))
import wf as wfmod  # noqa: E402
import wfcommon as wfc  # noqa: E402

fails = total = 0
def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:300]}"), flush=True)
    if not cond:
        fails += 1

def line(ts, outcome="create_failed", runner="hand"):
    return json.dumps({"ts": ts, "runner": runner, "outcome": outcome},
                      separators=(",", ":"))

LED = SEATS_GATE / wfc.ADMISSION_BROKER_FILE_NAME
def seed(rows):
    LED.parent.mkdir(parents=True, exist_ok=True)
    LED.write_text("".join(l + "\n" for l in rows))

RUN_DIR = RUNS / "gate-probe"
NODE = {"id": "probe"}

def evs_of(run_dir):
    try:
        return [json.loads(l)
                for l in (Path(run_dir) / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def door_gate_without_sleep(*args):
    """Record the door's requested pause while keeping the test load-free."""
    sleep_requests = []
    def skip_sleep(seconds, abort):
        sleep_requests.append(seconds)
        return not abort()
    with mock.patch.object(wfmod, "_admission_broker_abort_sleep", side_effect=skip_sleep):
        result = wfmod._admission_broker_gate_wait(*args)
    return result, sleep_requests

def iso(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
RUN_DIR.mkdir()

# ============ (0) the new admission_broker_view pair (pure, fake clock) =================
NOW = 1_000_000.0
est = wfc.admission_broker_estimate([line(NOW - 50, "convoy"), line(NOW - 30, "create_failed"),
                         line(NOW - 10, "create_failed"), line(NOW - 10, "create_failed"),
                         line(NOW - 20, "accepted")],
                        NOW)
check("(0a) admission_broker_estimate exposes storm_newest_ts = the NEWEST in-window storm "
      "(convoy|create_failed) outcome's ts, and storm_newest_count = how many "
      "rows carry it — accepted rows move neither",
      "storm_newest_ts" in est and "storm_newest_count" in est
      and est.get("storm_newest_ts") == NOW - 10
      and est.get("storm_newest_count") == 2
      and est["signal"] == "red", str(est))
est = wfc.admission_broker_estimate([line(NOW, "accepted"), line(NOW - 5, "other")], NOW)
check("(0b) no storm rows => storm_newest_ts/count are honest absence (None), "
      "not a fabricated zero", "storm_newest_ts" in est
      and est.get("storm_newest_ts") is None
      and "storm_newest_count" in est and est.get("storm_newest_count") is None,
      str(est))
led0 = HOME / "fixture0"
led0.mkdir()
(led0 / "door.jsonl").write_text(line(NOW - 30, "create_failed") + "\n")
v = wfc.admission_broker_view(led0 / "door.jsonl", now=NOW)
check("(0c) admission_broker_view carries both fields through", "storm_newest_ts" in v
      and v.get("storm_newest_ts") == NOW - 30
      and v.get("storm_newest_count") == 1, str(v))
v = wfc.admission_broker_view(HOME / "nope" / "door.jsonl", now=NOW)
check("(0d) the unknown path carries both as null (never absent, never invented)",
      "storm_newest_ts" in v and v.get("storm_newest_ts") is None
      and "storm_newest_count" in v and v.get("storm_newest_count") is None
      and v["signal"] == "unknown", str(v))

# ============ in-process gate legs on injected short parks =================
_ABSENT = object()      # main has no probe state at all: legs must FAIL per
                        # assertion there, never die on an AttributeError
_saved = (wfmod._ADMISSION_BROKER_PARK_MAX_S,
          getattr(wfmod, "_ADMISSION_BROKER_PROBE_SPACING_S", _ABSENT),
          getattr(wfmod, "_ADMISSION_BROKER_PROBE_PASS_S", _ABSENT))
try:
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5          # injected short park (the law reads
                                          # the constant verbatim at call time)

    # ---- (A) red with NO new storm outcome during the park => PROBE -------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    t_now = time.time()
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    r, sleeps = door_gate_without_sleep(
        RUN_DIR, NODE, 0, 1, 6, lambda: False)
    evs = evs_of(RUN_DIR)
    probes = [e for e in evs if e.get("event") == "door.probe"]
    parks = [e for e in evs if e.get("event") == "door.park"
             and e.get("signal") == "red"]
    check("(A) a red park re-read that saw no NEW storm outcome passes the spawn "
          "through as a probe: NO refusal, and the park itself still rode "
          "door.park signal=red and the shared pause seam was called once",
          r is None and len(parks) == 1 and len(sleeps) == 1
          and 0 < sleeps[0] <= wfmod._ADMISSION_BROKER_PARK_MAX_S
          and parks[0].get("park_s") == round(sleeps[0], 3),
          f"sleep_requests={sleeps} r={r} evs={evs}")
    check("(A2) the pass logs door.probe with the door.park field set (park_s, "
          "node, index, spawn, signal, convoy_recent, create_recent, "
          "ewma_per_min) and the armed counts verbatim",
          len(probes) == 1
          and {"park_s", "node", "index", "spawn", "signal", "convoy_recent",
               "create_recent", "ewma_per_min"} <= set(probes[0])
          and probes[0]["signal"] == "red" and probes[0]["create_recent"] == 3
          and probes[0]["node"] == "probe", str(probes))
    check("(A3) the probe pass stamped the LEDGER nothing (a parked/passing gate "
          "records no outcome — only spawns do)",
          LED.read_text().count("\n") == 3)

    # ---- (B) consecutive probes never share a start second ----------------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    r2 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 1, 1, 6, lambda: False)
    probes2 = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.probe"]
    spaced = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.park"
              and e.get("signal") == "probe_spacing"]
    gap = iso(probes2[0]["ts"]) - iso(probes[0]["ts"]) if len(probes2) == 1 else -1
    check("(B) the second probe of the SAME runner process is spaced behind the "
          "first (>= the shipped _ADMISSION_BROKER_PROBE_SPACING_S, > 1 s so retried "
          "creates of one run cannot share a start second): the wait itself "
          "is loud (door.park signal=probe_spacing)",
          r2 is None and len(probes2) == 1 and len(spaced) == 1
          and abs(gap) >= 1.0,
          f"gap={gap:.2f} evs={evs_of(RUN_DIR)}")
    check("(B2) the shipped spacing constant guarantees different seconds "
          "(>= 1.0 s between consecutive probe passes of one process)",
          getattr(wfmod, "_ADMISSION_BROKER_PROBE_SPACING_S", 0.0) >= 1.0)

    # ---- (C) a storm outcome that lands DURING the park keeps the refusal -
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    def _mid_park_stamp():
        time.sleep(0.4)                   # inside the 1.5 s injected park
        for _ in range(3):                # burst through the re-read: the
                                          # pass/refuse cut is the park-start
                                          # ts, and a burst can never straddle
                                          # it empty-handed
            with open(LED, "a") as f:
                f.write(line(time.time(), "create_failed",
                             runner="midpark") + "\n")
            time.sleep(0.35)
    th = threading.Thread(target=_mid_park_stamp, daemon=True)
    th.start()
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 1.5
    r3 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 2, 1, 6, lambda: False)
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5
    th.join(timeout=5)
    evs = evs_of(RUN_DIR)
    check("(C) a red re-read after a NEW storm outcome landed during the park is "
          "still the typed door_wait refusal (the gateway IS still failing) — "
          "no door.probe rode this leg",
          r3 is not None and r3.get("error_class") == "door_wait"
          and "still red after" in r3.get("error", "")
          and not [e for e in evs if e.get("event") == "door.probe"],
          f"r={r3}")
    check("(C2) the refusal carries the pre-park door snapshot on `door` and "
          "names the escape hatch, as before",
          r3.get("door", {}).get("signal") == "red"
          and "WORKFLOW_DOOR=off" in r3.get("error", ""))

    # ---- (D) a probe that cannot fit the wall gets the honest refusal now -
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    wfmod._ADMISSION_BROKER_PROBE_SPACING_S = 3.0
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = time.monotonic()   # a probe just passed
    r4, sleeps4 = door_gate_without_sleep(
        RUN_DIR, NODE, 3, 1, 1.2, lambda: False)
    parks4 = [e for e in evs_of(RUN_DIR)
              if e.get("event") == "door.park" and e.get("signal") == "red"]
    check("(D) spacing that no longer fits the remaining wall (same 15 % respawn "
          "reserve law) refuses typed door_wait naming the probe spacing — "
          "the red pause is exactly one bounded seam call",
          r4 is not None and r4.get("error_class") == "door_wait"
          and "probe spacing" in r4.get("error", "")
          and len(parks4) == 1 and len(sleeps4) == 1
          and 0 < sleeps4[0] <= wfmod._ADMISSION_BROKER_PARK_MAX_S
          and parks4[0].get("park_s") == round(sleeps4[0], 3),
          f"sleep_requests={sleeps4} parks={parks4} r={r4}")
    wfmod._ADMISSION_BROKER_PROBE_SPACING_S = _saved[1]
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None

    # ---- (E) untouched branches: zero-park refusal + amber pause ----------
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    r5, sleeps5 = door_gate_without_sleep(
        RUN_DIR, NODE, 4, 1, 0.4, lambda: False)
    parks5 = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.park"]
    check("(E1) a red door with a wall that cannot afford a park dies the "
          "typed refusal BEFORE any park: zero calls to the shared sleep seam "
          "and no door.park event",
          r5 is not None and r5.get("error_class") == "door_wait"
          and "cannot afford a bounded park" in r5.get("error", "")
          and not sleeps5 and not parks5,
          f"sleep_requests={sleeps5} parks={parks5} r={r5}")
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 2, "create_failed")])
    r6, sleeps6 = door_gate_without_sleep(
        RUN_DIR, NODE, 5, 1, 0.4, lambda: False)
    evs = evs_of(RUN_DIR)
    parks6 = [e for e in evs if e.get("event") == "door.park"]
    amber6 = [e for e in parks6 if e.get("signal") == "amber"]
    check("(E2) amber requests exactly ONE bounded pause then spawn-anyway",
          r6 is None and len(parks6) == 1 and len(amber6) == 1
          and len(sleeps6) == 1 and 0 < sleeps6[0] <= 0.2
          and amber6[0].get("park_s") == round(sleeps6[0], 3),
          f"sleep_requests={sleeps6} parks={parks6} r={r6}")

    # ---- (R1) the native-writer legs (operator R1): REAL admission_broker_stamp bytes,
    # PRODUCTION park durations on a VIRTUAL clock. The held head compared
    # the ledger's whole-second stamp with the fractional park start, so a
    # storm row landing in the park's FIRST fractional second (its int stamp
    # <= the park-start instant) passed as aged red. The decision compares
    # the ledger with itself: the (newest storm stamp, rows carrying it)
    # pair before the park against the same pair at the re-read. These legs
    # are RED at the held head (R1c is the probe control that must stay
    # green).
    VT_EPOCH = 1_765_000_000.0

    class _VT:
        """Virtual time module: time()/monotonic() share one line, sleep()
        moves it; every other attribute rides the real module."""
        def __init__(self, real, t):
            self._r = real
            self.t = float(t)
        def time(self):
            return self.t
        def monotonic(self):
            return self.t
        def sleep(self, s):
            self.t += float(s)
        def __getattr__(self, k):
            return getattr(self._r, k)

    # the test module's own `time` binding is the REAL module (bound before
    # any patch), so admission_broker_stamp/wf look virtual while this file keeps wall
    # clocks for its own bookkeeping.
    _sm_time, _wf_time = sys.modules["time"], wfmod.time

    def _r1_gate(seeds, land_at, idx):
        """seeds: [(virtual_ts, runner)]; land_at: virtual ts of ONE mid-park
        native create_failed landing, or None. Returns (refusal, events,
        landed_flag). The park runs at the PRODUCTION duration (120 s of
        virtual time)."""
        RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
        LED.unlink(missing_ok=True)
        for ts_spec, runner_name in seeds:
            wfc.admission_broker_stamp(LED, runner_name, "create_failed",
                           now=VT_EPOCH + ts_spec)
        vt = _VT(time, VT_EPOCH + 100.6)        # park starts at :100.6
        landed = []
        def _abort():
            # the sleep loop polls abort at every virtual slice: land the
            # row inside the park, deterministically, after park start.
            if land_at is not None and not landed and vt.t >= VT_EPOCH + land_at:
                wfc.admission_broker_stamp(LED, "midpark", "create_failed",
                               now=VT_EPOCH + land_at)
                landed.append(1)
            return False
        sys.modules["time"] = vt
        wfmod.time = vt
        try:
            r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, idx, 1, 300, _abort)
        finally:
            sys.modules["time"] = _sm_time
            wfmod.time = _wf_time
        return r, evs_of(RUN_DIR), landed

    wfmod._ADMISSION_BROKER_PARK_MAX_S = 120.0              # PRODUCTION park duration
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    r_a, evs_a, landed_a = _r1_gate([(97.4, "hand"), (98.4, "hand"),
                                     (100.2, "hand")], 100.8, 6)
    parks_a = [e for e in evs_a if e.get("event") == "door.park"
               and e.get("signal") == "red"]
    check("(R1a) a fresh storm row written by the NATIVE writer in the SAME "
          "whole second the park starts, AFTER the park started (stamp "
          "int(100.8)=100 <= park start 100.6: invisible to a stamp-vs-clock "
          "cut), ends the typed door_wait refusal — the pair rose (rows "
          "carrying the newest stamp 1->2). Landed=%s park_s=%s"
          % (bool(landed_a), parks_a and parks_a[0].get("park_s")),
          bool(landed_a) and len(parks_a) == 1 and parks_a[0]["park_s"] == 120.0
          and r_a is not None and r_a.get("error_class") == "door_wait"
          and "still red after" in r_a.get("error", "")
          and not [e for e in evs_a if e.get("event") == "door.probe"],
          f"r={r_a} parks={parks_a} landed={landed_a}")

    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    r_b, evs_b, landed_b = _r1_gate([(40.4, "hand"), (97.4, "hand"),
                                     (99.4, "hand")], 100.8, 6)
    check("(R1b) the equal-count rollover — one old outcome AGES OUT of the "
          "window during the park (stamp 40 is 180.6 s old at the re-read) "
          "while one NATIVE landing arrives in the park's first fractional "
          "second — ends the refusal: the storm count says 3 before and 3 "
          "after, only the pair moved (newest 99->100). Landed=%s"
          % bool(landed_b),
          bool(landed_b) and r_b is not None
          and r_b.get("error_class") == "door_wait"
          and "still red after" in r_b.get("error", "")
          and not [e for e in evs_b if e.get("event") == "door.probe"],
          f"r={r_b} landed={landed_b}")

    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    r_c, evs_c, landed_c = _r1_gate([(97.4, "hand"), (98.4, "hand"),
                                     (99.4, "hand")], None, 6)
    parks_c = [e for e in evs_c if e.get("event") == "door.park"
               and e.get("signal") == "red"]
    probes_c = [e for e in evs_c if e.get("event") == "door.probe"]
    check("(R1c) NO new storm row during a PRODUCTION 120 s park (virtual "
          "clock, native writer): the pair is unchanged, the aged-only red "
          "emits door.probe and passes (control — no landing: landed=%s)",
          not landed_c and r_c is None and len(parks_c) == 1
          and parks_c[0]["park_s"] == 120.0 and len(probes_c) == 1,
          f"r={r_c} parks={parks_c} probes={probes_c}")
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None             # virtual slot must not leak

    # ---- (R2) the spacing-slot and elapsed-wall legs (operator R2): a
    # probe that will not pass must not move the shared spacing slot, and
    # the "can this fit" check reads the wall ACTUALLY elapsed since this
    # gate call began, not the scheduled park. VIRTUAL clock, injected short
    # parks, shipped spacing constant. RED at the held head: it stored the
    # slot before the fit check and cut the fit against the scheduled park.
    # est-7ub5o: on the real clock R2a2 bet that L2 and L3 reach their
    # decisions within 1.5 s of L1's pass. A loaded runner took longer, no gap
    # was owed any more, and the leg had nothing left to measure (run 2789
    # attempt 2 shard 3: spaced=[] r3=None). Only the door's own parks move
    # this clock, so the gap owed is one exact number. Forced with a 5 s reply
    # stall at the refused probe's finish: the base reads 5 s elapsed and
    # goes red with that same shape; the virtual clock stays at 0.65 s.
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(VT_EPOCH + 700 - k, "create_failed") for k in (5, 4, 3)])
    sys.modules["time"] = wfmod.time = _VT(time, VT_EPOCH + 700.0)
    try:
        r_1 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 7, 1, 10, lambda: False)
        slot_1 = wfmod._ADMISSION_BROKER_PROBE_PASS_S       # L1 passed with no gap owed
        r_2 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 8, 1, 0.7, lambda: False)
        slot_2 = wfmod._ADMISSION_BROKER_PROBE_PASS_S
        RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
        r_3 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 9, 1, 10, lambda: False)
    finally:
        sys.modules["time"], wfmod.time = _sm_time, _wf_time
    check("(R2a1) the first probe passes; the second, refused for lack of "
          "wall AFTER its park, does NOT move the shared spacing slot (the "
          "slot still marks L1's real pass). L2 err=%s"
          % (r_2 or {}).get("error_class"),
          r_1 is None and slot_1 is not None
          and r_2 is not None and r_2.get("error_class") == "door_wait"
          and "probe spacing" in r_2.get("error", "")
          and slot_2 == slot_1,
          f"slot_1={slot_1} slot_2={slot_2} r2={r_2}")
    spaced3 = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.park"
               and e.get("signal") == "probe_spacing"]
    check("(R2a2) a probe with enough wall after a REFUSED probe waits only "
          "the gap owed to the last REAL pass (the shipped 1.5 s less the "
          "0.35 s and 0.5 s parked since then, not 1.5 s behind a pass that "
          "never happened; refusing at the fit gate must not invent debt)",
          r_3 is None and len(spaced3) == 1
          and abs(spaced3[0]["park_s"] - (1.5 - 0.35 - 0.5)) < 0.01,
          f"spaced={spaced3} r3={r_3}")
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None

    # (R2b) a park that wakes LATE: a scheduled 0.8 s park consumes 1.9 s of
    # a 2.0 s wall (virtual clock, one forced wake overrun). The fit check
    # must read the ELAPSED wall — the probe below the 15 % respawn reserve
    # gets the honest refusal, not a pass with 0.1 s left.
    def _r2b_gate():
        RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
        LED.unlink(missing_ok=True)
        for k in range(3):
            wfc.admission_broker_stamp(LED, "hand", "create_failed",
                           now=VT_EPOCH + 499.0 + k * 0.3)
        vt = _VT(time, VT_EPOCH + 500.0)
        woke = []
        def _late_wake():
            if not woke:
                woke.append(1)
                vt.t += 1.9                     # the wake lands late
            return False
        sys.modules["time"] = vt
        wfmod.time = vt
        try:
            wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.8
            return wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 10, 1, 2, _late_wake), \
                evs_of(RUN_DIR)
        finally:
            sys.modules["time"] = _sm_time
            wfmod.time = _wf_time
            wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5
            wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    r_4, evs_4 = _r2b_gate()
    check("(R2b) a park that overruns its schedule is refused when what is "
          "left of the wall falls below the respawn reserve — the fit check "
          "uses the wall ELAPSED since this gate call began (head passed "
          "with 0.1 s of a 2 s wall left, below the 0.3 s reserve)",
          r_4 is not None and r_4.get("error_class") == "door_wait"
          and "probe spacing" in r_4.get("error", "")
          and not [e for e in evs_4 if e.get("event") == "door.probe"],
          f"r={r_4} evs={evs_4}")
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None

    # ---- (R3) ONE lock hold makes the whole spacing decision (operator hold
    # 2, ITEM 1): the held head reads the last pass under the lock, RELEASES,
    # does the fit check, then takes the lock again to write the slot it
    # computed earlier, so gates of one runner preempted between the two
    # holds all compute the SAME slot. This leg forces that interleaving
    # instead of hoping for it: the module's probe lock is swapped for a
    # wrapper that yields at every RELEASE, and three red re-reads of THIS
    # process reach the spacing decision together over a start barrier. The
    # measure is a fake child's OWN start (the O_EXCL claim the child draws at
    # its birth, popped at the seam where the runner calls Popen), never the
    # door.probe event's intent — the same reading ACCEPT(3) uses. RED at the
    # held head: all three children start within milliseconds of each other.
    #
    # Time window (est-i1ztt): the claim mtime also carries that child's own
    # interpreter launch latency after the door's booked slot. The leg used to
    # run the shipped 1.5 s spacing and bet that launch jitter stayed under
    # 0.5 s. Loaded CI shards lost that bet twice: a 0.53 s skew (run 986
    # shard 3, first gap 0.969 s) and a second child about 5.0 s late (run
    # 2789 attempt 2 shard 3, gaps 6.521 s and 0.231 s). The leg now sets its
    # OWN spacing window to 8.0 s (and a 40 s wall to fit three slots plus the
    # reserve). That leaves 7.0 s of headroom: one child's launch may take up
    # to 7.0 s longer than the next one's before their gap falls under the
    # unchanged 1.0 s threshold. The two-hold defect still books one shared
    # slot and starts all three children within milliseconds.
    wfmod._ADMISSION_BROKER_PROBE_SPACING_S = 8.0
    class _YieldReleaseLock:
        """Probe-lock wrapper: the inner lock is ALREADY free when release()
        sleeps, so a sibling gets the entire decision before the releasing
        thread can re-acquire — the preemption the two-hold shape cannot
        survive."""
        def __init__(self, inner, yield_s):
            self._inner = inner
            self._yield_s = yield_s
        def acquire(self, blocking=True, timeout=-1):
            return self._inner.acquire(blocking, timeout)
        def release(self):
            self._inner.release()
            time.sleep(self._yield_s)
        def __enter__(self):
            self.acquire()
            return self
        def __exit__(self, *exc):
            self.release()
            return False

    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    att_r3 = HOME / "att-r3"
    shutil.rmtree(att_r3, ignore_errors=True)
    att_r3.mkdir(parents=True)
    q_r3 = att_r3 / "q.txt"
    q_r3.write_text("REVIEW dp59 r3\n")
    _lock0 = wfmod._ADMISSION_BROKER_PROBE_LOCK
    bar_r3 = threading.Barrier(3)
    refusal_r3 = {}

    def _r3_gate_then_spawn(k):
        bar_r3.wait()                   # all three reach the gate together
        r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 20 + k, 1, 40,
                                  lambda: False)
        if r is not None:
            refusal_r3[k] = r
            return
        # the gate passed this spawn; the runner's next act is Popen. Pop the
        # real fake child HERE so the assertion reads its birthtime, not an
        # event time. FAKE_CREATE_FAILS=0: it claims, answers, exits 0.
        subprocess.run([FAKE, "chat", "--query-file", str(q_r3), "--oneshot",
                        "-Q", "--source", "workflow"],
                       env=dict(os.environ, HERMES_HOME=str(HOME),
                                FAKE_LOG=str(att_r3 / "fake.log"),
                                FAKE_MODE="create_fail",
                                FAKE_CREATE_FAILS="0",
                                FAKE_CREATE_SHARED="1",
                                FAKE_ATTEMPT_DIR=str(att_r3)),
                       capture_output=True, text=True, timeout=30)
    wfmod._ADMISSION_BROKER_PROBE_LOCK = _YieldReleaseLock(_lock0, 0.05)
    try:
        ths_r3 = [threading.Thread(target=_r3_gate_then_spawn, args=(k,))
                  for k in range(3)]
        for t in ths_r3:
            t.start()
        for t in ths_r3:
            t.join(timeout=60)
    finally:
        wfmod._ADMISSION_BROKER_PROBE_LOCK = _lock0
    claim_r3 = att_r3 / "claims" / "shared"
    missing_r3 = [n for n in (0, 1, 2) if not (claim_r3 / str(n)).is_file()]
    starts_r3 = sorted((claim_r3 / str(n)).stat().st_mtime
                       for n in (0, 1, 2)) if not missing_r3 else []
    gaps_r3 = [round(b - a, 4) for a, b in zip(starts_r3, starts_r3[1:])]
    check("(R3) the whole spacing decision is ONE atomic lock hold: three red "
          "re-reads of one runner forced to reach it together (a probe lock "
          "that yields on every release) all pass with no refusal and none "
          "books a shared slot — their fake children's ACTUAL starts are "
          "pairwise >= 1.0 s apart in three distinct whole seconds",
          not refusal_r3 and not missing_r3 and len(starts_r3) == 3
          and min(gaps_r3) >= 1.0 and len({int(s) for s in starts_r3}) == 3,
          f"refusals={sorted(k for k in refusal_r3)} missing={missing_r3} "
          f"gaps={gaps_r3} starts={starts_r3}")
    spaced_r3 = [e for e in evs_of(RUN_DIR) if e.get("event") == "door.park"
                 and e.get("signal") == "probe_spacing"]
    check("(R3b) the children's gaps are the door's own waits: exactly the two "
          "owed spacing parks are logged, each >= 1.0 s (a leg that started "
          "three children in one second logged none)",
          len(spaced_r3) == 2 and all(e["park_s"] >= 1.0 for e in spaced_r3),
          str([(e.get("park_s")) for e in spaced_r3])[:300])
    wfmod._ADMISSION_BROKER_PROBE_SPACING_S = _saved[1]
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None

    # ---- (R4) the spacing decision reads ONLY clocks sampled INSIDE the
    # lock (operator hold 3, ITEM 1): the held head samples the elapsed wall
    # BEFORE acquiring the probe lock and fits against that sample, so a
    # gate descheduled between the sample and the acquisition decides on a
    # stale value. The delay is forced, not hoped for: the probe lock is
    # swapped for a wrapper that sleeps before it acquires. Against a 0.60 s
    # wall, a real 0.10 s red park and a forced 0.35 s delay just before the
    # lock, the head passes and books the slot with ~0.15 s left (below the
    # 0.25 s respawn reserve); the in-lock sample refuses typed door_wait and
    # leaves the slot untouched. RED at the held head.
    class _DelayAcquireLock:
        """Probe-lock wrapper: sleeps BEFORE the inner acquire, pinning the
        deschedule between any pre-lock sampling and the lock hold."""
        def __init__(self, inner, delay_s):
            self._inner = inner
            self._delay_s = delay_s
        def acquire(self, blocking=True, timeout=-1):
            time.sleep(self._delay_s)
            return self._inner.acquire(blocking, timeout)
        def release(self):
            return self._inner.release()
        def __enter__(self):
            self.acquire()
            return self
        def __exit__(self, *exc):
            self.release()
            return False

    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
    RUN_DIR.joinpath("events.jsonl").unlink(missing_ok=True)
    seed([line(t_now - 5, "create_failed"), line(t_now - 4, "create_failed"),
          line(t_now - 3, "create_failed")])
    wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.1          # the REAL 0.10 s red park
    _lock1 = wfmod._ADMISSION_BROKER_PROBE_LOCK
    wfmod._ADMISSION_BROKER_PROBE_LOCK = _DelayAcquireLock(_lock1, 0.35)
    try:
        r_5 = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 11, 1, 0.6, lambda: False)
    finally:
        wfmod._ADMISSION_BROKER_PROBE_LOCK = _lock1
        wfmod._ADMISSION_BROKER_PARK_MAX_S = 0.5
    check("(R4) a deschedule between the elapsed-wall sample and the probe "
          "lock buys no pass: 0.60 s wall, real 0.10 s red park, forced "
          "0.35 s delay before the lock — the gate returns the typed "
          "door_wait refusal (fit decided from clock reads taken inside the "
          "lock, the refusal still built after the release) and the spacing "
          "slot is untouched",
          r_5 is not None and r_5.get("error_class") == "door_wait"
          and "probe spacing" in r_5.get("error", "")
          and wfmod._ADMISSION_BROKER_PROBE_PASS_S is None
          and not [e for e in evs_of(RUN_DIR) if e.get("event") == "door.probe"],
          f"r={r_5} slot={wfmod._ADMISSION_BROKER_PROBE_PASS_S}")
    wfmod._ADMISSION_BROKER_PROBE_PASS_S = None
finally:
    (wfmod._ADMISSION_BROKER_PARK_MAX_S, wfmod._ADMISSION_BROKER_PROBE_SPACING_S,
     wfmod._ADMISSION_BROKER_PROBE_PASS_S) = _saved

# ============ e2e legs against the real runner + fake child =================
SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}

def mk_run(name, nodes, seats_dir, **meta):
    r = RUNS / name
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    Path(seats_dir).mkdir(parents=True, exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4,
         "retry_backoff": [1.0, 2.0], "retry_budget": 60}
    m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wf_run(name, extra_env, timeout, launch=(str(BUILD / "wf.py"), "run")):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"), **extra_env)
    try:
        subprocess.run([sys.executable, *launch, name],
                       env=env, capture_output=True, text=True, timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        return False

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def spawns_of(r):
    lg = r / "logs"
    return len(list(lg.glob("*.log"))) if lg.exists() else 0

# ---- (F) the bead's incident, end to end: three simultaneous create deaths,
# default retries, gateway then answers. Main: every retry parks and dies
# door_wait (2 of the ladder spent, zero real second creates). Fixed: every
# item gets a real second create, the starts are spaced, nobody dies
# door_wait, and the ledger ends 3 create_failed + 3 accepted. The window
# carries ONE third-party row (runner "prior"): a red at the gate instant
# must not depend on which sibling death stamps first (a third-party row is
# ordinary ledger life; the probe decision reads storm ts, never runner).
# est-7ub5o: the leg owns its time window. With the shipped 1.5 s spacing and a
# 12 s wall, the third probe had 1.2 s to spare before the door refused it, and
# the start gaps had 0.5 s to spare. The real runner now runs with a 2 s park,
# an 8 s spacing and a 60 s wall; the shipped constant keeps its own pin (B2).
# Measurements: the red claim-file gaps were 0.884 s (run 2789 attempt 2, shard
# 3) and 0.808 s (run 2794, shard 3). An 8 s spacing gives 7.0 s of room above
# the 1.0 s bar: with a 5.6 s / 5.0 s child-start stall the base claim gap is
# 0.89 s (RED) while the fixed Popen gaps stay 8 s (GREEN).
LAUNCH_F = ("-c", f"import sys; sys.path.insert(0, {str(BUILD)!r}); import wf; "
                  "wf._ADMISSION_BROKER_PARK_MAX_S = 2.0; "
                  "wf._ADMISSION_BROKER_PROBE_SPACING_S = 8.0; "
                  "wf.main(sys.argv[1])")
seats_f = HOME / "seats-f"
shutil.rmtree(seats_f, ignore_errors=True)
seats_f.mkdir(parents=True)
(t_now := time.time())
(seats_f / wfc.ADMISSION_BROKER_FILE_NAME).write_text(line(t_now - 10, "create_failed",
                                               runner="prior") + "\n")
r_f = mk_run("dp59-fan", [{
    "id": "f", "type": "agent", "goal": "REVIEW dp59 base", "timeout": 60,
    "schema": SCHEMA,
    "fanout": {"items": [{"q": f"dp{i}"} for i in range(3)],
               "quorum": 3,
               "goal": "REVIEW dp59 {q}"},
}], seats_f, item_concurrency=3)
finished = wf_run("dp59-fan", {"WF_SEATS_DIR": str(seats_f),
                               "FAKE_MODE": "create_fail",
                               "FAKE_CREATE_FAILS": "3",
                               "FAKE_CREATE_SHARED": "1",
                               "FAKE_ATTEMPT_DIR": str(HOME / "att-f")},
                  timeout=240, launch=LAUNCH_F)
rec_f = rec_of(r_f, "f")
items_f = rec_f.get("output", {}).get("all_results") or []
evs_f = evs_of(r_f)
probe_ts = sorted(e["ts"] for e in evs_f if e.get("event") == "door.probe")
# ACCEPT(3) measures SPACING at the children themselves: the runner's spawn
# ledger holds each child's launch instant (`started_ns`, taken as Popen
# returns; the last three rows are the three retried creates). door.probe event
# times are the gate's intent, not the spawn — the law is about starts. The
# fake's O_EXCL claims (N=3,4,5) prove that the retried creates really ran;
# their mtimes also carry the child's own interpreter start (est-7ub5o).
claim_f = HOME / "att-f" / "claims" / "shared"
# ITEM 2 (fixture): an absent claim file means that retried create never
# started — that is a named RED, not a crash. The first hold died here with an
# uncaught FileNotFoundError while COLLECTING timestamps, which reads as an
# engine fault instead of the door refusing a child.
missing_f = [n for n in (3, 4, 5) if not (claim_f / str(n)).is_file()]
starts_f = [ns / 1e9 for ns in sorted(
    row["started_ns"] for row in map(json.loads, (r_f / "spawn-ledger.jsonl")
                                     .read_text().splitlines())
    if row.get("role") == "child")[3:]]
led_f = [json.loads(l) for l in
         (seats_f / wfc.ADMISSION_BROKER_FILE_NAME).read_text().splitlines()]
own_f = [x for x in led_f if x.get("runner") == "dp59-fan"]
by_q = {str((x.get("item") or {}).get("q")): x for x in items_f}
check("(F) ACCEPT(1)+(3): three simultaneous create deaths with DEFAULT retries "
      "and an answering gateway — the fan still completes: every item DONE at "
      "attempts=2 (a real second create each; main dies door_wait at attempts=2 "
      "having created nothing), six spawns total, and NO door_wait anywhere on "
      "the run (finished={})".format(finished),
      finished and rec_f["status"] == "done" and len(by_q) == 3
      and all(by_q[f"dp{i}"]["status"] == "done"
              and by_q[f"dp{i}"].get("attempts") == 2 for i in range(3))
      and spawns_of(r_f) == 6
      and not [e for e in evs_f if e.get("error_class") == "door_wait"]
      and not [x for x in items_f if x.get("error_class") == "door_wait"],
      json.dumps({"rec": {k: rec_f.get(k) for k in ("status", "error_class")},
                  "items": {k: (v.get("status"), v.get("attempts"),
                                v.get("error_class")) for k, v in by_q.items()},
                  "spawns": spawns_of(r_f)})[:400])
check("(F2) ACCEPT(3): the three probe passes exist and the three retried "
      "creates' ACTUAL child starts (Popen instants, not door.probe "
      "event times) are pairwise >= 1.0 s apart — the retried creates of one "
      "run start in different seconds",
      len(probe_ts) == 3 and not missing_f and len(starts_f) == 3
      and min(b - a for a, b in zip(starts_f, starts_f[1:])) >= 1.0
      and len({int(s) for s in starts_f}) == 3,
      f"never_started={missing_f} (no O_EXCL claim => that retried create "
      f"never started); starts={starts_f} probes={probe_ts}")
check("(F3) the ledger tells the whole story: this run stamped exactly 3 "
      "create_failed (the burst) + 3 accepted (the probed second creates) — "
      "the seeded third-party row excluded",
      len(own_f) == 6
      and sum(1 for x in own_f if x.get("outcome") == "create_failed") == 3
      and sum(1 for x in own_f if x.get("outcome") == "accepted") == 3,
      str(led_f)[:300])

# ---- (G) a gateway that keeps failing stays BOUNDED: seeded red + every
# create dying. Both shapes end in a typed death once the ladder is spent —
# door_wait (main) or the create death itself (fixed, probed attempts) — with
# <= the default transient ladder's spawns. Never an endless probe loop.
seats_g = HOME / "seats-g"
shutil.rmtree(seats_g, ignore_errors=True)
seats_g.mkdir()
t_seed = time.time()
(seats_g / wfc.ADMISSION_BROKER_FILE_NAME).write_text("".join(
    line(t_seed - off, "create_failed", runner="prior") + "\n"
    for off in (30, 40, 50)))
r_g = mk_run("dp59-storm", [{"id": "solo", "type": "agent",
                             "goal": "REVIEW dp59 storm", "timeout": 8}],
             seats_g)
finished_g = wf_run("dp59-storm", {"WF_SEATS_DIR": str(seats_g),
                                   "FAKE_MODE": "create_fail",
                                   "FAKE_ATTEMPT_DIR": str(HOME / "att-g")},
                    timeout=120)
rec_g = rec_of(r_g, "solo")
check("(G) a red door and a gateway that keeps failing still ends the node in a "
      "TYPED death within its ladder (door_wait or session_create_failed), with "
      "<= 3 spawns and a bounded wall — probes ride the ladder, they do not "
      "replace it (finished={})".format(finished_g),
      finished_g and rec_g["status"] == "failed"
      and rec_g.get("error_class") in ("door_wait", "session_create_failed",
                                       "transport_exhausted")
      and int(rec_g.get("attempts") or 0) <= 3
      and spawns_of(r_g) <= 3,
      json.dumps({k: rec_g.get(k) for k in ("status", "error_class", "attempts")})
      + f" spawns={spawns_of(r_g)}")
check("(G2) the storm leg parked at the door (door.park events exist) — the "
      "bounded behavior is the door's own, not an accident of the backoff",
      any(e.get("event") == "door.park" for e in evs_of(r_g)))

# ---- (H) the docs the change touches say the new truth ---------------------
dt_ext = (BUILD / "references" / "death-table.md").read_text()
row = next((l for l in dt_ext.splitlines() if l.startswith("| `door_wait`")), "")
check("(H1) the death table's door_wait row carries the probe rule AND both "
      "probe-era refusal causes (a NEW storm outcome during the park; a probe "
      "spacing that cannot fit the remaining wall), states that a park cut "
      "short ends `cancelled` and NOT door_wait, and its payload list names "
      "the new pair",
      "door.probe" in row and "probe spacing" in row and "cancelled" in row
      and "cut short, or" not in row
      and "storm_newest_ts" in row and "storm_newest_count" in row,
      row[:300])
ops = (BUILD / "references" / "operations.md").read_text()
_ops_flat = " ".join(ops.split())
check("(H2) operations.md no longer says red-after-the-park is flatly terminal: "
      "the red sentence decides by NEW storm outcomes during the park, carries "
      "the spacing law, and BOTH payload enumerations carry the new pair "
      "(and the unreadable-ledger null list does too)",
      "still red, or a wall that cannot afford the park, dies typed"
      not in _ops_flat
      and ops.count("storm_newest_ts") >= 2 and "storm_newest_count" in ops
      and ops.count("storm_newest_count") >= 3
      and "door.probe" in ops and "probe_spacing" in ops)

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
