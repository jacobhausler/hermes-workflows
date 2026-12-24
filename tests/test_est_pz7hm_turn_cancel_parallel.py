#!/usr/bin/env python3
"""est-pz7hm: stop must ASK every session, and keep asking after the runner is gone.

Live 2026-12-24 (two managed workers, each inside a terminal command of 12 s):
`session.interrupt` answers only once the tool call in progress has ended, and
the sequential cancel pass spent its whole 12 s budget on the first worker's
answer — the second worker was never asked (`budget_exhausted`) and ran on.
The door's own cancel, called on the plugin host's event loop, failed with
`transport_error:RuntimeError` (`asyncio.run()` inside a running loop) so the
stop asked nobody at all.

This file pins the three repairs:
  A  every session is dialled at the same time, each interrupt is recorded as
     SENT the moment its frame is issued, and all are then polled until idle or
     the bound — 1, 2, 8 and 24 workers with commands of 1, 12 and 120 s (the
     clock is the real one, scaled 10x down: budget 1.2 s stands for the door's
     12 s, a command of 12 s is 0.6 s, of 120 s is 6.0 s).
  B  the same cancel called from INSIDE a running event loop (the plugin host's
     shape) settles instead of raising asyncio.run's RuntimeError.
  C  turns still running when the bound closes are recorded and the two-minute
     watchdog tick keeps asking, fenced to the exact generation the stop saw,
     until the turn is over or 15 minutes pass — one event per result, never a
     dial for a session that was started again or replaced.

Run: cd tests && python3 test_est_pz7hm_turn_cancel_parallel.py
"""
import asyncio
import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("WF_TEST_BUILD") or HERE).resolve()
if ROOT.name == "tests":
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

_SCRATCH = Path(tempfile.mkdtemp(prefix="wf-pz7hm-par-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "home")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "home" / "workflows")
os.environ["WF_TICK_SCHEDULE"] = "every 1m"

import wfcommon  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WN = _load("_pz7hm_wn", ROOT / "wake_native.py")

failures = 0


def check(label, ok, detail=""):
    global failures
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else "  ::  " + str(detail)[:600]))
    failures += not ok


# ---------------------------------------------------------------- scaled clock
#: the door's 12 s / 5 s / 0.25 s, scaled 10x down; a command of D seconds is
#: D / 10 s, so the whole matrix runs in seconds while the SHAPE (a turn ends
#: inside the budget, at the budget, or far past it) is the field's.
BUDGET_S, RPC_S, POLL_S = 1.2, 1.0, 0.02
CASES = [(1, "1 s", 0.05), (1, "12 s", 0.6), (1, "120 s", 6.0),
         (2, "1 s", 0.05), (2, "12 s", 0.6), (2, "120 s", 6.0),
         (8, "1 s", 0.05), (8, "12 s", 0.6), (8, "120 s", 6.0),
         (24, "1 s", 0.05), (24, "12 s", 0.6), (24, "120 s", 6.0)]


class ScaledGateway:
    """A gateway whose N sessions are all working in a LOOP of terminal commands
    of `dur_s` each (the live worker ran `sleep 12; date` again and again). The
    live shape: session.interrupt is ANSWERED only after the command in progress
    ends, and the turn ends with that command; a session whose interrupt was
    never sent keeps starting its next command and NEVER goes idle."""

    def __init__(self, sids, dur_s, gen=1):
        self.t0 = None
        self.dur_s = dur_s
        self.end_at = {}
        self.done = {s: False for s in sids}
        self.gen = {s: gen for s in sids}
        self.sent = {}
        self.calls = []

    def _end(self, sid):
        self.done[sid] = True

    def _cmd_end(self, sid, now):
        """The end of the command sid is in now (the loop starts the next one)."""
        if sid not in self.end_at:
            self.end_at[sid] = (self.t0 or now) + self.dur_s
        while now >= self.end_at[sid] and not self.done[sid]:
            self.end_at[sid] += self.dur_s
        return self.end_at[sid]

    async def rpc(self, method, **kw):
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self.t0 is None:
            self.t0 = now
        sid = kw.get("session_id")
        self.calls.append((method, dict(kw)))
        if method == "session.resume":
            running = not self.done.get(sid, False)
            if running:
                self._cmd_end(sid, now)
            return {"session_id": sid, "stored_session_id": sid,
                    "running": running,
                    "execution_generation": self.gen[sid],
                    "queue_held": False, "pending": []}
        if method == "session.interrupt":
            wait = max(0.0, self._cmd_end(sid, now) - now)
            if sid not in self.sent:
                self.sent[sid] = now
                loop.call_later(wait, self._end, sid)
            tmo = kw.get("_timeout") or 30.0
            await asyncio.sleep(min(wait, tmo))
            if wait > tmo:
                raise TimeoutError("the answer waits for the tool call to end")
            return {"status": "interrupted"}
        if method == "prompt.cancel":
            return {"admission_id": kw.get("admission_id"), "status": "terminal",
                    "outcome": "cancelled"}
        raise AssertionError(f"unexpected rpc {method}")


