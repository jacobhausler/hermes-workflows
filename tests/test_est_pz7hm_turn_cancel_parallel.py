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

    def __init__(self, sids, dur_s, gen=1, read_s=0.0):
        self.t0 = None
        self.dur_s = dur_s
        self.read_s = read_s
        self.lane = asyncio.Lock()      # core tui_gateway/ws.py: ONE serial lane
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
        # the client's _timeout bounds the WHOLE call, queueing included
        tmo = kw.pop("_timeout", None) or 30.0
        return await asyncio.wait_for(self._serve(method, kw), tmo)

    async def _serve(self, method, kw):
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self.t0 is None:
            self.t0 = now
        sid = kw.get("session_id")
        self.calls.append((method, dict(kw)))
        if method == "session.resume":
            # ONE read at a time per connection (each read costs read_s); a
            # reader that waits past its _timeout gets TimeoutError, as core's
            # serial lane does when the queue is long.
            async with self.lane:
                if self.read_s:
                    await asyncio.sleep(self.read_s)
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
    #: row_generation is the state.db row's runtime_generation the real callers
    #: (_end_run_turns, the door's custody dial) now pass with every entry.
    return [{"session_id": f"sess-{i}", "title": f"wf:20261224-probe:node{i}#a0",
             "node": f"node{i}", "row_generation": 1} for i in range(n)]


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

# ======================== A2: the serial read lane (core ws.py) ==============
#: core serves session.resume ONE AT A TIME per connection. 24 workers, a read
#: of 0.1 s, a 0.5 s RPC bound: a pass that queues all 24 reads at once times
#: out on the tail of the queue and their pass ENDS before their interrupt is
#: sent. Every interrupt must leave BEFORE any read is queued, and every
#: unresolved worker must be in the follow-up record with a generation.
_ent24 = entries_for(24)
_fake24 = ScaledGateway([e["session_id"] for e in _ent24], 0.6, read_s=0.1)
with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", 0.5), \
     patch.object(WN, "CANCEL_POLL_S", POLL_S):
    with dialing(_fake24):
        _res24 = WN.cancel_attempts(_ent24, _SCRATCH / "home", budget_s=BUDGET_S)
_reps24 = {s["session_id"]: s for s in _res24["sessions"]}
_never24 = [e["session_id"] for e in _ent24 if e["session_id"] not in _fake24.sent]
check("A2 24 workers behind a serial read lane: every session's interrupt was SENT",
      not _never24 and all(_reps24[e["session_id"]].get("interrupted_generations") == [1]
                           for e in _ent24),
      {"never_asked": _never24[:8], "sample": list(_reps24.values())[:2]})
_run24 = _SCRATCH / "workflows" / "serial24"
_run24.mkdir(parents=True, exist_ok=True)
_fol24 = wfcommon.record_turn_cancel_follow(_run24, "stop", _res24, home=_SCRATCH / "home")
_followed24 = {s["session_id"] for s in (_fol24 or {}).get("sessions") or []}
_unres24 = {sid for sid, r in _reps24.items()
            if r.get("outcome") not in ("settled", "revived_settled", "stale")}
check("A2 24 workers: every unresolved session is followed with a generation fence",
      bool(_unres24) and _unres24 <= _followed24
      and all(isinstance(x.get("generation"), int) for x in (_fol24 or {}).get("sessions") or []),
      {"unresolved": len(_unres24), "followed": len(_followed24),
       "missing": sorted(_unres24 - _followed24)[:6]})

# ======================== E: a revived turn [1, 2] ===========================
_rep12 = {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
    {"session_id": "sess-rev", "title": "wf:r:rev#a0", "node": "rev", "outcome": "unresolved",
     "reason": "budget_exhausted", "generation_seen": 1, "interrupted_generations": [1, 2]}]}
_run12 = _SCRATCH / "workflows" / "rev12"
_run12.mkdir(parents=True, exist_ok=True)
_doc12 = wfcommon.record_turn_cancel_follow(_run12, "stop", _rep12, home=_SCRATCH / "home")
check("E a revived turn is followed as its LAST interrupted generation ([1, 2] -> 2)",
      _doc12 and _doc12["sessions"][0]["generation"] == 2, _doc12)

