#!/usr/bin/env python3
"""est-40zxg.22 — preventive spawn spacing at the ONE gate point, plus a
jittered transient retry ladder.

RED at origin/main 3cbc7bb4: no spacing code exists (`git grep
'SPAWN_STAMP\\|min_interval\\|spawn_interval' origin/main -- wf.py
wfcommon.py` answers nothing) and `_retry_sleep`'s transient branches are
deterministic — same args, same delay. Siblings that die together therefore
re-drive in lockstep and re-collide on the gateway's titled-create lock
(field 2026-12-07, run 20261207-025043-hw-burndown-door-b: two siblings died
on create together, retried in the same second — backoff 4.0 s, zero jitter —
collided both times, then both died `door_wait` on a 120 s red park).

Legs (acceptance mapping in parentheses):
  S1  default-on: the second spawn of one process waits the interval and the
      paid wait rides the run ledger as `door.spacing spacing_ms`
      ("node.started (or the door ledger row) records the spacing wait in ms
      so the knob is tunable on data"). est-sy342.109 follow-up 4: the wait
      and the never-block are asserted on the stamp's RESERVATION DELTA and
      the door's own decision rows, never on wall dt between gate returns.
  S2  two FAKE RUNNER PROCESSES sharing one seats dir, three same-pass spawns
      each: every observable call advances the SHARED reservation by at least
      the interval ("N same-pass spawns across two fake runners sharing one
      seats dir start no closer than the interval" — the chain, not the start
      gaps, is the load-deterministic form of that law; est-sy342.109). One
      file in the seats dir besides the door's own surface: the stamp ("no
      new ledger file beyond one stamp").
  S3  a corrupt, empty, or far-future stamp never blocks a spawn and
      self-heals ("a corrupt/missing stamp file never blocks a spawn").
      The never-block proof is the door's OWN decision rows (no door.spacing
      / door.park booked), never a wall-clock bound, and every timing leg
      runs against its own fresh seats dir — review follow-up 2: a loaded
      runner stretched one owed-nothing call to 0.657 s, and a shared seats
      dir bled an earlier leg's stamp into S5b's gap floor.
  S4  interval 0 (and a negative knob) restores the pre-change blind pass —
      the door books NO wait decision and the stamp file is not even created
      ("interval 0 restores today's behaviour"; the pass-through is proved
      structurally, not by a dt bound — est-sy342.109). WORKFLOW_DOOR=off
      stays the exact escape hatch.
  S5  the knob retimes (0.15 s) and parses: garbage reads as the default. The
      retime is read off the reservation the write booked (delta >= the knob)
      and the paid wait the row carries (< the default's pay), not off the
      wall gap (est-sy342.109).
  S6  the run's create hold must not re-converge the spawns spacing
      separated: with the shared monotonic deadline armed, every same-pass
      gate call still advances the shared reservation by at least the
      interval, and the re-convergence the leg exists to catch is caught by
      the paid-wait rows — the reservation is the LAST act before admit, so
      a park cannot collapse the spacing it paid (B2; the return-instant gap
      floor this leg carried went red ONCE naturally at load ~5: a caller
      descheduled 0.41 s between its reservation and its return reads the
      next gap short — est-sy342.109).
  S7  the door path of a quorum drain: a real fan-out wave, interval 2.0, the
      QSLEEP straggler delayed to the gate by a persisted retry window, so it
      is UN-STARTED and parked at the door when the drain lands — the record
      carries the same quorum-moment evidence a killed RUNNING child carries
      (never cancel silently, whatever seam the cancel meets the lane at).
  S8  the dispatch-gate arm takes the NO-RESERVE arm (est-sy342.109 item 3):
      three back-to-back `wf.py dispatch-gate` calls against a fresh seats
      dir and a green door each report waited_s 0.0 and book NOTHING — no
      door.spacing row, no stamp file — because the gate spawns no child: the
      dispatched runner's own gate pass books the titled-create slot. (RED at
      4c90250: waited_s 0.0/0.73/0.67 and TWO door.spacing rows for ZERO
      spawns — a wasted reservation plus up to one interval per parked
      dispatch.)
  L1  the transient ladder never repeats a delay for the same args (dict and
      fixed-list branches) ("two attempts with the same attempt number do
      not get the same delay").
  L2  every draw stays inside the schedule bound — the value the persisted
      retry-window deadline is computed from ("bounds stay inside the
      persisted retry window").
  L3  the draw band at every rung of the default ladder is at least one
      create duration wide (healthy create median 3.6 s, p90 4.5 s): sibling
      retries re-spread over >= one create duration rather than re-converging
      (12-07 03:00Z amendment).
  L4  the rate-limited branch is untouched bytes.

Stdlib-only, no pytest; every sandbox pin is set BEFORE `wf` imports.
Run: python3 tests/test_spawn_spacing_40zxg22.py
"""
import fcntl
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_sp40z22"
RUNS = HOME / "workflows"
SEATS = HOME / "seats"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS)
os.environ.pop("WORKFLOW_DOOR", None)
os.environ.pop("WORKFLOW_SPAWN_SPACING_S", None)
sys.path.insert(0, str(BUILD))
import wf as wfmod  # noqa: E402

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:300]}"), flush=True)
    if not cond:
        fails += 1


shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()

STAMP = SEATS / "spawn-stamp.txt"
NODE = {"id": "sp"}
INTERVAL = 1.0   # the shipped default, knob unset


def use_seats(name):
    """H2 (review follow-up 2): give a timing leg its OWN fresh seats dir.
    The never-block and gap-floor assertions read the stamp and door ledger
    exactly as this leg armed them — no earlier leg's writes (shared stamp,
    shared door.jsonl) can bleed in: at the review head a mutated tree made
    S5b's 0.15 s gap read 0.041 across legs. S2's cross-process law still
    shares one dir: this leg's own."""
    global SEATS, STAMP
    SEATS = HOME / ("seats-" + name)
    shutil.rmtree(SEATS, ignore_errors=True)
    SEATS.mkdir(parents=True)
    os.environ["WF_SEATS_DIR"] = str(SEATS)
    STAMP = SEATS / "spawn-stamp.txt"


def fresh_run(name):
    r = RUNS / name
    r.mkdir()
    return r


def disarm_stamp():
    """Seed a past reservation so the next gate call owes nothing — legs stay
    independent of the waits earlier legs paid."""
    SEATS.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(f"{time.time() - 10.0:.3f}\n")


def use_default_knob():
    """R2 (est-40zxg.22 closing pass 3): scripts/suite.py now pins
    WORKFLOW_SPAWN_SPACING_S=0 in every case's env — the suite owns the pacing
    the tests see. Every leg that asserts the SHIPPED DEFAULT pops the knob
    itself, before it builds any child env, so no parent value can decide a
    default leg regardless of leg order. The import-time pop stays; this makes
    each default leg self-contained."""
    os.environ.pop("WORKFLOW_SPAWN_SPACING_S", None)


def reserved_slot():
    """Read the pool's current reservation under the SAME flock the gate books
    under, so a read can never land on the writer's truncate-then-write seam
    (a torn float is not a chain instant). est-sy342.109 follow-up 4: the gap
    legs assert on this value, never on wall dt between gate returns. The
    chain law is exact and load-free: every booking write computes
    `slot = max(prev, now)` and writes `slot + interval >= prev + interval`,
    so a gate call that observed tip `b` and leaves tip `a` owes
    `a - b >= interval` whenever it booked — while its own RETURN instant can
    drift arbitrarily far under load (the measured field red: a caller
    descheduled 0.41 s after reserving made the NEXT caller's gap read 0.59
    against a 1.0 s interval). A missing stamp reads as None (no file is
    created by the read); an empty/corrupt one reads as the gate's own 0.0."""
    if not STAMP.exists():
        return None
    try:
        with open(STAMP, "r+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.seek(0)
                return float(fh.read().strip() or "0.0")
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
    except (OSError, ValueError):
        return None


def gate(run, wall=60.0, i=0, spawn=1, abort=lambda: False):
    t0 = time.time()
    r = wfmod._door_gate_wait(run, NODE, i, spawn, wall, abort)
    return r, time.time() - t0, time.time()   # refusal, dt, end instant


def spacing_rows(run):
    try:
        return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()
                if '"door.spacing"' in l]
    except FileNotFoundError:
        return []


