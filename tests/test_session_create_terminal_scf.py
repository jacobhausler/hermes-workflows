#!/usr/bin/env python3
"""est-sy342.2 (after the #787 review, round 2) — a titled-session create
death is TYPED and TERMINAL, and a started park cannot be stretched by a
wall-clock rollback.

Field shape (live v2.3.1, run 20261205-115318-hw-w2-apply-rung20, width 20):
under a launch burst the gateway answers session.create slower than the CLI's
30 s RPC budget and the child dies rc=1. The review's census of that run:
EVERY one of the 60 titled-create captures is the ONE-LINE trailer

    No session found matching 'wf:...#a0' and a new titled session could not be created.

— cause-blind: the core (hermes_cli.main._resolve_continue_arg) prints the
trailer to stderr after ANY GatewayClientError and swallows the real cause
into its logger (hermes_cli.gateway_session_store.create_titled_session), so
the quiet runner's capture carries NO same-attempt cause signal at all. A
timed-out reply additionally cannot be told from a committed create whose
reply was lost (the gateway commits binding and title before returning,
through the shielded writer), so a re-drive gated on a store lookup miss can
mint a SECOND title for a create that already landed.

The law this file pins, per the review's remedy ("keep attribution unknown
and terminal" / "otherwise remove the unused rung and its knob"):

  * the class (typed by #758) commits at attempt 1: typed, verbatim,
    `unknown` cause — no re-drive, no convoy stamp, no second key, whatever
    lines ride beside the trailer (real field capture, timeout pair, explicit
    refusal, the review's mixed timeout+denial fixture, committed rows);
  * #778's self-heal machinery stays deleted: no _create_retry_rung, no
    _create_transient_cause, no `create_retry` run arg, no door create
    special-case (a fast create death reads `other` by the general wall-clock
    rule — invisible to red, exactly like every other typed child-side death);
  * _park_wait bounds elapsed on time.monotonic (a wall-clock step may not
    stretch a park the other owners still take — the round-2 probe measured
    62 s on a 2 s deadline with the wall-clock bound), and stop / quorum
    cancel interrupt a park that ACTUALLY started.

Gateway create contention under burst is core-side and stays open as #782.

Run: cd tests && python3 test_session_create_terminal_scf.py
"""
import json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path
from types import SimpleNamespace as NS
from threading import Event as Ev
from unittest.mock import patch as _patch

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_scf"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
wfcommon = wf.wfcommon

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"), flush=True)
    ok = ok and bool(cond)

MARKER_A = "No session found matching 'wf:r:n:0:x.y#a0' and a new titled session could not be created."

def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}; m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wf_run(run_id, extra_env=None, timeout=180):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"), **(extra_env or {}))
    try:
        return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                              env=env, capture_output=True, text=True,
                              timeout=timeout).stdout.strip()
    except subprocess.TimeoutExpired as e:
        # A terminal class must settle inside the leg; a still-re-driving
        # engine burns the window — surface partial stdout, the checks below
        # then FAIL on spawn/attempt counts rather than crashing the file.
        return ((e.stdout or b"") if isinstance(e.stdout, bytes)
                else (e.stdout or "")).strip() + "\nLEG_TIMEOUT"

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def spawns_of(run_id):
    return len(list((RUNS / run_id / "logs").glob("*.log")))

def events(r):
    try:
        return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def cont_keys(argv_log):
    lines = [l for l in argv_log.read_text().splitlines() if l.strip()] if argv_log.exists() else []
    return [re.search(r"--continue (\S+)", l).group(1)
            for l in lines if re.search(r"--continue (\S+)", l)]

SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}}, "required": ["result"]}

# ---- unit: the two-sided identity pin still TYPES the death ----
check("unit: verbatim refusal line pins the class", wf._is_session_create_line(MARKER_A) is True)
check("unit: prefix without the closing phrase is NOT the pin",
      wf._is_session_create_line("No session found matching 'wf:x#a0' and prose") is False)
check("unit: closing phrase without the quoted wf: opening is NOT the pin",
      wf._is_session_create_line("No session found matching xx and a new titled session could not be created.") is False)