# ======================== F: the state.db generation of an unread session ====
import sqlite3
_home_f = _SCRATCH / "home-f"
_home_f.mkdir(parents=True, exist_ok=True)
_c = sqlite3.connect(str(_home_f / "state.db"))
_c.execute("create table sessions (id text, title text, ended_at real, runtime_generation integer)")
_c.execute("insert into sessions values ('sess-unread', 'wf:r:u#a0', null, 5)")
_c.commit()
_c.close()
_run_f = _SCRATCH / "workflows" / "unread"
_run_f.mkdir(parents=True, exist_ok=True)
_rep_f = {"endpoint": True, "sessions": [
    {"session_id": "sess-unread", "title": "wf:r:u#a0", "node": "u",
     "outcome": "unresolved", "reason": "budget_exhausted"}]}
_doc_f = wfcommon.record_turn_cancel_follow(_run_f, "stop", _rep_f, home=_home_f)
check("F an unread unresolved session is followed with its state.db generation",
      _doc_f and [x["session_id"] for x in _doc_f["sessions"]] == ["sess-unread"]
      and _doc_f["sessions"][0]["generation"] == 5 and not _doc_f.get("unfenceable"), _doc_f)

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

# ======================== G: the gateway refuses the row generation ==========
#: The early interrupt carries the state.db row's runtime_generation and the
#: gateway fences it. stale_generation = our row is not the turn running now:
#: the pass falls back to the snapshot's own generation, as it always did.
class GatewayRPCError(Exception):
    pass


class _StaleGateway(ScaledGateway):
    async def rpc(self, method, **kw):
        if method == "session.interrupt" and kw.get("execution_generation") == 9:
            raise GatewayRPCError("stale_generation")
        return await super().rpc(method, **kw)


_ent_g = [{"session_id": "sess-s", "title": "wf:r:s#a0", "node": "s", "row_generation": 9},
          {"session_id": "sess-o", "title": "wf:r:o#a0", "node": "o", "row_generation": 1}]
_fake_g = _StaleGateway([e["session_id"] for e in _ent_g], 0.05, gen=1)
with patch.object(WN, "CANCEL_RPC_TIMEOUT_S", RPC_S), \
     patch.object(WN, "CANCEL_POLL_S", POLL_S):
    with dialing(_fake_g):
        _res_g = WN.cancel_attempts(_ent_g, _SCRATCH / "home", budget_s=BUDGET_S)
_rg = {x["session_id"]: x for x in _res_g["sessions"]}
check("G a refused row generation (stale_generation) falls back to the snapshot generation and settles",
      _rg["sess-s"].get("outcome") == "settled"
      and _rg["sess-s"].get("interrupted_generations") == [1]
      and _fake_g.sent.get("sess-s") is not None
      and _rg["sess-o"].get("outcome") == "settled", _rg)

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
    # settled by this pass: never followed
    {"session_id": "sess-c", "title": "wf:r:c#a0", "node": "c", "outcome": "settled",
     "reason": "readback_idle", "generation_seen": 2, "interrupted_generations": [2]},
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

# the stop's own report (the writer `stop`/runner exit use): status reads this file
wfcommon.record_turn_cancel(RDIR, "runner_exit", REPORTS)
_st_before = _door.act_status({"run_id": RUN_ID})
check("C while the follow-up is pending, status names the running turn",
      [t.get("session_id") for t in (_st_before.get("turns_running") or [])] == ["sess-a"],
      _st_before.get("turns_running"))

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
# review 690 of #157: status must show the PRESENT truth — the follow-up that
# settled the turn has to reach the persisted report, with no gateway call.
_st_after = _door.act_status({"run_id": RUN_ID})
_tc_after = json.loads((RDIR / "turn_cancel.json").read_text(encoding="utf-8"))
check("C status no longer names the turn the follow-up has settled",
      "turns_running" not in _st_after and wfcommon.turn_cancel_active(RDIR) == [],
      (_st_after.get("turns_running"), wfcommon.turn_cancel_active(RDIR)))
