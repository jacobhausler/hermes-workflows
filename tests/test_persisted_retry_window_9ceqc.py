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

est-sy342.128 (PR #940's MERGE review follow-ups) added the legs that hold the
lines the first cut left unguarded: U10/U11 (a ratelimit park's respawns are not
transient grants — the kept entry re-bases so a later boot neither refuses nor
over-states them), C0/C1b/C2 (a window's `base` is stamped ONCE, by the attempt
whose death opened it, and every later boot carries it unchanged), U12 (a legacy
entry with no `base` gets no floor at all), and U13 (a corrupt ledger is not
evidence a cap was spent). FU-6 of that review asked the closeout to cite the
rate rather than re-roll it: the 2-in-41 lottery is now replaced by L1 and L4b,
which force the seam with `FAKE_TRANSPORT_HOLD` instead of waiting for it, and by
C1b, which pins the anchor those legs depend on. The measurement itself (2 red
serial hermetic laps in 41 at main tip fa2b357e, attributed to the resumed boot's
post-grant re-spawn) is recorded in this docstring and in PR #940's body; the
per-lap logs behind it were not preserved in the review kit, so the number is
cited, not re-derivable from evidence on disk.

est-sy342.143 (PR #957's MERGE review FU-A): the park hand-back re-base only
runs when the park RETURNS. A runner SIGKILLed while its parked respawn's child
is alive left the billable spawn stranded as proven-but-unbooked
({attempts:1, base:0} beside logs a0..a2 — review probe P1e), and the next
boot's heal refused `lifetime_cap_spent` for a grant the transient ladder
never spent. `_ratelimit_park` now re-bases the window with `imminent=1`
BEFORE each of its own respawns opens its log. The #963 re-review narrowed that
pre-stamp onto the under-grant side: the raise is computed against the HEALED
grant count (H1 — `_drive_retry_ladders`' first rung IS the park, so an
un-healed count re-bases the resumed boot's own billable spawn and buys it a
second rung), and it rides `park_pending` so it binds only once the spawn it
pre-billed has a log (H2 — a kill between the stamp and the log open must not
leave a raise for a spawn that never happened; U14g pins main's count). The
U14 family kills a driven ladder at the crash instant (the respawn callback
raises; the hand-back never runs) and hands the disk state to the boot-side
consumers; U14g/U14h pin the cure is not wider
than the bug (a stamp alone must not heal, refuse, or resurrect); I1 resumes a
real killed park on its remaining rung and I2 revives one through the engine's
own watchdog (the redrive door type-refuses an interrupted run; the tick
zeroes the ledger at the generation boundary and respawns).

Plain script, no pytest: exits non-zero on the first red.
"""
import errno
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
            "gpt-mock-9; other models remain available (see "
            "`hermes auth list`).")  # mock model name: the public scrub, as in the probe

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

# ---------- est-sy342.143 FU-A (PR #957's MERGE review): the same over-refusal
# arrives through a KILL, not a verdict. The re-base above runs only when
# `_ratelimit_park` RETURNS; a runner SIGKILLed while its parked respawn runs
# leaves the P1 disk state behind (review probe P1e): {attempts:1, base:0}
# beside logs a0..a2. The next boot's `_window_proven_respawns` heals that to
# 2 and refuses `lifetime_cap_spent` at the default cap 2 — billing the ladder
# for a spawn it never granted, with a refusal text that over-states the
# grants. Cure: `_ratelimit_park` re-bases with `imminent=1` BEFORE each of its
# own respawns opens its log — the same value the hand-back would write once
# the spawn lands on disk, so a kill-instant snapshot can never strand a
# billable spawn again. The U14 family drives the REAL ladder and the REAL
# park and kills the drive at the crash instant (the respawn callback raises
# after writing its log; the hand-back never runs), then hands the disk state
# to the boot-side consumers. U14g/U14h pin the cure is not wider than the
# bug (a stamp alone must not heal, refuse, or resurrect); I1/I2 repeat the
# crash face against a real `wf.py run` child.
class _ParkCrash(Exception):
    pass

def _alog(tagdir, idx, n):
    return tagdir / "logs" / (f"a.{idx}.a{n}.log" if idx is not None else f"a.a{n}.log")

def park_crash_shape(tag, cap, seq, crash_at, idx=None, log_at_crash=True):
    """The probe's P1 shape through the real ladder, died mid-park: `seq` is
    the (error_class, spawn number) of every respawn the fake makes, and the
    drive raises at the `crash_at`-th respawn — the SIGKILL instant: the log
    is on disk (unless log_at_crash is False: killed between the stamp and
    the Popen) and no hand-back ever ran. The window file left behind is
    exactly what the next boot reads."""
    r = fresh_run(tag)
    (r / "logs").mkdir()
    _alog(r, idx, 0).write_text("boot 1's transport death\n")
    meta = unit_meta(r, ratelimit_interval=0.05, ratelimit_jitter=0.0,
                     retry_backoff=[0.01, 0.01])
    node = {"id": "a", "type": "agent", "timeout": 600,
            "retry": {"transient": cap, "bounded": 1}}
    made = []
    def respawn(**kw):
        cls, n = seq[min(len(made), len(seq) - 1)]
        if len(made) + 1 == crash_at:
            if log_at_crash:
                _alog(r, idx, n).write_text("x")
            raise _ParkCrash(n)
        made.append(n)
        _alog(r, idx, n).write_text("x")
        if cls == "done":
            return {"status": "done", "output": {"ok": 1}, "spawn": n, "ms": 5}
        return {"status": "failed", "error": "boom", "error_class": cls,
                "raw": BANNER10 if cls == "ratelimit" else "conn", "ms": 5,
                "spawn": n, "skey": f"a#a{n}", "profile_home": None}
    _oc, _or = wf._attempt_api_calls, wf.random
    wf._attempt_api_calls = lambda *a, **k: 0     # zero-call evidence: replay safe
    wf.random = random.Random(0.5)
    try:
        try:
            wf._transient_retry(meta, {"status": "failed", "error": "boom",
                                       "error_class": "transport", "ms": 5, "spawn": 0,
                                       "skey": "a#a0", "profile_home": None},
                                respawn, "node",
                                {"node": "a"} if idx is None else {"node": "a", "index": idx},
                                node=node)
        except _ParkCrash:
            pass
    finally:
        wf._attempt_api_calls, wf.random = _oc, _or
    return r, node

def next_boot(d, node, idx=None):
    """The probe's next-boot drive: the REAL gate, then — when it grants — the
    boot's first spawn dies transport and the real ladder runs. Returns the
    refusal (or None), the spawns the boot made, its final verdict, and the
    window file it left."""
    sp = wf._honor_retry_window(unit_meta(d), "a", idx, node=node)
    out = {"gate": sp}
    if sp is not None or not isinstance(sp, (dict, type(None))):
        return out
    hi = wf._spawn_floor_from_logs(d, {"id": "a"}, idx)
    n0 = hi + 1
    _alog(d, idx, n0).write_text("boot 2's first spawn dies transport\n")
    made = [n0]
    def respawn2(**kw):
        n = made[-1] + 1
        _alog(d, idx, n).write_text("x")
        made.append(n)
        return {"status": "failed", "error": "boom", "error_class": "transport",
                "raw": "conn", "ms": 5, "spawn": n, "skey": f"a#a{n}",
                "profile_home": None}
    _oc, _or = wf._attempt_api_calls, wf.random
    wf._attempt_api_calls = lambda *a, **k: 0
    wf.random = random.Random(0.5)
    try:
        rec = wf._transient_retry(unit_meta(d, retry_backoff=[0.01, 0.01]),
                                  {"status": "failed", "error": "boom",
                                   "error_class": "transport", "ms": 5,
                                   "spawn": n0, "skey": f"a#a{n0}",
                                   "profile_home": None},
                                  respawn2, "node",
                                  {"node": "a"} if idx is None else {"node": "a", "index": idx},
                                  node=node)
    finally:
        wf._attempt_api_calls, wf.random = _oc, _or
    out["boot_spawns"] = made
    out["final"] = {k: rec.get(k) for k in ("error_class", "attempts", "refusal")}
    out["window_after"] = json.loads((d / "retry-window.json").read_text()) \
        .get("a" if idx is None else f"a#{idx}")
    return out

_orig_rand14 = wf.random
try:
    # U14/U14b/U14c — the review's P1e face at the default cap 2: crash in the
    # park's FIRST respawn (a2 on disk, no hand-back).
    r14, node14 = park_crash_shape("u14-killpark", 2,
                                   [("ratelimit", 1), ("transport", 2)], 2)
    _w14 = json.loads((r14 / "retry-window.json").read_text())["a"]
    check("U14 the kill-instant disk state is the CURED shape: the park stamped its "
          "high-water BEFORE a2 opened its log, so the entry reads {attempts:1, "
          "base:1} — main leaves the raw {attempts:1, base:0} the next boot heals "
          "to 2 and refuses",
          _w14.get("attempts") == 1 and _w14.get("base") == 1, json.dumps(_w14))
    _out14 = next_boot(r14, node14)
    check("U14b the boot-side gate passes on the killed-park state: no "
          "`lifetime_cap_spent` refusal bought by a spawn the KILL prevented the "
          "hand-back from re-basing out (main refuses)",
          _out14.get("gate") is None, json.dumps(_out14.get("gate")))
    check("U14c the wait-resume then lands the cap exactly: the boot's first spawn "
          "dies transport, the floor heals the window to the two grants the "
          "generation has now seen (the first-spawn corpse counts as a filled "
          "grant, the under-grant bias), and the boot makes ONE spawn — the bound "
          "is spent with no park respawn ever billed, on the EXECUTED-ladder "
          "verdict with no refusal stamp (the boot spawned and let the ladder "
          "speak; a `lifetime_cap_spent` refusal would be the bug)",
          _out14.get("boot_spawns") == [3]
          and _out14.get("final", {}).get("error_class") == "transport_exhausted"
          and _out14.get("final", {}).get("refusal") is None
          and (_out14.get("window_after") or {}).get("attempts") == 2
          and (_out14.get("window_after") or {}).get("base") == 1,
          json.dumps(_out14))

    # U14d — cap 1: the kill face must still REFUSE (the one grant is spent,
    # U11's ruling), and only the grant COUNT may change.
    r14d, node14d = park_crash_shape("u14d-cap1", 1,
                                     [("ratelimit", 1), ("transport", 2)], 2)
    _gate14d = wf._honor_retry_window(unit_meta(r14d), "a", None, node=node14d)
    _rec14d = wf._window_spent_record(node14d, _gate14d or {})
    check("U14d at cap 1 the killed-park boot still refuses `lifetime_cap_spent`, "
          "and the refusal names the grants actually made (1) — main's un-stamped "
          "entry over-states it as the park's respawn (2)",
          isinstance(_gate14d, dict)
          and _rec14d.get("refusal") == "lifetime_cap_spent"
          and "1 persisted re-spawn grant(s)" in _rec14d.get("error", "")
          and "2 persisted" not in _rec14d.get("error", ""),
          json.dumps({k: _rec14d.get(k) for k in ("refusal", "attempts", "error")}))

    # U14e — the same kill inside a FAN-OUT ITEM's park (window key a#2, item
    # spawn logs a.2.aN): the restart-mid-wave face — a sibling-driven item
    # killed mid-park must not lose the item's remaining rung either.
    r14e, node14e = park_crash_shape("u14e-fan", 2,
                                     [("ratelimit", 1), ("transport", 2)], 2, idx=2)
    _w14e = json.loads((r14e / "retry-window.json").read_text())["a#2"]
    _out14e = next_boot(r14e, node14e, idx=2)
    check("U14e a fan-out item killed mid-park: the a#2 entry is stamped (base 1) "
          "and the boot grants its remaining rung (main heals to 2 and refuses "
          "the item's cap)",
          _w14e.get("attempts") == 1 and _w14e.get("base") == 1
          and _out14e.get("gate") is None and _out14e.get("boot_spawns") == [3],
          json.dumps({"entry": _w14e, "boot": _out14e}))

    # U14f — TWO parked respawns, killed in the second: every park spawn is
    # stamped out as it opens, so the entry sits at high-water-minus-grants
    # (base 2) and the boot still owes one rung. Main bills both park spawns
    # and refuses with '3 persisted' at cap 2.
    r14f, node14f = park_crash_shape("u14f-twopark", 2,
                                     [("ratelimit", 1), ("ratelimit", 2),
                                      ("transport", 3)], 3)
    _w14f = json.loads((r14f / "retry-window.json").read_text())["a"]
    _gate14f = wf._honor_retry_window(unit_meta(r14f), "a", None, node=node14f)
    check("U14f killed in the SECOND parked respawn: the entry rides base 2 "
          "(high-water 3 minus the one grant), the file is not healed, and the "
          "gate does not refuse (main: base 0, heals to 3, refuses)",
          _w14f.get("attempts") == 1 and _w14f.get("base") == 2
          and _gate14f is None, json.dumps({"entry": _w14f, "gate": _gate14f}))

    # U14g — the cure is not wider than the bug: killed AFTER the stamp but
    # BEFORE the log opened (no spawned child on disk) must leave the boot
    # exactly where an un-parked window leaves it. The raised base is
    # PROVISIONAL — the entry names the spawn it pre-billed, and because a
    # resumed boot numbers its own first spawn EXACTLY where the killed respawn
    # left off, the gate must revert the raise durably rather than let that
    # later corpse earn it. Reverted, the floor books the boot's first spawn as
    # the grant the stamp was for (main's count), so the boot runs ZERO rungs:
    # honouring the raise instead spends a second rung, and the over-grant is
    # the direction est-sy342.122 rules out (#963 re-review H2).
    r14g, node14g = park_crash_shape("u14g-nospawn", 2,
                                     [("ratelimit", 1), ("transport", 2)], 2,
                                     log_at_crash=False)
    _w14g = json.loads((r14g / "retry-window.json").read_text())["a"]
    _out14g = next_boot(r14g, node14g)
    check("U14g a kill between the stamp and the spawn's log open leaves NOTHING "
          "billable: the stamped raise carries `park_pending` naming the spawn it "
          "pre-billed (2), the boot-side gate reverts it (no heal, no refusal on "
          "the reverted base) and WIPES the marker — one entry never carries two "
          "pending raises — and the boot makes ONE spawn — its own first spawn "
          "fills the grant, the rung the honoured raise would spend is already spent",
          _w14g.get("attempts") == 1 and _w14g.get("base") == 1
          and isinstance(_w14g.get("park_pending"), dict)
          and _w14g["park_pending"].get("spawn") == 2
          and _out14g.get("gate") is None and _out14g.get("boot_spawns") == [2]
          and (_out14g.get("window_after") or {}).get("attempts") == 2
          and (_out14g.get("window_after") or {}).get("base") == 0
          and "park_pending" not in (_out14g.get("window_after") or {}),
          json.dumps({"entry": _w14g, "boot": _out14g}))

    # U14h — and a park that RECOVERS after being pre-stamped must still CLEAR
    # the window: the settle verdict outranks every re-base (the hand-back
    # re-base already had this law; the pre-respawn stamp must not resurrect).
    r14h, node14h = park_crash_shape("u14h-recover", 2,
                                     [("ratelimit", 1), ("done", 2)], 0)
    check("U14h a parked respawn that ANSWERS still clears the window: the "
          "pre-respawn stamp is gone with the entry, not written back "
          "(`retry-window.json` absent)",
          not (r14h / "retry-window.json").exists(),
          (r14h / "retry-window.json").read_text()
          if (r14h / "retry-window.json").exists() else "")

    # U14i — the PRE-LADDER face (#963 re-review H1): the chain's FIRST rung IS
    # `_ratelimit_park` (wf.py `_drive_retry_ladders`), so a resumed boot whose
    # own first spawn dies on the banner stamps the base before
    # `_transient_retry`'s entry heal has booked the spawn the previous boot
    # lost at the SIGKILL seam. Stamping `hi + 1 - attempts` there re-bases that
    # billable spawn into park currency and the SAME boot grants one extra
    # transient rung — past the cap+1 bound main honors (cap 2: main a0..a3,
    # head a0..a4). The disk state at boot 2's entry is the est-sy342.122
    # lost-increment shape verbatim: logs a0, a1 beside {attempts:1, base:0}
    # (rung 1's respawn died before its save could book it).
    r14i = fresh_run("u14i-preladder")
    (r14i / "logs").mkdir()
    _alog(r14i, None, 0).write_text("boot 1's transport death\n")
    _alog(r14i, None, 1).write_text("boot 1's rung-1 respawn: the save was lost\n")
    (r14i / "retry-window.json").write_text(json.dumps({"a": {
        "deadline": time.time() - 5.0, "attempts": 1, "base": 0,
        "log": [{"attempt": 0, "error_class": "transport", "at": "t"}]}}))
    node14i = {"id": "a", "type": "agent", "timeout": 600,
               "retry": {"transient": 2, "bounded": 1}}
    _made14i = []
    def spawn14i(**kw):
        _n14i = wf._spawn_floor_from_logs(r14i, {"id": "a"}, None) + 1
        _made14i.append(_n14i)
        _alog(r14i, None, _n14i).write_text("x")
        _c14i = "ratelimit" if len(_made14i) == 1 else "transport"
        return {"status": "failed", "error": "boom", "error_class": _c14i,
                "raw": BANNER10 if _c14i == "ratelimit" else "conn", "ms": 5,
                "spawn": _n14i, "skey": f"a#a{_n14i}", "profile_home": None}
    _oc, _or = wf._attempt_api_calls, wf.random
    wf._attempt_api_calls = lambda *a, **k: 0
    wf.random = random.Random(0.5)
    try:
        _rec14i = wf._drive_retry_ladders(
            unit_meta(r14i, ratelimit_interval=0.05, ratelimit_jitter=0.0,
                      retry_backoff=[0.01, 0.01]),
            spawn14i, "node", {"node": "a"}, node14i)
    finally:
        wf._attempt_api_calls, wf.random = _oc, _or
    _w14i = json.loads((r14i / "retry-window.json").read_text())["a"]
    check("U14i the pre-ladder park stamps against the HEALED grant count: boot 2's "
          "first spawn (a2 — the corpse the floor law books as the filled grant) "
          "stays billed, so the entry lands at base 1 (not hi+1-attempts 2), the "
          "drive adds ONE spawn (a3, the park's own respawn) and the ladder runs no "
          "second rung (head stamps base 2, un-books a2 and grants a4)",
          _w14i.get("attempts") == 2 and _w14i.get("base") == 1
          and _made14i == [2, 3] and not _alog(r14i, None, 4).exists()
          and _rec14i.get("error_class") == "transport_exhausted"
          and _rec14i.get("refusal") is None,
          json.dumps({"entry": _w14i, "made": _made14i,
                      "final": {k: _rec14i.get(k) for k in
                                ("error_class", "attempts", "refusal")}}))
finally:
    wf.random = _orig_rand14

# ---------- est-sy342.128 FU-3 (PR #940's MERGE review): a LEGACY entry — one
# written before the `base` key existed, by a runner that has since been
# replaced — gets NO floor. The review ruled this behaviour equal to origin/main
# (its probe P2) and mutant M6 (a missing `base` read as 0, the shape a naive
# `entry.get("base", 0)` gives) survived the whole focused file, so nothing here
# held the line. U12 is the gate face: with the logs AHEAD of the file, a
# base-less entry must neither heal nor refuse. U12b is the ladder face: the
# remaining rungs still run, and the entry takes its base from THIS boot's dying
# spawn (a late base can only under-count, which is the safe direction).
r12 = fresh_run("u12-legacy")
(r12 / "logs").mkdir()
for _i12 in range(4):
    (r12 / "logs" / f"a.a{_i12}.log").write_text("x")
(r12 / "retry-window.json").write_text(json.dumps(
    {"a": {"deadline": time.time() - 5.0, "attempts": 1,
           "log": [{"attempt": 0, "error_class": "transport", "at": "t"}]}}))
_before12 = json.loads((r12 / "retry-window.json").read_text())
_after12 = None
_orig_rand12 = wf.random
try:
    _spent12 = wf._honor_retry_window(unit_meta(r12), "a", None, node={"id": "a"})
    _after12 = json.loads((r12 / "retry-window.json").read_text())
    check("U12 a legacy entry (no `base`) whose spawn logs are AHEAD of the file gets "
          "NO floor: no refusal at the gate and no heal of the file it read (the "
          "pre-#940 behaviour, kept on purpose — a base is never guessed from logs)",
          _spent12 is None and _after12 == _before12,
          json.dumps({"spent": _spent12, "after": _after12}))

    # U12b the same entry meeting the ladder: the spawn that died is a.a4, so
    # the high-water is 3 and the file says 1 — with a floor derived from a
    # missing base this boot would heal to 3 and run ZERO rungs. It must run
    # its remaining rung instead, and the save may only then stamp the base at
    # its own dying spawn (3), never lower.
    (r12 / "logs" / "a.a3.log").write_text("x")
    _calls12 = []
    def _respawn12(**kw):
        _calls12.append(len(_calls12) + 4)
        (r12 / "logs" / f"a.a{len(_calls12) + 4}.log").write_text("x")
        return {"status": "failed", "error": "boom", "error_class": "transport",
                "raw": "conn", "ms": 5, "spawn": len(_calls12) + 4,
                "skey": f"a#a{len(_calls12) + 4}", "profile_home": None}
    _oc12 = wf._attempt_api_calls
    wf._attempt_api_calls = lambda *a, **k: 0
    wf.random = random.Random(0.5)
    try:
        _rec12 = wf._transient_retry(unit_meta(r12, retry_backoff=[0.01, 0.01]),
                                     {"status": "failed", "error": "boom",
                                      "error_class": "transport", "ms": 5, "spawn": 3,
                                      "skey": "a#a3", "profile_home": None},
                                     _respawn12, "node", {"node": "a"},
                                     node={"id": "a"})
    finally:
        wf._attempt_api_calls = _oc12
    _w12 = json.loads((r12 / "retry-window.json").read_text())["a"]
    check("U12b a legacy entry still runs its remaining rung (the spawn numbers say "
          "3 live and the file says 1: a guessed floor refuses them all) and takes its "
          "base from the spawn whose death opened the ladder",
          _calls12 == [4] and _w12.get("attempts") == 2 and _w12.get("base") == 3,
          json.dumps({"calls": _calls12, "rec": {k: _rec12.get(k) for k in ("error_class", "attempts")},
                      "window": _w12}))
finally:
    wf.random = _orig_rand12

# ---------- est-sy342.128 FU-5 (PR #940's MERGE review, nit): the heal must not
# turn a CORRUPT ledger into a refusal. The first cut normalized a non-int or
# negative `attempts` to 0, which for a node with `retry: {transient: 0}` refuses
# where the pre-#940 base did not: a junk field in one node's entry becomes a
# terminal `transport_exhausted` that buries the death the node really died of.
# U13 pins the corrupt shapes fall through to the clock, and U13b that a
# READABLE zero ledger still refuses exactly as it did before (the cure is not
# wider than the bug).
for _tag13, _val13 in (("str", "x"), ("neg", -1)):
    r13 = fresh_run(f"u13-corrupt-{_tag13}")
    (r13 / "logs").mkdir()
    (r13 / "logs" / "a.a0.log").write_text("x")
    (r13 / "retry-window.json").write_text(json.dumps(
        {"a": {"deadline": time.time() - 5.0, "attempts": _val13, "log": []}}))
    _got13 = wf._honor_retry_window(unit_meta(r13), "a", None,
                                    node={"id": "a", "retry": {"transient": 0}})
    check(f"U13 a corrupt attempts ({_val13!r}) under `retry.transient: 0` is not "
          "evidence the cap is spent: no refusal, no heal (the pre-#940 behaviour)",
          _got13 is None
          and json.loads((r13 / "retry-window.json").read_text())["a"]["attempts"] == _val13,
          json.dumps(_got13))
r13z = fresh_run("u13-zero")
(r13z / "logs").mkdir()
(r13z / "logs" / "a.a0.log").write_text("x")
(r13z / "retry-window.json").write_text(json.dumps(
    {"a": {"deadline": time.time() - 5.0, "attempts": 0, "log": []}}))
_check13z = wf._honor_retry_window(unit_meta(r13z), "a", None,
                                   node={"id": "a", "retry": {"transient": 0}})
check("U13b a READABLE zero ledger under `retry.transient: 0` still refuses (a cap of "
      "zero is spent on its face; the corrupt-ledger cure is not wider than the bug)",
      isinstance(_check13z, dict) and _check13z.get("attempts") == 0, json.dumps(_check13z))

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

def _ev_count(r, needle):
    """Lines of <run>/events.jsonl containing `needle` — for legs whose claim is
    that an event was NOT written (a count, not a substring test, so a second
    write is caught)."""
    p = Path(r) / "events.jsonl"
    if not p.exists():
        return 0
    return sum(1 for x in p.read_text().splitlines() if needle in x)

r = mk("est9c-restart",
       [{"id": "a", "type": "agent", "goal": "G"}],
       # A 3.0 s det draws under the 0.2 s kill delay: the fixed-list jitter
       # span is max(det/2, 4.0), so det=3 spans [0, 3] and the first boot
       # could spawn a.a1.log BEFORE the kill. det=8 draws [4, 8], so the
       # kill always lands mid-sleep and the resumed boot owns a1.
       retry_backoff=[8.0, 1.0])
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
# est-sy342.128 FU-4: record what the KILLED boot persisted, so L3 can tell a
# heal from a rung. `attempts >= 2` alone had no teeth against the pre-#940
# base: there the resumed boot's own rung-2 save also writes 2 (review FU-4).
# Only the heal leaves the killed boot's deadline in place and logs no
# `node.retrying` for the resumed boot — a rung's save rewrites the deadline
# with its own drawn delay.
_deadline_at_kill = json.loads((r2 / "retry-window.json").read_text())["a"]["deadline"]
_retrying_at_kill = _ev_count(r2, "node.retrying")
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
      "re-grant the fulfilled rung), and that the writer WAS the heal: the deadline "
      "the killed boot persisted rides unchanged and the resumed boot logged no "
      "node.retrying of its own — on the pre-#940 base this leg went green on the "
      "`>= 2` alone only because the 4th spawn's own rung save wrote that 2, and a "
      "rung rewrites the deadline with its drawn delay",
      kept2.get("a", {}).get("attempts", 0) >= 2
      and kept2.get("a", {}).get("deadline") == _deadline_at_kill
      and _ev_count(r2, "node.retrying") == _retrying_at_kill,
      json.dumps({"kept": kept2, "deadline_at_kill": _deadline_at_kill,
                  "retrying": [_retrying_at_kill, _ev_count(r2, "node.retrying")]}))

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

# ---------- est-sy342.128 FU-2 (PR #940's MERGE review): the base a window opens
# with is its OWN anchor, and every later boot must carry it UNCHANGED. The
# review's mutant M5 (a live window re-anchored from the caller's `_win_base`,
# which is this boot's dying spawn number) survived the whole pre-FU-2 file, so
# nothing here held the carry across boots. This is the cap-3 two-kill leg the
# review asked for: kill #1 in rung 1's sleep (the wide det-8 band of
# `retry_backoff: [8.0, 0.2]` — the designed kill, no race), kill #2 the moment
# the second boot's rung-2 respawn appears (the lost-increment seam, held open by
# FAKE_TRANSPORT_HOLD). C1b is the FU-2 claim: the base the FIRST boot stamped is
# what the SECOND boot's save writes, not its own spawn number. C2/C2b are the
# bound the carry exists to protect: the run stops at cap+1 spawns.
r5 = mk("est9c-basecarry",
        [{"id": "a", "type": "agent", "goal": "G", "retry": {"transient": 3}}],
        retry_backoff=[8.0, 0.2])
env5 = dict(runner_env(), FAKE_TRANSPORT_HOLD="1.2")
p5 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-basecarry"],
                      env=env5, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
seam5 = False
for _ in range(10000):
    time.sleep(0.02)
    try:
        _e5 = json.loads((r5 / "retry-window.json").read_text())["a"]
    except (OSError, ValueError, KeyError):
        continue
    if _e5.get("attempts") == 1 and _e5.get("base") == 0 \
            and not (r5 / "logs" / "a.a1.log").exists():
        p5.kill()
        p5.wait(timeout=30)
        seam5 = True
        break
check("C0 kill #1 landed inside rung 1's sleep, after its booking (base 0) and "
      "before its respawn", seam5,
      json.dumps({"win": json.loads((r5 / "retry-window.json").read_text())["a"],
                  "logs": [x.name for x in spawn_logs(r5)]}))

_w5 = json.loads((r5 / "retry-window.json").read_text())
_w5["a"]["deadline"] = time.time() - 5.0      # the leg is about the LEDGER, not the clock
(r5 / "retry-window.json").write_text(json.dumps(_w5))
p5b = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-basecarry"],
                       env=env5, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
seam5b = False
for _ in range(10000):
    time.sleep(0.02)
    if (r5 / "logs" / "a.a2.log").exists():   # rung 2's save precedes its respawn
        p5b.kill()
        p5b.wait(timeout=30)
        seam5b = True
        break
check("C0b kill #2 landed at the lost-increment seam (the second boot's rung-2 "
      "respawn in flight, its death unbooked)", seam5b,
      [x.name for x in spawn_logs(r5)])
carried5 = json.loads((r5 / "retry-window.json").read_text())["a"]
check("C1b the second boot's save carried the FIRST boot's base (0): `_win_base` is "
      "that boot's own dying spawn (1), and a save that re-anchors on it — review "
      "mutant M5, which the whole pre-FU-2 file let through — moves the window's "
      "anchor a boot later and under-bills one spawn per boot",
      carried5.get("attempts") == 2 and carried5.get("base") == 0,
      json.dumps(carried5))

_w5 = json.loads((r5 / "retry-window.json").read_text())
_w5["a"]["deadline"] = time.time() - 5.0
(r5 / "retry-window.json").write_text(json.dumps(_w5))
time.sleep(2.2)                               # the orphan dies OUTLIVED: no adoption
subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "est9c-basecarry"],
               env=env5, capture_output=True, text=True, timeout=120)
logs5 = [x.name for x in spawn_logs(r5)]
check("C2 the node stopped at cap+1 = 4 spawns: an anchor a later boot re-stamps is "
      "one spawn too cheap for every boot after the first, and the bound is spent on "
      "phantom grants",
      logs5 == ["a.a0.log", "a.a1.log", "a.a2.log", "a.a3.log"], logs5)
final5 = json.loads((r5 / "retry-window.json").read_text())["a"]
check("C2b the window closed at the cap with the anchor still the first boot's 0",
      final5.get("attempts") == 3 and final5.get("base") == 0, json.dumps(final5))

# ---------- est-sy342.143 FU-A (PR #957's MERGE review): the killed-mid-park
# face at the runner level. Boot 1 parks and is SIGKILLed while the park's OWN
# respawn is alive (the child holds SLEEP 5, so the kill window is the child's
# whole life, not a race); the parked respawn's answer therefore never reaches
# the hand-back re-base. The disk state left behind is the review's P1e shape
# ({attempts:1, base:0} beside logs a0..a2 on main; {attempts:1, base:1} with
# the cure, which stamps the park high-water BEFORE each respawn opens its
# log). I1 resumes and I2 redrives over it — the crash -> wait-resume and
# crash -> redrive interleavings of the park path. The goal's LINE 1 is the
# resume preamble's fixed line 1 so the fake's prompt-keyed mode counter sees
# every spawn (first, ladder respawn, parked respawn, next boot) under ONE
# key: transport -> banner -> park -> answer, in order.
_GOAL143 = "## Resume from a dead attempt (machine preamble) SLEEP 5"
_shutil_rmtree = shutil.rmtree
def killpark_run(tag):
    r_ = mk(tag, [{"id": "a", "type": "agent", "goal": _GOAL143,
                  "retry": {"transient": 2}}],
            retry_backoff=[0.3, 0.3], ratelimit_interval=0.35, ratelimit_jitter=0.0)
    _shutil_rmtree(HOME / f"att-{tag}", ignore_errors=True)
    return r_, dict(runner_env(), FAKE_MODE="ratelimit_after_transport",
                    FAKE_RL_FAILS="1", FAKE_ATTEMPT_DIR=str(HOME / f"att-{tag}"))

r6, env6 = killpark_run("est9c-killpark")
p6 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-killpark"],
                      env=env6, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
parked6 = False
t_end6 = time.time() + 90
while time.time() < t_end6:
    if (r6 / "logs" / "a.a2.log").exists():     # the PARK's respawn: log opened, child alive
        os.kill(p6.pid, signal.SIGKILL)
        p6.wait()
        parked6 = True
        break
    time.sleep(0.02)
check("K0 the kill landed mid-park (the park's own respawn a2 was in flight at SIGKILL)",
      parked6, [x.name for x in spawn_logs(r6)])
time.sleep(6.5)                                # the orphan dies OUTLIVED: no adoption
subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "est9c-killpark"],
               env=env6, capture_output=True, text=True, timeout=180)
rec6 = json.loads((r6 / "nodes" / "a.json").read_text())
logs6 = [x.name for x in spawn_logs(r6)]
check("I1 the boot after a killed park RESUMES on its remaining rung instead of "
      "refusing: the parked respawn was never billed, so the node is re-driven to "
      "an answer (spawn a3) and settles done — main heals the un-stamped {1, 0} "
      "entry to 2 and commits `lifetime_cap_spent` without EVER spawning a3",
      rec6.get("status") == "done" and logs6 == ["a.a0.log", "a.a1.log",
                                                 "a.a2.log", "a.a3.log"],
      json.dumps({"status": rec6.get("status"),
                  "error_class": rec6.get("error_class"), "logs": logs6}))
check("I1b the settled answer cleared the window (no healed entry left behind)",
      not (r6 / "retry-window.json").exists(),
      (r6 / "retry-window.json").read_text() if (r6 / "retry-window.json").exists() else "")

# I2 — the same kill through the engine's OWN revival: the `redrive` verb is
# the FAILED-run door and must type-refuse an interrupted one (the death scene
# stands — my stamped entry must not tempt it into a resurrection), and the
# watchdog tick is the crash->redrive face: it zeroes the grant ledger at the
# generation boundary (P40 — the stamped base and the pacer deadline survive
# byte-exact) and respawns a fresh runner. The revived boot must reach its
# answer with NO `lifetime_cap_spent` anywhere: on main the crash state heals
# to a spent cap the moment ANY un-zeroed debt reads it, and a stamp that
# over-bills would refuse the fresh generation's first spawn.
r7, env7 = killpark_run("est9c-killpark-rd")
p7 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "est9c-killpark-rd"],
                      env=env7, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
parked7 = False
t_end7 = time.time() + 90
while time.time() < t_end7:
    if (r7 / "logs" / "a.a2.log").exists():
        os.kill(p7.pid, signal.SIGKILL)
        p7.wait()
        parked7 = True
        break
    time.sleep(0.02)
check("K0b the kill landed mid-park on the revival shape too", parked7,
      [x.name for x in spawn_logs(r7)])
time.sleep(6.5)                                 # the orphan dies OUTLIVED: no adoption
_rd7 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "redrive", "est9c-killpark-rd",
                       "--mode=same-fingerprint-resume"],
                      env=env7, capture_output=True, text=True, timeout=60)
check("K1 the redrive door type-REFUSES the interrupted run (failed-run verb; the "
      "death scene stands — revival rides the watchdog, not a smuggled redrive)",
      _rd7.returncode == 1 and "interrupted" in (_rd7.stdout + _rd7.stderr),
      (_rd7.stdout + _rd7.stderr)[:200])
# The tick bakes its own cron shim and refuses an UNROOTED entrypoint (the same
# fence test_grant_ledger_generation_3qo rides); a hermetic worktree declares
# itself a stable root for the tick only.
_env7t = dict(env7, WF_ARGV_STABLE_ROOTS=str(BUILD))
_wd7 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "tick"],
                      env=_env7t, capture_output=True, text=True, timeout=120)
_reset7 = [x for x in ((r7 / "events.jsonl").read_text().splitlines()
                       if (r7 / "events.jsonl").exists() else [])
           if "grant_ledger_reset" in x]
_end7 = time.time() + 120
rec7 = {}
while time.time() < _end7:
    rec7 = json.loads((r7 / "nodes" / "a.json").read_text()) \
        if (r7 / "nodes" / "a.json").exists() else {}
    if rec7.get("status") in ("done", "failed", "partial", "skipped") \
            and (r7 / "logs" / "a.a3.log").exists():
        break
    time.sleep(0.1)
check("I2 the watchdog revival of a killed park ran its fresh generation: the P40 "
      "boundary zeroed the ONE booked grant, the respawn made its spawn (a3), and "
      "the run settled with NO `lifetime_cap_spent` anywhere (this is the pin of "
      "the crash -> tick-revival interleave of the park path: the revived boot "
      "reads the killed park's disk state through the ledger zeroing, so any "
      "misread of that state surfaces here first as a refusal of the fresh "
      "generation's first spawn — the over-bill counterfactual belongs to the "
      "U14 faces, not to this label). The tick "
      "may exit 1 AFTER its revival work on the cron-shim bake — this harness is a "
      "linked git worktree, which the bake fence calls volatile by construction; "
      "the revival events and the settled record are the claim, and they stand.",
      (len(_reset7) >= 1 and (_wd7.returncode == 0 or "refusing to bake" in _wd7.stderr)
       and (r7 / "logs" / "a.a3.log").exists()
       and rec7.get("status") == "done"
       and "lifetime_cap_spent" not in json.dumps(rec7)),
      json.dumps({"tick_rc": _wd7.returncode, "resets": _reset7[-1:],
                  "rec": {k: rec7.get(k) for k in ("status", "error_class", "refusal")},
                  "tick_out": (_wd7.stdout + _wd7.stderr)[-300:]}))

# ---------- est-sy342.150 FU-A (#963 re-review follow-up): the settle-before-
# restamp branch in `_retry_window_rebase_park` (`eff = _park_pending_base(d, hi)`)
# was unpinned — mutant MH2d (`eff = cur_b`) left this file at 61/0 and the
# review's probe differed from head on no face. The branch is reachable: a
# provisional raise whose revert write failed (FU-B's fail-open face) or whose
# boot-side gate never ran leaves an UNEARNED `park_pending` on disk, and the
# next park's pre-spawn stamp must settle it FIRST (H2: "a re-stamp can never
# compound onto a raise whose respawn never landed"). MH2d starts the new raise
# from the RAISED base, making an unearned raise permanent or compounding it.
# Hand-seeded faces (in-process, deterministic): the raise is unearned while the
# spawn it pre-billed has no log (`hi < spawn`).
r15 = fresh_run("u15-settle-restamp")
(r15 / "logs").mkdir()
for _i15 in (0, 1):
    (r15 / "logs" / f"a.a{_i15}.log").write_text("x")
(r15 / "retry-window.json").write_text(json.dumps({"a": {
    "deadline": time.time() + 60.0, "attempts": 1, "base": 2,
    "park_pending": {"spawn": 2, "base": 1}, "log": []}}))
wf._retry_window_rebase_park(r15, "a", "a", None, imminent=1)
_w15 = json.loads((r15 / "retry-window.json").read_text())["a"]
check("U15 a re-stamp over an UNEARNED raise settles to the fallback base: hi 1 "
      "(a2 never opened its log) with the imminent spawn already inside the "
      "fallback floor leaves {base: 1} and NO marker — the unearned raise "
      "forfeits and nothing re-raises (MH2d: eff = cur_b keeps the stranded "
      "base 2, making the unearned raise permanent)",
      _w15.get("base") == 1 and "park_pending" not in _w15, json.dumps(_w15))

r15b = fresh_run("u15-restamp-raise")
(r15b / "logs").mkdir()
for _i15b in (0, 1, 2):
    (r15b / "logs" / f"a.a{_i15b}.log").write_text("x")
(r15b / "retry-window.json").write_text(json.dumps({"a": {
    "deadline": time.time() + 60.0, "attempts": 1, "base": 2,
    "park_pending": {"spawn": 4, "base": 1}, "log": []}}))
wf._retry_window_rebase_park(r15b, "a", "a", None, imminent=1)
_w15b = json.loads((r15b / "retry-window.json").read_text())["a"]
check("U15b a re-stamp that DOES raise starts the raise from the fallback base: "
      "hi 2 (a4 — and so a3 — unlanded), eff 1, booked max(1, 2-1)=1, nb "
      "max(1, 2+1-1)=2 → {base: 2, park_pending: {spawn: 3, base: 1}} — the new "
      "marker names the CURRENT pre-billed spawn and carries the OLD fallback, "
      "never the raised base (MH2d: eff 2 → booked 1 counts the unearned raise "
      "as ground → nb 3 and marker fallback 2 — the raise compounds)",
      _w15b.get("base") == 2
      and _w15b.get("park_pending") == {"spawn": 3, "base": 1},
      json.dumps(_w15b))

# ---------- est-sy342.161 item 3 (#978 follow-up FU-3): the same
# `eff = _park_pending_base(d, hi)` line also serves the HAND-BACK call
# (imminent=0), which U15/U15b did not pin. The reviewer read this branch
# unprobed ("I did not probe it"); probed before shipping (t/probes/
# probe_u15c.py): the U15 seed at imminent=0 settles to {base: 1} marker-less
# at head, and MH2d keeps base 2 with the marker dropped — an unearned raise
# made permanent. The natural reachable shape is a park respawn refused
# before its log opens (door, seat or budget refusal) followed by the
# hand-back; the pin is at the settled-entry face, so it holds whatever the
# arrival route.
r15c = fresh_run("u15-handback-settle")
(r15c / "logs").mkdir()
for _i15c in (0, 1):
    (r15c / "logs" / f"a.a{_i15c}.log").write_text("x")
(r15c / "retry-window.json").write_text(json.dumps({"a": {
    "deadline": time.time() + 60.0, "attempts": 1, "base": 2,
    "park_pending": {"spawn": 2, "base": 1}, "log": []}}))
wf._retry_window_rebase_park(r15c, "a", "a", None, imminent=0)
_w15c = json.loads((r15c / "retry-window.json").read_text())["a"]
check("U15c (est-sy342.161 FU-3) the HAND-BACK call (imminent=0) settles an "
      "UNEARNED raise on the same eff line: the U15 seed with hi 1 (a2 never "
      "opened its log) gives eff 1, booked 1, nb max(1, 1+0-1)=1 → {base: 1} "
      "and NO marker — the unearned raise forfeits at the hand-back face too "
      "(MH2d: eff = cur_b keeps base 2, marker dropped — the unearned raise "
      "becomes permanent; red under that mutation, shown in the receipt)",
      _w15c.get("base") == 1 and "park_pending" not in _w15c, json.dumps(_w15c))

# ---------- est-sy342.150 FU-B (#963 re-review follow-up): the boot gate is a
# read path that writes, and BOTH writes must fail open (owner law: new
# durable writes fail open). `_window_proven_respawns` persists the durable
# revert of an unearned raise; the heal-save beside it in `_honor_retry_window`
# was already unguarded on main. With the guards an ENOSPC on the revert or an
# EROFS on the heal leaves the disk stale (the marker is inert only while the
# entry reads closed; on a live one the boot's first spawn takes the pre-billed
# number and re-earns the raise, and the next ladder-open save drops the marker
# while keeping that base — bounded at one marker per entry, under-billing at
# most one spawn, the over-grant side; 978.md's bound) while the gate still
# answers; without them the boot
# dies on a disk fault during a read. The raisers replace the WRITE seams at
# the call boundary — the real ENOSPC/EROFS sources (write_text / os.replace)
# surface identically as OSError there.
r16 = fresh_run("u16-revert-enospc")
(r16 / "logs").mkdir()
for _i16 in (0, 1):
    (r16 / "logs" / f"a.a{_i16}.log").write_text("x")
_SEED16 = {"a": {"deadline": time.time() - 5.0, "attempts": 1, "base": 2,
                 "park_pending": {"spawn": 2, "base": 1}, "log": []}}
(r16 / "retry-window.json").write_text(json.dumps(_SEED16))
_orig_revert16 = wf._retry_window_park_revert
def _revert_enospc(*a, **k):
    raise OSError(errno.ENOSPC, "No space left on device")
wf._retry_window_park_revert = _revert_enospc
_blew16 = None
try:
    _gate16 = wf._honor_retry_window(unit_meta(r16), "a", None,
                                     node={"id": "a", "retry": {"transient": 2}})
except OSError as _e16:
    _blew16 = _e16
    _gate16 = "raised"
finally:
    wf._retry_window_park_revert = _orig_revert16
check("U16 (FU-B) an ENOSPC on the durable revert FAILS OPEN: the boot gate "
      "still answers (None — the reverted floor 1-1 bills zero, the cap is not "
      "spent) instead of raising out of the read path, and the disk entry stays "
      "exactly as seeded (raised base + marker on a LIVE ledger, attempts 1: "
      "one pending raise that is NOT inert there — the boot's first spawn takes "
      "the pre-billed number and re-earns the raise, and the next ladder-open "
      "save drops the marker while keeping that base, so it stays bounded at "
      "one marker per entry and under-bills at most one spawn, the over-grant "
      "side, per 978.md). No guard: OSError "
      "escapes _window_proven_respawns and the boot dies",
      _blew16 is None and _gate16 is None
      and json.loads((r16 / "retry-window.json").read_text()) == _SEED16,
      json.dumps({"blew": str(_blew16), "gate": _gate16,
                  "file": json.loads((r16 / "retry-window.json").read_text())}))

r16b = fresh_run("u16-heal-erofs")
(r16b / "logs").mkdir()
for _i16b in (0, 1, 2):
    (r16b / "logs" / f"a.a{_i16b}.log").write_text("x")
(r16b / "retry-window.json").write_text(json.dumps({"a": {
    "deadline": time.time() - 5.0, "attempts": 1, "base": 0, "log": []}}))
_orig_save16 = wf._retry_window_save
def _save_erofs(*a, **k):
    raise OSError(errno.EROFS, "Read-only file system")
wf._retry_window_save = _save_erofs
_blew16b = None
try:
    _gate16b = wf._honor_retry_window(unit_meta(r16b), "a", None,
                                      node={"id": "a", "retry": {"transient": 2}})
except OSError as _e16b:
    _blew16b = _e16b
    _gate16b = "raised"
finally:
    wf._retry_window_save = _orig_save16
check("U16b (FU-B) an EROFS on the heal-save FAILS OPEN: the gate still answers "
      "with the refusal the PROVEN count deserves (logs 0..2 over base 0 prove "
      "2 spawns against cap 2 → the spent entry comes back and the caller "
      "commits the exhausted verdict), while the disk keeps the stale 1 — a "
      "lost heal under-counts for one boot at worst, never crashes it. No "
      "guard: OSError escapes the gate",
      _blew16b is None and isinstance(_gate16b, dict)
      and _gate16b.get("attempts") == 2
      and json.loads((r16b / "retry-window.json").read_text())["a"]["attempts"] == 1,
      json.dumps({"blew": str(_blew16b), "gate": _gate16b,
                  "file": json.loads((r16b / "retry-window.json").read_text())}))

# ---------- est-sy342.150 FU-D (#963 hold FU-1 carried): the COMPOSED chain —
# a park that hand-backs (re-base raises the base), THEN a later boot whose
# first spawn is the est-sy342.122 lost increment and whose first rung is
# again the park. U14g and U14i pin the two hold faces separately; this walks
# them over ONE entry in sequence: the hand-back's raised base must become the
# floor the later heal and the later stamp compute against, so the lost
# increment books exactly one rung and the chain never manufactures an extra
# spawn on either side (over-grant) or strands a billable spawn (over-refusal).
r17, node17 = park_shape("u17-compose", 3, [("ratelimit", 1), ("transport", 2)])
_w17a = json.loads((r17 / "retry-window.json").read_text())["a"]
check("U17a (FU-D) boot 1's park RETURNED: the hand-back left {attempts: 1, "
      "base: 1} — the park's respawn a2 re-based out, the one transient grant "
      "booked, no marker (the composition's starting state at cap 3)",
      _w17a.get("attempts") == 1 and _w17a.get("base") == 1
      and "park_pending" not in _w17a, json.dumps(_w17a))
_w17b = {}
_made17 = []
def spawn17(**kw):
    _n17 = wf._spawn_floor_from_logs(r17, {"id": "a"}, None) + 1
    if len(_made17) == 1:      # the park's own respawn: snapshot the stamped state
        _w17b.update(json.loads((r17 / "retry-window.json").read_text())["a"])
    _made17.append(_n17)
    _alog(r17, None, _n17).write_text("x")
    _c17 = "ratelimit" if len(_made17) == 1 else "transport"
    return {"status": "failed", "error": "boom", "error_class": _c17,
            "raw": BANNER10 if _c17 == "ratelimit" else "conn", "ms": 5,
            "spawn": _n17, "skey": f"a#a{_n17}", "profile_home": None}
_orig_rand17 = wf.random
_oc17 = wf._attempt_api_calls
wf._attempt_api_calls = lambda *a, **k: 0
wf.random = random.Random(0.5)
try:
    _rec17 = wf._drive_retry_ladders(
        unit_meta(r17, ratelimit_interval=0.05, ratelimit_jitter=0.0,
                  retry_backoff=[0.01, 0.01]),
        spawn17, "node", {"node": "a"}, node17)
finally:
    wf._attempt_api_calls, wf.random = _oc17, _orig_rand17
check("U17b (FU-D) boot 2's first spawn (a3) dies on the banner — the LOST "
      "INCREMENT face over the hand-back's raised base: the pre-ladder stamp "
      "sees {attempts: 1, base: 1} beside hi 3 and books against the HEALED "
      "count max(1, 3-1)=2 → nb max(1, 3+1-2)=2 with the marker "
      "{spawn: 4, base: 1} — a3 stays billable under the raised base, it is "
      "not re-based into park currency (the naive booked = cur_a form stamps "
      "base 3 and strands a3, buying boot 2 one extra rung — the H1 face read "
      "through a hand-back-raised base)",
      _w17b.get("base") == 2
      and _w17b.get("park_pending") == {"spawn": 4, "base": 1},
      json.dumps(_w17b))
_w17c = json.loads((r17 / "retry-window.json").read_text())["a"]
check("U17c (FU-D) boot 2's saves rebuild the entry WITHOUT the marker: the "
      "lost increment (a3) is booked by the transient entry's heal (proven "
      "4-2 = 2 over the file's 1 — the rung count in U17d is its witness), the "
      "settled provisional raise is never written back by the rung saves, and "
      "the base holds at 2 — the file closes at {attempts: 3, base: 2} with no "
      "`park_pending`",
      _w17c.get("attempts") == 3 and _w17c.get("base") == 2
      and "park_pending" not in _w17c, json.dumps(_w17c))
check("U17d (FU-D) the composed chain grants EXACTLY the cap: boot 2 made "
      "three spawns (a3 its dying first spawn, a4 the park's respawn, a5 the "
      "one remaining rung), the drive ends `transport_exhausted` with NO "
      "refusal stamp, and the entry closes at {attempts: 3, base: 2} — the "
      "naive-booked or heal-less forms make a 4th spawn here",
      _made17 == [3, 4, 5]
      and _rec17.get("error_class") == "transport_exhausted"
      and _rec17.get("refusal") is None
      and _w17c.get("attempts") == 3 and _w17c.get("base") == 2,
      json.dumps({"made": _made17,
                  "final": {k: _rec17.get(k) for k in
                            ("error_class", "attempts", "refusal")},
                  "entry": _w17c}))
_gate17 = wf._honor_retry_window(unit_meta(r17), "a", None, node=node17)
_rec17e = wf._window_spent_record(node17, _gate17 or {})
check("U17e (FU-D) boot 3 refuses honestly: the floor proves 5-2 = 3 grants "
      "against cap 3 — `lifetime_cap_spent` naming the "
      "3 grants actually made (1, 3, 5 — a1's rung, the lost increment, the "
      "last rung), never the two park respawns the base absorbed",
      isinstance(_gate17, dict)
      and _rec17e.get("refusal") == "lifetime_cap_spent"
      and "3 persisted re-spawn grant(s)" in _rec17e.get("error", ""),
      json.dumps({k: _rec17e.get(k) for k in ("refusal", "attempts", "error")}))

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)