def wait_rows(run):
    """The door's OWN wait decisions for this run — paid spacing or a park.
    A spawn that owed no wait books no row, so an empty list IS the
    never-block evidence, read from the decision rather than the wall."""
    try:
        return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()
                if '"door.spacing"' in l or '"door.park"' in l]
    except FileNotFoundError:
        return []


# ---------------- S1 default-on: first passes, second waits, ledger loud ----
use_default_knob()   # R2: this leg tests the shipped default, not a parent's pin
run1 = fresh_run("s1")
use_seats("s1")
r, dt1, end1 = gate(run1, i=0)
check("S1a a missing stamp never blocks: the first spawn passed with NO wait "
      "decision booked (est-sy342.109: the door's OWN rows are the never-block "
      "evidence, not a dt bound)",
      r is None and not wait_rows(run1), f"dt={dt1:.3f} r={r}")
check("S1b the gate gained exactly one file in the seats dir — the stamp",
      STAMP.exists() and sorted(p.name for p in SEATS.iterdir()) == ["spawn-stamp.txt"],
      str(sorted(p.name for p in SEATS.iterdir())) if SEATS.exists() else "no seats dir")
try:
    sv = float(STAMP.read_text().strip()) if STAMP.exists() else 0.0
except ValueError:
    sv = -1.0
check("S1c the stamp carries one wall instant (the reserved next-allowed slot)",
      end1 <= sv <= end1 + INTERVAL + 0.05, f"stamp={sv} end={end1:.3f}")
before2 = reserved_slot()
r, dt2, end2 = gate(run1, i=1)
after2 = reserved_slot()
delta2 = (after2 or 0.0) - (before2 or 0.0)
gap = end2 - end1
rows = spacing_rows(run1)
check("S1d the second same-pass spawn was made to wait: the call advanced the "
      "pool's reservation by >= the interval AND the door booked a paid-wait "
      "row (est-sy342.109: reservation delta + door row, not wall dt — the "
      "return-instant floor red once naturally under load, where the chain "
      "cannot)",
      r is None and before2 is not None and after2 is not None
      and delta2 >= INTERVAL - 0.01 and len(rows) == 1 and rows[0]["spacing_ms"] > 0,
      f"delta={delta2:.3f} gap={gap:.3f} dt={dt2:.3f} rows={str(rows)[:200]}")
check("S1e the paid wait rides the run ledger: one door.spacing row with spacing_ms, "
      "node, interval_s",
      len(rows) == 1 and rows[0]["spacing_ms"] > 0 and rows[0]["node"] == "sp"
      and rows[0].get("interval_s") == 1.0, str(rows))

