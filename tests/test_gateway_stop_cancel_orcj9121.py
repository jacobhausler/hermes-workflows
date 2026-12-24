"""est-orcj9.121: bounded, truthful canonical gateway cancellation on stop/kill.

A child CLI process that disappears is NOT a stopped gateway TURN: every child
session lives in the gateway, which keeps running its turn without the CLI that
opened it (field shape 2026-12-08: CLI died, gateway turn ran on past stop).
`action=stop` and `action=kill` therefore dial the canonical control path —
`session.interrupt` with the exact session_id read from gateway authority
(state.db, ONE open row under the SPAWNED title) and the exact
execution_generation read from the gateway's own `session.resume` snapshot —
explicitly cancel the queued admissions the snapshot observed (hold_queue is a
temporary shield: the repro revived on a queued automation prompt), and re-read
under ONE total bounded budget. The reply reports what actually settled, went
stale, revived, or remained unresolved; it makes no claim about future arrivals.

Custody is captured at the stop/kill seam (before the marker can let a runner
finalize the record) and rides PROCESS-PROVEN liveness: the canonical session
is RESOLVED AND PINNED at that snapshot from the ONE open state.db row under
the title the live child actually carries — a same-title replacement opened
inside the handoff window is a different session and is left alone (custody
changed: refused, never dialled). A CLI that exited and was reaped leaves
LAUNCH EVIDENCE only (stamped pid + argv title): the launch proves a process
existed, not which session owns the turn, and main carries no durable
attempt-to-canonical-session-ID link, so those lanes keep the OS handoff,
report the gateway turn UNRESOLVED and dial zero RPCs (HOLD 7524578894).
Refusal is absolute: absent or ambiguous rows, a
pre-Popen launch marker (proves no process), a recycled or rebuilt title, or
an unloadable wake module dial NOTHING (a detached native rollback guardian's
session and an unrelated sibling turn are never touched). Cancel accounting
reads BOTH receipt fields (the installed gateway's cancelled receipt is the
pair status "terminal" + outcome "cancelled"; "cancelled" is not a status);
settled requires affirmative readback (running explicitly false, pending
explicitly present), never drops refused/unverified cancel evidence, and
post-action reads are readback only — they never cancel and never expand the
pre-interrupt admission snapshot that revival attribution is measured against.
The OS-side kill
(runner killpg + orphan sweep), the marker/event ordering and the run_child
watch loop are unchanged; this pass only adds the gateway half.

Every row runs the REAL door and the REAL wake transport against a scripted
fake gateway: only `_connect`/`discover` are patched, so the dial sequence, the
generation fence, the re-read loop and the total budget are the shipped code.
No real control calls are ever made (the sandboxed HERMES_HOME has no gateway;
rows that could dial assert the fake's call log instead).

Run: cd tests && python3 test_gateway_stop_cancel_orcj9121.py
"""
import asyncio
import contextlib
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE)
ROOT = BUILD.parent
os.environ["HERMES_HOME"] = str(BUILD / "home-orcj9121")
os.environ["WF_RUNS_ROOT"] = str(BUILD / "home-orcj9121" / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(BUILD / "fake")
os.environ["HERMES_SPAWN_OWN_GROUP"] = "0"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("hw121", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso
_iso.install(door)
import wfcommon

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond

HOME121 = Path(os.environ["HERMES_HOME"])
if HOME121.exists():
    shutil.rmtree(HOME121)
HOME121.mkdir(parents=True)
DB = HOME121 / "state.db"

NODE = lambda i, **kw: dict({"id": i, "type": "agent", "goal": "x"}, **kw)
CHILDREN = []

#: Today's no-child stop reply, byte-pinned by section M. A lane that proves no
#: process (a pre-Popen marker) must return EXACTLY these bytes: the verb dials
#: nothing and adds no explanation — the reply the changelog's pre-Popen wording
#: must match (est-sy342.89 item 2).
NO_CHILD = {"ok": True, "note": "stop durable; the live-runner consume is expected but NOT "
            "observed inside the handoff window: verify at the next status read; if the run "
            "stalls, re-drive by resubmitting the stop once the run reads interrupted"}

def stub_child(title):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", title])
    CHILDREN.append(p)
    return p.pid

def seed_session(title, sid, gen=1, ended=None):
    c = sqlite3.connect(str(DB))
    try:
        c.execute("create table if not exists sessions (id text primary key, title text, "
                  "started_at text default '2099-12-08T00:00:00', ended_at text, "
                  "runtime_generation integer)")
        c.execute("insert or replace into sessions (id, title, ended_at, runtime_generation) "
                  "values (?,?,?,?)", (sid, title, ended, gen))
        c.commit()
    finally:
        c.close()

def close_session(sid):
    c = sqlite3.connect(str(DB))
    try:
        c.execute("update sessions set ended_at='2099-12-08T00:00:00' where id=?", (sid,))
        c.commit()
    finally:
        c.close()

def wipe_sessions():
    c = sqlite3.connect(str(DB))
    c.execute("create table if not exists sessions (id text primary key, title text, "
              "started_at text default '2099-12-08T00:00:00', ended_at text, "
              "runtime_generation integer)")
    c.execute("delete from sessions")
    c.commit()
    c.close()

def rec(rid, g, nid, title, attempt=0, status="running", pid=None, spawned=None):
    byid = {n["id"]: n for n in g["nodes"]}
    out = {"status": status, "skey": f"wf:{rid}:{nid}", "attempt": attempt,
           "spawn_cmd": ["fake", "--continue", spawned or title],
           "efp": wfcommon.efp(byid, byid[nid]), "fp_rule_version": wfcommon.FP_RULE_VERSION}
    if pid is not None:
        out["pid"] = pid
    return out

def make_run(name, recs):
    """A run whose runner the test replaces with the alive-patch; node records
    are stamped by hand against live stub children."""
    nodes = [NODE("a"), NODE("b", after=["a"]), NODE("c")]
    with patch.object(door, "_spawn_runner", lambda *a, **k: None):
        res = door.act_run({"graph": {"name": name, "nodes": nodes}})
    rid = res["run_id"]
    r = HOME121 / "workflows" / rid
    (r / "events.jsonl").write_text(
        json.dumps({"ts": "2026-12-08T00:00:00+00:00", "event": "run.started"}) + "\n")
    graph = json.loads((r / "graph.json").read_text())
    for nid, stamp in recs.items():
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(stamp(rid, graph)))
    return rid, r

_real_alive = door.runner_alive
def with_alive(seq, hook=None):
    setattr(door, "runner_alive", fake_alive(tuple(seq), hook=hook))
def fake_alive(seq, hook=None):
    state = {"i": 0}
    def f(_r):
        i = state["i"]; state["i"] += 1
        if hook: hook(i)
        return seq[i] if i < len(seq) else seq[-1]
    return f
def restore_alive():
    setattr(door, "runner_alive", _real_alive)
RESPAWN = []
door._respawn_runner = lambda r: RESPAWN.append(Path(r).name)


# ---- the scripted fake gateway (runs the REAL wake transport against it) ----
class GatewayRPCError(Exception):
    pass

def snap(sid, running, gen, pending=(), held=False):
    return {"session_id": sid, "stored_session_id": sid, "running": running,
            "execution_generation": gen, "queue_held": held, "pending": list(pending)}
def adm(aid, status, gen=None):
    d = {"admission_id": aid, "status": status}
    if gen is not None:
        d["execution_generation"] = gen
    return d

def cancel_receipt(aid, status, outcome=None, sid="sess-b", gen=None, seq=4, epoch=17):
    """The EXACT prompt.cancel wire shape the installed gateway returns, read
    (never written) from /opt/hermes: dataclasses.asdict of
    gateway/session_contract.py::AdmissionReceipt (lines 52-59) as serialized
    by gateway/session_authority.py::_receipt (522-527), typed
    AdmissionStatus in tui_gateway/contracts/canonical.py (33-43): status in
    {queued, started, unknown, terminal}, outcome a free string. The SQLite
    cancellation transaction (gateway/session_authority.py::AdmissionAuthority.
    _commit_cancel, 1091-1103, persistence/authority/admissions.py::cancel)
    commits a real cancel as the pair status="terminal" AND outcome="cancelled"
    — the status string "cancelled" never exists on this wire. A cancelled
    receipt must therefore be accounted from BOTH fields."""
    return {"admission_id": aid, "ref": {"profile_id": "default", "session_id": sid},
            "sequence": seq, "status": status, "outcome": outcome,
            "authority_epoch": epoch, "execution_generation": gen}

class FakeGateway:
    """Scripted rpc: pops scripted dicts (raise Exceptions propagate, callables
    compute), then repeats `tail` forever. Records (method, kwargs, probe) —
    the ATTEMPTED call is logged BEFORE dispatch: an exhausted script must not
    hide a spurious call (HOLD 7522212882: the log-after-dispatch order kept
    the dial-after-refusal mutant alive)."""
    def __init__(self, script, tail=None, probe=None):
        self.script, self.tail, self.probe = list(script), tail, probe
        self.calls = []
    async def rpc(self, method, **kw):
        self.calls.append((method, dict(kw), self.probe() if self.probe else None))
        item = self.script.pop(0) if self.script else self.tail
        if item is None:
            raise AssertionError(f"fake gateway script exhausted at {method}")
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(method, kw)
        return item

WN = door._wake_native()
check("wake_native exposes the cancel transport (cancel_attempts)",
      WN is not None and hasattr(WN, "cancel_attempts"), repr(WN))

@contextlib.contextmanager
def dialing(fake):
    """Route the real wake transport through the scripted fake; no socket, no
    real gateway is ever dialed."""
    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        yield fake
    with patch.object(WN, "discover", lambda home: "fake://endpoint"), \
         patch.object(WN, "_connect", _connect):
        yield

def sids(fake):
    return [kw.get("session_id") for _m, kw, _p in fake.calls]

def methods(fake):
    return [m for m, _kw, _p in fake.calls]


@contextlib.contextmanager
def dialing_slow(fake, discover_s, connect_s):
    """dialing() with real wall time on the pre-RPC legs: discovery and the
    transport's connect each sleep inside the dial (est-sy342.89 item 1 — the
    whole-verb witness pays those costs, not just the RPC budget)."""
    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        time.sleep(connect_s)     # rides BEFORE the cancel deadline arms
        yield fake

    def _discover(home):
        time.sleep(discover_s)    # rides BEFORE the event loop even starts
        return "fake://endpoint"
    with patch.object(WN, "discover", _discover), \
         patch.object(WN, "_connect", _connect):
        yield


@contextlib.contextmanager
def dialing_hang(fake, discover_s, connect_s):
    """dialing_slow() with the connect cost paid ASYNC (est-sy342.105 item 1).

    A blocking `time.sleep` (dialing_slow) cannot witness the verb's outer
    backstop: the loop never regains control, so the dial ends when the sleep
    ends no matter whether `asyncio.wait_for(_pass, budget_s + 1.0)` exists.
    Here the hung connect awaits on the loop and is cancellable, so the ONLY
    thing that can end the verb is that backstop — delete it and the dial rides
    the whole hang and dials."""
    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        await asyncio.sleep(connect_s)   # past budget_s + 1, cancellable
        yield fake

    def _discover(home):
        time.sleep(discover_s)
        return "fake://endpoint"
    with patch.object(WN, "discover", _discover), \
         patch.object(WN, "_connect", _connect):
        yield


class DiscoveryRecorder:
    """Stands in for `hermes_cli.gateway_runtime.discover_gateway_endpoint` and
    keeps the kwargs the shipped `WN.discover` actually handed it, so the finite
    discovery timeout is an observable rather than a line of code
    (est-sy342.105 item 1)."""
    def __init__(self, endpoint="fake://endpoint"):
        self.calls = []
        self.endpoint = endpoint
    def __call__(self, home, **kw):
        self.calls.append((home, dict(kw)))
        return types.SimpleNamespace(state="ready", endpoint=self.endpoint,
                                     reason_code="")

_discover_rec = DiscoveryRecorder()


@contextlib.contextmanager
def stub_gateway_runtime(recorder):
    """Run the REAL `WN.discover` against a stub `hermes_cli.gateway_runtime`
    (fresh module objects, restored on exit — no attribute is written onto a
    package another row may hold)."""
    _rt = types.ModuleType("hermes_cli.gateway_runtime")
    setattr(_rt, "discover_gateway_endpoint", recorder)
    _pkg = types.ModuleType("hermes_cli")
    _pkg.__path__ = []
    setattr(_pkg, "gateway_runtime", _rt)
    with patch.dict(sys.modules, {"hermes_cli": _pkg,
                                  "hermes_cli.gateway_runtime": _rt}):
        yield


# ================= A: clean stop — interrupt, queue drain, readback ============
with_alive((True,))  # runner alive the whole grace: mode "live", marker present
try:
    rid, r = make_run("gsa", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                    pid=stub_child(f"wf:{i}:b#a0"))})
    wipe_sessions(); seed_session(f"wf:{rid}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 5, [adm("A5", "started"), adm("Q6", "queued")]),
                        {"status": "interrupted"},
                        cancel_receipt("Q6", "terminal", "cancelled"),
                        snap("sess-b", False, 5, held=True)],
                       probe=lambda: {"stop_request": (r / "stop.request").exists()})
    with dialing(fake):
        out = door.act_stop({"run_id": rid})
