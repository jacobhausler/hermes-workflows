#!/usr/bin/env python3
"""est-ilnvx — the W0 admission door: ledger, estimator, gate, trim, watchdog
consumer, status payload, escape hatch. ADMISSION-BROKER-SPEC acceptance minus
the fleet soak (that rides the release lap).

Scale law this suite proves at every fan size the owner demanded (1/10/100/
1k/10k+ items), arithmetic first, asserts after:

  A ledger line is fixed-format <= ADMISSION_BROKER_LINE_CAP_B (256 B), one write() below
  PIPE_BUF, so any spawn rate costs one O_APPEND syscall and reads cost one
  bounded <=128 KB tail. The AGE cap (1200 s) is the operative bound at every
  realistic rate: at R creates/min the file holds at most 20*R lines, and the
  2026-11-30 fleet night (~10k/day peaking ~40/min) peaks at ~800 lines ~ 72 KB
  at ~90 B/line — under the 128 KB byte cap, so no trim even trips mid-night.
  The byte cap only binds a wedged writer: at the worst-case 256 B line the
  128 KB tail is <= 512 lines; the count cap 2000 bounds byte-syphon writers
  with tiny lines. 1 item/day: <=1 line, age cap idles. 100k+/day: the file is
  a constant 128 KB, trims every few spawns, and ENOSPC on any of those trims
  degrades exactly one writer's appends (B5) — the broker can never GROW the
  file while it is unable to bound it.

Self-lockup (the owner's fail-open directive) is structural, and B/C/D pin it
as behavior: red needs >=3 real convoy events inside a 180 s window that the
EWMA window can even hold, so a lone stale stamp can never starve the fleet;
a parked broker records nothing new (D1 asserts the parked launch itself
stamps nothing), so red ages out at the storm window by itself
(A5: the same 3 convosys 200 s old read green); and an unreadable ledger, a
degraded writer, or WORKFLOW_DOOR=off all spawn blind like today, verbatim.

Sections: A estimator (pure, fake clock) | B ledger/trim (real fs, real errno)
| C gate (in-process, real clock, sub-second walls) | D contract launches
through the real runner against tests/fake (red parks a spawn, off passes,
accepted stamps, status seats:true payload) | E the watchdog consumes the
same signal (red tick defers every revival).

Run: python3 tests/test_admission_broker_ilnvx.py
"""
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "homeILNVX"
RUNS = HOME / "workflows"
SEATS = HOME / "seats"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins door-internal law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py
sys.path.insert(0, str(BUILD))
import wf as wfmod  # noqa: E402
wfc = wfmod.wfcommon

fails = total = 0
def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:300]}"), flush=True)
    if not cond:
        fails += 1

def line(ts, outcome="accepted", runner="hand"):
    return json.dumps({"ts": int(ts), "runner": runner, "outcome": outcome},
                      separators=(",", ":"))

def seed(p, lines):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(l + "\n" for l in lines))

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()

# ---------------- A — the pure estimator on a fake clock ----------------
N = 1_000_000.0            # fake clock; every ts below is relative to N
def est(lines, now=N):
    return wfc.admission_broker_estimate(lines, now)

e = est([])
check("A1 empty ledger is green (fail-open read, blind spawn)",
      e["signal"] == "green" and e["convoy_recent"] == 0)

e = est(["{not json", "[]", '"str"', "null",
         line(N, "bogus_outcome"), line(N, "convoy", runner="x"),
         "[1,2]"], now=N)
# the one convoy line above IS parseable and inside the window — but a
# malformed-line storm must not arm red: 1 convoy -> amber ceiling.
check("A2 torn/unparseable/unknown-outcome lines skipped; one real convoy caps at amber",
      e["signal"] == "amber" and e["convoy_recent"] == 1)

e = est([line(N - 10, "convoy"), line(N - 20, "convoy")])
check("A3 two convosys storm <3: amber, never red",
      e["signal"] == "amber" and e["convoy_recent"] == 2)

e = est([line(N - 10, "convoy"), line(N - 20, "convoy"), line(N - 30, "convoy")])
check("A4 three convosys arm red with convoy_recent counting the storm",
      e["signal"] == "red" and e["convoy_recent"] == 3)