# ---------------- S2 two fake runners, one seats dir, same pass -------------
CHILD = (
    "import fcntl, json, os, sys, time\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, os.environ['HW_BUILD'])\n"
    "import wf\n"
    "run = Path(os.environ['HW_RUN'])\n"
    "stamp = Path(os.environ['WF_SEATS_DIR']) / 'spawn-stamp.txt'\n"
    "def reserved():\n"
    "    if not stamp.exists():\n"
    "        return None\n"
    "    with open(stamp, 'r+', encoding='utf-8') as fh:\n"
    "        fcntl.flock(fh, fcntl.LOCK_EX)\n"
    "        try:\n"
    "            fh.seek(0)\n"
    "            return float(fh.read().strip() or '0.0')\n"
    "        finally:\n"
    "            fcntl.flock(fh, fcntl.LOCK_UN)\n"
    "for i in range(3):\n"
    "    before = reserved()\n"
    "    r = wf._door_gate_wait(run, {'id': 'lane'}, i, i + 1, 60.0, lambda: False)\n"
    "    assert r is None, r\n"
    "    print(json.dumps({'start': time.time(), 'before': before,\n"
    "                      'after': reserved()}), flush=True)\n"
)
la, lb = RUNS / "s2a", RUNS / "s2b"
la.mkdir()
lb.mkdir()
use_seats("s2")
use_default_knob()   # R2: the children must space at the default, not a suite pin
disarm_stamp()       # tip in the past: every child's before-read sees a real tip
env = dict(os.environ, HW_BUILD=str(BUILD))
pa = subprocess.Popen([sys.executable, "-c", CHILD], env=dict(env, HW_RUN=str(la)),
                      stdout=subprocess.PIPE, text=True)
pb = subprocess.Popen([sys.executable, "-c", CHILD], env=dict(env, HW_RUN=str(lb)),
                      stdout=subprocess.PIPE, text=True)
starts = []
advances = []
for p in (pa, pb):
    out = p.communicate(timeout=120)[0]
    check("S2a the fake runner exited clean", p.returncode == 0, out[-300:])
    recs = [json.loads(l) for l in out.splitlines() if l.strip()]
    starts += [rec["start"] for rec in recs]
    advances += [round(rec["after"] - rec["before"], 3) for rec in recs
                 if rec["before"] is not None and rec["after"] is not None]
starts.sort()
gaps = [round(b - a, 3) for a, b in zip(starts, starts[1:])]
min_adv = min(advances) if advances else -1.0
check("S2b two runners sharing one seats dir: all 6 same-pass calls ADVANCE the "
      "shared reservation by >= the interval (the pool-wide, cross-process "
      "spacing law read off the chain, not off the start gaps — an in-flight "
      "deschedule stretches a caller's own start, never the gap the chain "
      "keeps; est-sy342.109)",
      len(starts) == 6 and len(advances) == 6 and min_adv >= INTERVAL - 0.01,
      f"advances={advances} start_gaps={gaps}")
check("S2c the cross-process spacing still costs at most one extra interval per "
      "spawn (total wall < 8 s for 6 slots — not a wedge)",
      starts and starts[-1] - starts[0] < 8.0,
      f"span={starts[-1] - starts[0] if starts else -1:.2f}")
n2 = [len(spacing_rows(la)) >= 2, len(spacing_rows(lb)) >= 2]
check("S2d each runner's waits are loud on its own ledger (>=2 door.spacing rows per run)",
      all(n2), f"rows_a={len(spacing_rows(la))} rows_b={len(spacing_rows(lb))}")
check("S2e still exactly one new seats-dir file after the cross-process fan",
      STAMP.exists() and sorted(p.name for p in SEATS.iterdir()) == ["spawn-stamp.txt"],
      str(sorted(p.name for p in SEATS.iterdir())))

# ---------------- S3 corrupt / empty / far-future stamps never block --------
# H2 (review follow-up 2): never-block is proved from the door's OWN decision
# rows, not a wall-clock bound — a loaded runner once stretched an
# owed-nothing call to 0.657 s and reddened a correct leg. The door records a
# wait decision (door.spacing / door.park) whenever it makes a spawn wait;
# no row plus no refusal IS the fail-open.
use_default_knob()   # R2: S3b/S3c assert the default's reservation — self-contained
run3 = fresh_run("s3")
use_seats("s3")
STAMP.write_text("not-a-float\n\n")
r, dt, end = gate(run3)
check("S3a a corrupt stamp never blocks (fail-open): the door took no spacing "
      "or park decision for the spawn",
      r is None and not wait_rows(run3), f"dt={dt:.3f} rows={wait_rows(run3)}")
try:
    healed = float(STAMP.read_text().strip())
except ValueError:
    healed = -1.0