check("unit: prose carrying the phrase inside a sentence is NOT the pin",
      wf._is_session_create_line("The CLI previously said: " + MARKER_A) is False)
check("unit: the pin still drives _classify_rc_output",
      wf._classify_rc_output("banner\n" + MARKER_A) == ("session_create_failed", MARKER_A))

# ---- unit: #778's self-heal machinery stays DELETED (no knob, no classifier,
# no rung, no attribution stamp — the review's "remove the unused rung and
# its knob" alternative; nothing may quietly re-add a second title) ----
for _gone in ("_create_retry_rung", "_create_retry_conf", "_create_transient_cause"):
    check(f"unit: {_gone} is deleted, not orphaned", not hasattr(wf, _gone))
check("unit: no create_cause attribution stamp survives in the runner",
      "create_cause" not in (BUILD / "wf.py").read_text())
check("unit: create_retry is not a door run arg",
      '"create_retry"' not in (BUILD / "__init__.py").read_text())

# ---- membership: terminal class, outside BOTH ladders ----
check("session_create_failed is in ERROR_CLASSES", "session_create_failed" in wf.ERROR_CLASSES)
check("it is NOT in the Q4 _RETRYABLE_CLASSES (no ladder burn)",
      "session_create_failed" not in wf._RETRYABLE_CLASSES)
check("it is NOT in _BOUNDED_RETRY_CLASSES (nothing re-drives it)",
      "session_create_failed" not in wf._BOUNDED_RETRY_CLASSES)

# ---- unit: the shared _park_wait is bounded on a MONOTONIC clock and a
# started park is interruptible by stop AND by quorum cancel (the review's
# round-2 asks, pinned at the helper so every park owner inherits the law;
# the wall-clock rollback here is one-way and deterministic) ----
_t0 = time.monotonic()
_rolled = NS(time=lambda: time.time() - 10.0 if time.monotonic() - _t0 > 0.05 else time.time(),
             monotonic=time.monotonic, sleep=time.sleep)
with _patch.object(wf, "time", _rolled):
    _w0 = time.monotonic()
    _done = wf._park_wait({"_stop": Ev()}, 0.2)
    _el = time.monotonic() - _w0
check("unit: a 10 s wall-clock rollback mid-park cannot stretch a 0.2 s wait "
      "(elapsed rides the monotonic clock; the wall-clock bound measured ~10.2 s)",
      _done is False and _el < 1.5, f"interrupted={_done} elapsed={_el:.2f}s")
_meta_s = {"_stop": Ev()}
threading.Timer(0.05, _meta_s["_stop"].set).start()
_w0 = time.monotonic(); _intr = wf._park_wait(_meta_s, 30.0); _el = time.monotonic() - _w0
check("unit: stop interrupts a park that ACTUALLY started (30 s park died at ~0.1 s)",
      _intr is True and 0.04 < _el < 2.0, f"interrupted={_intr} elapsed={_el:.2f}s")
_meta_q = {"_stop": Ev()}; _cxl = Ev()
threading.Timer(0.05, _cxl.set).start()
_w0 = time.monotonic(); _intr = wf._park_wait(_meta_q, 30.0, cancel=_cxl); _el = time.monotonic() - _w0
check("unit: quorum cancel interrupts a park that ACTUALLY started",
      _intr is True and 0.04 < _el < 2.0, f"interrupted={_intr} elapsed={_el:.2f}s")
_w0 = time.monotonic(); _done = wf._park_wait({"_stop": Ev()}, 0.2); _el = time.monotonic() - _w0
check("unit: a full 0.2 s park completes (returns False) within a sane bound",
      _done is False and 0.15 <= _el < 2.0, f"interrupted={_done} elapsed={_el:.2f}s")

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
(HOME / "fake.log").write_text("")

