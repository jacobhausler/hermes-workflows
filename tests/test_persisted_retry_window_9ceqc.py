#!/usr/bin/env python3
"""est-9ceqc (graft of atbrace:hw-r0a): bounded transient retry whose backoff
window and attempt count persist per node, so a restart mid-backoff honors the
window instead of re-driving straight into the provider blip that caused it.

Pinned law:
  * the default transient schedule is exponential: base 2 s, ceiling 30 s, and
    the ladder stays bounded (default cap 2 re-spawns = 3 total attempts);
  * an explicit two-element `retry_backoff` keeps the fixed-schedule semantics;
  * before every transient-ladder sleep the runner persists
    {deadline, attempts} for that node into run/retry-window.json, and clears
    the key once the node settles anything but the transient death;
  * a boot that finds a future deadline waits it out (stop-aware, polled, in
    the owning node's own thread) BEFORE its first spawn for that node, and a
    past deadline never waits;
  * the ladder's attempt counter seeds from the persisted count, so restarts
    cannot amplify attempts past the node's cap;
  * the wait never blocks the shared tick: a sibling worker finishes while the
    honoring wait runs, and a set stop short-circuits the wait at once.

The integration case SIGKILLs a real runner mid-backoff (FAKE_MODE=transport),
resumes it the same way an operator does, and pins: no spawn before the
persisted deadline, exactly 3 spawns total across the two processes (the
surviving cap), and a transport_exhausted verdict on the committed record.

est-sy342.122 adds the lost-increment legs (field red: hosted run
48413931506 attempt 1 — a 4th spawn over a SIGKILL restart, measured 2/41
serial hermetic laps at main tip). The pre-sleep window save counts GRANTED
respawns, and a SIGKILL landing between a rung's respawn and the next save
loses that increment; a resumed boot then fulfills the phantom grant AND
re-grants, overshooting the cap. Cure: the run's spawn-log floor (the same
est-hls8y ground truth that seeds the spawn-number allocator) outranks the
window file at BOTH count consumers — the boot-side lifetime-cap gate and the
transient ladder's entry seed — and the file is healed so every later reader
agrees. Integration case 2 forces that exact window deterministically with
FAKE_TRANSPORT_HOLD, and case 3 pins the refusal face one boot deeper.
The floor is a WINDOW bound, not a lifetime one: the entry stamps `base` (the
spawn number of the attempt whose death opened the ladder) and the proven count
is the highest spawn number minus that base. The logs outlive a `redrive`
(est-hls8y) while the redrive drops the grant ledger (P40), so a lifetime floor
bills a re-driven drive for its predecessor's spawns and refuses its first
spawn — the hosted reds at 4d827d0c (test_fan_redrive_preserve_sy342_40 X2/X3,
test_fan_storm_recovery_scf34 ACCEPT(4c)). Case 4 pins the other side of that
law: a node that spent its cap, redriven, gets its FULL fresh ladder.

Plain script, no pytest: exits non-zero on the first red.
"""
import importlib.util
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}; m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r


# ---------- unit half: the policy, the window file, the honoring wait ----------

os.environ["HERMES_HOME"] = str(HERE / "home9z")
os.environ["WF_RUNS_ROOT"] = str(HERE / "home9z" / "workflows")
wf = importlib.util.module_from_spec(
    importlib.util.spec_from_file_location("wf_under_test", BUILD / "wf.py"))
importlib.util.spec_from_file_location("wf_under_test", BUILD / "wf.py").loader.exec_module(wf)

def fresh_run(name):
    r = Path(os.environ["WF_RUNS_ROOT"]) / name
    shutil.rmtree(r, ignore_errors=True)
    r.mkdir(parents=True)
    return r

def unit_meta(r, **over):
    m = {"_run": r, "_stop": threading.Event(), "_procs_lock": threading.Lock(),
         "_retries_left": 6, "_procs": {}, "_spawn_n": {}}
    m.update(over)
    return m