finally:
    restore_alive()
note = json.dumps(out)
check("A stop reply reports the canonical pass", "canonical gateway cancel" in note, note)
check("A interrupt carries the snapshot's exact generation + hold_queue",
      methods(fake) == ["session.resume", "session.interrupt", "prompt.cancel", "session.resume"]
      and fake.calls[1][1].get("execution_generation") == 5
      and fake.calls[1][1].get("hold_queue") is True, fake.calls)
check("A every session.resume asks for the snapshot only, with no key a stock core refuses",
      all(kw.get("omit_messages") is True and set(kw) == {"session_id", "omit_messages", "_timeout"}
          for m, kw, _p in fake.calls if m == "session.resume"),
      [kw for m, kw, _p in fake.calls if m == "session.resume"])
check("A every rpc rides a bounded per-call timeout",
      all(isinstance(kw.get("_timeout"), float) and 0 < kw["_timeout"] <= 5.0 + 1e-9
          for _m, kw, _p in fake.calls), [(c[1].get("_timeout")) for c in fake.calls])
check("A the observed queued admission is explicitly cancelled",
      any(m == "prompt.cancel" and kw.get("admission_id") == "Q6" for m, kw, _p in fake.calls),
      fake.calls)
check("A settled is reported only from the idle readback",
      "settled" in note and "temporary shield" in note, note)