e = est([line(N - 190, "convoy"), line(N - 200, "convoy"), line(N - 210, "convoy"),
         line(N - 220, "convoy"), line(N - 230, "convoy")])
check("A5 a storm that aged out of the 180 s window reads green (no self-lockup)",
      e["signal"] == "green" and e["convoy_recent"] == 0)

e = est([line(N, "convoy"), line(N + 400, "convoy"), line(N + 401, "convoy"),
         line(N + 402, "convoy")])
check("A7 future-stamped beyond the 300 s skew are ignored, not trusted",
      e["signal"] == "amber" and e["convoy_recent"] == 1)

e = est([line(N - 1201, "convoy"), line(N - 1300, "convoy"),
         line(N - 1400, "convoy"), line(N - 1500, "convoy")])
check("A9 lines older than the age cap are outside the window (skipped)",
      e["signal"] == "green" and e["lines_in_window"] == 0)

# EWMA: accepted at age 0 / one half-life / two half-lives carries weights
# 1 + 1/2 + 1/4; the Poisson kernel of the half-life-H exponential is H/ln2,
# so rate/min = ln2/H * 60 * sum(w).
e = est([line(N, "accepted"), line(N - 300, "accepted"), line(N - 600, "accepted")])
want = (math.log(2.0) / wfc.ADMISSION_BROKER_EWMA_HALFLIFE_S) * 60.0 * 1.75
check("A6 EWMA drifts accepted arrivals at half-life 300 s (exact kernel)",
      abs(e["ewma_per_min"] - want) < 1e-9,
      f"got {e['ewma_per_min']} want {want}")

e = est([line(N, "convoy")[:-1], line(N - 1, "convoy"), line(N - 2, "convoy")])
check("A8 torn final line (no newline / partial json) skipped like any unparseable",
      e["signal"] == "amber" and e["convoy_recent"] == 2)

# ---------------- B — the ledger file: trim caps, rename-only, degraded ----
LED = SEATS / wfc.ADMISSION_BROKER_FILE_NAME

seed(LED, [line(N - 5000), line(N - 100, "convoy")])   # one line past the age cap
wfc.admission_broker_stamp(LED, "w1", "accepted", now=N - 5000)    # stamps an old line...
wfc.admission_broker_stamp(LED, "w2", "accepted", now=N)           # ...which the next stamp trims
recs = [json.loads(l) for l in LED.read_text().splitlines()]
check("B1 age cap: over-age lines are trimmed at the next stamp, in-window kept, fresh appended",
      [r0["ts"] for r0 in recs] == [N - 100, N],
      f"{recs}")

seed(LED, [line(N - i, "accepted") for i in range(2005)])
wfc.admission_broker_stamp(LED, "w3", "accepted", now=N)
check("B2 count cap: 2005 in-window lines trim to <= 2000 + the fresh stamp",
      LED.read_text().count("\n") <= 2001,
      f"{LED.read_text().count(chr(10))} lines")

pad = "z" * 200
seed(LED, [json.dumps({"ts": int(N), "runner": pad, "outcome": "accepted"},
                      separators=(",", ":")) for _ in range(600)])   # ~147 KB
seed_path_ino_before = LED.stat().st_ino
wfc.admission_broker_stamp(LED, "w4", "accepted", now=N)
after = LED.stat()
check("B3 size cap: a >128 KB ledger trims to the byte cap plus one line",
      after.st_size <= wfc.ADMISSION_BROKER_SIZE_CAP + wfc.ADMISSION_BROKER_LINE_CAP_B,
      f"{after.st_size} bytes")
check("B3b trim is rename-only: the path changed inode (never truncate-in-place)",
      after.st_ino != seed_path_ino_before)

# fd-continuity law: a writer whose O_APPEND fd opened BEFORE the trim keeps
# writing to the dying inode (its line is a lost sample, never a sparse hole);
# any writer that opens AFTER the rename lands on the new inode.
seed(LED, [json.dumps({"ts": int(N), "runner": pad, "outcome": "accepted"},
                      separators=(",", ":")) for _ in range(600)])