def entries_for(n):
    return [{"session_id": f"sess-{i}", "title": f"wf:20261224-probe:node{i}#a0",
             "node": f"node{i}"} for i in range(n)]


@contextlib.contextmanager
def dialing(fake):
    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        yield fake
    with patch.object(WN, "discover", lambda home: "fake://endpoint"), \
         patch.object(WN, "_connect", _connect):
        yield


def per_case(n, label, d_s):
    entries = entries_for(n)
    fake = ScaledGateway([e["session_id"] for e in entries], d_s)
    t0 = time.monotonic()
    with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", RPC_S), \
         patch.object(WN, "CANCEL_POLL_S", POLL_S):
        # a plain caller: the runner / watchdog tick shape
        with dialing(fake):
            res = WN.cancel_attempts(entries, _SCRATCH / "home", budget_s=BUDGET_S)
    took = time.monotonic() - t0
    reps = {s["session_id"]: s for s in res["sessions"]}
    tag = f"[{n} workers, command {label}]"
    sent_ok = all(reps[e["session_id"]].get("interrupted_generations") == [1]
                  and e["session_id"] in fake.sent for e in entries)
    check(f"A {tag} every session's interrupt was SENT (recorded at send, not at answer)",
          sent_ok, {k: (v.get("interrupted_generations"), v.get("outcome"),
                        v.get("reason")) for k, v in list(reps.items())[:3]})
    if d_s <= 0.6:
        check(f"A {tag} every turn settled inside the bound",
              all(v.get("outcome") == "settled" for v in reps.values()),
              [v.get("reason") for v in reps.values()][:4])
    else:
        check(f"A {tag} a turn past the bound is unresolved with its interrupt SENT, never settled",
              all(v.get("outcome") != "settled" for v in reps.values())
              and all(v.get("outcome") == "unresolved" for v in reps.values()),
              [v.get("outcome") for v in reps.values()][:4])
    check(f"A {tag} the pass stayed inside its budget", took < BUDGET_S + 3.0, took)
    return res


for _n, _label, _d in CASES:
    per_case(_n, _label, _d)

# =========================== B: the door inside a running event loop ==========
#: The plugin host calls the door on its OWN loop: asyncio.run() there raises
#: RuntimeError("asyncio.run() cannot be called from a running event loop") and
#: the door answered "canonical gateway cancel: 2 unresolved
#: (transport_error:RuntimeError)". The same call must settle in a loop thread.
_box = {}


async def _in_loop():
    fake = ScaledGateway(["sess-loop"], 0.05)
    with dialing(fake):
        return WN.cancel_attempts([{"session_id": "sess-loop", "title": "wf:r:n#a0"}],
                                  _SCRATCH / "home", budget_s=BUDGET_S), fake


with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", RPC_S), patch.object(WN, "CANCEL_POLL_S", POLL_S):
    _res_loop, _fake_loop = asyncio.run(_in_loop())
check("B called inside a running loop, the cancel settles (no transport_error:RuntimeError)",
      _res_loop["sessions"][0].get("outcome") == "settled"
      and "RuntimeError" not in json.dumps(_res_loop)
      and _fake_loop.sent.get("sess-loop") is not None, _res_loop)