check("A the cancelled-admission count is pinned exactly (not suppressible)",
      "1 observed queued admission(s) cancelled" in note, note)
check("A the stop marker is written before the control RPC (audit order)",
      fake.calls and fake.calls[0][2]["stop_request"] is True, fake.calls[:1])
check("A the stop verb stays ok and keeps its handoff wording",
      out.get("ok") is True and "stop durable" in note, note)

# ============== B: consumed boundary — custody was captured at the seam =======
def _consume(i, r=r):
    if i == 1:
        # what the runner's boundary does: consumes the marker, finalizes the record
        (r / "stop.request").unlink()
        g = json.loads((r / "graph.json").read_text())
        (r / "nodes" / "b.json").write_text(json.dumps(rec(rid, g, "b", f"wf:{rid}:b#a0",
                                                           status="done")))
with_alive((True, False, False, False, False, False, False, False, False, False),
           hook=_consume)
try:
    fake = FakeGateway([snap("sess-b", True, 6, []), {"status": "interrupted"},
                        snap("sess-b", False, 6)],
                       probe=lambda: {"stop_request": (r / "stop.request").exists(),
                                      "rec_status": json.loads((r / "nodes" / "b.json").read_text()).get("status")})
    with dialing(fake):
        out = door.act_stop({"run_id": rid})
finally:
    restore_alive()
note = json.dumps(out)
check("B dialled from custody captured BEFORE the runner finalized the record",
      sids(fake) == ["sess-b"] * len(fake.calls) and len(fake.calls) >= 2, fake.calls)
check("B the boundary consumption is still reported past-tense", "stop committed" in note, note)
check("B at dial time the marker is gone and the record is terminal (no re-read)",
      fake.calls and fake.calls[0][2]["stop_request"] is False
      and fake.calls[0][2]["rec_status"] == "done", fake.calls[:1])
check("B settled reported", "settled" in note, note)

# ============ C: the field shape — runner died, CLI dead, turn live ===========
rid2, r2 = make_run("gsc", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid2}:b#a0", "sess-b")
with_alive((False,))
RESPAWN.clear()
try:
    fake = FakeGateway([snap("sess-b", True, 2, [adm("Q4", "queued")]),
                        {"status": "interrupted"},
                        cancel_receipt("Q4", "terminal", "cancelled"),
                        snap("sess-b", False, 2)],
                       probe=lambda: {"stop_request": (r2 / "stop.request").exists()})
    with dialing(fake):
        out = door.act_stop({"run_id": rid2})
finally:
    restore_alive()
check("C stop still dials when only the durable marker + records remain (respawn path)",
      RESPAWN == [rid2] and sids(fake) == ["sess-b"] * 4 and "settled" in json.dumps(out),
      (RESPAWN, methods(fake)))