check("S3b the corrupt stamp was replaced by a real reservation", healed > 0, str(healed))
disarm_stamp()
STAMP.write_text(str(time.time() + 1_000_000.0))
_rows3 = len(wait_rows(run3))
r, dt, end = gate(run3, i=2)
check("S3c a far-future stamp (clock skew) never blocks and self-heals: NO new "
      "wait decision (the delta on this run's ledger, not the whole file — "
      "est-sy342.109 carry), and the stamp now holds the clamped reservation",
      r is None and len(wait_rows(run3)) == _rows3
      and end <= float(STAMP.read_text().strip()) <= end + INTERVAL + 0.05,
      f"dt={dt:.3f} stamp={STAMP.read_text().strip()}")
STAMP.write_text("")
_rows3 = len(wait_rows(run3))
r, dt, end = gate(run3, i=3)
check("S3d an empty stamp never blocks: no new wait decision (ledger delta, "
      "est-sy342.109 carry)",
      r is None and len(wait_rows(run3)) == _rows3,
      f"dt={dt:.3f} rows={wait_rows(run3)[_rows3:]}")

# ---------------- S4 interval 0 == today's blind pass ------------------------
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"
run4 = fresh_run("s4")
use_seats("s4")
r, dt, _ = gate(run4)
r2, dt2, _ = gate(run4, i=1)
check("S4a interval 0: two same-pass spawns pass with NO wait decision booked "
      "(est-sy342.109: the blind path is proved structurally — no door row, no "
      "booking — not by a dt bound)",
      r is None and r2 is None and not wait_rows(run4),
      f"dt={dt:.3f}/{dt2:.3f} rows={wait_rows(run4)}")
check("S4b interval 0 touches no stamp file (the pre-change blind path verbatim)",
      not STAMP.exists())
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "-5"
gate(run4, i=2)
check("S4c a negative knob is off, not an exception or a wait",
      not STAMP.exists())
os.environ.pop("WORKFLOW_SPAWN_SPACING_S", None)

# ---------------- S5 off hatch and knob parsing ------------------------------
use_default_knob()   # R2: S5c asserts garbage-reads-as-the-shipped-default —
# the leg sets its own knob value from here on, so no parent value can ride in
# and answer for the default.
os.environ["WORKFLOW_DOOR"] = "off"
run5 = fresh_run("s5")
use_seats("s5")
r, dt, _ = gate(run5)
r2, dt2, _ = gate(run5, i=1)
check("S5a WORKFLOW_DOOR=off bypasses spacing too (exact fail-open, one hatch): "
      "no wait decision, no booking (est-sy342.109: structural, not dt)",
      r is None and r2 is None and not wait_rows(run5) and not STAMP.exists(),
      f"dt={dt:.3f}/{dt2:.3f}")
os.environ.pop("WORKFLOW_DOOR", None)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0.15"
disarm_stamp()
r, dt, e1 = gate(run5)
b2 = reserved_slot()
r, dt, e2 = gate(run5, i=1)
a2 = reserved_slot()
delta = (a2 or 0.0) - (b2 or 0.0)
rows5 = spacing_rows(run5)
paid = rows5[-1]["spacing_ms"] if rows5 else -1
check("S5b the knob retimes: the second call booked a reservation exactly the "
      "knob's size advanced (>= 0.15, the chain law) but strictly under a "
      "default-interval pay (the door's own spacing_ms row < 900 ms — with the "
      "1.0 default the pair pays ~1000). est-sy342.109: the retime reads off "
      "the stamp and the row, not the wall gap",
      0.15 - 0.01 <= delta < 1.0 and 0 < paid < 900,
      f"delta={delta:.3f} paid_ms={paid} gap={e2 - e1:.3f}")
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "soon"
check("S5c garbage on the knob reads as the default, never as off and never raises",
      getattr(wfmod, "_spawn_spacing_s", lambda: -1.0)() == 1.0)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "2.5"