old_fd = os.open(LED, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
wfc.admission_broker_stamp(LED, "w5", "accepted", now=N)           # triggers the trim
os.write(old_fd, line(N, "convoy", runner="old-fd-continuity").encode() + b"\n")
os.close(old_fd)
fresh = wfc.admission_broker_tail(LED)
joined = "\n".join(fresh)
check("B4 old-fd writes strand on the dying inode (bounded sample loss, no hole)",
      "old-fd-continuity" not in joined
      and json.loads(fresh[-1])["runner"] == "w5")
seed(LED, [line(N - i) for i in range(5)])
wfc.admission_broker_stamp(LED, "w6", "accepted", now=N)
check("B4b after a rename, a fresh append lands on the new inode",
      any(json.loads(l)["runner"] == "w6" for l in LED.read_text().splitlines()))

# degraded path: a read-only dir makes the trim's tmp-create fail for real
# (EACCES, the same errno family as ENOSPC). The writer must degrade: appends
# skipped, file never grows, reads report unknown (fail-open blind spawn), and
# the second stamp after the dir recovers re-attempts the trim once and clears.
seed(SEATS / "d2" / wfc.ADMISSION_BROKER_FILE_NAME,
     [line(N - 1300), line(N - 5)])
LED2 = SEATS / "d2" / wfc.ADMISSION_BROKER_FILE_NAME
size_before = LED2.stat().st_size
os.chmod(SEATS / "d2", 0o555)
wfc.admission_broker_stamp(LED2, "w7", "accepted", now=N)          # trim needed, fails
check("B5 degraded writer: failed trim skips the append — file never grew, and"
      " every read of it is unknown (the degraded-writer behavior, read through the"
      " canonical surface)",
      LED2.stat().st_size == size_before
      and wfc.admission_broker_view(LED2, now=N)["signal"] == "unknown")
os.chmod(SEATS / "d2", 0o755)
wfc.admission_broker_stamp(LED2, "w8", "accepted", now=N)          # second stamp re-attempts once
recs = [json.loads(l) for l in LED2.read_text().splitlines()]
check("B5b degraded clears on the next stamp: trim ran, file is bounded and real",
      wfc.admission_broker_view(LED2, now=N)["signal"] != "unknown"
      and [r["ts"] for r in recs] == [N - 5, N])
check("B6 missing ledger reads unknown; an empty one reads green",
      wfc.admission_broker_view(SEATS / "nope" / wfc.ADMISSION_BROKER_FILE_NAME)["signal"] == "unknown"
      and (seed(LED, [])) is None
      and wfc.admission_broker_view(LED, now=N)["signal"] == "green")

# ---------------- C — the gate point (real clock, sub-second walls) --------
RUN_DIR = RUNS / "gate-probe"
RUN_DIR.mkdir(parents=True)
NODE = {"id": "probe"}
LED.unlink(missing_ok=True)
seed(LED, [line(time.time() - i, "convoy") for i in (1, 2, 3)])

t0 = time.time()
r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 0, 1, 4, lambda: False)
dt = time.time() - t0
evs = [json.loads(l) for l in (RUN_DIR / "events.jsonl").read_text().splitlines()]
# est-sy342.59: the -1/-2/-3 rows age during the 2 s wall-clamped park and
# NOTHING NEW can land (a parked broker records nothing) — refusing an aged
# red dead-lettered every retried create whatever the retry budget. The
# aged-only red now passes as a probe; the live-storm refusal (a NEW outcome
# landing during the park) is the D1 contract leg below and the (C) leg of
# tests/test_admission_broker_red_probe_sy34259.py.
check("C1 red ledger parks the spawn; a re-read red ONLY from aging passes as a probe",
      r is None and 1.5 < dt < 6.0
      and any(e["event"] == "door.park" and e["signal"] == "red" for e in evs)
      and any(e["event"] == "door.probe" and e["signal"] == "red" for e in evs),
      f"dt={dt:.2f} r={r}")
_probes = [e for e in evs if e.get("event") == "door.probe"]
check("C1b the probe pass carries the park field set (signal red, counts, ewma)",
      len(_probes) == 1 and _probes[0]["signal"] == "red"
      and _probes[0]["convoy_recent"] == 3 and "ewma_per_min" in _probes[0],
      str(_probes))