# =========================== D: the generation fence ==========================
#: A follow-up pass names the exact generation the stop saw. A session that now
#: runs another generation was started again for something else: stale, no dial.
_fake_f = ScaledGateway(["sess-g"], 5.0, gen=7)
with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", RPC_S), patch.object(WN, "CANCEL_POLL_S", POLL_S), \
     dialing(_fake_f):
    _res_f = WN.cancel_attempts([{"session_id": "sess-g", "title": "wf:r:n#a0",
                                  "generation": 3}], _SCRATCH / "home", budget_s=BUDGET_S)
check("D a fenced pass never interrupts a generation that moved (stale/generation_moved, zero dials)",
      _res_f["sessions"][0].get("outcome") == "stale"
      and _res_f["sessions"][0].get("reason") == "generation_moved"
      and _fake_f.sent == {}, (_res_f, _fake_f.calls))

_fake_f2 = ScaledGateway(["sess-g"], 0.05, gen=3)
with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", RPC_S), patch.object(WN, "CANCEL_POLL_S", POLL_S), \
     dialing(_fake_f2):
    _res_f2 = WN.cancel_attempts([{"session_id": "sess-g", "title": "wf:r:n#a0",
                                   "generation": 3}], _SCRATCH / "home", budget_s=BUDGET_S)
check("D a fenced pass settles the exact generation it named",
      _res_f2["sessions"][0].get("outcome") == "settled"
      and _fake_f2.sent.get("sess-g") is not None, _res_f2)

# =========================== C: follow-up + the watchdog tick =================
_wd_home = _SCRATCH / "tick-home"
os.environ["HERMES_HOME"] = str(_wd_home / "home")
os.environ["WF_RUNS_ROOT"] = str(_wd_home / "runs")
_wd_home.mkdir(parents=True, exist_ok=True)
os.environ["WF_ARGV_STABLE_ROOTS"] = str(_wd_home / "runs")


def _install_fake_cron(store):
    jobs = types.ModuleType("cron.jobs")

    def create_job(prompt, schedule, name=None, repeat=None, deliver=None,
                   origin=None, script=None, no_agent=False, **kw):
        job = {"id": f"fake-{len(store['jobs']) + 1}", "name": name, "prompt": prompt,
               "schedule": schedule, "script": script, "no_agent": no_agent}
        store["jobs"].append(job)
        return dict(job)

    jobs.create_job = create_job
    jobs.list_jobs = lambda include_disabled=False: [dict(j) for j in store["jobs"]]
    jobs.remove_job = lambda jid: (store["jobs"].clear() or True) if any(
        j["id"] == jid for j in store["jobs"]) else False
    pkg = types.ModuleType("cron")
    pkg.jobs = jobs
    sys.modules["cron"] = pkg
    sys.modules["cron.jobs"] = jobs


def _uninstall_cron():
    for k in ("cron", "cron.jobs"):
        sys.modules.pop(k, None)


_cron_store = {"jobs": []}
_install_fake_cron(_cron_store)
import wf_caller_scrub  # noqa: E402
wf_caller_scrub.scrub_caller_identity()
# the shim-baking guard refuses a volatile worktree; this checkout IS the stable root
os.environ["WF_ARGV_STABLE_ROOTS"] = str(ROOT)
_door = _load("_pz7hm_door", ROOT / "__init__.py")
_door._spawn_runner = lambda r: None
import wf_test_isolation  # noqa: E402
wf_test_isolation.install(_door)
_wd = _load("_pz7hm_wd", ROOT / "runner_watchdog.py")
_wd.bind(_door._common)

GRAPH = {"name": "pz7hm-follow", "nodes": [
    {"id": "a", "type": "echo", "output": {"ok": True}}]}
launched = _door.act_run({"graph": GRAPH})
RUN_ID = launched.get("run_id")
RDIR = Path(os.environ["WF_RUNS_ROOT"]) / str(RUN_ID)
with (RDIR / "events.jsonl").open("a") as _f:
    _f.write(json.dumps({"ts": "2026-12-24T07:00:00+00:00", "event": "run.stopped"}) + "\n")