# U1 default schedule is the exponential acceptance policy
pol = wf._retry_conf_params({})[0]
check("default schedule is exp base 2s ceiling 30s",
      isinstance(pol, dict) and pol.get("base") == 2.0 and pol.get("ceiling") == 30.0, pol)

# U2 the exponential delay: a jittered ladder centred on 2, 4, 8, 16, 30, 30
# (attempt i is 0-based). est-40zxg.22: same args never repeat a delay; every
# draw stays inside the schedule ceiling (the bound the persisted retry-window
# deadline rides). Bands are det +/- max(det/2, 4.0 s) clamped to [0, 30].
delays = [wf._retry_sleep(pol, i, "hermes -z: agent failed: Connection error.")
          for i in range(6)]
BANDS = [(0.0, 6.0), (0.0, 8.0), (4.0, 12.0), (8.0, 24.0), (15.0, 30.0), (15.0, 30.0)]
check("exp delays jitter around rungs 2/4/8/16/30/30, each inside its band",
      all(lo <= d <= hi for d, (lo, hi) in zip(delays, BANDS)), delays)

# U3 an explicit fixed tuple keeps its indexed ladder as the CENTRE of the
# jitter band (est-40zxg.22): rung 5 -> [1, 9], rung 20 -> [10, 20], bound by
# the schedule max.
fixed = (5.0, 20.0)
d0, d1, d7 = (wf._retry_sleep(fixed, i, "Connection error.") for i in (0, 1, 7))
check("fixed tuple jitters inside the schedule (5 -> [1,9]; 20 -> [10,20])",
      1.0 <= d0 <= 9.0 and 10.0 <= d1 <= 20.0 and 10.0 <= d7 <= 20.0,
      (d0, d1, d7))

# U4 malformed exp dicts fall back to the default policy
bad = wf._retry_conf_params({"retry_backoff": {"base": -1, "ceiling": 30}})[0]
check("malformed exp dict falls to default", bad is wf.DEFAULT_RETRY_BACKOFF or
      (isinstance(bad, dict) and bad.get("base") == 2.0), bad)
tup = wf._retry_conf_params({"retry_backoff": [0.05, 0.1]})[0]
check("explicit tuple still honored", tuple(tup) == (0.05, 0.1), tup)

# U5 the window persists around the sleep and clears once the node settles done
# (#611): the deadline/respawn relation is walked on a FAKE CLOCK — virtual
# time advances only through the engine's own sleep() — so the pin is exact
# and load-insensitive. The old two-sided wall-clock bound
# (-0.15 <= deadline - respawn_t <= 0.08) reddened on loaded runners AFTER the
# deadline was correctly honored: the overshoot bound measured scheduler and
# fs delay, not the persisted contract. The guarantees it stood in for are now
# pinned directly: the persisted deadline equals the scheduled delay, and the
# respawn happens at-or-after that deadline (never early).
run5 = fresh_run("u5")
snap = {}
_orig_calls = wf._attempt_api_calls
wf._attempt_api_calls = lambda *a, **k: 0

class _FakeClock:
    """Virtual clock for the backoff seam: time() reads virtual time and
    sleep() advances it; every other attribute (gmtime, strftime, monotonic,
    ...) delegates to the real module, so untouched paths keep real behavior."""
    def __init__(self):
        self._t = time.time()
    def time(self):
        return self._t
    def sleep(self, s):
        if s <= 0:
            raise RuntimeError("backoff seam received non-positive sleep: virtual"
                               " time would not advance (est-mwxun, #611)")
        self._t += s
    def __getattr__(self, name):
        return getattr(time, name)