n_lines = LED.read_text().count("\n")
check("C1c a parked broker records nothing new (no self-starvation fuel)",
      n_lines == 3, f"{n_lines} lines")

LED.unlink()
seed(LED, [line(time.time() - 1, "convoy")])
t0 = time.time()
r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 1, 1, 0.2, lambda: False)
dt = time.time() - t0
check("C2 amber is ONE bounded pause then spawn-anyway",
      r is None and 0.05 < dt < 3.0,
      f"dt={dt:.2f}")
evs = [json.loads(l) for l in (RUN_DIR / "events.jsonl").read_text().splitlines()]
check("C2b the amber pause emits its own door.park",
      any(e["event"] == "door.park" and e["signal"] == "amber" for e in evs))

LED.unlink()
seed(LED, [line(time.time() - 1), line(time.time() - 2)])
t0 = time.time()
r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 2, 1, 30, lambda: False)
check("C3 green passes blind with no event and no sleep",
      r is None and (time.time() - t0) < 0.2)

os.environ["WORKFLOW_DOOR"] = "off"
LED.unlink()
seed(LED, [line(time.time() - i, "convoy") for i in (1, 2, 3)])
parks_before = (RUN_DIR / "events.jsonl").read_text().count("door.park")
t0 = time.time()
r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 3, 1, 4, lambda: False)
check("C4 WORKFLOW_DOOR=off passes a red ledger blind, instantly, no events",
      r is None and (time.time() - t0) < 0.2
      and (RUN_DIR / "events.jsonl").read_text().count("door.park") == parks_before)
os.environ.pop("WORKFLOW_DOOR", None)

r = wfmod._admission_broker_gate_wait(RUN_DIR, NODE, 4, 1, 4, lambda: True)
check("C5 an abort that speaks during the pause cancels (never spawns into a cancel)",
      r is not None and r["error_class"] == "cancelled")

# ---------------- D — contract: the real runner against a red ledger -------
def mk_run(name, env_extra, timeout_node=6):
    r = RUNS / name
    r.mkdir()
    (r / "nodes").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": [
        {"id": "solo", "type": "agent", "goal": "ok"}]}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": FAKE, "concurrency": 1,
         "node_timeout": timeout_node, "retry_backoff": [0.05, 0.05]}))
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               WF_SEATS_DIR=str(SEATS / name), FAKE_LOG=str(HOME / f"{name}.fake.log"))
    env.update(env_extra)
    subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", name],
                   env=env, capture_output=True, text=True, timeout=120)
    rec = json.loads((r / "nodes" / "solo.json").read_text())
    evs = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    led = SEATS / name / wfc.ADMISSION_BROKER_FILE_NAME
    led_lines = ([json.loads(l) for l in led.read_text().splitlines()]
                 if led.exists() else [])
    spawns = len(list((r / "logs").glob("*.a*.log"))) if (r / "logs").exists() else 0
    return rec, evs, led_lines, spawns

# D1 hand-stamped red PLUS a storm outcome landing mid-park (the true field
# shape — the storm is still firing while the spawn waits): the launch parks,
# dies typed door_wait, ZERO spawns, ZERO convoy-shaped deaths — the contract
# half of the spec. est-sy342.59 narrowed the refusal to NEW outcomes during
# the park, so the leg supplies one. The stamp is EVENT-DRIVEN: it waits for
# this run's own `door.park signal:red` line (written at park start), lands
# ~0.4 s into the 3 s wall-clamped park (>= 2 s margin to the re-read) and
# never races the runner's boot time. The refusal itself still costs no
# ledger row: the 4th line is the test's own mid-park stamp, not the parked
# launch's.
seed(SEATS / "d1" / wfc.ADMISSION_BROKER_FILE_NAME,
     [line(time.time() - i, "convoy") for i in (1, 2, 3)])