# ============ D: lane kill — one lane dialled, guardian and sibling left alone
rid3, r3 = make_run("gsd", {"a": lambda i, g: rec(i, g, "a", f"wf:{i}:a#a0",
                                                  pid=stub_child(f"wf:{i}:a#a0")),
                            "b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions()
seed_session(f"wf:{rid3}:b#a0", "sess-b")
seed_session(f"wf:{rid3}:a#a0", "sess-a")
seed_session("guardian:rollback-native", "sess-guardian")   # detached native session
seed_session("chat:main", "sess-seat")                       # the operator's own seat turn
fake = FakeGateway([snap("sess-b", True, 4, [adm("A4", "started")]), {"status": "interrupted"},
                    snap("sess-b", False, 4)],
                   probe=lambda: {"kill_marker": (r3 / "kill" / "b.json").exists()})
with_alive((True,))
try:
    with dialing(fake):
        out = door.act_kill({"run_id": rid3, "node": "b"})
finally:
    restore_alive()
note = json.dumps(out)
check("D lane kill dials ONLY the killed lane's session",
      sids(fake) == ["sess-b"] * len(fake.calls) and len(fake.calls) >= 2, fake.calls)
check("D the sibling lane, the guardian and the seat turn are never dialled",
      "sess-a" not in sids(fake) and "sess-guardian" not in sids(fake)
      and "sess-seat" not in sids(fake), sids(fake))
check("D the kill marker is written before the control RPC (audit order)",
      fake.calls and fake.calls[0][2]["kill_marker"] is True, fake.calls[:1])
check("D the kill note keeps its wording and reports the settle",
      "lane kill recorded" in note and "settled" in note, note)

# ================= E: refusal — never guess, never dial unrelated ==============
rid4, r4 = make_run("gse", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
fake = FakeGateway([])
wipe_sessions()
with_alive((True,))
try:
    with dialing(fake):
        out_norow = door.act_stop({"run_id": rid4})
    seed_session(f"wf:{rid4}:b#a0", "sess-x1")
    seed_session(f"wf:{rid4}:b#a0", "sess-x2")   # ambiguous: two open rows under one title
    with dialing(fake):
        out_amb = door.act_stop({"run_id": rid4})
finally:
    restore_alive()
check("E zero open rows refuses the dial (nothing guessed)",
      fake.calls == [] and "never dialled" in json.dumps(out_norow), (fake.calls, out_norow))
check("E two open rows refuse the dial (ambiguous custody)",
      fake.calls == [] and "never dialled" in json.dumps(out_amb)
      and "ambiguous" in json.dumps(out_amb).lower(), (fake.calls, out_amb))

# F: a closed row (ended_at set) is not open custody either
wipe_sessions(); seed_session(f"wf:{rid4}:b#a0", "sess-x", ended="2026-12-08T00:00:00")
fake = FakeGateway([])
with_alive((True,))
try:
    with dialing(fake):
        out_closed = door.act_stop({"run_id": rid4})
finally:
    restore_alive()
check("F an ended session row refuses the dial",
      fake.calls == [] and "never dialled" in json.dumps(out_closed), (fake.calls, out_closed))

# G: a pre-Popen launch marker proves NO process: nothing to cancel, no claim
rid5, r5 = make_run("gsg", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b", status="running")})
wipe_sessions(); seed_session(f"wf:{rid5}:b#a0", "sess-b")
fake = FakeGateway([])
with_alive((True,))
try:
    with dialing(fake):
        out5 = door.act_stop({"run_id": rid5})
finally:
    restore_alive()
check("G a pre-Popen marker dials nothing and adds no cancel claim",
      fake.calls == [] and "canonical gateway cancel" not in json.dumps(out5), (fake.calls, out5))
check("G the pre-Popen reply is byte-identical to the no-child reply (est-sy342.89 item 2)",
      out5 == NO_CHILD, out5)

#: est-sy342.89 item 2 (doc side): the 874 entry's pre-Popen wording must
#: match the reply these pins just proved — the byte-identical no-child note,
#: no dial and no added explanation — and must never lump that lane into the
#: refusal list whose replies DO explain ("dial nothing and say so"). B1
#: (HOLD 7541252917): the v2.5.1 fold (#904) deleted the fragment, so the pin
#: reads changelog.d/874.md when it exists and the ONE folded ## 2.5.1
#: CHANGELOG.md bullet otherwise — it fails only on the wording of whichever
#: source it read, so no future fold can lose the correction silently.
#: est-sy342.105 item 3 closes the residue of that design: reading ONLY the
#: fragment left a correct fragment beside an old-wording folded bullet green
#: (D6), reachable whenever a fragment is re-added after a fold. The claim is
#: now applied to EVERY 874 source that exists. Pre-fold the fragment is the
#: only source (the fold is what writes the bullet), so the legs still cannot
#: false-red a pending fragment; post-fold the bullet is; a re-add means both.
_FRAG874 = ROOT / "changelog.d" / "874.md"

def _folded_874_norm():
    # The ## 2.5.1 bullet this fragment was folded into: title line through the
    # blank line closing the entry, whitespace-normalised like the fragment.
    _in_251, _cap = False, None
    for _ln in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        if _ln.startswith("## "):
            if _cap is not None:
                break
            _in_251 = _ln.startswith("## 2.5.1")
        elif _cap is None:
            if _in_251 and _ln.startswith("- fix(door): stop/kill stop the canonical"):
                _cap = [_ln]
        elif _ln.strip() == "" or _ln.startswith("- "):
            break
        else:
            _cap.append(_ln)
    return " ".join(" ".join(_cap).split()) if _cap else ""

def _docs874_claim(_norm):
    return (_norm != ""
            and "no dial and no added explanation" in _norm
            and "or a pre-Popen marker dial nothing and say so" not in _norm
            and "a pre-Popen marker still proves no process and dials nothing" not in _norm)

_DOCS874 = []
if _FRAG874.exists():
    _DOCS874.append(("changelog.d/874.md",
                     " ".join(_FRAG874.read_text(encoding="utf-8").split())))
_folded = _folded_874_norm()
if _folded:
    _DOCS874.append(("CHANGELOG.md ## 2.5.1 stop/kill entry", _folded))
check("DOCS 874 pre-Popen wording matches the byte-identical no-child reply in every source that exists (est-sy342.89 item 2, est-sy342.105 item 3)",
      bool(_DOCS874) and all(_docs874_claim(_t) for _s, _t in _DOCS874),
      [(s, _docs874_claim(t)) for s, t in _DOCS874]
      or "no 874 source: changelog.d/874.md absent and no ## 2.5.1 stop/kill bullet matched")

# H: a recycled attempt counter must not steer the dial — the LAUNCHED title rules
rid6, r6 = make_run("gsh", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0", attempt=5,
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions()
seed_session(f"wf:{rid6}:b#a0", "sess-launch")   # the title the process actually carries
seed_session(f"wf:{rid6}:b#a5", "sess-recycled")  # what attempt-based guessing would name
fake = FakeGateway([snap("sess-launch", True, 1, []), {"status": "interrupted"},
                    snap("sess-launch", False, 1)])
with_alive((True,))
try:
    with dialing(fake):
        door.act_kill({"run_id": rid6, "node": "b"})
finally:
    restore_alive()
check("H the dial follows the launched title, never a re-derived recycled one",
      set(sids(fake)) == {"sess-launch"} and "sess-recycled" not in sids(fake), sids(fake))

# ====================== I: stale generation — report, do not touch ============
rid7, r7 = make_run("gsi", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid7}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 7, [adm("Q9", "queued")]),
                    GatewayRPCError("stale_generation")])
with_alive((True,))
try:
    with dialing(fake):
        out7 = door.act_stop({"run_id": rid7})
finally:
    restore_alive()
check("I stale_generation stops the pass at the fence (no cancel, no re-read)",
      methods(fake) == ["session.resume", "session.interrupt"], methods(fake))
check("I stale is reported as stale, not as settled",
      "stale-generation" in json.dumps(out7) and " settled" not in json.dumps(out7),
      json.dumps(out7))

# ============ J: revival — attributable re-interrupt vs unknown custody ======
rid8, r8 = make_run("gsj", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid8}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 7, [adm("A7", "started"), adm("Q9", "queued")]),
                    {"status": "interrupted"},
                    cancel_receipt("Q9", "started", gen=7),   # claimed before the cancel
                    snap("sess-b", True, 8, [adm("Q9", "started", gen=8)]),
                    {"status": "interrupted"},
                    snap("sess-b", False, 8)])
with_alive((True,))
try:
    with dialing(fake):
        out8 = door.act_stop({"run_id": rid8})
finally:
    restore_alive()
check("J a revival on an OBSERVED admission is independently attributable and re-interrupted",
      methods(fake).count("session.interrupt") == 2
      and fake.calls[4][1].get("execution_generation") == 8, methods(fake))
check("J the revived settle is reported as revived then settled",
      "revived" in json.dumps(out8).lower() and "settled" in json.dumps(out8), json.dumps(out8))
check("J a claim-raced 'started' receipt is not tallied as cancelled",
      "observed queued admission(s) cancelled" not in json.dumps(out8), json.dumps(out8))

fake = FakeGateway([snap("sess-b", True, 7, [adm("A7", "started")]),
                    {"status": "interrupted"},
                    snap("sess-b", True, 9, [adm("X9", "started", gen=9)]),
                    "UNREACHABLE"])
with_alive((True,))
try:
    with dialing(fake):
        out9 = door.act_stop({"run_id": rid8})
finally:
    restore_alive()
check("J a later generation NOT attributable to this attempt is reported unresolved",
      methods(fake) == ["session.resume", "session.interrupt", "session.resume"]
      and "revival_unattributed" in json.dumps(out9) and "settled" not in json.dumps(out9),
      (methods(fake), json.dumps(out9)))

