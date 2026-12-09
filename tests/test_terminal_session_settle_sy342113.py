#!/usr/bin/env python3
"""est-sy342.113: no boot may revive a workflow child turn that belongs to a
TERMINAL run or to a superseded attempt of a live run.

THE DISEASE (field, three instances on the 2026-12-09 14:19Z and 17:58Z gateway
boots): run 20261209-030818-hw-wave1-1209 went terminal at 06:26:41Z (run.blocked,
no runner process), yet the 14:19Z boot revived its superseded #a0 sessions
(fix_rcdisconnect, fix_wallkill — killed mid-turn by the 03:46Z restart and
re-driven as #a1/#a2) into FRESH execution generations replaying the dead lap's
"[IMPORTANT: Background process proc_... completed]" notice plus the boot notice;
one re-grounded already-landed work, one ran a 900 s local test and polled its own
merged PR. In the SAME boot the six LIVE runs' own current children came back
running=false, pending=1 and were NOT auto-revived — the marker, not the row, is
what a boot reads.

THE CORE MECHANISM (read-only survey, file:line in the receipt): a SIGKILL wave
marks every session RUNNING at shutdown with a durable resume_pending marker
(gateway/run_shutdown.py:897-909 `_mark_running_sessions_resume_pending`); the
next boot revives exactly the entries whose marker is fresh inside
_AUTO_CONTINUE_FRESHNESS_SECS (gateway/run.py:885,945 `_is_fresh_gateway_interruption`)
and whose resume_reason rides `_AUTO_RESUME_REASONS` = {restart_timeout,
shutdown_timeout, restart_interrupted} (gateway/run.py:3522) with an origin
(gateway/run_restored_delivery.py:10-31), then `_schedule_resume_pending_sessions`
spawns a real turn (gateway/run_startup.py:626-685) — replaying the queued
notices. A live run's child whose turn was already dialled reads running=false
at shutdown, never gets the marker, and sits at pending=1 until the operator's
`workflow wait` revives it — which is exactly why bead hard limit 1 forbids
settling the CURRENT attempt of a live run.

THE CURE (plugin side, this file pins it): `_end_run_turns` — only when the RUN
ITSELF records a terminal state (the one read model, never the cleanup's `why`:
a SIGTERM'd run is `interrupted` and `workflow wait` revives it, so its live
turns must stand; B2) — and `run_child`'s pre-Popen seam (superseded spawn)
push every non-ended prior attempt's exact spawned title through
`_gateway_turn_settle` — the ONE settle path (#874 canonical cancel first,
control-socket fallback second, row readback as the only settlement proof,
already-terminal at zero dial cost, permanent store shapes answered at once —
B1(3)) — and record the outcome as one session.settle event. Fail-open
everywhere.

Fakes are the closest faithful seams: the fake gateway's rpc trio implements the
documented admission contract (session.resume snapshot / session.interrupt
generation-fenced hold_queue / prompt.cancel receipt PAIR), and the REAL
wake_native.cancel_attempts runs over it via monkeypatched discover/_connect —
so "settled implies the queue is drained" is proven against production code
(wake_native.py:460-518), not against a stub. The boot decider mirrors the core
laws cited above. Everything is counted in CALLS and STATES; no elapsed-time
assertions; hermetic temp homes, no live gateway, no network.

Run: python3 tests/test_terminal_session_settle_sy342113.py
"""
import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, "/opt/hermes")
import wf  # noqa: E402
import wake_native  # noqa: E402

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {detail[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


class GatewayRPCError(Exception):
    """Named like core's wire error so wake_native._reason codes it honestly."""


SCHEMA = ("create table sessions (id text primary key, title text, model text, "
          "billing_provider text, input_tokens int, output_tokens int, "
          "cache_read_tokens int, reasoning_tokens int, api_call_count int, "
          "tool_call_count int, estimated_cost_usd real, last_activity_at real, "
          "last_activity_description text, ended_at real, started_at real, "
          "expiry_finalized int default 0)")

AUTO_RESUME_REASONS = {"restart_timeout", "shutdown_timeout", "restart_interrupted"}


class FakeGateway:
    """state.db + the gateway-side turn store + the control socket, one object.

    * rpc_calls records EVERY canonical call (method, params) — the legs count
      these instead of sleeping.
    * sock_frames records every control-socket request; the envelope gate is
      core's own: keys exactly {protocol, verb, id, params}, protocol 1, else
      an unknown verb answer (gateway/control_socket.py).
    * verbs names which control verbs this (patched) core answers; an answering
      session.interrupt applies the observed one-shot semantics: the turn dies
      (running=False, generation+1), the ROW ENDS (end_reason=cancel_requested,
      ended_at in state.db — the field shape under cancel dials), and queued
      admissions go terminal (the queue is drained, not carried).
    * shutdown()/boot() mirror the core revival laws cited in the module
      docstring: only a RUNNING session is marked, only a fresh marker + an
      AUTO reason + an origin + a live row revives, and a revived turn DRAINS
      the queue (the replayed notices ride into the turn).
    """

    def __init__(self, home, verbs=("session.interrupt",), answer_socket=True):
        self.db = Path(home) / "state.db"
        con = sqlite3.connect(self.db)
        con.execute(SCHEMA)
        con.commit()
        con.close()
        self.sessions = {}          # sid -> dict (turn store; ended_at mirrors db)
        self.rpc_calls = []
        self.sock_frames = []
        self.verbs = set(verbs)
        self.answer_socket = answer_socket
        self.sock_path = Path(home) / "gateway.sock"

    # -- store -------------------------------------------------------------
    def seed(self, sid, title, running=False, pending=(), ended=None, origin="local",
             resume_reason="restart_interrupted"):
        con = sqlite3.connect(self.db)
        con.execute("insert into sessions (id,title,model,billing_provider,input_tokens,"
                    "output_tokens,cache_read_tokens,reasoning_tokens,api_call_count,"
                    "tool_call_count,estimated_cost_usd,last_activity_at,"
                    "last_activity_description,ended_at,started_at) "
                    "values (?,?,?,?,0,0,0,0,0,0,0.0,?,?,?,?)",
                    (sid, title, "stub", "stub", time.time(), "seeded", ended, time.time()))
        con.commit()
        con.close()
        self.sessions[sid] = {"title": title, "running": running, "generation": 7,
                              "pending": [dict(r) for r in pending],
                              "resume_pending": None, "marked_at": None,
                              "origin": origin, "resume_reason": resume_reason,
                              "ended_at": ended, "turn_started": 0, "replayed": []}

    def _end_row(self, sid, reason):
        s = self.sessions[sid]
        now = time.time()
        con = sqlite3.connect(self.db)
        con.execute("update sessions set ended_at=? where id=?", (now, sid))
        con.commit()
        con.close()
        s["ended_at"] = now
        s["running"] = False
        s["generation"] += 1
        for r in s["pending"]:
            if r["status"] in ("queued", "started"):
                r["status"] = "terminal"
                r["outcome"] = reason

    def live_queue(self, sid):
        return [r for r in self.sessions[sid]["pending"]
                if r["status"] not in ("terminal", "cancelled")]

    # -- canonical (wake_native) channel ------------------------------------
    async def rpc(self, method, _timeout=None, **kw):
        self.rpc_calls.append((method, kw))
        sid = kw.get("session_id")
        s = self.sessions.get(sid)
        if s is None:
            raise GatewayRPCError("not_found")
        if method == "session.resume":
            return {"session_id": sid, "stored_session_id": sid,
                    "running": s["running"], "execution_generation": s["generation"],
                    "pending": [dict(r) for r in s["pending"]], "queue_held": False}
        if method == "session.interrupt":
            if not s["running"]:
                return {"ok": True}
            if kw.get("execution_generation") != s["generation"]:
                raise GatewayRPCError("stale_generation")
            self._end_row(sid, "cancel_requested")   # one-shot end, queue drained
            return {"ok": True}
        if method == "prompt.cancel":
            aid = kw.get("admission_id")
            for r in s["pending"]:
                if r["admission_id"] == aid:
                    if r["status"] == "queued":
                        r["status"] = "terminal"
                        r["outcome"] = "cancelled"
                        return {"status": "terminal", "outcome": "cancelled"}
                    return {"status": "terminal", "outcome": r.get("outcome", "completed")}
            raise GatewayRPCError("not_found")
        raise GatewayRPCError("unknown_method")

    # -- control socket fallback channel -------------------------------------
    def start_socket(self):
        try:
            os.unlink(self.sock_path)
        except OSError:
            pass
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(str(self.sock_path))
        self._srv.listen(8)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            msg = json.loads(conn.recv(65536).decode())
        except Exception:
            conn.close()
            return
        self.sock_frames.append(msg)
        rep = {"ok": False, "error": "invalid_params"}
        try:
            if (isinstance(msg, dict) and set(msg) == {"protocol", "verb", "id", "params"}
                    and msg.get("protocol") == 1):
                verb = msg.get("verb")
                if self.answer_socket and verb in self.verbs:
                    sid = (msg.get("params") or {}).get("session_id")
                    if sid in self.sessions:
                        self._end_row(sid, "cancel_requested")
                    rep = {"ok": True}
                elif not self.answer_socket:
                    rep = {"ok": False, "error": "unknown verb: " + str(verb)}
                else:
                    rep = {"ok": False, "error": "unknown verb: " + str(verb)}
        finally:
            conn.sendall(json.dumps(rep).encode() + b"\n")
            conn.close()

    def stop_socket(self):
        try:
            self._srv.close()
        except OSError:
            pass

    # -- the core's restart pair ----------------------------------------------
    def shutdown(self, now_ts):
        # gateway/run_shutdown.py:897-909 — RUNNING sessions take the durable
        # resume_pending marker before the drain; everything else goes quiet.
        for s in self.sessions.values():
            if s["running"]:
                s["resume_pending"] = s["resume_reason"]
                s["marked_at"] = now_ts

    def boot(self, now_ts, freshness=3600.0):
        # gateway/run_startup.py:626 + run_restored_delivery.py:10-31 +
        # run.py:885/3522 — fresh marker, AUTO reason, an origin, a live row.
        revived = []
        for sid, s in self.sessions.items():
            if not s.get("resume_pending"):
                continue
            marked = s.get("marked_at")
            if marked is None or now_ts - marked > freshness:
                continue                      # stale marker: recorded, never resumed
            if s.get("origin") is None:
                continue
            if s.get("resume_reason") not in AUTO_RESUME_REASONS:
                continue
            if s.get("ended_at") is not None:
                continue                      # a terminal row has no turn to resume
            s["resume_pending"] = None
            s["running"] = True
            s["generation"] += 1
            s["turn_started"] += 1
            s["replayed"] = [r["admission_id"] for r in s["pending"]
                             if r["status"] in ("queued", "started")]
            for r in s["pending"]:
                if r["status"] in ("queued", "started"):
                    r["status"] = "terminal"
                    r["outcome"] = "delivered"
            revived.append(s["title"])
        return revived


def seed_ledger(run, rows):
    with open(Path(run) / "spawn-ledger.jsonl", "a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def seed_terminal(run, reason="blocked by failed: nid"):
    """est-sy342.113 B2: give the run its OWN terminal record — graph.json plus
    an exit verdict that the read model validates (fingerprinted), the field
    shape (wave1 closed `run.blocked` and wfcommon.run_state derives status
    `failed` from the `blocked by failed` verdict; RUN_TERMINAL owns the set).
    Without this the run is `interrupted` and the terminal settle pass must NOT
    run — which is exactly what leg (vii) pins."""
    graph = {"name": "sy342-113-leg", "nodes": [{"id": "nid", "type": "agent"}]}
    (Path(run) / "graph.json").write_text(json.dumps(graph))
    rec = {"reason": reason, "at": wf.now(),
           "graph_fingerprint": wf.graph_fingerprint(graph),
           "fp_rule_version": wf.FP_RULE_VERSION}
    (Path(run) / "runner_exit.json").write_text(json.dumps(rec))
    return graph


def events(run):
    p = Path(run) / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def settle_events(run):
    return [e for e in events(run) if e.get("event") == "session.settle"]


def meta_for(run):
    return {"_run": str(Path(run)), "_procs": {}, "_procs_lock": threading.Lock(),
            "_term_done": False}


def gw_wake():
    """The wake adapter the runner would find on a seat whose endpoint answers."""
    return wake_native


def wake_env(gw, home, sock=None, wake=..., wait=5.0):
    """Patch exactly the seams the settle path touches: the seat env, the wake
    adapter resolution (default: the REAL wake_native module over the fake
    gateway), and the settle readback bound."""
    ctx = patch.multiple(wf, _native_wake=lambda: (gw_wake() if wake is ... else wake),
                         _GATEWAY_SETTLE_WAIT_S=wait)
    return ctx


@asynccontextmanager
async def _fake_connect(endpoint):
    class _C:
        async def rpc(self, method, _timeout=None, **kw):
            return await GW.rpc(method, _timeout=_timeout, **kw)
    yield _C()


GW = None   # the current leg's gateway, bound for _fake_connect


def patch_wake_channel(gw):
    return patch.multiple(wake_native,
                          discover=lambda home: {"url": "ws://fake/gateway"},
                          _connect=_fake_connect)


class _env:
    def __init__(self, assign):
        self.assign = assign

    def __enter__(self):
        self.saved = {}
        for k in ("HERMES_HOME", "HERMES_WF_GATEWAY_SOCK", "STUB_GW_SOCK",
                  "HERMES_TUI_GATEWAY_URL"):
            self.saved[k] = os.environ.get(k)
            os.environ.pop(k, None)
        os.environ.update(self.assign)
        return self

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


# ============================================================================
# (i) TERMINAL run, superseded #a0 not ended, one stale queued background
# notice; drive the runner-leaving transition, then a gateway restart. On
# origin/main the exit dial has no fallback channel and no verification: the
# row dies the run terminal RUNNING, the SIGKILL wave marks it, and the boot
# revives it (turn #1 starts and the dead lap's notice replays). At head the
# settle fallback ends the row and drains the queue, and the boot finds
# NOTHING to revive or replay. wake channel: absent (reaped-viewer shape).
# ============================================================================
def leg_i():
    global GW
    with TemporaryDirectory(prefix="sy342-113-i-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNZ"
        home.mkdir(); run.mkdir()
        seed_terminal(run)   # B2: the run's OWN record says terminal (failed close)
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        title = f"wf:{run.name}:nid#a0"
        gw.seed("s0", title, running=False, pending=[{"admission_id": "a-notice",
                                                      "status": "queued"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None):
            wf._end_run_turns(meta_for(run), why="leg-i")
        gw.shutdown(time.time() + 60)
        revived = gw.boot(time.time() + 61)
        check("(i) a terminal run's un-ended #a0 leaves the settle pass NOT revivable: "
              "the boot starts no turn",
              revived == [] and gw.sessions["s0"]["turn_started"] == 0,
              f"revived={revived}")
        check("(i) the settle drains the pending queue: the boot finds nothing to replay",
              gw.live_queue("s0") == [],
              f"queue={gw.sessions['s0']['pending']}")
        check("(i) the fallback dialled the control socket once, with core's exact envelope",
              len(gw.sock_frames) == 1
              and set(gw.sock_frames[0]) == {"protocol", "verb", "id", "params"}
              and gw.sock_frames[0]["verb"] == "session.interrupt"
              and gw.sock_frames[0]["params"] == {"session_id": "s0"},
              f"frames={gw.sock_frames}")
        check("(i) no canonical call was possible and none was faked: zero rpc calls",
              gw.rpc_calls == [], f"rpc={gw.rpc_calls}")
        se = settle_events(run)
        check("(i) the terminal transition records ONE session.settle event naming the row "
              "settled through the socket fallback",
              len(se) == 1 and se[0]["why"] == "terminal:leg-i"
              and se[0]["rows"] == [{"title": title, "settled": True,
                                     "phase": "settled_after_dial"}],
              f"events={se}")
        gw.stop_socket()


# ============================================================================
# (ii) LIVE run, node attempt #a1 spawning while #a0 is un-ended: the spawn
# seam settles #a0 through the canonical #874 channel (the REAL
# wake_native.cancel_attempts over the fake gateway) and touches NOTHING
# else — the sibling item's live turn and the about-to-launch current title
# both survive untouched (bead hard limit 1). A concurrent sibling of a live
# run is exactly the operator's `workflow wait` patient: after the restart it
# is the ONLY thing the boot may revive.
# ============================================================================
def leg_ii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-ii-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNL"
        home.mkdir(); run.mkdir()
        gw = GW = FakeGateway(home)
        gw.start_socket()
        prior = f"wf:{run.name}:nid:X1#a0"
        sibling = f"wf:{run.name}:other:0#a0"
        gw.seed("s0", prior, running=True,
                pending=[{"admission_id": "a-old", "status": "queued"}])
        gw.seed("sS", sibling, running=True,
                pending=[{"admission_id": "a-hold", "status": "queued"}])
        seed_ledger(run, [
            {"ts": "t", "pid": 11, "role": "runner", "node": None, "index": None,
             "skey": None, "purpose": "workflow-runner"},
            {"ts": "t", "pid": 12, "role": "child", "node": "nid", "index": None,
             "skey": f"wf:{run.name}:nid:X1", "attempt": 0,
             "purpose": "workflow-runner"},
            # a sibling's row and an attempt-less legacy row must prove nothing:
            {"ts": "t", "pid": 13, "role": "child", "node": "other", "index": 0,
             "skey": f"wf:{run.name}:other", "attempt": 0, "purpose": "workflow-runner"},
            {"ts": "t", "pid": 14, "role": "child", "node": "nid", "index": None,
             "skey": f"wf:{run.name}:nid:X0", "purpose": "workflow-runner"},
        ])
        try:
            with _env({"HERMES_HOME": str(home)}), wake_env(gw, home), \
                    patch_wake_channel(gw):
                rows = wf._settle_superseded_spawns(
                    run, {"id": "nid"}, None, f"wf:{run.name}:nid:X2", 1,
                    {"profile_home": str(home)})
        except AttributeError as e:
            rows = None
            check("(ii) the spawn seam exists on origin/main (RED: no superseded-spawn settle)",
                  False, str(e))
        else:
            check("(ii) the #a1 spawn settles this node's un-ended #a0",
                  rows == [{"title": prior, "settled": True, "phase": "cancel_settled"}],
                  f"rows={rows}")
            methods = [m for m, _ in gw.rpc_calls]
            check("(ii) the settle ran the canonical cancel exactly once over the prior "
                  "session: snapshot, interrupt, queued-admission cancel, readback",
                  methods == ["session.resume", "session.interrupt", "prompt.cancel",
                              "session.resume"]
                  and {kw.get("session_id") for _, kw in gw.rpc_calls} == {"s0"},
                  f"calls={gw.rpc_calls}")
            check("(ii) the queued notice went terminal by receipt (the boot finds no replay)",
                  gw.live_queue("s0") == [],
                  f"pending={gw.sessions['s0']['pending']}")
            check("(ii) the current attempt and the sibling live turn were NOT dialled: "
                  "#a1 has no call, the sibling keeps its running turn and pending notice",
                  all(kw.get("session_id") != "sS" for _, kw in gw.rpc_calls)
                  and gw.sessions["sS"]["running"] is True
                  and gw.live_queue("sS") == [{"admission_id": "a-hold", "status": "queued"}],
                  f"sibling={gw.sessions['sS']}")
            check("(ii) the spawn records one session.settle event naming the superseded pass",
                  len(settle_events(run)) == 1
                  and settle_events(run)[0]["why"].startswith("superseded node=nid"),
                  f"events={settle_events(run)}")
            gw.shutdown(time.time() + 60)
            revived = gw.boot(time.time() + 61)
            check("(ii) after the restart the boot revives ONLY the live sibling — the "
                  "operator's `workflow wait` patient — while the settled prior stays dead",
                  revived == [sibling], f"revived={revived}")
        gw.stop_socket()


# ============================================================================
# (iii) A settle that CANNOT dial (no wake adapter, stale socket file that
# refuses) must be a recorded fact and nothing more: the runner-leaving
# cleanup still kills and reaps the registered child, reaches its terminal
# state, and the failure rides the session.settle event with its phase.
# ============================================================================
def leg_iii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-iii-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNF"
        home.mkdir(); run.mkdir()
        seed_terminal(run)   # B2: the run's OWN record says terminal (failed close)
        gw = GW = FakeGateway(home)
        title = f"wf:{run.name}:nid#a0"
        gw.seed("s0", title, running=False,
                pending=[{"admission_id": "a-notice", "status": "queued"}])
        # Stale socket: bound once, then the listener closed and the FILE left
        # behind — lexists passes, connect is refused (the rotated-endpoint shape).
        stale = home / "gateway.sock"
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(stale))
        s.close()
        child = subprocess.Popen(["sleep", "31"], start_new_session=True)
        meta = meta_for(run)
        meta["_procs"][f"nid:{id(child)}"] = child
        raised = None
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(stale)}), \
                wake_env(gw, home, wake=None):
            try:
                wf._runner_term_cleanup(meta, reason="leg-iii")
            except Exception as e:                      # noqa: BLE001
                raised = e
        check("(iii) a settle that cannot dial never blocks the terminal transition: "
              "the cleanup returned and reaped the registered child",
              raised is None and child.poll() is not None, f"raised={raised!r}")
        se = settle_events(run)
        check("(iii) the failure is RECORDED: one session.settle event, settled false, "
              "phase naming the dial failure",
              len(se) == 1 and se[0]["rows"][0]["settled"] is False
              and se[0]["rows"][0]["phase"].startswith("cancel_dial_failed"),
              f"events={se}")
        check("(iii) the unsettled row survives honestly untouched (running=false, "
              "notice still queued) — the record says so; nothing was claimed",
              gw.sessions["s0"]["ended_at"] is None
              and gw.live_queue("s0") != [],
              f"s0={gw.sessions['s0']}")


# ============================================================================
# (iv) The bead's provable half: the SETTLED outcome of the real
# wake_native.cancel_attempts guarantees the queue drain — production code,
# not a stub. Two faces: running=true with one queued notice (interrupt ends
# the turn, prompt.cancel takes the notice, idle readback settles), and
# running=false with one queued notice (no interrupt; the explicit cancel
# alone settles). Both leave NO queue row outside terminal/cancelled, which
# is precisely what a boot needs to find nothing to replay.
# ============================================================================
def leg_iv():
    global GW
    with TemporaryDirectory(prefix="sy342-113-iv-") as td:
        home = Path(td) / "home"
        home.mkdir()
        gw = GW = FakeGateway(home)
        gw.seed("r0", "wf:RUNW:nid#a0", running=True,
                pending=[{"admission_id": "q1", "status": "queued"}])
        gw.seed("r1", "wf:RUNW:nid#a1", running=False,
                pending=[{"admission_id": "q2", "status": "queued"}])
        with patch_wake_channel(gw):
            rep = wake_native.cancel_attempts(
                [{"session_id": "r0", "title": "wf:RUNW:nid#a0"},
                 {"session_id": "r1", "title": "wf:RUNW:nid#a1"}], str(home))
        sess = {r["session_id"]: r for r in rep["sessions"]}
        check("(iv) production cancel_attempts settles BOTH faces (running and idle)",
              sess["r0"]["outcome"] == "settled" and sess["r1"]["outcome"] == "settled",
              f"rep={rep}")
        check("(iv) settled means an empty live queue on BOTH rows — the boot can replay "
              "nothing off a settled outcome",
              gw.live_queue("r0") == [] and gw.live_queue("r1") == [],
              f"r0={gw.sessions['r0']['pending']} r1={gw.sessions['r1']['pending']}")
        check("(iv) the running face took interrupt + receipt-cancel; the idle face only "
              "the receipt-cancel (no needless interrupt of a dead turn)",
              gw.sessions["r0"]["running"] is False
              and ("prompt.cancel", {"session_id": "r0", "admission_id": "q1"}) in gw.rpc_calls
              and all(m != "session.interrupt" for m, kw in gw.rpc_calls
                      if kw.get("session_id") == "r1"),
              f"calls={gw.rpc_calls}")


# ============================================================================
# (v) The already-ended row costs NOTHING on either cure: cure (a) meets it
# through the ledger and short-circuits at `already_terminal` with zero dials;
# cure (b) never even names it (the exit query selects OPEN rows only, so an
# ended row is not touched, not dialled, and not even recorded — the cheap
# common path where every lane ended cleanly long before).
# ============================================================================
def leg_v():
    global GW
    with TemporaryDirectory(prefix="sy342-113-v-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNT"
        home.mkdir(); run.mkdir()
        gw = GW = FakeGateway(home, verbs=())      # no socket verb could answer anyway
        gw.start_socket()
        ended = f"wf:{run.name}:nid:A1#a0"
        gw.seed("s0", ended, running=False, ended=time.time())
        seed_ledger(run, [{"ts": "t", "pid": 12, "role": "child", "node": "nid",
                           "index": None, "skey": f"wf:{run.name}:nid:A1",
                           "attempt": 0, "purpose": "workflow-runner"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None), patch_wake_channel(gw):
            rows = wf._settle_superseded_spawns(
                run, {"id": "nid"}, None, f"wf:{run.name}:nid:A2", 1,
                {"profile_home": str(home)})
            wf._end_run_turns(meta_for(run), why="leg-v")
        check("(v) cure (a) on an already-terminal row: zero canonical calls, zero socket "
              "frames, one already_terminal settled row on the event",
              rows == [{"title": ended, "settled": True, "phase": "already_terminal"}]
              and gw.rpc_calls == [] and gw.sock_frames == []
              and len(settle_events(run)) == 1
              and settle_events(run)[0]["rows"] == [{"title": ended, "settled": True,
                                                     "phase": "already_terminal"}],
              f"rows={rows} rpc={gw.rpc_calls} sock={gw.sock_frames} ev={settle_events(run)}")
        check("(v) cure (b) on an all-ended run: the exit query names no row — no dial, "
              "no settle pass, no second event",
              len(settle_events(run)) == 1
              and all(e.get("event") != "runner.turn_cancel" for e in events(run)),
              f"events={events(run)}")
        gw.stop_socket()


# ============================================================================
# (vi) Store-honesty on the settle read — the B1(3) face. The store read is
# on the spawn hook's HOT path (and on every terminal-exit settle), and the
# function contract is NEVER-RAISES (wf.py has no module-level `import
# sqlite3`; a bare `except sqlite3.OperationalError` turns every store failure
# into NameError — the shape this head must not ship). Three faces:
#   A. NO state.db: DEFINITE absence (the `_lane_turn_rows` law) — return at
#      once with an honest phase, zero retries, never a raise.
#   B. present but PERMANENTLY UNOPENABLE (a file sqlite cannot read as a
#      database at all): same honesty, at once.
#   C. LOCKED store ("database is locked"): transient contention — the
#      bounded `_GATEWAY_SETTLE_READ_TRIES` retry (main's shape, with its
#      0.15 s between tries) must SURVIVE; fast-failing this is dropping the
#      retry `bd_2026-11-25-cj2` exists for.
# Counts are SLEEP CALLS, not wall time.
# ============================================================================
def leg_vi():
    with TemporaryDirectory(prefix="sy342-113-vi-") as td:
        sleeps = {"n": 0}

        def counting_sleep(x):
            sleeps["n"] += 1

        def settle_once(h):
            out = raised = None
            with patch.object(wf.time, "sleep", counting_sleep):
                try:
                    out = wf._gateway_turn_settle("wf:RUNH:nid#a0", Path(h))
                except Exception as exc:                          # noqa: BLE001
                    raised = exc
            return out, raised

        # A. absent store
        home_a = Path(td) / "home-a"
        home_a.mkdir()
        out, raised = settle_once(home_a)
        check("(vi) a home WITHOUT state.db is definite absence: `_gateway_turn_settle` "
              "returns at once (phase store_absent, zero retries) and never raises — "
              "the never-raises contract holds on every store shape",
              raised is None and out is not None and out["settled"] is False
              and out["phase"] == "store_absent" and sleeps["n"] == 0,
              f"raised={raised!r} out={out} sleeps={sleeps['n']}")

        # B. present but permanently unopenable: a file sqlite cannot read as
        # a database at all. (A disk I/O error — e.g. a directory in the
        # file's place — is NOT a named-permanent shape and stays on the
        # retry side: only messages that PROVE the store cannot answer
        # fast-fail; anything else keeps the bounded ladder.)
        home_b = Path(td) / "home-b"
        home_b.mkdir()
        (home_b / "state.db").write_bytes(b"not a database at all")
        sleeps["n"] = 0
        out, raised = settle_once(home_b)
        check("(vi) a present but UNOPENABLE store is the same permanent shape: "
              "store_unopenable at once, zero retries, never a raise",
              raised is None and out is not None and out["settled"] is False
              and out["phase"].startswith("store_unopenable") and sleeps["n"] == 0,
              f"raised={raised!r} out={out} sleeps={sleeps['n']}")

        # C. locked store: the file exists, EVERY read answers 'database is
        # locked' — transient; the main retry ladder must be intact, VERBATIM:
        # TRIES attempts and a sleep after each failed one (main sleeps on the
        # last try too — this count pins the ladder's shape, not just its
        # existence: a fast-path that swallows locks reads 0).
        home_c = Path(td) / "home-c"
        home_c.mkdir()
        (home_c / "state.db").write_bytes(b"")
        def locked_connect(*a, **k):
            raise sqlite3.OperationalError("database is locked")
        sleeps["n"] = 0
        with patch.object(sqlite3, "connect", locked_connect):
            out, raised = settle_once(home_c)
        check("(vi) a LOCKED store keeps main's bounded retry verbatim: "
              "_GATEWAY_SETTLE_READ_TRIES tries with the 0.15 s between, and the "
              "honest read_failed phase — the fast path must not swallow it",
              raised is None and out is not None and out["settled"] is False
              and out["phase"] == "read_failed:OperationalError"
              and sleeps["n"] == wf._GATEWAY_SETTLE_READ_TRIES,
              f"raised={raised!r} out={out} sleeps={sleeps['n']}")


# ============================================================================
# (vii) B2 — hard limit 1 on the TERMINAL gate, the review HOLD's P1b shape:
# the runner dies on SIGTERM (`_runner_term_cleanup(meta, "sigterm")`, the
# `_term_die` route) over a run that has NOT recorded a terminal state — it
# reads `interrupted` and `workflow wait` revives it. The node's CURRENT
# attempt is running with one queued notice and re-arms once, so the est-sy342.5
# exit dial answers `stale` — a claim about the fence, never an idle readback
# (the #931 law), so at the ungated head the settle fallback followed and ENDED
# the live run's current attempt, draining the very notice the operator's
# post-restart `workflow wait` rides. The cure reads the run's own derived
# state: non-terminal -> the pass stands down; the dial still ran, and the
# row's state is exactly what main leaves it.
# ============================================================================
def leg_vii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-vii-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNSIG"
        home.mkdir(); run.mkdir()
        # The run's own record: a graph, NO exit verdict — SIGTERM'd runners
        # write runner_exit.json only AFTER the cleanup, so at pass time (and
        # forever, if the death stands) this run is `interrupted`.
        (run / "graph.json").write_text(json.dumps(
            {"name": "sy342-113-vii", "nodes": [{"id": "nid", "type": "agent"}]}))
        gw = GW = FakeGateway(home)
        gw.start_socket()
        cur = f"wf:{run.name}:nid:K1#a0"
        gw.seed("c0", cur, running=True,
                pending=[{"admission_id": "n1", "status": "queued"}])
        orig = gw.rpc
        state = {"rearmed": 0}

        async def rpc(method, _timeout=None, **kw):
            # One re-arm (the P1b shape): the first interrupt meets a
            # generation that moved after the snapshot — a turn still
            # producing — so the exit dial answers `stale`.
            if method == "session.interrupt" and state["rearmed"] == 0:
                state["rearmed"] = 1
                gw.sessions["c0"]["generation"] += 1
            return await orig(method, _timeout=_timeout, **kw)
        gw.rpc = rpc
        meta = meta_for(run)
        raised = None
        with _env({"HERMES_HOME": str(home)}), wake_env(gw, home, wait=3.0), \
                patch_wake_channel(gw):
            try:
                wf._runner_term_cleanup(meta, "sigterm")
            except Exception as exc:                      # noqa: BLE001
                raised = exc
        s = gw.sessions["c0"]
        check("(vii) a SIGTERM exit of a NON-terminal run settles nothing: the current "
              "attempt keeps its running turn and its queued notice (hard limit 1; "
              "removing the terminal-state gate reddens exactly this check)",
              raised is None and s["running"] is True and s["ended_at"] is None
              and gw.live_queue("c0") == [{"admission_id": "n1", "status": "queued"}],
              f"raised={raised!r} s={s}")
        check("(vii) the exit dial still ran on every exit (est-sy342.5 untouched): "
              "exactly the stale-answered snapshot+interrupt, and NO session.settle event",
              [m for m, _ in gw.rpc_calls] == ["session.resume", "session.interrupt"]
              and settle_events(run) == [],
              f"calls={[m for m, _ in gw.rpc_calls]} ev={settle_events(run)}")
        gw.stop_socket()


# ============================================================================
# Wiring pins: the two hooks sit at their required seams (before Popen and
# outside _procs_lock for (a); at the tail of the exit dial for (b)). Source
# order, not line numbers.
# ============================================================================
def leg_wiring():
    src = (ROOT / "wf.py").read_text(encoding="utf-8")
    a = src.index("def run_child(")
    b = src.index("log_created = time.time()", a)
    c = src.index("_settle_superseded_spawns(run, node, index, skey, attempt, route)", b)
    d = src.index('with meta["_procs_lock"]:', b)
    check("(wiring) the superseded settle runs at the spawn seam AFTER the capture opens "
          "and BEFORE the _procs_lock check->Popen->register section",
          b < c < d)
    e = src.index("def _end_run_turns(")
    f = src.index('log(run, "runner.turn_cancel"', e)
    g = src.index("_settle_session_titles(", e)
    check("(wiring) the terminal settle runs inside _end_run_turns, after the exit dial",
          e < f < g < e + src[e:].index("def _settle_session_titles"))


if __name__ == "__main__":
    for leg in (leg_i, leg_ii, leg_iii, leg_iv, leg_v, leg_vi, leg_vii, leg_wiring):
        try:
            leg()
        except AttributeError as exc:           # RED on origin/main, leg (ii)'s hook
            check(f"{leg.__name__}: present on origin/main (RED: missing symbol)",
                  False, str(exc))
        except Exception as exc:                # a crash is a failure, never a pass
            check(f"{leg.__name__}: completed", False, f"{type(exc).__name__}: {exc}")
    print(("ALL PASS" if fails == 0 else f"{fails}/{total} FAILED"))
    sys.exit(0 if fails == 0 else 1)
