#!/usr/bin/env python3
"""est-fanout-stragglers (sys-nxrhxo) — the fanout.stragglers wake fires exactly
once on a fat-tail cohort and never on a healthy one, through the REAL engine.

Design both offices ratified (threads 1558442494/1558443003, owner directive
1558443586): t0 is the COHORT MEDIAN finish, floor = max(grace, cohort p50 ms);
>=2 items must still be open (a majority already committed needs no smoke — the
quorum law); one wake per driven wave, RE-ARMED by a launch-stamp change (retry
is the straggler's second home). The grace constant is an ENGINE value
(wfcommon.STRAGGLER_GRACE_S=180 — relocated from wf.py by the post-#738 fold,
census-earned by two independent offices:
36-cohort tail median 153s / p90 5,693s; 34-cohort p90 max/median 4.0).
`run.json straggler_grace_s`/`straggler_poll_s` are LAUNCHER seams for this
test only — FANOUT_KEYS deliberately omits them, so a graph that tries to tune
its own clock fails validation with "unknown key" (peer ruling: a threshold the
timed party can tune is culture, not a sign).

Test geometry (the RED-on-base pair both seats demanded — "didn't look" vs
"nothing to see" must never collapse into one green):
  A healthy cohort (6 fast items)         -> ZERO fanout.stragglers lines,
                                             ZERO straggler wakes.
  B fat tail (4 fast + 2 long QSLEEP)     -> EXACTLY ONE fanout.stragglers
                                             events line (open=[4,5], items=6)
                                             AND exactly ONE wake.jsonl probe
                                             row for the event (owner stamped;
                                             endpoint absent records the typed
                                             missing_endpoint degradation — the
                                             transition-instance identity, not
                                             delivery, is what's pinned).
  C mixed cohort under a saturated cap  -> >=1 fanout.stragglers lines (the
  (est-waf8y D1, est-c0jo1 passport)       queued-behind-cap shape must FIRE,
                                           never be eaten by the disc), zero
                                           straggler-watchdog errors, run done.
RED at the pre-PR head: the event name does not exist, so case B fails on the
zero-count line (the healthy case passes on base too — that asymmetry is the
proof that case A's silence is earned, not vacuous).
RED at the pre-D1-fix head (est-waf8y): case C fails its >=1 line check — the
disc line formatted the missing launch stamp's 'q' string default with :.3f,
raising ValueError inside the watchdog, which logged item.commit.error every
poll and never let the wake fire for a cohort mixing launched and queued-open
items. Every pre-C fixture launched all (item_concurrency = len(goals)), so
the cap never saturated and the shape was fixture-invisible.

Runner-authored wake law (PR#97 r5): the wake text is fixed template prose; the
named facts (indices, counts, ages) ride events.jsonl only. This test asserts
the wake.jsonl row carries NO caller text — no item payload leaks into it.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

FAKE = str(HERE / "fake")
fails = total = 0
def check(name, ok, detail=""):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL " + name) + (f" :: {detail[:300]}" if detail and not ok else ""), flush=True)
    if not ok:
        fails += 1

_scratch = Path(tempfile.mkdtemp(prefix="wfnxr-"))
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins stragglers-event law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py
BASE_ENV = {k: v for k, v in os.environ.items()
            if not k.startswith(("WF_", "FAKE_", "HERMES_WF_")) and k != "HERMES_HOME"}
BASE_ENV["HERMES_HOME"] = str(_scratch / "home")
BASE_ENV["WF_RUNS_ROOT"] = str(_scratch / "runs")
BASE_ENV["FAKE_LOG"] = str(_scratch / "fake.log")
BASE_ENV["WORKFLOW_MAX_SEATS"] = "0"   # WP-23: the seat opt-out is the env knob
Path(BASE_ENV["HERMES_HOME"]).mkdir(parents=True, exist_ok=True)

SCHEMA = {"type": "object", "required": ["result"], "properties": {"result": {"type": "string"}}}

# ---- 0. pure cohort math (stdlib, deterministic ledger replay — the two
# shapes the census named, plus the boundary and fairness laws) ----
# getattr-gated so a pre-fix base prints legible FAIL lines instead of an
# AttributeError crash (the RED pair must show WHICH law is missing).
import wf, wfcommon
# The post-#738 fold (0fb938a0) reverted the ship20 A6 move: straggler_verdict's
# trunk home is wfcommon (STRAGGLER_GRACE_S with it), and wf.py callers reach it
# as wfcommon.straggler_verdict. The getattr gate stays: a base lacking the
# helper must print legible FAILs, not an AttributeError crash.
_sv = getattr(wfcommon, "straggler_verdict", None)
def _v(fires, *a, **k):
    # fires=True  -> expect a verdict; False -> expect silence AND the function
    #                to exist at all (silence from a missing module is not a law).
    if _sv is None:
        return False
    v = _sv(*a, **k)
    return (v is not None) if fires else (v is None)
T = 1_000_000.0
check("math fat tail fires (4 done, 2 open, age 400s > floor 180)",
      _v(True, T + 400, [T, T + 1, T + 2, T + 3],
         {4: T, 5: T + 0.5}, [60, 61, 59, 60], [4, 5]))
check("math single straggler stays silent (>=2 open is the quorum law)",
      _v(False, T + 9999, [T, T + 1, T + 2, T + 3], {}, [60] * 4, [4]))
check("math queued-never-launched items are scheduling, not squirreling",
      _v(False, T + 99999, [T], {}, [], [1, 2]))
check("math legit-slow cohort raises its own floor (p50 ms 600s > age 400s)",
      _v(False, T + 400, [T], {1: T, 2: T}, [600.0], [1, 2]))
check("math late-launched item is young (aged from launch, never from t0)",
      _v(False, T + 50, [T - 100], {1: T + 45, 2: T + 46}, [10.0], [1, 2]))
check("math boundary is strict (age == grace stays silent)",
      _v(False, T + 180, [T], {1: T, 2: T}, [10.0], [1, 2]))
# Door law (peer ruling): the author cannot tune the clock they're timed by.
_bad = {"name": "x", "nodes": [{"id": "f", "type": "agent",
        "fanout": {"items": [{"goal": "g"}], "straggler_grace_s": 1}}]}
_errs = wfcommon.validate_graph_errors(
    [{"id": "f", "type": "agent",
      "fanout": {"items": [{"goal": "g"}], "straggler_grace_s": 1}}])
check("door refuses fanout.straggler_grace_s as an unknown graph key "
      "(grace lives in run.json meta = launcher seam, never the graph)",
      any("straggler_grace_s" in e["field"] for e in _errs), str(_errs[:2]))

def mk(run_id, goals, grace_s=2, poll_s=0.5, item_concurrency=None):
    r = Path(BASE_ENV["WF_RUNS_ROOT"]) / run_id
    if r.exists():
        shutil.rmtree(r)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    items = [{"goal": g} for g in goals]
    graph = {"name": run_id, "nodes": [
        {"id": "fan", "type": "agent", "timeout": 120,
         "fanout": {"items": items, "schema": SCHEMA}}]}
    (r / "graph.json").write_text(json.dumps(graph))
    # owner stamped as the door's dict shape: notify() writes its probe ledger
    # against it; with no reachable api_server the row records the typed
    # missing_endpoint degradation (the transition instance is what's pinned).
    (r / "run.json").write_text(json.dumps({
        "hermes_bin": FAKE, "item_concurrency": item_concurrency or len(goals),
        # est-waf8y D2: pin the fixture's launch-all precondition against the
        # GLOBAL seat semaphore too (default cap 4 < 6 items). Under machine
        # load the semaphore splits the wave into launch waves; each queued->
        # launched stamp flip re-arms the AUDIT latch (and, before az9, used to
        # mint a second honest wake and break the EXACTLY-ONE count — the
        # passport's run1 flake). The documented WORKFLOW_MAX_SEATS=0 env
        # opt-out is the sanctioned disable (BASE_ENV pins it) — these
        # fixtures test the census, not seat admission.
        "owner": {"session_id": "nxr-test-session"},
        "straggler_grace_s": grace_s, "straggler_poll_s": poll_s}))
    return r

def run_wf(r, timeout=120):
    return subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", r.name],
                          env=BASE_ENV, capture_output=True, text=True, timeout=timeout)

def strag_lines(r):
    p = r / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") == "fanout.stragglers":
            out.append(e)
    return out

def misfire_rows(r):
    """w3-23: the misfire census rows — a wake that named an item which then
    committed inside ONE grace window of the wake."""
    p = r / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") == "fanout.straggler_misfire":
            out.append(e)
    return out


def strag_wakes(r):
    p = r / "wake.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") == "fanout.stragglers":
            out.append(e)
    return out

# ---- A. healthy cohort: six fast items, everything lands well inside the floor
ra = mk("nxr-healthy", ["reply ok"] * 6, grace_s=2, poll_s=0.5)
ta = time.time()
run_wf(ra)
la = strag_lines(ra)
check("A healthy cohort: ZERO fanout.stragglers event lines", len(la) == 0,
      f"lines={json.dumps(la)[:200]}")
check("A healthy cohort: ZERO straggler wakes", len(strag_wakes(ra)) == 0)
check("A healthy cohort still completes (not a vacuous green)",
      json.loads((ra / "nodes" / "fan.json").read_text())["status"] == "done")

# ---- B. fat tail: 4 fast + 2 that squirrel 12s (cohort median ~1s, grace 2s)
rb = mk("nxr-fattail", ["reply ok"] * 4 + ["QSLEEP 12 reply ok"] * 2,
        grace_s=2, poll_s=0.5)
tb = time.time()
run_wf(rb)
lb = strag_lines(rb)
check("B fat tail: EXACTLY ONE fanout.stragglers event line", len(lb) == 1,
      f"lines={json.dumps(lb)[:300]}")
if lb:
    e = lb[0]
    check("B names the open pair and the cohort counts",
          e.get("open") == [4, 5] and e.get("done") == 4 and e.get("items") == 6,
          json.dumps({k: e.get(k) for k in ("open", "done", "items")}))
    # The engine fires on the UNROUNDED age (> floor_s) and reports round(age, 1):
    # a true 2.01-2.04 s fires correctly and reports exactly the floor, so the
    # bound on the reported value is >= floor_s, never a strict > (CI flake).
    check("B fires EARLY (age past floor, before the sleepers land): "
          "reported age is at least the floor",
          e.get("oldest_open_age_s", 0) >= e.get("floor_s", 2),
          str(e.get("oldest_open_age_s")))
    check("B silent-classification field present (budget_cue-derived)",
          isinstance(e.get("silent"), list), str(e.get("silent")))
check("B a straggler that lands ~10 s after the wake is NOT a misfire "
      "(the counter would be useless if it counted every slow tail)",
      misfire_rows(rb) == [], json.dumps(misfire_rows(rb))[:200])
wb = strag_wakes(rb)
check("B fat tail: EXACTLY ONE straggler wake probe row", len(wb) == 1,
      f"rows={json.dumps(wb)[:300]}")
if wb:
    row = wb[0]
    txt = row.get("text") or ""
    check("B wake row is runner-authored template text (no caller payload)",
          "FAN-OUT STRAGGLERS" in txt and "QSLEEP" not in txt
          and "reply ok" not in txt and "nxr-test-session" not in txt,
          txt[:200])
    check("B run still completes after the smoke (observation, not interference)",
          json.loads((rb / "nodes" / "fan.json").read_text())["status"] == "done")

# ---- C. est-waf8y D1 (est-c0jo1 passport leg 3): the MIXED cohort under a
# SATURATED cap — the shape every prior fixture avoided (mk launched all:
# item_concurrency was always len(goals), so no item ever queued behind the
# cap). Geometry: cap 2; items 0-1 fast (they land FIRST and set the cohort
# median), items 2-3 the QSLEEP 12 pair (they launch when the two lane slots
# free, ~t1, and hold BOTH slots for 12s), items 4-5 fast (they queue behind
# the pair with NO launch stamp for the pair's whole 12s). From ~t3 the cohort
# is verdict-eligible AND mixed: open=[2,3,4,5], launched=[2,3] aged past
# floor 2, queued=[4,5] — the oldest is aged from max(median finish, launch),
# so the fast first-wave completions never re-base the sleepers' age (the
# sleeper-first geometry does exactly that and goes silent). The disc line
# formats item 4's missing stamp with :.3f -> ValueError -> wake NEVER fires
# for this shape and every poll logs a straggler-watchdog item.commit.error.
# Post-fix the wake fires. A later fire when the pair lands and 4/5's stamps
# flip is an AUDIT-ONLY refresh under the az9 notice-identity law (the re-stamp
# moves the disc, not the disposition shape), so the wake pin stays at the
# first trip; the regression pair is (>=1 event line, mixed first payload) +
# (zero straggler-watchdog errors).
rc_ = mk("nxr-mixedcap", ["reply ok"] * 2 + ["QSLEEP 12 reply ok"] * 2
         + ["reply ok"] * 2, grace_s=2, poll_s=0.5, item_concurrency=2)
run_wf(rc_, timeout=180)
lc = strag_lines(rc_)
check("C mixed cohort: >=1 fanout.stragglers line fires (pre-fix: the disc ValueError ate the wake)",
      len(lc) >= 1, f"lines={json.dumps(lc)[:300]}")
if lc:
    e = lc[0]
    # The FIRST fire is provably mixed: the sleeper pair (2,3) launched and aged,
    # the tail (4,5) still queued — the tail cannot launch until a sleeper lands
    # (~t13) and the first fire is due by ~t3+poll, so {2,4,5} is in open at the
    # first line under any honest timing.
    check("C first wake names the mixed cohort (launched sleeper 2 + queued tail 4,5 all open)",
          {2, 4, 5} <= set(e.get("open", [])), json.dumps(e.get("open")))
wakes_c = strag_wakes(rc_)
check("C mixed cohort: >=1 straggler wake probe row reaches the ledger",
      len(wakes_c) >= 1, f"rows={json.dumps(wakes_c)[:200]}")
errs_c = []
for _line in (rc_ / "events.jsonl").read_text().splitlines():
    try:
        _e = json.loads(_line)
    except Exception:
        continue
    if _e.get("event") == "item.commit.error" and \
            "straggler-watchdog" in str(_e.get("error", "")):
        errs_c.append(_e)
check("C zero straggler-watchdog errors (pre-fix: the verdict instant raised and the poll kept raising)",
      len(errs_c) == 0, f"errors={json.dumps(errs_c)[:300]}")
check("C run completes (the smoke observes, it does not interfere)",
      json.loads((rc_ / "nodes" / "fan.json").read_text())["status"] == "done")

# ---- D. w3-23 misfire census: the rule, then the wave wiring.
_rule = getattr(wf, "_straggler_misfire", None)
check("D rule: an item the wake NAMED that commits 1 s after a 4 s-grace wake is"
      " a misfire", _rule is not None and _rule(1000.0, 4, {4, 5}, set(), 1001.0, 4.0))
check("D rule: exactly one window counts as inside (boundary is inclusive)",
      _rule is not None and _rule(1000.0, 4, {4}, set(), 1004.0, 4.0))
check("D rule: past the window is a genuine straggler, not a misfire",
      _rule is not None and not _rule(1000.0, 4, {4}, set(), 1004.01, 4.0))
check("D rule: an item the wake did NOT name is never a misfire",
      _rule is not None and not _rule(1000.0, 9, {4, 5}, set(), 1000.1, 4.0))
check("D rule: no wake fired => no misfire (the counter cannot precede the event)",
      _rule is not None and not _rule(None, 4, set(), set(), 1000.1, 4.0))
check("D rule: one row per (wake, item) — an already-counted item stays counted off",
      _rule is not None and not _rule(1000.0, 4, {4}, {4}, 1000.1, 4.0))
# A forced POSITIVE at the wave level is deliberately not asserted: whether a
# named item lands inside the window is exactly the measurement the counter
# exists to report, and a fixture tuned to force it would be tuning the
# observation (child startup alone varies 1-25 s between a quiet host and a
# loaded one, which is the same order as the window). So the wave leg pins the
# two things that are invariant: the counter never invents a row for a cohort
# whose items landed outside the window (case B: 2 s grace, ~10 s late), and any
# row that does appear is honest — a named index, inside the window, one per
# (wake, item). The positive path is the pure rule above plus the log call that
# reads it.
check("D wiring: no misfire row for a cohort whose named items landed far outside"
      " the window", misfire_rows(rb) == [], json.dumps(misfire_rows(rb))[:200])
check("D wiring: the counter rides the same census the wake row names (a fired wake"
      " left a stragglers row in each wave ledger)",
      len(strag_lines(rb)) == 1 and len(strag_lines(rc_)) >= 1,
      f"b={len(strag_lines(rb))} c={len(strag_lines(rc_))}")

print("DONE fanout_stragglers_nxr", "OK" if fails == 0 else "FAIL")
sys.exit(0 if fails == 0 else 1)