# ---- e2e: EVERY create-death shape is TERMINAL at ONE spawn — the real
# field capture (trailer only, the actual 60/60 census shape), the timeout
# pair the rung's own claim rested on, an explicit refusal, the review's
# mixed timeout-then-permission-denied adversarial fixture, and a committed-
# row control. No retry event, no second --continue key, class kept verbatim. ----
def terminal_leg(name, cause, row=None, timeout=90):
    argv = HOME / f"argv-{name}.log"
    r = mk(name, [{"id": "a", "type": "agent", "goal": f"REVIEW scf {name}",
                   "schema": SCHEMA}])
    env = {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
           "FAKE_ATTEMPT_DIR": str(HOME / f"att-{name}"), "WORKFLOW_DOOR": "off",
           "FAKE_ARGV_LOG": str(argv)}
    if cause:
        env["FAKE_CREATE_CAUSE"] = cause
    if row:
        env["FAKE_CREATE_ROW"] = row
    wf_run(name, env, timeout=timeout)
    rec = rec_of(r, "a")
    evs = events(r)
    keys = cont_keys(argv)
    check(f"e2e {name}: terminal at attempt 1 — one spawn, attempts 1, class "
          "kept, zero retry events, ONE titled key ever requested",
          rec["status"] == "failed" and rec.get("error_class") == "session_create_failed"
          and rec.get("attempts") == 1 and spawns_of(name) == 1
          and len(keys) == 1 and keys[0].endswith("#a0")
          and not any("retry" in str(e.get("event")) for e in evs),
          str(rec)[:300] + f" | spawns={spawns_of(name)} keys={keys}")

terminal_leg("scf-field", "trailer")      # the verbatim field shape (0/60 attributable)
terminal_leg("scf-pair", None)            # timeout pair + trailer: the rung's own trigger, now inert
terminal_leg("scf-refusal", "refusal")    # explicit permission_denied
terminal_leg("scf-mixed", "mixed")        # review's adversarial fixture
terminal_leg("scf-row", None, row="1")    # committed create, zero billing: no second title

# ---- e2e STORM (the incident shape, 20261205-115318-hw-w2-apply-rung20: a
# width-N fan-out dead-letters its items on a create burst): three lanes
# launch the same tick, ONE shared create counter, door ON. Every item dies
# terminal at attempt 1 — no re-drive multiplies the burst — and the ledger
# says `other` for every death, so the class alone can never arm estate-wide
# red. The shared counter also pins the fake's claims/<key>/N serialization:
# concurrent cold-starts must not lose a draw (main's .gen flake fix is
# subsumed by it — this leg is the surviving consumer of that property). ----
r_s = mk("scf-storm", [{"id": c, "type": "agent", "goal": f"REVIEW scf storm {c}",
                        "schema": SCHEMA} for c in "abc"], concurrency=3)
wf_run("scf-storm", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                     "FAKE_CREATE_SHARED": "1",
                     "FAKE_ATTEMPT_DIR": str(HOME / "att-storm"),
                     "WORKFLOW_DOOR": "on"}, timeout=90)
storm_ok = all(rec_of(r_s, c)["status"] == "failed"
               and rec_of(r_s, c).get("error_class") == "session_create_failed"
               and rec_of(r_s, c).get("attempts") == 1 for c in "abc")
storm_rows = [r0 for _p in sorted(HOME.rglob("door.jsonl"))
              for r0 in (json.loads(l) for l in _p.read_text().splitlines())
              if r0.get("runner") == "scf-storm"]
check("e2e storm: 3 simultaneous create deaths -> 3 terminal items, EXACTLY 3 "
      "spawns (a re-driving engine would show up to 12), zero retry events",
      storm_ok and spawns_of("scf-storm") == 3
      and not any("retry" in str(e.get("event")) for e in events(r_s)),
      f"spawns={spawns_of('scf-storm')}")
check("e2e storm: the door ledger holds EXACTLY 3 rows — one per death — each "
      "`other` (never convoy — the class is invisible to the estate storm signal)",
      len(storm_rows) == 3 and all(r0.get("outcome") == "other" for r0 in storm_rows),
      f"rows={len(storm_rows)} " + str(storm_rows)[:200])


# ---- e2e: the deleted knob is INERT — a stray create_retry block cannot
# re-arm a re-drive (there is nothing left to read it) ----
r_co = mk("scf-inert", [{"id": "a", "type": "agent", "goal": "REVIEW scf inert",
                         "schema": SCHEMA}])