check("C the persisted report carries the settle (outcome + who proved it)",
      any(s.get("session_id") == "sess-a" and s.get("outcome") == "settled"
          and s.get("settled_by") == "follow" and s.get("settled_at")
          for s in _tc_after.get("sessions") or []), _tc_after)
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

# -- tick 5: an unresolved session with no generation ANYWHERE is never dialled,
#    is named in an event once, and turn_cancel_done is never written over it
_evp = RDIR / "events.jsonl"
_doc_u = wfcommon.record_turn_cancel_follow(RDIR, "stop", {"endpoint": True, "sessions": [
    {"session_id": "sess-nofence", "title": "wf:r:nf#a0", "node": "nf",
     "outcome": "unresolved", "reason": "identity_mismatch"}]}, home=_wd_home / "home")
check("C a session that cannot be fenced is kept as unfenceable, never as a followed row",
      _doc_u and _doc_u.get("sessions") == []
      and [x["session_id"] for x in _doc_u.get("unfenceable") or []] == ["sess-nofence"], _doc_u)
_dones_before = sum(1 for x in _evp.read_text().splitlines() if '"watchdog.turn_cancel_done"' in x)
_dials5 = []
_wd._WAKE.cancel_attempts = lambda entries, home, budget_s=None: _dials5.append(1) or {
    "endpoint": True, "sessions": []}
try:
    _wd.tick(door=_door)
    _wd.tick(door=_door)
finally:
    _wd._WAKE.cancel_attempts = _real_cancel
_ev = [json.loads(x) for x in _evp.read_text().splitlines() if '"watchdog.' in x]
_named5 = [e for e in _ev if e.get("event") == "watchdog.turn_cancel_unfollowed"
           and e.get("session_id") == "sess-nofence"]
check("C it is named once in watchdog.turn_cancel_unfollowed, zero dials, no done event over it",
      not _dials5 and len(_named5) == 1
      and sum(1 for x in _evp.read_text().splitlines()
              if '"watchdog.turn_cancel_done"' in x) == _dones_before
      and wfcommon.turn_cancel_follow(RDIR) is not None, _ev[-4:])
wfcommon.drop_turn_cancel_follow(RDIR)

# ================= H: an amend mid-follow-pass is not a death (est-cs51w) =====
# tick() read run_state once, then _follow_turn_cancels() dialled sessions
# (budget-bound) and dead_runner_candidate() judged the OLD reading. An amend
# that boots a runner meanwhile was seen as a death: grant ledger reset,
# respawn and a runner.reaped wake naming the NEW pid. The judgment must use a
# fresh read with its own lock probe; the wake names the first reading's pid.
import subprocess  # noqa: E402

_cs_runs = _wd_home / "runs-cs51w"
_cs_runs.mkdir(parents=True, exist_ok=True)
_saved_runs_root = os.environ.get("WF_RUNS_ROOT")
os.environ["WF_RUNS_ROOT"] = str(_cs_runs)
_spawns_cs = []
_real_door_spawn_cs = _door._spawn_runner
_door._spawn_runner = lambda r: _spawns_cs.append(Path(r))

_HOLDER_SRC = """
import fcntl, os, sys
from pathlib import Path
run = Path(sys.argv[1])
lock = (run / 'runner.lock').open('a+b')
fcntl.flock(lock, fcntl.LOCK_EX)
(run / 'wf.pid').write_text(str(os.getpid()))
print('live', flush=True)
sys.stdin.readline()
"""


def _cs_follow_doc(run_dir, sid):
    return wfcommon.record_turn_cancel_follow(
        run_dir, "stop", {"endpoint": True, "sessions": [
            {"session_id": sid, "title": f"wf:r:{sid}#a0", "node": sid,
             "outcome": "unresolved", "reason": "budget_exhausted",
             "generation_seen": 1, "interrupted_generations": [1]}]},
        home=_wd_home / "home")


def _cs_rows(run_dir, name):
    p = Path(run_dir) / name
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