def _storm_during_park():
    _ev = RUNS / "d1" / "events.jsonl"
    for _ in range(500):                         # <= 25 s of waiting
        try:
            if '"door.park"' in _ev.read_text() and '"red"' in _ev.read_text():
                break
        except FileNotFoundError:
            pass
        time.sleep(0.05)
    else:
        return                                   # no park seen: leave the
                                                 # leg to fail honestly
    for _ in range(10):                          # 0.25 s cadence for ~2.5 s
                                                 # of a 3 s park: at least
                                                 # one stamp lands BEFORE the
                                                 # re-read takes its snapshot
        with open(SEATS / "d1" / wfc.ADMISSION_BROKER_FILE_NAME, "a") as f:
            f.write(line(time.time(), "convoy") + "\n")
        time.sleep(0.25)
threading.Thread(target=_storm_during_park, daemon=True).start()
rec, evs, led_lines, spawns = mk_run("d1", {})
check("D1 red ledger: node fails door_wait with ZERO spawns (nothing reached Popen)",
      rec["status"] == "failed" and rec["error_class"] == "door_wait" and spawns == 0,
      json.dumps({k: rec.get(k) for k in ("status", "error_class")}))
check("D1b >0 door.park events rode the run; no convoy-class death was invented",
      any(e["event"] == "door.park" for e in evs)
      and not [e for e in evs if e.get("error_class") in
               ("early_death", "transport", "unknown")])
check("D1c the parked launch stamped nothing (every ledger row is a hand row — "
      "none carries the run's own stamp; the mid-park storm bursts are the "
      "test's)",
      len(led_lines) >= 4 and all(r0["runner"] == "hand" for r0 in led_lines),
      str(led_lines)[:200])

# D2 the escape hatch against the same red: byte-identical blind spawn.
seed(SEATS / "d2r" / wfc.ADMISSION_BROKER_FILE_NAME,
     [line(time.time() - i, "convoy") for i in (1, 2, 3)])
rec, evs, led_lines, spawns = mk_run("d2r", {"WORKFLOW_DOOR": "off"})
check("D2 WORKFLOW_DOOR=off: the red ledger is ignored, the child runs and commits done",
      rec["status"] == "done" and spawns == 1
      and not any(e["event"] == "door.park" for e in evs)
      and len(led_lines) == 3,   # the accepted stamp is skipped too: off is EXACTLY fail-open
      json.dumps({k: rec.get(k) for k in ("status", "error_class")}))

# D3 an honest launch on an empty ledger: accepted stamp lands, status seats:true
# reports the door with a live number (never a fabricated one).
rec, evs, led_lines, spawns = mk_run("d3", {})
check("D3 green launch stamps ONE accepted outcome at the judgment seam",
      rec["status"] == "done" and len(led_lines) == 1
      and led_lines[0]["outcome"] == "accepted" and led_lines[0]["ms"] >= 0)

# D4 (renumbered D6): the ship-blocker regression (est-ilnvx lane, found by
# test_stop_reason_status_95): a FAST typed child-side death (cap_exhausted
# via FAKE_MODE) must stamp `other` — the create was ABSORBED, the child's
# own verdict killed it. Stamping it convoy armed a false red and the next
# launch died door_wait. Convoy is for deaths NO child turn owns.
rec, evs, led_lines, spawns = mk_run("d6", {"FAKE_MODE": "typed_maxturns"})
check("D6 fast typed child-side death stamps other, not convoy (door stays green)",
      rec["status"] == "failed" and rec["error_class"] == "cap_exhausted"
      and len(led_lines) == 1 and led_lines[0]["outcome"] == "other"
      and wfc.admission_broker_view(SEATS / "d6" / wfc.ADMISSION_BROKER_FILE_NAME)["signal"] == "green",
      json.dumps({"rec": rec.get("error_class"), "led": led_lines}))
spec = importlib.util.spec_from_file_location("hw_door_ilnvx", BUILD / "__init__.py")
door_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door_mod)
_saved_seats = os.environ["WF_SEATS_DIR"]
os.environ["WF_SEATS_DIR"] = str(SEATS / "d3")   # seats:true reports THIS seat's door —
st_on = door_mod.act_status({"run_id": "d3", "seats": True})   # the env-resolved seats dir
st_off = door_mod.act_status({"run_id": "d3"})
os.environ["WF_SEATS_DIR"] = _saved_seats
d = st_on.get("door") or {}
check("D4 status seats:true attaches door:{signal, ewma_per_min, convoy_recent, ledger_path}",
      d.get("signal") == "green" and isinstance(d.get("ewma_per_min"), (int, float))
      and d.get("convoy_recent") == 0
      and d.get("ledger_path") == str(SEATS / "d3" / wfc.ADMISSION_BROKER_FILE_NAME),
      json.dumps(d))