# ===================== K: one total budget, never a false claim ===============
rid9, r9 = make_run("gsk", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                  pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid9}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 3, []), {"status": "interrupted"}],
                   tail=snap("sess-b", True, 3, []))   # never settles under the fake
with_alive((True,))
try:
    with patch.object(door, "GATEWAY_CANCEL_BUDGET_S", 0.5):
        t0 = time.monotonic()
        with dialing(fake):
            out10 = door.act_stop({"run_id": rid9})
        took = time.monotonic() - t0
finally:
    restore_alive()
check("K budget exhaustion reports unresolved, never settled",
      "budget_exhausted" in json.dumps(out10) and "settled" not in json.dumps(out10)
      and "stale" not in json.dumps(out10), json.dumps(out10))
check("K the pass respects the total wall budget", took < 3.0, took)

# ================== L: no endpoint / missing transport = honest ===============
fake = FakeGateway([])
wipe_sessions(); seed_session(f"wf:{rid9}:b#a0", "sess-b")
with_alive((True,))
try:
    with patch.object(WN, "discover", lambda home: None):
        out11 = door.act_stop({"run_id": rid9})
    with patch.object(door, "_wake_native", lambda: None):
        out12 = door.act_stop({"run_id": rid9})
finally:
    restore_alive()
check("L a gateway that cannot be discovered is an honest NOT-cancelled",
      "NOT cancelled" in json.dumps(out11) and "settled" not in json.dumps(out11),
      json.dumps(out11))
check("L a missing wake module refuses the dial, stop stays durable",
      "never dialled" in json.dumps(out12) and out12.get("ok") is True, json.dumps(out12))

# ================= M: no children -> the reply is exactly today's =============
rid10, r10 = make_run("gsm", {})
with_alive((True,))
try:
    out13 = door.act_stop({"run_id": rid10})
finally:
    restore_alive()
check("M a run without verified live children returns today's reply byte-identical",
      out13 == NO_CHILD, out13)

# ====== N: the reaped CLI is LAUNCH EVIDENCE, not session custody ==============
# Blocker 1 (HOLD comment 7524578894): the stamped pid + argv title prove the
# launch reached Popen; they do NOT identify the canonical session. main
# carries no durable attempt-to-canonical-session-ID link (write_spawn_record
# stores no gateway session id), so once the CLI exited and was reaped the
# verbs keep the OS handoff, report the gateway turn UNRESOLVED and dial ZERO
# RPCs — even with an open row sitting under the launched title BEFORE the
# call: a same-title replacement would otherwise be interrupted in the
# original's place. The record here is written by the UNCHANGED runner's own
# write_spawn_record, not a hand-built dict.
import wf as _runner  # the runner module (root is on sys.path)

rid11, r11 = make_run("gsn", {})
_g11 = json.loads((r11 / "graph.json").read_text())
_byid11 = {n["id"]: n for n in _g11["nodes"]}
title_n = f"wf:{rid11}:b#a0"
_pn = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", title_n])
_pn.kill(); _pn.wait()                     # exited AND reaped: no live-PID evidence left
_runner.write_spawn_record(r11, _byid11["b"], _byid11, None, 0,
                           ["fake", "--continue", title_n],
                           r11 / "logs" / "b.0.log", _pn.pid, f"wf:{rid11}:b")
wipe_sessions(); seed_session(title_n, "sess-repl-n")   # replacement open BEFORE the verb
# The transcript below is COMPLETE for the replacement session (resume, interrupt
# ack, the Q2 cancel receipt, the idle readback with Q2 terminal): if a code
# shape ever dialled this same-title row, the pass would run to a truthful
# `settled` — not die on an exhausted script and land on an unresolved
# (transport_error) note that the unresolved-note pin cannot tell apart from the
# custody refusal (est-sy342.89 item 3). The zero-attempted-RPC pin stays.
fake = FakeGateway([snap("sess-repl-n", True, 3, [adm("Q2", "queued")]),
                    {"status": "interrupted"},
                    cancel_receipt("Q2", "terminal", "cancelled"),
                    snap("sess-repl-n", False, 3, [adm("Q2", "terminal")])],
                   probe=lambda: {"stop_request": (r11 / "stop.request").exists()})
with_alive((True,))
try:
    with dialing(fake):
        out14 = door.act_stop({"run_id": rid11})
finally:
    restore_alive()
note = json.dumps(out14)
check("N stop dials NOTHING for a reaped CLI, even with a same-title open row",
      fake.calls == [] and "sess-repl-n" not in sids(fake), fake.calls)
check("N the reaped-CLI unresolved note is the custody refusal, never a transport fault "
      "(est-sy342.89 item 3: with the complete transcript above, a code shape that dialled "
      "the replacement reports settled here — a transport-fault wording also fails this pin)",
      out14.get("ok") is True and "stop durable" in note and "settled" not in note
      and "gateway turn(s) unresolved" in note
      and "launch evidence, not session custody" in note
      and "transport" not in note, note)
fake = FakeGateway([snap("sess-repl-n", True, 4, []), {"status": "interrupted"},
                    snap("sess-repl-n", False, 4)],
                   probe=lambda: {"kill_marker": (r11 / "kill" / "b.json").exists()})
with_alive((True,))
try:
    with dialing(fake):
        out15 = door.act_kill({"run_id": rid11, "node": "b"})
finally:
    restore_alive()
note = json.dumps(out15)
check("N lane kill dials NOTHING for a reaped CLI", fake.calls == [], fake.calls)
check("N the reaped-CLI lane kill keeps its wording and reports unresolved",
      "lane kill recorded" in note and "unresolved" in note and "settled" not in note
      and (r11 / "kill" / "b.json").exists(), note)