clock5 = _FakeClock()
try:
    meta5 = unit_meta(run5, retry_backoff=[0.05, 0.05])
    def respawn5(**kw):
        if (run5 / "retry-window.json").exists():
            snap["window"] = json.loads((run5 / "retry-window.json").read_text())
        snap["t"] = clock5.time()
        return {"status": "done", "output": {"x": 1}, "spawn": 1}
    t5 = clock5.time()
    wf.time = clock5
    try:
        rec = wf._transient_retry(meta5, {"status": "failed", "error_class": "transport",
                                          "error": "boom", "ms": 1},
                                  respawn5, "node", {"node": "n"}, node={"id": "n"})
    finally:
        wf.time = time
    w = snap.get("window", {})
    # est-40zxg.22: the transient delay now jitters, so the persisted deadline
    # rides now + DRAWN delay, bounded by the schedule's own rung (0.05 for
    # [0.05, 0.05] -> draw in [0, 0.05]). The window law is unchanged: the
    # deadline is inside the persisted window bound and already passed by the
    # time the re-spawn runs.
    check("window persisted per node during the backoff",
          rec["status"] == "done" and "n" in w
          and w["n"]["attempts"] == 1
          and t5 <= w["n"]["deadline"] <= t5 + 0.05 + 1e-6
          and snap["t"] >= w["n"]["deadline"], json.dumps(snap))
    check("window cleared once the node settled done",
          not (run5 / "retry-window.json").exists())

    # U6 the persisted count seeds the cap: spent cap = zero re-spawns, no wait
    run6 = fresh_run("u6")
    (run6 / "retry-window.json").write_text(json.dumps(
        {"n": {"deadline": time.time() - 5.0, "attempts": 2}}))
    calls6 = []
    meta6 = unit_meta(run6, retry_backoff=[0.05, 0.05])
    rec6 = wf._transient_retry(meta6, {"status": "failed", "error_class": "transport",
                                       "error": "boom", "ms": 1},
                               lambda **kw: calls6.append(1) or {"status": "done"},
                               "node", {"node": "n"}, node={"id": "n"})
    check("persisted attempts seed the cap (no respawn over the cap)",
          rec6["status"] == "failed" and not calls6)
    keep6 = json.loads((run6 / "retry-window.json").read_text())
    check("window survives a transient verdict so restarts cannot re-grant the cap",
          keep6["n"]["attempts"] == 2)

    # U7 a future deadline is honored before the first spawn of the boot
    run7 = fresh_run("u7")
    (run7 / "retry-window.json").write_text(json.dumps(
        {"n": {"deadline": time.time() + 0.5, "attempts": 1}}))
    t0 = time.time()
    wf._honor_retry_window(unit_meta(run7), "n")
    el = time.time() - t0
    check("restart honors the window (no respawn before the deadline)",
          0.40 <= el <= 2.0, el)

    # U8 the wait is stop-aware and polled, never a wall on the shutdown path
    run8 = fresh_run("u8")
    (run8 / "retry-window.json").write_text(json.dumps(
        {"n": {"deadline": time.time() + 10.0, "attempts": 1}}))
    m8 = unit_meta(run8)
    m8["_stop"].set()
    t0 = time.time()
    wf._honor_retry_window(m8, "n")
    check("stop short-circuits the honoring wait", time.time() - t0 < 0.3)

    # U9 the wait is per node-key: a sibling worker finishes while it runs
    run9 = fresh_run("u9")
    (run9 / "retry-window.json").write_text(json.dumps(
        {"n": {"deadline": time.time() + 0.6, "attempts": 1}}))
    seen = {}
    def honor():
        wf._honor_retry_window(unit_meta(run9), "n")
        seen["honor"] = time.time()
    def sibling():
        time.sleep(0.15)
        seen["sibling"] = time.time()
    th = [threading.Thread(target=f) for f in (honor, sibling)]
    [t.start() for t in th]; [t.join() for t in th]
    check("backoff never blocks a sibling worker (shared tick stays live)",
          seen.get("sibling", 9e9) < seen.get("honor", -1), seen)
finally:
    wf._attempt_api_calls = _orig_calls