REPORTS = {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
    {"session_id": "sess-a", "title": "wf:r:a#a0", "node": "a", "outcome": "unresolved",
     "reason": "budget_exhausted", "generation_seen": 4, "interrupted_generations": [4]},
    # settled by this pass: never followed
    {"session_id": "sess-b", "title": "wf:r:b#a0", "node": "b", "outcome": "settled",
     "reason": "readback_idle", "generation_seen": 2, "interrupted_generations": [2]},
    # no integer generation observed: no fence, never followed
    {"session_id": "sess-c", "title": "wf:r:c#a0", "node": "c", "outcome": "unresolved",
     "reason": "identity_mismatch"},
]}
doc = wfcommon.record_turn_cancel_follow(RDIR, "runner_exit", REPORTS, home=_wd_home / "home")
check("C only the unresolved, generation-fenced turns are followed",
      isinstance(doc, dict) and [s["session_id"] for s in doc["sessions"]] == ["sess-a"]
      and doc["sessions"][0]["generation"] == 4, doc)
check("C the record carries the 15 minute bound from its first write",
      doc and abs((doc["expires_at"] - doc["created_at"]) - 900.0) < 0.01
      and abs(doc["created_at"] - time.time()) < 5.0, doc)

# a second write never extends the bound, and drops nothing it was handed
_later = wfcommon.record_turn_cancel_follow(
    RDIR, "stop", {"sessions": [{"session_id": "sess-a", "title": "wf:r:a#a0",
                                 "node": "a", "outcome": "unresolved",
                                 "reason": "budget_exhausted", "generation_seen": 4,
                                 "interrupted_generations": [4]}]},
    home=_wd_home / "home")
check("C a re-write keeps the original bound (never extended)",
      _later and _later["expires_at"] == doc["expires_at"]
      and _later["created_at"] == doc["created_at"], _later)

# a later pass that settled the row drops it from the follow-up
_settled_back = wfcommon.record_turn_cancel_follow(
    RDIR, "stop", {"sessions": [{"session_id": "sess-a", "title": "wf:r:a#a0", "node": "a",
                                 "outcome": "settled", "reason": "readback_idle",
                                 "generation_seen": 4, "interrupted_generations": [4]}]},
    home=_wd_home / "home")
check("C a pass that settles a followed row removes it (no stale follow-up)",
      _settled_back is None and wfcommon.turn_cancel_follow(RDIR) is None, _settled_back)
wfcommon.record_turn_cancel_follow(RDIR, "runner_exit", REPORTS, home=_wd_home / "home")

# -- tick 1: the turn is still running -> kept, event, cron armed though no run is active
calls = []


def _wake_unresolved(entries, home, budget_s=None):
    calls.append([dict(e) for e in entries])
    return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
        {"session_id": e["session_id"], "title": e["title"], "node": e.get("node"),
         "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}


_real_cancel = _wd._WAKE.cancel_attempts
_wd._WAKE.cancel_attempts = _wake_unresolved
try:
    res1 = _wd.tick(door=_door)
finally:
    _wd._WAKE.cancel_attempts = _real_cancel
_ev = [json.loads(x) for x in (RDIR / "events.jsonl").read_text().splitlines()
       if '"watchdog.' in x]
check("C the tick asks the followed turn with its EXACT generation fence",
      calls and calls[0][0].get("generation") == 4 and calls[0][0]["session_id"] == "sess-a",
      calls[:1])
check("C one event per result, and the record stays while the turn runs",
      any(e.get("event") == "watchdog.turn_cancel_follow" and e.get("session_id") == "sess-a"
          and e.get("outcome") == "unresolved" for e in _ev)
      and wfcommon.turn_cancel_follow(RDIR) is not None,
      _ev[-3:])
check("C the cron tick stays armed for a pending follow-up with no active run",
      res1.get("active") == 0 and any(j["name"] == "hermes-workflows-tick"
                                      for j in _cron_store["jobs"]), (res1, _cron_store))

# -- tick 2: the turn is over -> dropped, done event, cron torn down
_wd._WAKE.cancel_attempts = lambda entries, home, budget_s=None: {
    "schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
        {"session_id": e["session_id"], "title": e["title"], "outcome": "settled",
         "reason": "readback_idle"} for e in entries]}
try:
    res2 = _wd.tick(door=_door)
finally:
    _wd._WAKE.cancel_attempts = _real_cancel
_ev = [json.loads(x) for x in (RDIR / "events.jsonl").read_text().splitlines()
       if '"watchdog.' in x]