# The pre-Popen launch marker still proves NO process: nothing was ever
# launched, so there is no turn to call unresolved and no claim to add.
rid_g2, _r_g2 = make_run("gsg2", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b", status="running")})
wipe_sessions(); seed_session(f"wf:{rid_g2}:b#a0", "sess-g2")
fake = FakeGateway([])
with_alive((True,))
try:
    with dialing(fake):
        out16 = door.act_stop({"run_id": rid_g2})
finally:
    restore_alive()
check("N a dead-CLI custody law keeps the pre-Popen refusal: no pid stamp, no dial, no claim",
      fake.calls == [] and "canonical gateway cancel" not in json.dumps(out16)
      and "unresolved" not in json.dumps(out16), (fake.calls, out16))

# ====== O: the session is PINNED at the custody snapshot, not at dial time =========
# Blocker 2 (HOLD comment 7522212882): after the marker the original row closed and
# another session opened under the SAME title. A title lookup at dial time would
# interrupt the replacement and never touch the original. The pinned custody must
# refuse on the custody change instead.
rid12, r12 = make_run("gso", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                    pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid12}:b#a0", "sess-orig")
def _replace(i, r=r12, t=f"wf:{rid12}:b#a0"):
    if i == 0:   # inside the handoff window: original closes, a replacement opens
        close_session("sess-orig")
        seed_session(t, "sess-repl", gen=9)
with_alive((False,), hook=_replace)
fake = FakeGateway([snap("sess-repl", True, 9, []), {"status": "interrupted"},
                    snap("sess-repl", False, 9)])
try:
    with dialing(fake):
        out17 = door.act_stop({"run_id": rid12})
finally:
    restore_alive()
note = json.dumps(out17)
check("O a same-title replacement after the marker is never interrupted (zero RPCs attempted)",
      fake.calls == [] and "sess-repl" not in sids(fake), (methods(fake), sids(fake)))
check("O the custody change is refused as an unverified canonical turn, not a settle",
      "custody changed" in note and "settled" not in note and "never dialled" in note, note)

# ========== P: the receipt and the drained queue, not the RPC's ok ==========
# Blocker 3 (HOLD 7522212882): the canonical handler returns the CURRENT
# admission receipt (already-terminal and claim-race cases included), and a
# successful RPC is not a cancelled admission. Idle is not queue drain: a
# settled verdict must account for the receipt AND the post-action pending
# state under the same deadline; refusal, missing evidence and budget
# exhaustion never become success.
rid13, r13 = make_run("gsp", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                    pid=stub_child(f"wf:{i}:b#a0"))})
for _tag, _rcpt, _must, _must_not in (
        ("cancelled", cancel_receipt("Q6", "terminal", "cancelled"),
         ["1 observed queued admission(s) cancelled", "settled"], ["already terminal"]),
        ("terminal", cancel_receipt("Q6", "terminal"),
         ["1 observed queued admission(s) already terminal (not cancelled)"],
         ["admission(s) cancelled"]),
        ("completed", cancel_receipt("Q6", "terminal", "completed"),
         ["1 observed queued admission(s) already terminal (not cancelled)"],
         ["admission(s) cancelled"]),
        ("missing-status", {"admission_id": "Q6"},
         [], ["observed queued admission(s) cancelled", "already terminal"])):
    wipe_sessions(); seed_session(f"wf:{rid13}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 5, [adm("Q6", "queued")]),
                        {"status": "interrupted"}, _rcpt,
                        snap("sess-b", False, 5, [adm("Q6", "terminal")])])
    with_alive((True,))
    try:
        with dialing(fake):
            outp = door.act_stop({"run_id": rid13})
    finally:
        restore_alive()
    note = json.dumps(outp)
    check(f"P1 {_tag} receipt: read as what it says, never tallied as cancelled",
          all(m in note for m in _must) and all(x not in note for x in _must_not), note)

rid14, r14 = make_run("gsp2", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                     pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions(); seed_session(f"wf:{rid14}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 5, [adm("Q6", "queued")]),
                    {"status": "interrupted"},
                    GatewayRPCError("permission_denied"),
                    snap("sess-b", False, 5, [adm("Q6", "queued")])])
with_alive((True,))
try:
    with dialing(fake):
        outq = door.act_kill({"run_id": rid14, "node": "b"})
finally:
    restore_alive()
note = json.dumps(outq)
check("P2 a refused cancel that leaves the observed admission queued never reports settled",
      "settled" not in note and "queue_not_drained" in note and "lane kill recorded" in note,
      (methods(fake), note))

# ============ Q: settled requires AFFIRMATIVE authority evidence ==================
# HOLD 7524578894 blocker 3: an ABSENT running/pending field read as idle/empty
# and was reported settled. Settled requires running explicitly false AND
# pending explicitly present; an absent field is unresolved.
rid15, r15 = make_run("gsq", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                    pid=stub_child(f"wf:{i}:b#a0"))})
for _tag, _final in (
        ("absent-running", {"session_id": "sess-b", "stored_session_id": "sess-b",
                            "execution_generation": 5, "queue_held": True, "pending": []}),
        ("absent-pending", {"session_id": "sess-b", "stored_session_id": "sess-b",
                            "running": False, "execution_generation": 5,
                            "queue_held": True})):
    wipe_sessions(); seed_session(f"wf:{rid15}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 5, []), {"status": "interrupted"}, _final])
    with_alive((True,))
    try:
        with dialing(fake):
            outq1 = door.act_stop({"run_id": rid15})
    finally:
        restore_alive()
    note = json.dumps(outq1)
    check(f"Q a settle readback with {_tag} is unresolved, never settled",
          "settled" not in note and "settlement_unproven" in note, note)

# ====== R: refused/unverified cancel evidence survives into the reply ==============
# HOLD 7524578894 blocker 3: a cancel_failed (refusal) or cancel_unverified
# (missing status) receipt was dropped once pending read empty — the reply
# said settled over missing evidence.
for _tag, _rcpt, _code in (
        ("refused", GatewayRPCError("permission_denied"), "cancel_failed"),
        ("missing-status", {"admission_id": "Q6"}, "cancel_unverified")):
    wipe_sessions(); seed_session(f"wf:{rid15}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 5, [adm("Q6", "queued")]),
                        {"status": "interrupted"}, _rcpt,
                        snap("sess-b", False, 5, [])])
    with_alive((True,))
    try:
        with dialing(fake):
            outr1 = door.act_stop({"run_id": rid15})
    finally:
        restore_alive()
    note = json.dumps(outr1)
    check(f"R a {_tag} cancel over an affirmative idle/empty readback reports unresolved",
          "settled" not in note and _code in note, note)

# ===== S: an admission first seen AFTER the interrupt is read, never cancelled =====
# HOLD 7524578894 blocker 3: the post-action path sent prompt.cancel for an
# independent prompt first seen after the interrupt. Such an admission is read
# to assess settlement but carries no attempt attribution, so it is never
# cancelled; while it sits queued the queue has not drained and the pass says
# so instead of buying the idle read with someone else's cancel.
wipe_sessions(); seed_session(f"wf:{rid15}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 5, [adm("A5", "started")]),
                    {"status": "interrupted"},
                    snap("sess-b", False, 5, [adm("A5", "terminal"), adm("Q99", "queued")]),
                    cancel_receipt("Q99", "terminal", "cancelled")],
                   tail=snap("sess-b", False, 5, [adm("A5", "terminal")]))
with_alive((True,))
try:
    with dialing(fake):
        outs1 = door.act_stop({"run_id": rid15})
finally:
    restore_alive()
note = json.dumps(outs1)
check("S the post-action read sends no prompt.cancel for an unattributed admission",
      methods(fake) == ["session.resume", "session.interrupt", "session.resume"], methods(fake))
check("S an independently queued admission blocks settle (queue_not_drained)",
      "settled" not in note and "queue_not_drained" in note, note)