# w2-23: status stamps its own observation as whole seconds (`observed_at`);
# two consecutive reads can straddle a second boundary on a loaded runner, so
# compare modulo the opt-in key AND that freshness stamp (the stamp rides both
# reads — pin its presence and the <=1 s drift the two calls can show).
check("D4b the payload is byte-identical minus the opt-in key",
      "door" not in st_off
      and isinstance(st_on.get("observed_at"), int)
      and isinstance(st_off.get("observed_at"), int)
      and abs(st_on["observed_at"] - st_off["observed_at"]) <= 1
      and {k: v for k, v in st_on.items() if k not in ("door", "observed_at")}
          == {k: v for k, v in st_off.items() if k != "observed_at"})
check("D5 door_wait is a closed-set member (seat_wait twin)",
      "door_wait" in wfmod.ERROR_CLASSES)

# ---------------- E — the watchdog consumes the same signal -----------------
# tick() must DEFER every respawn on red (the synchronized-respawn fix):
# the run stays honest pending work, nothing respawns, one
# watchdog.respawn_deferred event per deferred revival; green/off pass.
# (The arm/teardown seam is stubbed HERE — it is pinned by test_tick_bridge
# and test_runner_watchdog_ip975; this section covers the door consumption,
# and the residency law by design refuses to bake a linked-worktree
# entrypoint into a persisted shim, which would raise before the verdict.)
_rwd = importlib.util.spec_from_file_location("hw_rwd_ilnvx", BUILD / "runner_watchdog.py")
assert _rwd is not None and _rwd.loader is not None
rwd = importlib.util.module_from_spec(_rwd)
_rwd.loader.exec_module(rwd)
rwd.bind(wfc)
rwd.ensure_tick = lambda core_config=None: {"armed": "stubbed-here"}  # type: ignore[attr-defined]
rwd.teardown_tick = lambda: {"removed": "stubbed-here"}  # type: ignore[attr-defined]
WD = RUNS / "wd-pending"
(WD / "nodes").mkdir(parents=True)
(WD / "graph.json").write_text(json.dumps({"name": "wd-pending", "nodes": [
    {"id": "solo", "type": "agent", "goal": "ok"}]}))
(WD / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 1,
                                         "node_timeout": 6}))
os.environ["WF_SEATS_DIR"] = str(SEATS / "wd")
seed(SEATS / "wd" / wfc.ADMISSION_BROKER_FILE_NAME,
     [line(time.time() - i, "convoy") for i in (1, 2, 3)])
out = rwd.tick(door=door_mod)
wd_events = ([json.loads(l) for l in (WD / "events.jsonl").read_text().splitlines()]
             if (WD / "events.jsonl").exists() else [])
check("E1 red tick defers every respawn: signal red, zero revived, one respawn_deferred event",
      out["door"] == {"signal": "red", "respawns_deferred": 1}
      and out["revived"] == []
      and [e for e in wd_events if e["event"] == "watchdog.respawn_deferred"],
      json.dumps(out))
seed(SEATS / "wd" / wfc.ADMISSION_BROKER_FILE_NAME, [line(time.time(), "accepted")])
os.environ["WORKFLOW_DOOR"] = "off"
out = rwd.tick(door=door_mod)
check("E2 WORKFLOW_DOOR=off makes the watchdog deaf to the door (signal 'off', no defers)",
      out["door"]["signal"] == "off" and out["door"]["respawns_deferred"] == 0)
os.environ["WORKFLOW_DOOR"] = "on"
out = rwd.tick(door=door_mod)   # green on an accepted-only ledger (the revived leg
check("E3 green tick does not defer (the revival leg is the pre-existing law)",
      out["door"] == {"signal": "green", "respawns_deferred": 0}
      if out["revived"] == [] else out["door"]["signal"] == "green",
      json.dumps(out))

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