check("C a turn that ended drops the record and the event says so",
      wfcommon.turn_cancel_follow(RDIR) is None
      and any(e.get("event") == "watchdog.turn_cancel_done" for e in _ev), _ev[-3:])
_res2b = _wd.tick(door=_door)   # the next tick sees nothing pending and drains
check("C with nothing pending the next tick tears the cron job down",
      res2.get("active") == 0 and _res2b.get("active") == 0
      and not _res2b.get("turn_cancel_follow") and _cron_store["jobs"] == [],
      (res2.get("turn_cancel_follow"), _res2b, _cron_store))

# -- tick 3: the session was started again (generation moved) -> dropped, never touched again
wdoc = wfcommon.record_turn_cancel_follow(
    RDIR, "runner_exit", REPORTS, home=_wd_home / "home")
_moved = []


def _wake_moved(entries, home, budget_s=None):
    _moved.append([dict(e) for e in entries])
    return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
        {"session_id": e["session_id"], "title": e["title"], "outcome": "stale",
         "reason": "generation_moved"} for e in entries]}


_wd._WAKE.cancel_attempts = _wake_moved
try:
    _wd.tick(door=_door)
    _first = len(_moved)
    _wd.tick(door=_door)
finally:
    _wd._WAKE.cancel_attempts = _real_cancel
check("C a session whose generation moved is dropped after one fenced ask, never dialled again",
      _first == 1 and len(_moved) == 1 and wfcommon.turn_cancel_follow(RDIR) is None,
      (_moved, wfcommon.turn_cancel_follow(RDIR)))

# -- tick 4: past the bound -> expired event, zero dials
wdoc = wfcommon.record_turn_cancel_follow(
    RDIR, "runner_exit", REPORTS, home=_wd_home / "home")
wdoc["created_at"] = time.time() - 1000.0
wdoc["expires_at"] = time.time() - 40.0
wfcommon.save_turn_cancel_follow(RDIR, wdoc)
_exp = []
_wd._WAKE.cancel_attempts = lambda entries, home, budget_s=None: _exp.append(1) or {}
try:
    _wd.tick(door=_door)
finally:
    _wd._WAKE.cancel_attempts = _real_cancel
_ev = [json.loads(x) for x in (RDIR / "events.jsonl").read_text().splitlines()
       if '"watchdog.' in x]
check("C past the 15 minute bound the record expires with an event and zero dials",
      not _exp and wfcommon.turn_cancel_follow(RDIR) is None
      and any(e.get("event") == "watchdog.turn_cancel_expired" for e in _ev),
      (_exp, _ev[-3:]))

# -- the runner's retry order: a session that never got its interrupt is asked first
_order = []


class _WnFake:
    def __init__(self):
        self.n = 0

    def cancel_attempts(self, entries, home, budget_s=None):
        self.n += 1
        out = []
        for i, e in enumerate(entries):
            if self.n == 1:
                # first attempt: sess-two never got an interrupt
                ig = [] if "two" in e["title"] else [1]
                out.append({**e, "outcome": "unresolved", "reason": "budget_exhausted",
                            "generation_seen": 1, "interrupted_generations": ig})
            else:
                out.append({**e, "outcome": "settled", "reason": "readback_idle",
                            "generation_seen": 1, "interrupted_generations": [1]})
        _order.append([e["title"] for e in entries])
        return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": out}


_wf = _load("_pz7hm_wf", ROOT / "wf.py")
_wnfake = _WnFake()
_real_native_wake = _wf._native_wake
_wf._native_wake = lambda: _wnfake
try:
    _rep = _wf._turn_dial_retry({"_run": RDIR}, [
        {"session_id": "sess-one", "title": "wf:r:one#a0"},
        {"session_id": "sess-two", "title": "wf:r:two#a0"}], _wd_home / "home", "runner_exit")
finally:
    _wf._native_wake = _real_native_wake
check("C the next attempt asks first the session that never got its interrupt",
      len(_order) >= 2 and "two" in _order[1][0]
      and all(s.get("outcome") == "settled" for s in (_rep or {}).get("sessions") or []),
      (_order, _rep))

_uninstall_cron()
print("RESULT:", "FAILURES" if failures else "ALL PASS")
sys.exit(1 if failures else 0)