# ==== T: post-action reads are READBACK ONLY — they never expand attribution ====
# HOLD 7526403707 item 1 (the reviewer's sequence, forced for BOTH verbs): the
# initial snapshot runs generation 51 with only its started admission; the first
# post-interrupt read STILL shows 51 running and first sees an independent
# queued automation admission; the next read shows that admission started as
# generation 52. An admission first seen on a read taken AFTER the first
# interrupt is not this attempt's work: the pass sends exactly ONE
# session.interrupt (for 51), never re-interrupts 52, and says
# revival_unattributed — never attributable, never settled. Attribution rides
# the pre-interrupt snapshot alone (test J is that positive control).
for _verb, _act in (("stop", lambda i: door.act_stop({"run_id": i})),
                    ("kill", lambda i: door.act_kill({"run_id": i, "node": "b"}))):
    rid16, _r16 = make_run("gst", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                         pid=stub_child(f"wf:{i}:b#a0"))})
    wipe_sessions(); seed_session(f"wf:{rid16}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 51, [adm("A51", "started")]),
                        {"status": "interrupted"},
                        snap("sess-b", True, 51, [adm("A51", "started"), adm("Q52", "queued")]),
                        snap("sess-b", True, 52, [adm("Q52", "started", gen=52)])],
                       tail=snap("sess-b", False, 52, [adm("A51", "terminal"),
                                                       adm("Q52", "terminal")]))
    with_alive((True,))
    try:
        with dialing(fake):
            outt = _act(rid16)
    finally:
        restore_alive()
    note = json.dumps(outt)
    ints = [kw.get("execution_generation") for m, kw, _p in fake.calls
            if m == "session.interrupt"]
    check(f"T {_verb}: an admission first seen after the interrupt buys no second interrupt",
          ints == [51], (methods(fake), ints))
    check(f"T {_verb}: the queued-then-started generation 52 is revival_unattributed, never settled",
          "revival_unattributed" in note and "settled" not in note, note)

# ====== T2: an admission first seen DURING the attributing read expands nothing ===
# est-sy342.89 item 4 (#874 MERGE review 7528481262, FOLLOW-UPS 4): the reviewed
# pass removed BOTH post-action expansions of the trusted admission set, and T
# walks the shape where no re-interrupt ever happens. This is the other shape:
# the pre-interrupt snapshot DOES carry a queued Q52, so the claim-raced revival
# to generation 52 is legitimately attributable and gets its re-interrupt (J's
# control). The SAME read that attributes gen 52 first shows an independent Q53
# sitting queued — exactly the admission a pass with any live trusted-set would
# reach for. Post-action reads are readback only: the interrupt sequence stays
# [51, 52] (a trusted-set expansion would add a third interrupt when Q53 starts
# as generation 53), prompt.cancel rides Q52 alone (a cancel-side expansion
# would dial Q53), and the gen-53 start reports revival_unattributed — never
# settled. T cannot catch the cancel-side expansion (it asserts no
# prompt.cancel identity and never takes the re-interrupt branch); this pins it
# separately.
for _verb, _act in (("stop", lambda i: door.act_stop({"run_id": i})),
                    ("kill", lambda i: door.act_kill({"run_id": i, "node": "b"}))):
    rid17, _r17 = make_run("gst53", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                           pid=stub_child(f"wf:{i}:b#a0"))})
    wipe_sessions(); seed_session(f"wf:{rid17}:b#a0", "sess-b")
    fake = FakeGateway([snap("sess-b", True, 51, [adm("A51", "started"), adm("Q52", "queued")]),
                        {"status": "interrupted"},                       # interrupt(51)
                        cancel_receipt("Q52", "started", gen=51),        # claim race
                        snap("sess-b", True, 52, [adm("Q52", "started", gen=52),
                                                  adm("Q53", "queued")]),  # attributing read
                        {"status": "interrupted"},                       # interrupt(52)
                        snap("sess-b", True, 53, [adm("Q52", "terminal"),
                                                  adm("Q53", "started", gen=53)])],
                       tail=snap("sess-b", True, 53, [adm("Q52", "terminal"),
                                                      adm("Q53", "started", gen=53)]))
    with_alive((True,))
    try:
        with dialing(fake):
            outt2 = _act(rid17)
    finally:
        restore_alive()
    note = json.dumps(outt2)
    ints = [kw.get("execution_generation") for m, kw, _p in fake.calls
            if m == "session.interrupt"]
    cancels = [kw.get("admission_id") for m, kw, _p in fake.calls if m == "prompt.cancel"]
    check(f"T2 {_verb}: the gen-53 start seen beside the attributing read buys no third interrupt",
          ints == [51, 52], (methods(fake), ints))
    check(f"T2 {_verb}: the admission first seen on the attributing read is never cancelled",
          cancels == ["Q52"], (methods(fake), cancels))
    check(f"T2 {_verb}: gen 53 reports revival_unattributed, never settled",
          "revival_unattributed" in note and "settled" not in note, note)

# ===== U: the WHOLE stop verb is deadline-bounded across every cost class at once =
# est-sy342.89 item 1 (#874 MERGE review 7528481262, FOLLOW-UPS 1): A caps each
# per-RPC timeout and K caps the re-read budget, but no witness paid discovery,
# connect, SQLite contention and TWO lanes' RPCs together inside one verb. Here
# the verb costs all of them at once: the custody read waits behind an EXCLUSIVE
# state.db writer, discovery and the transport's connect each sleep inside the
# dial (before the budget even arms), and two process-proven live lanes share
# the one budget the door passes. BOTH lanes are dialled at the same time: a
# never-idle poll of the first lane must not cost the second lane its interrupt
# (live 2026-12-24: the sequential pass spent the whole budget on lane one and
# never asked lane two). Each lane's interrupt carries its own generation.
# Every leg's bound is a pin: a leg that stopped capping its per-call timeout by
# the remaining budget reddens the _timeout pin even while the wall holds, an
# unbounded leg reddens the wall bound, and a first dial that arrived before the
# DB wait + discovery + connect were actually paid reddens the sequence pin.
rid18, _r18 = make_run("gsu", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                     pid=stub_child(f"wf:{i}:b#a0")),
                               "c": lambda i, g: rec(i, g, "c", f"wf:{i}:c#a0",
                                                     pid=stub_child(f"wf:{i}:c#a0"))})
wipe_sessions()
seed_session(f"wf:{rid18}:b#a0", "sess-b", gen=5)
seed_session(f"wf:{rid18}:c#a0", "sess-c", gen=7)
_db_hold = sqlite3.connect(str(DB), isolation_level=None,
                           check_same_thread=False)  # SQLite contention at the seam
_db_hold.execute("begin exclusive")
_db_hold.execute("insert or replace into sessions (id, title, ended_at, runtime_generation) "
                 "values ('lock-holder', 'lock:probe', NULL, 1)")