check("S5d the knob retimes the accessor too",
      getattr(wfmod, "_spawn_spacing_s", lambda: -1.0)() == 2.5)
os.environ.pop("WORKFLOW_SPAWN_SPACING_S", None)

# ---------------- S6 the create hold must not re-converge spaced spawns ------
# B2: _CREATE_HOLD parks every spawn of a run on ONE shared monotonic
# deadline, so spacing paid BEFORE the parks collapses: measured at
# 38fe49dc (t/probe/hold_probe.py), four same-pass spawns behind a 3 s hold
# paid three door.spacing waits and admitted at 3.001/3.001/3.001/3.002 s —
# gaps 0.000 s, inside the interval the stamp exists to enforce. The
# reservation is now the LAST act before admit, so behind the hold the
# admits still serialize at the interval.
use_default_knob()   # R2: S6 asserts the default interval against the hold — self-contained
run6 = RUNS / "s6"
run6.mkdir()
use_seats("s6")
disarm_stamp()
with wfmod._CREATE_HOLD_LOCK:
    wfmod._CREATE_HOLD[run6.name] = time.monotonic() + 2.0   # the shared deadline
ends6 = []
obs6 = []
t6 = time.monotonic()
def _hold_pass(i):
    before = reserved_slot()
    r = wfmod._door_gate_wait(run6, NODE, i, i + 1, 60.0, lambda: False)
    assert r is None, r
    ends6.append(time.monotonic())
    obs6.append((before, reserved_slot()))
ts6 = [threading.Thread(target=_hold_pass, args=(i,)) for i in range(4)]
for t in ts6:
    t.start()
    time.sleep(0.02)
for t in ts6:
    t.join()
with wfmod._CREATE_HOLD_LOCK:
    wfmod._CREATE_HOLD.pop(run6.name, None)
ends6.sort()
gaps6 = [round(b - a, 3) for a, b in zip(ends6, ends6[1:])]
adv6 = [round(a - b, 3) for (b, a) in obs6 if b is not None and a is not None]
check("S6 with the run's create hold armed, every same-pass admit advanced the "
      "shared reservation by >= the interval — the hold cannot re-converge the "
      "spacings (est-sy342.109: the reservation delta is the law; the "
      "return-instant gap floor this leg carried read [0.59, 1.0, 1.0] once "
      "naturally at load ~5, where the chain still read the exact interval)",
      len(ends6) == 4 and min(ends6) - t6 >= 1.8
      and len(adv6) == 4 and min(adv6) >= INTERVAL - 0.01,
      f"advances={adv6} gaps={gaps6} admits={[round(e - t6, 3) for e in ends6]}")
check("S6 the hold-postponed admits book their waits loudly (the paid rows are "
      "the re-convergence tripwire: four admits behind one shared deadline that "
      "collapsed onto one slot would book < 3 waits)",
      len(spacing_rows(run6)) >= 3, f"{len(spacing_rows(run6))} rows")

# ---------------- S7 quorum drain during the spacing park keeps the evidence --
# The B1 twin of test_quorum_default_flip_eh1 leg C, at the DOOR path: a real
# fan-out wave (fake children, real runner), interval 2.0, and the QSLEEP
# straggler delayed to the gate by a 0.8 s persisted retry window — so the two
# quick lanes hold the near slots, the straggler parks AT THE DOOR, and the
# drain's SIGKILL scan finds no registered child: the cancel lands during the
# spacing wait, before the spawn ever happened. Deterministic (the window is
# the engine's own pre-spawn seam, est-9ceqc), and it is the exact incident
# shape: the record must carry the same quorum-moment evidence the killed-
# RUNNING path carries — 'never cancel silently', whatever seam the cancel
# meets the lane at (the relabel at the run_child door-return site,
# est-40zxg.22 B1).
r7 = RUNS / "s7-quorum-spacing"
(r7 / "nodes").mkdir(parents=True)
(r7 / "gates").mkdir()
(r7 / "graph.json").write_text(json.dumps({"name": r7.name, "nodes": [
    {"id": "w", "type": "agent", "fanout": {
        "goal": "{item}", "items": [{"goal": "SLEEP 0.3 a"}, {"goal": "SLEEP 0.3 b"},
                                    {"goal": "QSLEEP 30 running"}],
        "quorum_drain_s": 0}}]}))
