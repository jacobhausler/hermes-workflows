#!/usr/bin/env python3
"""est-sy342.2 / est-sy342.34 — the titled-session create death under the
est-sy342.34 contract: TYPED and TRANSIENT-UNDER-LADDER, and a started park
cannot be stretched by a wall-clock rollback. The refill hold and the
create-aware door signal are pinned across the create-storm family:
tests/test_fan_create_retry_scf34.py (retry, ledger shape),
tests/test_fan_refill_hold_scf34.py (the hold), tests/test_fan_storm_recovery_scf34.py
(the gate, the recovery) — harness and law map in tests/fan_door_lib.py.

Field history. The #787 review (v2.4.0) made the class terminal at attempt 1
because a lookup miss cannot prove absence of commit and a re-drive could mint
a second title. The 2026-12-06 field incident (live 2.3.1, runs
20261206-140624-gateway-gil-diet-r4 et al.) re-ground the trade: at a full
gateway, titled creates fail IN BURSTS and clear minutes later — 13 failed
creates in 8 minutes across three runs, the door reading green the whole time,
fans dead-lettering their rosters at one item per ~34 s because the instant
refill supplied the next arrival into the burst. est-sy342.34 settles it:

  * the class rides the TRANSIENT ladder (retry.transient, the run's backoff
    schedule, retry_budget — no new knob; #778's rung/classifier/create_retry
    stay deleted); the trailer death is STRUCTURAL zero tool calls, so a
    MISSING state.db row is the shape of the death, not replay risk (see
    _STRUCTURAL_ZERO_CLASSES). Positive billed-row evidence (api_calls > 0)
    still keeps the death terminal at attempt 1, the #787 control unchanged;
  * a committed-late create may mint a second title for the retried attempt —
    accepted: the field's orphan rows carry api_call_count 0 and no client,
    strictly cheaper than dead-lettering a roster;
  * the class stays CAUSE-BLIND (the review census: 0/60 field captures
    attributable): every capture shape — bare trailer, timeout pair, explicit
    refusal, the mixed adversarial fixture — burns the SAME capped ladder. A
    permanent denial now costs the node its retry.transient, not the roster;
  * the author can still refuse the re-drive (retry {"transient": 0} keeps the
    verbatim #787 shape);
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

# Fast schedules everywhere in this file: the CAP is a count law, not a clock
# law, and the per-file wall is a hang guard — the hold's TIME assertions live
# in test_fan_refill_hold_scf34.py.
FAST_BACKOFF = {"base": 0.2, "ceiling": 1}

def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30,
         "retry_backoff": FAST_BACKOFF, "retry_budget": 12}; m.update(meta)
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
        # A capped leg must settle inside the window; a still-re-driving
        # engine burns it — surface partial stdout, the checks below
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
# no rung, no attribution stamp — est-sy342.34 re-drives through the EXISTING
# transient ladder; nothing may quietly re-add a second ladder) ----
for _gone in ("_create_retry_rung", "_create_retry_conf", "_create_transient_cause"):
    check(f"unit: {_gone} is deleted, not orphaned", not hasattr(wf, _gone))
check("unit: no create_cause attribution stamp survives in the runner",
      "create_cause" not in (BUILD / "wf.py").read_text())
check("unit: create_retry is not a door run arg",
      '"create_retry"' not in (BUILD / "__init__.py").read_text())

# ---- membership (est-sy342.34): the class rides the TRANSIENT ladder ONLY ----
check("session_create_failed is in ERROR_CLASSES", "session_create_failed" in wf.ERROR_CLASSES)
check("it IS in the Q4 _RETRYABLE_CLASSES (est-sy342.34 reverses #787's terminal contract)",
      "session_create_failed" in wf._RETRYABLE_CLASSES)
check("the structural-zero exception names ONLY the create death",
      wf._STRUCTURAL_ZERO_CLASSES == frozenset({"session_create_failed"}))
check("it is NOT in _BOUNDED_RETRY_CLASSES (no tool-progress re-drive)",
      "session_create_failed" not in wf._BOUNDED_RETRY_CLASSES)

# ---- unit (review round): the LEDGER predicate is narrower than the ladder —
# every exclusion branch pinned at the helper so a refactor cannot silently
# widen what arms the estate create-storm signal ----
_SC = "banner\n" + MARKER_A
check("predicate: fast rc=1 trailer death with no report is a ledger create death",
      wf._scf_ledger_death(_SC, 1, 500, None, False) is True)
check("predicate: a SLOW death (past the 60 s convoy wall) is not — the create "
      "was alive whatever it died of (echoed-trailer billed child can't arm red)",
      wf._scf_ledger_death(_SC, 1, 61_000, None, False) is False)
check("predicate: rc=0 is not (the answer arrived)",
      wf._scf_ledger_death(_SC, 0, 500, None, False) is False)
check("predicate: a typed turn-report class owns its death (child's, not gateway's)",
      wf._scf_ledger_death(_SC, 1, 500, "crashed", False) is False)
check("predicate: our lane kill is not a create death",
      wf._scf_ledger_death(_SC, 1, 500, None, True) is False)
check("predicate: no marker, no stamp",
      wf._scf_ledger_death("plain rc1", 1, 500, None, False) is False)
check("hold schedule: the rung is the deterministic ladder value, ceiling-clamped",
      wf._hold_delay({"base": 2.0, "ceiling": 30}, 0) == 2.0
      and wf._hold_delay({"base": 2.0, "ceiling": 30}, 3) == 16.0
      and wf._hold_delay({"base": 2.0, "ceiling": 30}, 10) == 30.0
      and wf._hold_delay([1.0, 2.0, 4.0], 9) == 4.0)

# ---- unit: the shared _park_wait is bounded on a MONOTONIC clock and a
# started park is interruptible by stop AND by quorum cancel (the #787 round-2
# law, untouched by the reversal; pinned at the helper so every park owner
# inherits it) ----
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

# ---- e2e: EVERY create-death capture shape burns the SAME capped transient
# ladder — the real field capture (trailer only, the actual 60/60 census
# shape), the timeout pair, an explicit refusal, the review's mixed
# timeout-then-permission-denied fixture, and the committed-zero-row shape.
# Default retry.transient=2: THREE spawns, the ladder's own verdict
# (transport_exhausted) with the class verbatim in attempts_log, retry events
# loud, three distinct titled keys — the second-title concession est-sy342.34
# accepts in exchange for the roster surviving the burst. ----
def ladder_leg(name, cause=None, row=None, timeout=120):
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
    logged = [a for a in (rec.get("attempts_log") or [])
              if a.get("error_class") == "session_create_failed"]
    check(f"e2e {name}: the death burns the node's transient ladder — 3 spawns, "
          "attempts 3, attempts_log verbatim, retry events, 3 distinct titled keys",
          rec["status"] == "failed" and rec.get("error_class") == "transport_exhausted"
          and rec.get("attempts") == 3 and spawns_of(name) == 3
          and len(keys) == 3 and len(set(keys)) == 3
          and len(logged) == 2
          and any("retry" in str(e.get("event"))
                  and e.get("error_class") == "session_create_failed" for e in evs),
          str(rec)[:300] + f" | spawns={spawns_of(name)} keys={keys}")

ladder_leg("scf-field", "trailer")        # the verbatim field shape (0/60 attributable)
ladder_leg("scf-pair")                    # timeout pair + trailer: #778's own trigger
ladder_leg("scf-refusal", "refusal")      # explicit permission_denied: cause-blindness
#   is the point — a permanent denial costs this node its capped ladder and the
#   backoff, not the roster (the #787 failure mode that inverted the ruling).
ladder_leg("scf-mixed", "mixed")          # review's adversarial fixture
ladder_leg("scf-row", row="1")            # committed create, ZERO billing: positive
#   zero-evidence proves the replay safe — the clearest reversal of #787's
#   "no second title" posture.

# ---- e2e AUTHOR OPT-OUT: retry {"transient": 0} keeps the #787 shape exactly
# (one spawn, attempts 1, class kept verbatim) — the reversal is the DEFAULT,
# not a forced re-drive, and the stray `create_retry` key still does nothing
# (10 spawns would mean the deleted knob was resurrected; the ladder caps at 3).
r_z = mk("scf-zerocap", [{"id": "a", "type": "agent", "goal": "REVIEW scf zerocap",
                          "schema": SCHEMA, "retry": {"transient": 0, "bounded": 0}}])
wf_run("scf-zerocap", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                       "FAKE_ATTEMPT_DIR": str(HOME / "att-zerocap"),
                       "WORKFLOW_DOOR": "off"}, timeout=90)
check("e2e opt-out: retry.transient=0 keeps the death terminal at attempt 1, "
      "class verbatim (the author can still refuse the re-drive)",
      rec_of(r_z, "a")["status"] == "failed"
      and rec_of(r_z, "a").get("error_class") == "session_create_failed"
      and rec_of(r_z, "a").get("attempts") == 1 and spawns_of("scf-zerocap") == 1,
      str(rec_of(r_z, "a"))[:300])
r_co = mk("scf-inert", [{"id": "a", "type": "agent", "goal": "REVIEW scf inert",
                         "schema": SCHEMA}])
_m = json.loads((r_co / "run.json").read_text()); _m["create_retry"] = {"cap": 9, "base_s": 0.05}
(r_co / "run.json").write_text(json.dumps(_m))
wf_run("scf-inert", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                     "FAKE_ATTEMPT_DIR": str(HOME / "att-inert"), "WORKFLOW_DOOR": "off"},
         timeout=90)
check("e2e inert: the deleted create_retry knob STILL does nothing — the burn is "
      "the transient cap (3 spawns), not the knob's cap 9 (which would show 10)",
      spawns_of("scf-inert") == 3
      and rec_of(r_co, "a").get("attempts") == 3,
      f"spawns={spawns_of('scf-inert')}")

# ---- e2e CONTROLS: positive ledger evidence and the harvest law keep their
# #787 shapes under the reversal (billed row -> terminal at one spawn;
# schema-valid fence -> partial; #4 harvest law never needed the ladder). ----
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

print(f"TOTAL {'PASS' if ok else 'FAIL'}")
raise SystemExit(0 if ok else 1)