# ---------- est-sy342.128 FU-1 (PR #940's MERGE review): a ratelimit park's
# respawns are NOT transient grants. The review's probe P1 shape (its kit:
# hw-lanes/rwfloor/t/review/probe/probe.py), driven in-process here: a transport
# death at a0 opens the ladder, rung 1 (a1) dies on the credential banner, and
# `_ratelimit_park` takes over — the PARK's respawn (a2) then dies transport. The
# park's respawns raise the spawn high-water without being grants, so a window
# left at {attempts:1, base:0} makes the floor `hi - base` bill them to this
# ladder: the next boot's `_honor_retry_window` heals the window to 2 and refuses
# `lifetime_cap_spent` (main grants the remaining rung), and its text names "2
# persisted re-spawn grant(s)" when ONE was made. Ruling: re-base the entry when
# the park hands back, so only the transient grants the ledger already books
# count and the refusal text names the grants actually made. U10 is the
# over-refusal; U11 pins the text at the cap-1 boundary, where a refusal IS the
# right verdict and only the count may change.
BANNER10 = ("hermes -z: agent failed: Anthropic credentials are rate-limited for "
            "claude-fable-5-1; other Claude models remain available (see "
            "`hermes auth list`).")

def park_shape(tag, cap, seq):
    """Run the probe's P1 shape through the REAL ladder: `seq` is the
    (error_class, spawn number) of every respawn the fake makes, and the run
    dir's log files grow with each one — the same disk state a parked runner
    leaves behind."""
    r = fresh_run(tag)
    (r / "logs").mkdir()
    (r / "logs" / "a.a0.log").write_text("boot 1's transport death\n")
    meta = unit_meta(r, ratelimit_interval=0.05, ratelimit_jitter=0.0,
                     retry_backoff=[0.01, 0.01])
    node = {"id": "a", "type": "agent", "timeout": 600,
            "retry": {"transient": cap, "bounded": 1}}
    made = []
    def respawn(**kw):
        cls, n = seq[min(len(made), len(seq) - 1)]
        made.append(n)
        (r / "logs" / f"a.a{n}.log").write_text("x")
        return {"status": "failed", "error": "boom", "error_class": cls,
                "raw": BANNER10 if cls == "ratelimit" else "conn", "ms": 5,
                "spawn": n, "skey": f"a#a{n}", "profile_home": None}
    _oc, _or = wf._attempt_api_calls, wf.random
    wf._attempt_api_calls = lambda *a, **k: 0     # zero-call evidence: replay safe
    wf.random = random.Random(0.5)
    try:
        wf._transient_retry(meta, {"status": "failed", "error": "boom",
                                   "error_class": "transport", "ms": 5, "spawn": 0,
                                   "skey": "a#a0", "profile_home": None},
                            respawn, "node", {"node": "a"}, node=node)
    finally:
        wf._attempt_api_calls, wf.random = _oc, _or
    return r, node

_orig_rand10 = wf.random
try:
    r10, node10 = park_shape("u10-park", 2, [("ratelimit", 1), ("transport", 2)])
    w10 = json.loads((r10 / "retry-window.json").read_text())["a"]
    check("U10 the park's respawns are re-based out of the window's grant floor "
          "(a kept window says {attempts:1, base:1}: hi 2 minus the ONE transient "
          "grant), not the raw opening spawn",
          w10.get("attempts") == 1 and w10.get("base") == 1, json.dumps(w10))
    spent10 = wf._honor_retry_window(unit_meta(r10), "a", None, node=node10)
    check("U10b the next boot grants the remaining rung: no `lifetime_cap_spent` "
          "refusal bought by a spawn the PARK made (main grants it too)",
          spent10 is None, json.dumps(spent10))
    check("U10c and the file it read stayed unhealed",
          json.loads((r10 / "retry-window.json").read_text())["a"]["attempts"] == 1)

    r11, node11 = park_shape("u11-park-text", 1, [("ratelimit", 1), ("transport", 2)])
    spent11 = wf._honor_retry_window(unit_meta(r11), "a", None, node=node11)
    rec11 = wf._window_spent_record(node11, spent11 or {})
    check("U11 where the one grant really IS spent the boot still refuses, and the "
          "refusal text names the grants actually made (1, not the park's respawn)",
          isinstance(spent11, dict)
          and rec11.get("refusal") == "lifetime_cap_spent"
          and "1 persisted re-spawn grant(s)" in rec11.get("error", "")
          and "2 persisted" not in rec11.get("error", ""),
          json.dumps({k: rec11.get(k) for k in ("refusal", "attempts", "error")}))