(r7 / "run.json").write_text(json.dumps({"hermes_bin": str(HERE / "fake"),
                                         "concurrency": 1, "item_concurrency": 3,
                                         "node_timeout": 60}))
use_seats("s7")
disarm_stamp()   # the pass owes its waits: the straggler's slot lands seconds ahead
(r7 / "retry-window.json").write_text(json.dumps(
    {"w#2": {"deadline": time.time() + 0.8, "attempts": 0, "log": []}}))
flog7 = HOME / "s7.log"
flog7.write_text("")
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "2.0"
p7 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", r7.name],
                      env=dict(os.environ, FAKE_LOG=str(flog7)),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
t7 = time.time()
rec7 = None
while time.time() - t7 < 60:
    try:
        d7 = json.loads((r7 / "nodes" / "w.json").read_text())
    except Exception:
        d7 = {}
    if d7.get("status") in ("done", "failed"):
        rec7 = d7
        break
    time.sleep(0.05)
try:
    p7.wait(timeout=30)
except subprocess.TimeoutExpired:
    p7.kill()
    p7.wait()
os.environ.pop("WORKFLOW_SPAWN_SPACING_S", None)
rs7 = (rec7 or {}).get("output", {}).get("all_results") or []
cancel7 = [x for x in rs7 if x.get("error_class") == "cancelled"]
check("S7 the drain wave still commits: 2 done, 1 cancelled, node done",
      (rec7 or {}).get("status") == "done"
      and len([x for x in rs7 if x.get("status") == "done"]) == 2 and len(cancel7) == 1,
      json.dumps({"status": (rec7 or {}).get("status"),
                  "s": [x.get("status") for x in rs7]})[:200])
check("S7 the armed straggler never spawned (cancelled pre-spawn, zero tokens spent)",
      len([l for l in flog7.read_text().splitlines() if l.strip()]) == 2,
      flog7.read_text()[:200])
check("S7 the cancel landed during the door spacing",
      any("at the admission door" in (x.get("error") or "") for x in cancel7),
      json.dumps([x.get("error") for x in cancel7])[:250])
check("S7 the door-path quorum cancel carries the quorum-moment evidence",
      any("quorum moment" in (x.get("error") or "") for x in cancel7),
      json.dumps([x.get("error") for x in cancel7])[:250])

# ---------------- S8 the dispatch-gate arm books no spacing reservation -------
# est-sy342.109 item 3: the parked dispatch verb applies the gate's admission
# laws but spawns NOTHING — the titled create belongs to the dispatched runner,
# whose own gate pass books its slot. RED at 4c90250: three back-to-back calls
# against a fresh seats dir and a green door reported waited_s 0.0/0.73/0.67
# and booked two pool slots for zero spawns.
use_default_knob()   # the arm must dodge the SHIPPED default, not a suite pin
p8 = RUNS / "s8-park"
p8.mkdir()
use_seats("s8")      # fresh dir: the FIRST call would owe nothing even reserved
_spec8 = json.dumps({"wait_s": 5.0, "park_dir": str(p8), "park_name": "s8"})
_out8 = []
for _i in range(3):
    _c8 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "dispatch-gate",
                          _spec8], env=dict(os.environ), capture_output=True,
                         text=True, timeout=60)
    check(f"S8 dispatch-gate call {_i} exited 0 with one JSON verdict",
          _c8.returncode == 0 and _c8.stdout.strip().startswith("{"),
          (_c8.stderr or "")[-200:])
    _out8.append(json.loads(_c8.stdout))