_m = json.loads((r_co / "run.json").read_text()); _m["create_retry"] = {"cap": 9, "base_s": 0.05}
(r_co / "run.json").write_text(json.dumps(_m))
wf_run("scf-inert", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                     "FAKE_ATTEMPT_DIR": str(HOME / "att-inert"), "WORKFLOW_DOOR": "off"},
         timeout=90)
check("e2e inert: create_retry meta changes nothing (1 spawn, attempts 1)",
      spawns_of("scf-inert") == 1 and rec_of(r_co, "a").get("attempts") == 1,
      f"spawns={spawns_of('scf-inert')}")

# ---- e2e CONTROLS: positive ledger evidence and the harvest law keep their
# shapes without the rung (billed row -> terminal; schema-valid fence ->
# partial; #4 harvest law never needed the rung) ----
r_api = mk("scf-api", [{"id": "a", "type": "agent", "goal": "REVIEW scf api",
                        "schema": SCHEMA}])
wf_run("scf-api", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                   "FAKE_CREATE_API": "1", "FAKE_ATTEMPT_DIR": str(HOME / "att-api"),
                   "WORKFLOW_DOOR": "off"})
rec_api = rec_of(r_api, "a")
check("e2e control: a create death whose row billed work is terminal (unchanged)",
      rec_api["status"] == "failed" and rec_api.get("error_class") == "session_create_failed"
      and spawns_of("scf-api") == 1, str(rec_api)[:300])
r_f = mk("scf-fenced", [{"id": "a", "type": "agent", "goal": "REVIEW scf fenced",
                         "schema": SCHEMA}])
wf_run("scf-fenced", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                      "FAKE_CREATE_FENCED": "1", "FAKE_ATTEMPT_DIR": str(HOME / "att-fenced"),
                      "WORKFLOW_DOOR": "off"})
check("e2e control: a schema-valid fence on a create death still commits partial "
      "at ONE spawn (#4 harvest law)",
      rec_of(r_f, "a")["status"] == "partial" and spawns_of("scf-fenced") == 1
      and not any("retry" in str(e.get("event")) for e in events(r_f)),
      str(rec_of(r_f, "a"))[:300])

# ---- e2e door LEDGER: create deaths are NOT convoy (neither the timeout-pair
# nor the refusal shape): the class is invisible to the estate storm signal by
# the general wall-clock rule, so a permanent denial — or a create storm —
# never arms estate-wide red from this death alone. Door ON for these runs. ----
r_l = mk("scf-ledger", [{"id": "a", "type": "agent", "goal": "REVIEW scf ledger",
                         "schema": SCHEMA}])
wf_run("scf-ledger", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                      "FAKE_ATTEMPT_DIR": str(HOME / "att-ledger"),
                      "WORKFLOW_DOOR": "on"}, timeout=90)
r_l2 = mk("scf-ledger-refusal", [{"id": "a", "type": "agent",
                                  "goal": "REVIEW scf ledger refusal",
                                  "schema": SCHEMA}])
wf_run("scf-ledger-refusal", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                              "FAKE_CREATE_CAUSE": "refusal",
                              "FAKE_ATTEMPT_DIR": str(HOME / "att-ledger2"),
                              "WORKFLOW_DOOR": "on"}, timeout=90)
cand = [p for p in HOME.rglob("door.jsonl")]
dp = cand[0] if cand else None
rows = [json.loads(l) for l in dp.read_text().splitlines()] if dp else []
pair_rows = [r0 for r0 in rows if r0.get("runner") == "scf-ledger"]
ref_rows = [r0 for r0 in rows if r0.get("runner") == "scf-ledger-refusal"]
check("door ledger: a timeout-shaped create death is `other`, NOT convoy "
      "(at 3342ee93 it stamped convoy and armed red on the wrong thing)",
      dp is not None and len(pair_rows) >= 1
      and all(r0.get("outcome") == "other" for r0 in pair_rows),
      str(dp) + " " + str(rows)[:300])
check("door ledger: an explicit refusal is likewise not convoy",
      len(ref_rows) >= 1 and all(r0.get("outcome") != "convoy" for r0 in ref_rows),
      str(ref_rows)[:300])

print(f"TOTAL {'PASS' if ok else 'FAIL'}")
raise SystemExit(0 if ok else 1)