finally:
    wf.random = _orig_rand10

# ---------- integration half: SIGKILL mid-backoff, resume, window honored ----------

HOME = HERE / "home9y"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)

def runner_env():
    return dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
                FAKE_LOG=str(HOME / "fake.log"), FAKE_MODE="transport",
                FAKE_API_CALLS="0")   # zero-call evidence: the Q4 retry gate's precondition

def spawn_logs(r):
    return sorted((r / "logs").glob("*.log"))

r = mk("est9c-restart",
       [{"id": "a", "type": "agent", "goal": "G"}],
       retry_backoff=[3.0, 1.0])
(HOME / "fake.log").unlink(missing_ok=True)

proc = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-restart"],
                        env=runner_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

deadline = None
t_end = time.time() + 25
while time.time() < t_end:
    try:
        win = json.loads((r / "retry-window.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        time.sleep(0.05); continue
    if isinstance(win.get("a"), dict):
        deadline = win["a"]["deadline"]
        break
check("runner persists {deadline, attempts} before sleeping",
      deadline is not None, "no retry-window.json appeared")
if deadline is not None:
    check("persisted record carries the attempt count",
          json.loads((r / "retry-window.json").read_text())["a"]["attempts"] == 1)
    time.sleep(0.2)
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait()
    t_restart = time.time()
    subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "est9c-restart"],
                   env=runner_env(), capture_output=True, text=True, timeout=120)
    rec = json.loads((r / "nodes" / "a.json").read_text())
    logs = spawn_logs(r)
    check("restart honors the window: no spawn before the persisted deadline",
          len(logs) >= 2 and logs[1].stat().st_mtime >= deadline - 0.2,
          f"deadline={deadline} mtimes={[round(l.stat().st_mtime, 2) for l in logs]}")
    check("the resumed boot waited (the window was real, not skipped)",
          len(logs) >= 2 and logs[1].stat().st_mtime >= t_restart)
    check("the surviving cap bounds total spawns to 3 across the restart",
          len(logs) == 3, f"spawn logs: {[l.name for l in logs]}")
    check("the node settles transport_exhausted with the cross-restart attempt total",
          rec.get("error_class") == "transport_exhausted" and rec.get("attempts") == 3
          and len(rec.get("attempts_log") or []) == 1, json.dumps(rec.get("error_class")))
    w = (r / "retry-window.json")
    kept = json.loads(w.read_text()) if w.exists() else {}
    check("the transient verdict keeps the spent cap persisted",
          kept.get("a", {}).get("attempts", 0) >= 2, kept)

# ---------- integration case 2 (est-sy342.122): SIGKILL at the lost-increment seam ----------
# The first case kills DURING rung-1's sleep (the window's designed case) and
# reds only when the rung-0 jitter draws under the kill delay AND the runner's
# classification is fast — a few percent (2/41 serial hermetic laps at main
# tip fa2b357e; hosted field red run 48413931506 attempt 1, attributed to the
# RESUMED boot's post-grant re-spawn over the dead boot's already-Popen'd
# respawn). This case lands the kill on that seam DETERMINISTICALLY:
# FAKE_TRANSPORT_HOLD keeps rung-1's respawn alive until after the kill, so
# the window file can only ever say attempts=1 ("grant unfilled") while the
# logs prove the grant was fulfilled — the exact disk state the file alone
# cannot disambiguate. The cap law: three lifetime spawns, no fourth.
r2 = mk("est9c-lost",
        [{"id": "a", "type": "agent", "goal": "G"}],
        retry_backoff=[0.3, 0.3])
env2 = dict(runner_env(), FAKE_TRANSPORT_HOLD="1.2")
proc2 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-lost"],
                         env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