_waits8 = [o["park"]["waited_s"] for o in _out8]
check("S8 the no-reserve dispatch-gate arm: three back-to-back parked calls on "
      "a green door each report outcome cleared and waited_s 0.0 — the gate "
      "spawns nothing, so it neither pays the interval nor books a slot for a "
      "create that is not its own",
      all(o["park"]["outcome"] == "cleared" for o in _out8)
      and all(w == 0.0 for w in _waits8),
      f"waits={_waits8}")
_sp8 = ([json.loads(l) for l in (p8 / "events.jsonl").read_text().splitlines()
         if '"door.spacing"' in l] if (p8 / "events.jsonl").exists() else [])
check("S8 the arm booked NOTHING for the pool: zero door.spacing rows in the "
      "batch dir and no spawn-stamp.txt ever created in the seats dir",
      not _sp8 and not STAMP.exists(),
      f"rows={str(_sp8)[:200]} stamp={STAMP.exists()}")

# ---------------- L the transient ladder jitters -----------------------------
POL = wfmod._retry_conf_params({})[0]   # default exp policy: base 2, ceiling 30
RAW = "hermes -z: agent failed: Connection error."


def draws(i, n=300, pol=POL, raw=RAW):
    return [wfmod._retry_sleep(pol, i, raw) for _ in range(n)]


d1 = wfmod._retry_sleep(POL, 1, RAW)
d2 = wfmod._retry_sleep(POL, 1, RAW)
check("L1 same args, same attempt number: the exponential branch never repeats a delay",
      d1 != d2, f"{d1} == {d2}")
fx = (5.0, 20.0)
check("L1b same args: the fixed-index branch never repeats a delay either",
      wfmod._retry_sleep(fx, 0, RAW) != wfmod._retry_sleep(fx, 0, RAW))
check("L1c same attempt, different sibling draws (the incident shape): two calls at i=1 differ",
      wfmod._retry_sleep(POL, 1, RAW) != wfmod._retry_sleep(POL, 1, RAW))
all_draws = [dr for i in range(12) for dr in draws(i, 40)]
check("L2 every transient draw stays inside the schedule ceiling (the bound the "
      "persisted retry-window deadline rides)",
      all(0.0 <= d <= 30.0 for d in all_draws),
      f"min={min(all_draws):.3f} max={max(all_draws):.3f}")
small = {"base": 1.0, "ceiling": 1.5}
sd = draws(0, 200, pol=small)
check("L2b a ceiling SMALLER than the jitter floor still bounds the draw (never overruns "
      "the window)", all(0.0 <= d <= 1.5 for d in sd),
      f"max={max(sd):.3f}")
check("L2c the fixed-list bound holds too (tuple (2,4) never draws past 4)",
      all(0.0 <= d <= 4.0 for d in draws(5, 200, pol=(2.0, 4.0))))
CREATE_DUR = 3.6   # measured healthy-create median, seconds (bead: 3.6 s, p90 4.5 s)
widths = {i: round(max(v) - min(v), 3) for i, v in
          ((i, draws(i, 400)) for i in (0, 1, 2, 3, 4, 6, 10))}
check("L3 every rung's draw band is at least one create duration wide (sibling retries "
      "re-spread, they do not re-converge)",
      all(w >= CREATE_DUR for w in widths.values()), str(widths))
check("L3b the shipped floor constant carries the margin (>= 4.0 s)",
      getattr(wfmod, "_RETRY_JITTER_SPAN_FLOOR_S", 0.0) >= 4.0,
      str(getattr(wfmod, "_RETRY_JITTER_SPAN_FLOOR_S", None)))
rl = draws(0, 100, raw="openai.RateLimitError: Error code: 429 - slow down")
rl2 = draws(1, 100, raw="Error code: 429")
check("L4 the rate-limited branch is untouched: i=0 stays within [0, 5], i=1 within [0, 20]",
      all(0.0 <= d <= 5.0 for d in rl) and all(0.0 <= d <= 20.0 for d in rl2))

print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILURES'} ({total} checks)")
sys.exit(1 if fails else 0)