try:
    # -- leg 1: the amend starts a runner DURING the follow pass -------------
    _la1 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-amend"}})
    RA = _cs_runs / str(_la1["run_id"])
    (RA / "wf.pid").write_text("99999901")      # the dead runner the census sees
    _cs_follow_doc(RA, "sess-cs1")
    del _spawns_cs[:]                            # the launch above is not a respawn
    _cs1 = {}

    def _amend_during_follow(entries, home, budget_s=None):
        child = subprocess.Popen([sys.executable, "-c", _HOLDER_SRC, str(RA)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        _cs1["child"] = child
        if child.stdout.readline().strip() != "live":
            raise AssertionError("the amended runner failed to take the lock")
        _cs1["pid"] = int((RA / "wf.pid").read_text())
        return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"], "node": e.get("node"),
             "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}

    _wd._WAKE.cancel_attempts = _amend_during_follow
    try:
        res_h1 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
        if "child" in _cs1:
            _cs1["child"].stdin.write("release\n")
            _cs1["child"].stdin.flush()
            _cs1["child"].wait(timeout=10)
    _ev1 = _cs_rows(RA, "events.jsonl")
    _wake1 = _cs_rows(RA, "wake.jsonl")
    check("H1 the follow pass ran, then a live newcomer was judged live: no respawn, no wake, no grant reset",
          _cs1.get("pid") and _cs1["pid"] != 99999901
          and str(_la1["run_id"]) not in (res_h1.get("revived") or [])
          and not _spawns_cs and not _wake1
          and not any(e.get("event") == "watchdog.grant_ledger_reset" for e in _ev1)
          and any(e.get("event") == "watchdog.turn_cancel_follow" for e in _ev1),
          {"revived": res_h1.get("revived"), "spawns": [str(x) for x in _spawns_cs],
           "wake": _wake1[-2:], "cs1": _cs1.get("pid")})

    # -- leg 2: a real corpse woken after the pass names the FIRST pid --------
    with (RA / "events.jsonl").open("a") as _f:
        _f.write(json.dumps({"ts": "2026-12-31T14:00:00+00:00", "event": "run.stopped"}) + "\n")
    wfcommon.drop_turn_cancel_follow(RA)
    _la2 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-pid"}})
    RB = _cs_runs / str(_la2["run_id"])
    (RB / "wf.pid").write_text("99999902")
    _cs_follow_doc(RB, "sess-cs2")
    del _spawns_cs[:]

    def _new_pid_during_follow(entries, home, budget_s=None):
        (RB / "wf.pid").write_text("99999903")
        return {"endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"], "node": e.get("node"),
             "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}

    _wd._WAKE.cancel_attempts = _new_pid_during_follow
    try:
        res_h2 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
    _wake2 = [w for w in _cs_rows(RB, "wake.jsonl") if w.get("event") == "runner.reaped"]
    _tid = f"{_la2['run_id']}|runner.reaped|99999902"
    check("H2 the revived run's wake names the first reading's pid, not the newcomer",
          str(_la2["run_id"]) in (res_h2.get("revived") or [])
          and any(w.get("id") == _tid and "pid 99999902" in (w.get("text") or "")
                  and "99999903" not in (w.get("text") or "") for w in _wake2),
          {"revived": res_h2.get("revived"), "wake": _wake2[-1:]})

    # -- H3..H7: cure of review 1477 (est-cs51w cure): one valid state per run --
    # The first two legs quiet RB (the H2 run) so its pending follow-up cannot
    # dial or respawn during the legs below.
    wfcommon.drop_turn_cancel_follow(RB)
    with (RB / "events.jsonl").open("a") as _f:
        _f.write(json.dumps({"ts": "2026-12-31T14:05:00+00:00", "event": "run.stopped"}) + "\n")

    def _cs_unresolved(entries):
        return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": [
            {"session_id": e["session_id"], "title": e["title"], "node": e.get("node"),
             "outcome": "unresolved", "reason": "budget_exhausted"} for e in entries]}

    # -- H3: a KEYED run directory vanishes mid-pass (quarantine shape) --------
    _lk_vanish = "lk-cs51w-vanish"
    _la3 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-vanish"},
                          "lane_key": _lk_vanish})
    RC = _cs_runs / str(_la3["run_id"])
    (RC / "wf.pid").write_text("99999904")
    _cs_follow_doc(RC, "sess-cs3")
    del _spawns_cs[:]
    _cs3 = {}

    def _vanish_during_follow(entries, home, budget_s=None):
        _cs3["to"] = _wd_home / ("quarantine-" + RC.name)   # outside the census root
        RC.rename(_cs3["to"])
        return _cs_unresolved(entries)

    _wd._WAKE.cancel_attempts = _vanish_during_follow
    try:
        res_h3 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
    _lane3 = _door._lane_paths(_lk_vanish)[0]
    check("H3 a keyed run directory that vanishes mid-pass: the tick returns and its orphaned lane is pruned",
          isinstance(res_h3, dict) and _cs3.get("to") is not None
          and str(_la3["run_id"]) not in (res_h3.get("revived") or [])
          and not _spawns_cs and not _lane3.exists(),
          {"lane_exists": _lane3.exists(), "res": res_h3})

    # -- H4: an unreadable graph in an EXISTING keyed directory (keep lane) ----
    _lk_nograph = "lk-cs51w-nograph"
    _la4 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-nograph"},
                          "lane_key": _lk_nograph})
    RD = _cs_runs / str(_la4["run_id"])
    (RD / "wf.pid").write_text("99999905")
    _cs_follow_doc(RD, "sess-cs4")
    del _spawns_cs[:]

    def _corrupt_during_follow(entries, home, budget_s=None):
        (RD / "graph.json").write_text("{not json")
        return _cs_unresolved(entries)

    _wd._WAKE.cancel_attempts = _corrupt_during_follow
    try:
        res_h4 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
    _lane4 = _door._lane_paths(_lk_nograph)[0]
    check("H4 an unreadable graph in an existing directory: the tick returns (no crash), no revival, the lane is kept",
          isinstance(res_h4, dict)
          and str(_la4["run_id"]) not in (res_h4.get("revived") or [])
          and not _spawns_cs and _lane4.exists(),
          {"lane_exists": _lane4.exists(), "res": res_h4})
    wfcommon.drop_turn_cancel_follow(RD)

    # -- H5 (d): a run that becomes a live TERMINAL holder during the pass keeps
    #    its lane: the map carries the fresh state, not the pre-follow reading.
    _lk_live = "lk-cs51w-live-terminal"
    _la5 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-liveterm"},
                          "lane_key": _lk_live})
    RE = _cs_runs / str(_la5["run_id"])
    with (RE / "events.jsonl").open("a") as _f:
        _f.write(json.dumps({"ts": "2026-12-31T14:10:00+00:00", "event": "run.stopped"}) + "\n")
    _cs_follow_doc(RE, "sess-cs5")
    del _spawns_cs[:]
    _cs5 = {}

    def _holder_during_follow(entries, home, budget_s=None):
        child = subprocess.Popen([sys.executable, "-c", _HOLDER_SRC, str(RE)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        _cs5["child"] = child
        if child.stdout.readline().strip() != "live":
            raise AssertionError("the terminal holder failed to take the lock")
        return _cs_unresolved(entries)

    _wd._WAKE.cancel_attempts = _holder_during_follow
    try:
        res_h5 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
        if "child" in _cs5:
            _cs5["child"].stdin.write("release\n")
            _cs5["child"].stdin.flush()
            _cs5["child"].wait(timeout=10)
    _lane5 = _door._lane_paths(_lk_live)[0]
    check("H5 a run that becomes a live terminal holder during the pass keeps its lane (fresh map state)",
          isinstance(res_h5, dict) and _cs5.get("child") is not None
          and _lane5.exists() and not _spawns_cs,
          {"lane_exists": _lane5.exists(), "res": res_h5})
    wfcommon.drop_turn_cancel_follow(RE)

    # -- H6 (d): a run that COMPLETES (dead terminal) during the pass drops its
    #    lane: the fresh map state, not the pre-follow reading, is what prunes.
    _lk_done = "lk-cs51w-completed"
    _la6 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-completed"},
                          "lane_key": _lk_done})
    RF = _cs_runs / str(_la6["run_id"])
    (RF / "wf.pid").write_text("99999906")
    _cs_follow_doc(RF, "sess-cs6")
    del _spawns_cs[:]

    def _stop_during_follow(entries, home, budget_s=None):
        with (RF / "events.jsonl").open("a") as _f:
            _f.write(json.dumps({"ts": "2026-12-31T14:20:00+00:00", "event": "run.stopped"}) + "\n")
        return _cs_unresolved(entries)

    _wd._WAKE.cancel_attempts = _stop_during_follow
    try:
        res_h6 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
    _lane6 = _door._lane_paths(_lk_done)[0]
    check("H6 a run that completes (dead terminal) during the pass has its lane pruned (fresh map state)",
          isinstance(res_h6, dict) and not _lane6.exists()
          and str(_la6["run_id"]) not in (res_h6.get("revived") or []),
          {"lane_exists": _lane6.exists(), "res": res_h6})
    wfcommon.drop_turn_cancel_follow(RF)   # H7 dials RG alone: no other pending follow doc

    # -- H7: the fallback stays: no pid at the FIRST read and a dead pid appears
    #    during the follow pass -> the wake names the later pid (not a first-read claim).
    _la7 = _door.act_run({"graph": {**GRAPH, "name": "cs51w-pidfallback"}})
    RG = _cs_runs / str(_la7["run_id"])
    _cs_follow_doc(RG, "sess-cs7")
    _cs7_pre = (RG / "wf.pid").exists()     # no first-read pid, by construction
    del _spawns_cs[:]

    def _pid_appears_during_follow(entries, home, budget_s=None):
        (RG / "wf.pid").write_text("99999907")
        return _cs_unresolved(entries)

    _wd._WAKE.cancel_attempts = _pid_appears_during_follow
    try:
        res_h7 = _wd.tick(door=_door)
    finally:
        _wd._WAKE.cancel_attempts = _real_cancel
    _wake7 = [w for w in _cs_rows(RG, "wake.jsonl") if w.get("event") == "runner.reaped"]
    _tid7 = f"{_la7['run_id']}|runner.reaped|99999907"
    check("H7 no pid at the first read + a dead pid appearing during the pass -> the wake names that pid (fallback kept)",
          not _cs7_pre
          and str(_la7["run_id"]) in (res_h7.get("revived") or [])
          and any(w.get("id") == _tid7 and "pid 99999907" in (w.get("text") or "")
                  for w in _wake7),
          {"revived": res_h7.get("revived"), "wake": _wake7[-1:]})
    wfcommon.drop_turn_cancel_follow(RG)
    with (RG / "events.jsonl").open("a") as _f:
        _f.write(json.dumps({"ts": "2026-12-31T14:25:00+00:00", "event": "run.stopped"}) + "\n")

    # -- I (review 1477 follow-up, est-54f4y): the post-heal read keeps the
    #    same one-valid-state guard as the post-follow read. A run whose
    #    directory vanishes between the heal and that read must not store None
    #    (which crashes _prune_lanes) and must not be respawned on a stale
    #    pre-heal reading: the tick returns.
    _lk_heal = "lk-est54f4y-postheal"
    _la8 = _door.act_run({"graph": {**GRAPH, "name": "est54f4y-postheal"},
                          "lane_key": _lk_heal})
    RH = _cs_runs / str(_la8["run_id"])
    (RH / "wf.pid").write_text("99999908")
    del _spawns_cs[:]
    _real_run_state_i = _door.run_state
    _real_heal_i = _wd._COMMON.heal_wedged_runner_lock
    _heal_i = {"calls": 0}

    def _postheal_vanish(r, telemetry=True, lock_state=None, **kw):
        if Path(r).name == RH.name:
            _heal_i["calls"] += 1
            if _heal_i["calls"] == 1:
                return {"run_id": RH.name, "status": "pending", "runner_live": False,
                        "runner_lock": "wedged", "runner_lock_detail": {}}
            _heal_i["moved"] = _wd_home / ("quarantine-" + RH.name)
            RH.rename(_heal_i["moved"])
            return None
        return _real_run_state_i(r, telemetry=telemetry, lock_state=lock_state, **kw)

    def _postheal_heal(r, *a, **kw):
        if Path(r).name == RH.name:
            return {"ok": True, "reason": "healed"}
        return _real_heal_i(r, *a, **kw)

    _door.run_state = _postheal_vanish
    _wd._COMMON.heal_wedged_runner_lock = _postheal_heal
    try:
        res_i = _wd.tick(door=_door)
    finally:
        _door.run_state = _real_run_state_i
        _wd._COMMON.heal_wedged_runner_lock = _real_heal_i
    _lane_i = _door._lane_paths(_lk_heal)[0]
    check("I a run whose dir vanishes between the heal and the post-heal read: the tick returns, no respawn, orphaned lane pruned",
          isinstance(res_i, dict) and _heal_i.get("calls") == 2
          and _heal_i.get("moved") is not None
          and str(_la8["run_id"]) not in (res_i.get("revived") or [])
          and not _spawns_cs and not _lane_i.exists(),
          {"calls": _heal_i.get("calls"), "lane_exists": _lane_i.exists(),
           "revived": res_i.get("revived"), "res": res_i})

    # -- J (review 1492 follow-up, est-uiymb): the VALID-heal positive path.
    #    Pair I with a run whose wedged lock really heals: a real flock held on
    #    runner.lock, a simulated empty kernel-lock ledger and a dead admission
    #    lease. The real heal strands the old inode; the post-heal read returns
    #    a valid interrupted/free state, so the tick must request exactly ONE
    #    revival. An always-skip guard that passes leg I fails here.
    import fcntl  # noqa: E402
    _lk_heal_ok = "lk-estuiymb-valid-heal"
    _la9 = _door.act_run({"graph": {**GRAPH, "name": "estuiymb-valid-heal"},
                          "lane_key": _lk_heal_ok})
    RJ = _cs_runs / str(_la9["run_id"])
    (RJ / "wf.pid").write_text("99999909")
    (RJ / "runner.lease").write_text(json.dumps(
        {"pid": 99999909, "boottime": 0, "at": time.time() - 3600.0}))
    _held_fd = (RJ / "runner.lock").open("a+b")
    fcntl.flock(_held_fd.fileno(), fcntl.LOCK_EX)
    del _spawns_cs[:]
    _real_proc_locks_j = _door._common._proc_locks_index
    _door._common._proc_locks_index = lambda: {}
    try:
        res_j = _wd.tick(door=_door)
    finally:
        _door._common._proc_locks_index = _real_proc_locks_j
        try:
            fcntl.flock(_held_fd.fileno(), fcntl.LOCK_UN)
        finally:
            _held_fd.close()
    _stranded_j = [p for p in RJ.iterdir()
                   if p.name.startswith("runner.lock.stranded-")]
    _evj = _cs_rows(RJ, "events.jsonl")
    check("J a valid heal (real flock, empty ledger, dead lease): the post-heal read is kept and the tick requests one revival",
          isinstance(res_j, dict) and _stranded_j
          and any(e.get("event") == "run.lock_healed" for e in _evj)
          and str(_la9["run_id"]) in (res_j.get("revived") or [])
          and len(_spawns_cs) == 1 and _spawns_cs[0] == RJ,
          {"revived": res_j.get("revived"),
           "spawns": [str(x) for x in _spawns_cs],
           "stranded": [p.name for p in _stranded_j], "res": res_j})

finally:
    _door._spawn_runner = _real_door_spawn_cs
    if _saved_runs_root is None:
        os.environ.pop("WF_RUNS_ROOT", None)
    else:
        os.environ["WF_RUNS_ROOT"] = _saved_runs_root

_uninstall_cron()
print("RESULT:", "FAILURES" if failures else "ALL PASS")
sys.exit(1 if failures else 0)