seam = False
t_end = time.time() + 60
while time.time() < t_end:
    if (r2 / "logs" / "a.a1.log").exists():      # rung-1's respawn is in flight
        os.kill(proc2.pid, signal.SIGKILL)
        proc2.wait()
        seam = True
        break
    time.sleep(0.02)
check("L0 the lost-increment seam was reached (respawn in flight at the kill)", seam)
time.sleep(2.2)                                  # the orphan dies OUTLIVED: no adoption
subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "est9c-lost"],
               env=env2, capture_output=True, text=True, timeout=120)
rec2 = json.loads((r2 / "nodes" / "a.json").read_text())
logs2 = spawn_logs(r2)
check("L1 the surviving cap bounds total spawns to 3 across the killed respawn",
      len(logs2) == 3, f"spawn logs: {[l.name for l in logs2]}")
check("L2 the resumed boot settles transport_exhausted with the lifetime count 3 "
      "and the carried ledger (never attempts=1 with attempts_log=[])",
      rec2.get("error_class") == "transport_exhausted" and rec2.get("attempts") == 3
      and len(rec2.get("attempts_log") or []) >= 1,
      json.dumps({k: rec2.get(k) for k in ("error_class", "attempts")}))
w2 = (r2 / "retry-window.json")
kept2 = json.loads(w2.read_text()) if w2.exists() else {}
check("L3 the window file is healed to the proven spent count (restarts cannot "
      "re-grant the fulfilled rung)", kept2.get("a", {}).get("attempts", 0) >= 2, kept2)

# L4: the boot-side refusal face, one boot deeper. A SECOND boot also killed
# mid-its-first-respawn (before it could ladder or commit) leaves the file at
# attempts=1 with TWO proven respawns; the next boot's `_honor_retry_window`
# must heal-and-refuse at its first sighting — no fourth spawn, no re-grant.
r3 = mk("est9c-lost2",
        [{"id": "a", "type": "agent", "goal": "G"}],
        retry_backoff=[0.3, 0.3])
proc3 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-lost2"],
                         env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _spawned in ("a.a1.log", "a.a2.log"):        # kill boot 1 at its respawn, boot 2 at its own
    gone = False
    t_end = time.time() + 60
    while time.time() < t_end:
        if (r3 / "logs" / _spawned).exists():
            os.kill(proc3.pid, signal.SIGKILL)
            proc3.wait()
            gone = True
            break
        time.sleep(0.02)
    check(f"L4a boot killed with {_spawned} in flight", gone)
    time.sleep(2.2)                              # orphan dies, no adoption
    if _spawned == "a.a1.log":                   # the next boot must exist to make a.a2
        proc3 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-lost2"],
                                 env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
proc3 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-lost2"],
                         env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
proc3.wait(timeout=120)
rec3 = json.loads((r3 / "nodes" / "a.json").read_text())
logs3 = spawn_logs(r3)
check("L4b the third boot refused: TOTAL_SPAWNS stays 3 (heal-and-refuse at first sighting)",
      len(logs3) == 3, f"spawn logs: {[l.name for l in logs3]}")
check("L4c the refusal settles transport_exhausted with lifetime count 3 and the carried ledger",
      rec3.get("error_class") == "transport_exhausted" and rec3.get("attempts") == 3
      and len(rec3.get("attempts_log") or []) >= 1,
      json.dumps({k: rec3.get(k) for k in ("error_class", "attempts")}))

# ---------- integration case 4 (est-sy342.122): a REDRIVEN node gets its full
# fresh ladder. The other side of the floor law: a node that spent its cap, then
# goes through the engine's own `redrive` verb, must re-spawn the WHOLE ladder.
# The redrive drops the grant ledger at the runner-generation boundary (P40:
# "grants die with the generation") and keeps the spawn logs verbatim
# (est-hls8y), so a floor counted over the node's lifetime bills the fresh drive
# for its predecessor's spawns and refuses its FIRST spawn — which is what made
# hosted `gates` red at 4d827d0c on test_fan_redrive_preserve_sy342_40 (X2/X3)
# and test_fan_storm_recovery_scf34 (ACCEPT(4c)). Subtracting the window's
# `base` is the cure; a mutation that drops the base (lifetime floor) reddens
# R2/R3 here.
r4 = mk("est9c-redrive", [{"id": "a", "type": "agent", "goal": "G"}],
        retry_backoff=[0.3, 0.3])