def _release_db(_h=_db_hold):
    time.sleep(0.30)
    _h.execute("commit")
    _h.close()
_dbt = threading.Thread(target=_release_db, daemon=True)
def _u_tail(method, kw):
    # per-session answers: the fake gateway keeps BOTH sessions running forever
    sid = kw.get("session_id")
    if method == "session.resume":
        return snap(sid, True, 5 if sid == "sess-b" else 7, [])
    return {"status": "interrupted"}

fake = FakeGateway([], tail=_u_tail,
                   probe=lambda: {"stop_request": (_r18 / "stop.request").exists(),
                                  "elapsed_s": time.monotonic() - t0})
with patch.object(door, "GATEWAY_CANCEL_BUDGET_S", 1.0), \
     patch.object(WN, "CANCEL_POLL_S", 0.02):
    t0 = time.monotonic()
    # est-sy342.105 item 2: the release timer is armed AFTER t0, so the whole
    # 0.30 s of SQLite contention is inside the sequence pin's window. Arming it
    # before t0 let the gap between the arming and t0 (thread launch, the
    # FakeGateway and patch.object lines) subtract from the measured elapsed_s:
    # the pin's lower bound is 0.85 against 0.90 s of pre-dial cost, so that gap
    # was the leg's whole margin, and a loaded runner eating 50 ms of thread
    # startup reddened a leg that measures a real cost. After t0 the same gap
    # ADDS to elapsed_s — the lower bound becomes independent of it.
    _dbt.start()
    with_alive((True,))
    try:
        with dialing_slow(fake, 0.30, 0.30):
            out18 = door.act_stop({"run_id": rid18})
        took = time.monotonic() - t0
    finally:
        restore_alive()
        _dbt.join(5)
note = json.dumps(out18)
check("U every dialled rpc caps its timeout by the REMAINING verb budget, not by 5 s",
      fake.calls and all(isinstance(kw.get("_timeout"), float)
                         and 0 < kw["_timeout"] <= 1.0 + 1e-9 for _m, kw, _p in fake.calls),
      [c[1].get("_timeout") for c in fake.calls])
check("U the first dial waited for the contended custody read and the slow pre-RPC legs",
      fake.calls and fake.calls[0][2]["stop_request"] is True
      and fake.calls[0][2]["elapsed_s"] >= 0.85, fake.calls[:1])
check("U both lanes are asked inside the one budget: the second lane gets its own interrupt",
      set(sids(fake)) == {"sess-b", "sess-c"} and
      {(kw.get("session_id"), kw.get("execution_generation")) for m, kw, _p in fake.calls
       if m == "session.interrupt"} == {("sess-b", 5), ("sess-c", 7)}
      and "2 unresolved (budget_exhausted)" in note and "settled" not in note,
      (methods(fake)[:6], note))
check("U the whole verb — DB wait + discovery + connect + budget + outer backstop — stays bounded",
      took < 4.0, took)

# ===== V: the two backstops U cannot see (est-sy342.105 item 1) =====
# U pays connect as a BLOCKING sleep, so its dial only ever stops because the
# sleep ended: with `asyncio.wait_for(_pass, budget_s + 1.0)` deleted around a
# genuinely hung connect, U rides the hang and stays green (measured: U's four
# legs all pass on that mutation), and the verb has no bound left. V1 pays the
# connect ASYNC for _V_HANG_S, far past budget_s + 1, so the backstop is the
# only thing that can end the verb: zero RPCs dialled, budget_exhausted
# reported, and the wall landing at the backstop's own moment. The bound is
# _V_WALL_BOUND = 4.5 s against a nominal ~2.8 (the door pays its 0.75 s
# handoff grace before it dials) and a hang 2x the bound, so a red here means
# the backstop is gone or mis-sized, not that the runner was busy; measured at
# 7-way oversubscription on one core the wall reached 3.2 s. V2 pins the other
# half — the shipped `discover` must hand the gateway's discovery call a FINITE
# timeout, so a dropped kwarg (an unbounded wait inside discovery) reddens a leg
# instead of just moving a line.
_V_BUDGET_S, _V_HANG_S = 1.0, 9.0      # the backstop fires at _V_BUDGET_S + 1.0
_V_WALL_BOUND = 4.5                    # ~1.7 s above the nominal wall; hang is 9.0
rid19, _r19 = make_run("gsv", {"b": lambda i, g: rec(i, g, "b", f"wf:{i}:b#a0",
                                                     pid=stub_child(f"wf:{i}:b#a0"))})
wipe_sessions()
seed_session(f"wf:{rid19}:b#a0", "sess-b")
fake = FakeGateway([snap("sess-b", True, 5, [])],
                   tail=snap("sess-b", True, 5, []),
                   probe=lambda: {"stop_request": (_r19 / "stop.request").exists()})
with patch.object(door, "GATEWAY_CANCEL_BUDGET_S", _V_BUDGET_S), \
     patch.object(WN, "CANCEL_POLL_S", 0.02):
    t0v = time.monotonic()
    with_alive((True,))
    try:
        with dialing_hang(fake, 0.05, _V_HANG_S):
            out19 = door.act_stop({"run_id": rid19})
        took_v = time.monotonic() - t0v
    finally:
        restore_alive()
_vnote = json.dumps(out19)
check("V1 a connect hung past budget_s+1 is cut by the verb backstop: zero dials, no false settle",
      fake.calls == [] and "1 unresolved (budget_exhausted)" in _vnote
      and "settled" not in _vnote, (len(fake.calls), methods(fake)[:3], _vnote))
check("V1 the backstop, not the hang, ends the verb: budget_s+1 <= wall < bound, well inside the hang",
      _V_BUDGET_S + 1.0 <= took_v < _V_WALL_BOUND, took_v)
if os.environ.get("WF_V_PROBE"):
    print(f"V1 margin wall={took_v:.3f} backstop={_V_BUDGET_S + 1.0:.1f} "
          f"bound={_V_WALL_BOUND} slack_to_bound={_V_WALL_BOUND - took_v:.3f} "
          f"hang={_V_HANG_S}")
with stub_gateway_runtime(_discover_rec):
    _v_ep = WN.discover(HOME121)
_v_to = (_discover_rec.calls[0][1].get("timeout") if _discover_rec.calls else None)
check("V2 the shipped discover hands gateway discovery a FINITE timeout, never an unbounded wait",
      _v_ep == _discover_rec.endpoint and len(_discover_rec.calls) == 1
      and isinstance(_v_to, (int, float)) and not isinstance(_v_to, bool)
      and 0 < _v_to <= 10.0, _discover_rec.calls)

for _p in CHILDREN:
    try:
        _p.kill()
    except ProcessLookupError:
        pass

print("RESULT:", "ALL PASS" if ok else "FAILURES")
sys.exit(0 if ok else 1)