env4 = runner_env()
subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "est9c-redrive"],
               env=env4, capture_output=True, text=True, timeout=120)
logs4 = spawn_logs(r4)
win4 = json.loads((r4 / "retry-window.json").read_text())
check("R0 the first drive spent its cap (3 spawns) and stamped the window's base "
      "at the spawn whose death opened the ladder",
      [l.name for l in logs4] == ["a.a0.log", "a.a1.log", "a.a2.log"]
      and win4.get("a", {}).get("attempts") == 2
      and win4.get("a", {}).get("base") == 0, json.dumps(win4))
# Age the pacer before the re-drive: this leg is about the GRANT ledger, not the
# backoff clock, and a live deadline would only cost the fresh boot a wait
# (test_fan_storm_recovery_scf34 ACCEPT(4c) ages the same file for the same
# reason). The attempts and the new `base` key ride untouched — the reset is the
# redrive door's job, not this leg's.
win4["a"]["deadline"] = time.time() - 5.0
(r4 / "retry-window.json").write_text(json.dumps(win4))
_rd4 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "redrive", "est9c-redrive",
                       "--mode=same-fingerprint-resume"],
                      env=env4, capture_output=True, text=True, timeout=60)
_reset_ev = [x for x in (r4 / "events.jsonl").read_text().splitlines()
             if "grant_ledger_reset" in x] if (r4 / "events.jsonl").exists() else []
check("R1 the redrive ran and dropped the persisted grants (the P40 generation "
      "reset rode the door, so the fresh window starts unspent)",
      _rd4.returncode == 0 and len(_reset_ev) >= 1,
      (_rd4.stdout + _rd4.stderr)[:200] + f" reset_events={len(_reset_ev)}")
# The re-drive's runner is detached: bound the wait for the fresh drive to
# settle on its own terminal record (the spawn-ledger-witness shape the storm
# legs use), then assert once on what actually settled.
_end4 = time.time() + 120
while time.time() < _end4:
    logs4 = spawn_logs(r4)
    rec4 = json.loads((r4 / "nodes" / "a.json").read_text()) \
        if (r4 / "nodes" / "a.json").exists() else {}
    if rec4.get("status") in ("done", "failed", "partial", "skipped") \
            and len(logs4) >= 6:
        break
    time.sleep(0.1)
logs4 = spawn_logs(r4)
rec4 = json.loads((r4 / "nodes" / "a.json").read_text())
check("R2 the redriven drive ran its FULL fresh ladder: 3 MORE spawns at the next "
      "spawn numbers (a lifetime floor refuses them all and settles the node on "
      "the refusal instead)",
      [l.name for l in logs4] == [f"a.a{i}.log" for i in range(6)],
      f"spawn logs: {[l.name for l in logs4]}")
check("R2b the fresh drive settled on its OWN executed ladder, not on a boot-side "
      "refusal (transport_exhausted with no `refusal` stamp)",
      rec4.get("error_class") == "transport_exhausted" and "refusal" not in rec4
      and rec4.get("attempts") == 6,      # the lifetime count: 3 + 3 spawns
      json.dumps({k: rec4.get(k) for k in ("error_class", "attempts", "refusal")}))
win4b = json.loads((r4 / "retry-window.json").read_text())
check("R3 the re-driven window re-stamped its base at the spawn that opened the "
      "FRESH ladder (the zeroed ledger closed the old window; the new one counts "
      "only its own spawns)",
      win4b.get("a", {}).get("base") == 3 and win4b.get("a", {}).get("attempts") == 2,
      json.dumps(win4b))

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)