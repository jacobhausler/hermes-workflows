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
running=false, pending=1 and were NOT auto-revived — the rows a boot may
schedule, and their fence state, are what decide.

THE CORE MECHANISM (read-only survey, file:line in the receipt): wf children are
revived at boot by the CANONICAL FIFO restore, not by the legacy marker —
run_runtime.py:506,649 calls `recover_local_sessions_async(schedule=True)`, and
session_local_startup.py:86 `if rows and not unknown: authority._schedule(...)`
schedules EVERY restored session whose store holds pending admission rows
(ended_at does not exempt: the field's zombie #a0 rows were ended at boot and
rode their replayed background-process notices anyway), unless
session_authority.py:1872 `admissions.recover` fenced a lost in-flight turn
`unknown` (that fence is why the six live runs' mid-turn children came back
running=false, pending=1 and were NOT auto-revived). The legacy marker path
(run_shutdown.py:897-909 marks RUNNING sessions at a SIGKILL wave;
run_startup.py:626-685 revives fresh markers) SKIPS any session holding a
canonical admission (line 643 `holds_admission` -> continue) — so it never
fires for a wf child while its notice sits in the queue. Which row-set a boot
reads is the whole cure's point: a settle that only ENDS a row leaves the rows
that the canonical restore schedules.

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
                              "ended_at": ended, "turn_started": 0, "replayed": [],
                              "inflight": False}

    def _end_row(self, sid, reason):
        s = self.sessions[sid]
        now = time.time()
        s["inflight"] = False   # an ended row has no in-flight admission: the
        # next boot's admissions.recover fences nothing, so the canonical path
        # can only schedule rows this dial left in the queue — and a settled
        # queue is empty, which is the whole point.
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
        # A turn that was open at the death also leaves its admission IN
        # FLIGHT: session_authority.py:1872 `admissions.recover` fences such
        # rows `unknown` at the next boot (the field's six live children —
        # restored, fenced, pending=1, NOT auto-revived).
        for s in self.sessions.values():
            if s["running"]:
                s["inflight"] = True
                s["running"] = False
                s["resume_pending"] = s["resume_reason"]
                s["marked_at"] = now_ts

    def boot(self, now_ts, freshness=3600.0):
        # B4-CORRECTED fake boot: models BOTH revival paths, per the read-only
        # survey of the core (receipt): (1) the LEGACY marker path
        # (gateway/run_startup.py:626-685 `_schedule_resume_pending_sessions`)
        # — fresh marker, AUTO reason, origin — and line 643 `holds_admission`
        # -> continue SKIPS any session holding a canonical admission, so it
        # NEVER fires for a wf child row (its pending notice IS an admission);
        # (2) the CANONICAL FIFO restore (gateway/run_runtime.py:506,649
        # -> session_local_startup.py:86 `if rows and not unknown:
        # authority._schedule(...)`, boot set from session_local_recovery.py:
        # 530-534): schedules any restored session whose store holds pending
        # rows, whether or not it was running at shutdown, unless recovery
        # fenced one `unknown` (the `inflight` face). An idle session holding
        # NO rows is revived by neither path — no even-ephemeral eligibility.
        revived = []
        for sid, s in self.sessions.items():
            if s.get("origin") is None:
                continue
            holds = any(r["status"] in ("queued", "started") for r in s["pending"])

            def _fire():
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

            marked = (s.get("resume_pending")
                      and s.get("marked_at") is not None
                      and now_ts - s["marked_at"] <= freshness
                      and s.get("resume_reason") in AUTO_RESUME_REASONS)
            if marked and not holds and not s.get("inflight"):
                _fire()                        # path (1): no admission held
            elif holds and not s.get("inflight"):
                _fire()                        # path (2): canonical rows
            # `inflight` rows fenced `unknown`: recorded, never scheduled.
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
# notice; drive the runner-leaving transition, then a gateway restart. The row
# is seeded IDLE and HOLDING the queued notice — the field's zombie shape:
# under the CANONICAL FIFO restore (the B4-corrected decider) a boot schedules
# any restored session whose store holds pending rows, and an idle row was
# never marked in-flight, so nothing fences it: without the settle fallback
# the queue survives the exit and the boot starts turn #1 replaying the dead
# lap's notice. (A running=True seed passes this leg vacuously even with no
# cure at all: shutdown leaves its admission in flight, boot fences it
# `unknown`, and NEITHER revival path fires — the FU-A point.) At head the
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
        # FU-A: idle-with-notice (the field zombie shape), NOT running=True —
        # see the leg header for why the running seed hid the revive check.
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
        # B3 seed (1) — the CURRENT title itself in the ledger (the re-armed-
        # generation shape: the runner records its own spawn row before the
        # next supersede pass can see it). Only the `t == cur` exclusion stands
        # between this live row and a dial that would drain its notice.
        cur = f"wf:{run.name}:nid:X2#a1"           # == skey + "#a" + attempt below
        gw.seed("sC", cur, running=True,
                pending=[{"admission_id": "a-cur", "status": "queued"}])
        # B3 seed (2) — a SAME-NODE fan item with a DIFFERENT index, live.
        # Only the item-index filter stands between it and a dial.
        fan = f"wf:{run.name}:nid:F0#a0"
        gw.seed("sF", fan, running=True,
                pending=[{"admission_id": "a-fan", "status": "queued"}])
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
            # the current spawn's own row (same node, same index, same attempt):
            {"ts": "t", "pid": 15, "role": "child", "node": "nid", "index": None,
             "skey": f"wf:{run.name}:nid:X2", "attempt": 1,
             "purpose": "workflow-runner"},
            # same node, DIFFERENT (fan) index, live:
            {"ts": "t", "pid": 16, "role": "child", "node": "nid", "index": 0,
             "skey": f"wf:{run.name}:nid:F0", "attempt": 0,
             "purpose": "workflow-runner"},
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
            # B3 teeth: each live row is protected by EXACTLY ONE clause of the
            # filter, and these two checks die when that clause is mutated away
            # (receipt: M1 = drop `t == cur` reddens the current-title check;
            # M3 = drop the index clause reddens the fan check).
            check("(ii-B3) the CURRENT title seeded in the ledger was read but NOT dialled "
                  "(hard limit 1 against its own re-armed row: running, queue intact, "
                  "zero calls for sC — the ONLY thing standing between is `t == cur`)",
                  all(kw.get("session_id") != "sC" for _, kw in gw.rpc_calls)
                  and gw.sessions["sC"]["running"] is True
                  and gw.sessions["sC"]["ended_at"] is None
                  and gw.live_queue("sC") == [{"admission_id": "a-cur", "status": "queued"}],
                  f"cur={gw.sessions['sC']} calls={gw.rpc_calls}")
            check("(ii-B3) the SAME-NODE fan item at a DIFFERENT index was read but NOT "
                  "dialled (running, queue intact, zero calls for sF — the ONLY thing "
                  "standing between is the item-index filter)",
                  all(kw.get("session_id") != "sF" for _, kw in gw.rpc_calls)
                  and gw.sessions["sF"]["running"] is True
                  and gw.sessions["sF"]["ended_at"] is None
                  and gw.live_queue("sF") == [{"admission_id": "a-fan", "status": "queued"}],
                  f"fan={gw.sessions['sF']} calls={gw.rpc_calls}")
            check("(ii) the spawn records one session.settle event naming the superseded pass",
                  len(settle_events(run)) == 1
                  and settle_events(run)[0]["why"].startswith("superseded node=nid")
                  and all(p["title"] not in (cur, fan)
                          for p in settle_events(run)[0]["rows"]),
                  f"events={settle_events(run)}")
            gw.shutdown(time.time() + 60)
            revived = gw.boot(time.time() + 61)
            # B4-corrected fake: the live rows die mid-turn (their admission is
            # fenced `unknown` at recover — the field's six live children), and
            # the settled prior has neither a marker that may fire (it holds
            # nothing; the marker never fires for a holder anyway) nor rows.
            # NOTHING revives; the operator's `workflow wait` is the resume.
            check("(ii) after the restart nothing auto-revives: the settled prior is "
                  "dead-and-drained, the live rows are fenced pending-not-revived",
                  revived == []
                  and gw.sessions["s0"]["ended_at"] is not None
                  and gw.live_queue("s0") == []
                  and gw.sessions["sS"]["pending"] == [
                      {"admission_id": "a-hold", "status": "queued"}]
                  and gw.sessions["sC"]["pending"] == [
                      {"admission_id": "a-cur", "status": "queued"}]
                  and gw.sessions["sF"]["pending"] == [
                      {"admission_id": "a-fan", "status": "queued"}],
                  f"revived={revived}")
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
# (v) B4 — the row-side cost AND the CORRECTED BOOT. An already-ended row
# costs NOTHING on either cure: cure (a) meets it through the ledger and
# short-circuits at `already_terminal` with zero dials; cure (b) never even
# names it (the exit query selects OPEN rows only). The mechanism this bead
# first recorded WRONG: wf children are NOT revived by the legacy
# resume_pending marker (gateway/run_startup.py:643 `holds_admission` ->
# continue — a wf child always holds its pending notice until settled); they
# are revived by the CANONICAL FIFO restore (gateway/run_runtime.py:506,649
# `recover_local_sessions_async(schedule=True)` -> session_local_startup.py:86
# `if rows and not unknown: authority._schedule(...)`; boot set from
# session_local_recovery.py:530-534; lost turns fenced `unknown` by
# session_authority.py:1872 `admissions.recover`). So the fake boot below
# schedules any session holding live admission rows and unfenced — ended_at
# does NOT exempt it (the field's zombie #a0 rows were ended at boot and rode
# their replayed notices anyway) — and NEVER revives an idle session holding
# no rows. The settle's cure is thus the DRAIN (hold_queue=false interrupt +
# receipt-cancel pair, legs (ii)/(iv)), which leaves the canonical restore
# with no rows to schedule. Residual face pinned here too: the marker itself
# is gateway-owned and core deliberately does not clear it on a soft interrupt
# (`_should_clear_resume_pending_after_turn`, run.py:3000 — "clearing then
# loses the signal"), and no verb reaches it from a plugin; a settled row
# still freshly marked revives ONE empty-notice turn (replayed == []: no
# queued content, no lap replay) inside the window. That is core's marker
# behavior, recorded in the PR body as a core gap alongside the
# control-socket fallback — not this PR's disease.
# ============================================================================
def leg_v():
    global GW
    with TemporaryDirectory(prefix="sy342-113-v-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNT"
        home.mkdir(); run.mkdir()
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        ended = f"wf:{run.name}:nid:A1#a0"
        gw.seed("s0", ended, running=False, ended=time.time(),
                pending=[{"admission_id": "q0", "status": "queued"}])   # ended AND holding
        gw.seed("s2", f"wf:{run.name}:nid:C1#a0", running=False, ended=time.time())  # idle, no rows: never
        marked_row = f"wf:{run.name}:nid:B1#a0"
        gw.seed("s4", marked_row, running=True,
                pending=[{"admission_id": "q4", "status": "queued"}])
        # s4 carries a durable marker from an EARLIER hard wave, and its turn
        # was left in flight by that wave (recover will fence it at boot —
        # until this settle resolves everything the fence could ride).
        gw.sessions["s4"].update(resume_pending="restart_interrupted",
                                 marked_at=time.time() - 30, inflight=True)
        seed_ledger(run, [{"ts": "t", "pid": 12, "role": "child", "node": "nid",
                           "index": None, "skey": f"wf:{run.name}:nid:A1",
                           "attempt": 0, "purpose": "workflow-runner"},
                          {"ts": "t", "pid": 13, "role": "child", "node": "nid",
                           "index": None, "skey": f"wf:{run.name}:nid:B1",
                           "attempt": 0, "purpose": "workflow-runner"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None), patch_wake_channel(gw):
            rows = wf._settle_superseded_spawns(
                run, {"id": "nid"}, None, f"wf:{run.name}:nid:A2", 1,
                {"profile_home": str(home)})
            wf._end_run_turns(meta_for(run), why="leg-v")
        check("(v) cure (a) on an already-terminal row: zero canonical calls, no socket "
              "frame for IT (the open s4 got exactly one), one already_terminal settled "
              "row on the event",
              any(r == {"title": ended, "settled": True, "phase": "already_terminal"}
                  for r in rows)
              and gw.rpc_calls == []
              and [f["params"]["session_id"] for f in gw.sock_frames] == ["s4"]
              and len(settle_events(run)) == 1
              and settle_events(run)[0]["rows"] == [
                  {"title": ended, "settled": True, "phase": "already_terminal"},
                  {"title": marked_row, "settled": True, "phase": "settled_after_dial"}],
              f"rows={rows} rpc={gw.rpc_calls} sock={gw.sock_frames} ev={settle_events(run)}")
        check("(v) cure (b): the exit pass names no OPEN row (the spawn pass already "
              "settled it) — no further dial, no second event",
              len(settle_events(run)) == 1
              and [f["verb"] for f in gw.sock_frames] == ["session.interrupt"]
              and all(e.get("event") != "runner.turn_cancel" for e in events(run)),
              f"events={events(run)}")
        # -- the corrected boot -------------------------------------------
        gw.shutdown(time.time() + 60)          # nothing running now: no new marks
        revived = gw.boot(time.time() + 61)
        check("(v) the CORRECTED fake boot revives the ended-but-HOLDING row (canonical: "
              "rows exist, nothing fenced — ended_at does NOT exempt) and the settled "
              "fresh-marker row with NO replayable content, and never the row-less idle",
              sorted(revived) == sorted([ended, marked_row])
              and gw.sessions["s4"]["replayed"] == []          # drained: nothing to ride
              and gw.sessions["s4"]["turn_started"] == 1
              and gw.sessions["s2"]["turn_started"] == 0,
              f"revived={revived} s4={gw.sessions['s4']} s2={gw.sessions['s2']}")
        check("(v) the settled queue stayed terminal through the empty-notice revive: "
              "the dead lap's notices can NEVER replay (the bead's disease)",
              all(r["status"] == "terminal" and r["outcome"] != "delivered"
                  for r in gw.sessions["s4"]["pending"])
              and gw.live_queue("s0") == [],
              f"s4={gw.sessions['s4']['pending']}")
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
# (viii) est-sy342.124 FU-B — HOME fall-through on DEFINITE ABSENCE. Both
# settle passes hand the titles a two-home list (the attempt's profile home,
# the runner's home). A first home that answers a DEFINITE-ABSENCE phase
# (`store_absent`: no state.db at all; `store_unopenable:*`: a file sqlite
# cannot read as a database) proves nothing about the SECOND home's store —
# the prior attempt may have spawned there. On origin/main the fall-through
# breaks on any non-`no_row` phase, so a definite-absent first home leaves
# the runner-home row unsettled and revivable: the same disease through a
# different door. A phase that IS an answer (`ambiguous_rows`: the store
# spoke, custody law stops) must NOT fall through — the cure's width is
# exactly the absence family, not "any failure".
# ============================================================================
def leg_viii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-viii-") as td:
        absent = Path(td) / "home-absent"
        absent.mkdir()                       # a real dir, NO state.db
        unopen = Path(td) / "home-unopen"
        unopen.mkdir()
        (unopen / "state.db").write_bytes(b"not a database at all")
        home, run = Path(td) / "home-run", Path(td) / "RUNH"
        home.mkdir(); run.mkdir()
        seed_terminal(run)                   # terminal: the exit shape is legit
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        # A. store_absent first base: the row lives in the runner home.
        t_a = f"wf:{run.name}:nid:A9#a0"
        gw.seed("s0", t_a, running=False,
                pending=[{"admission_id": "a-n0", "status": "queued"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None):
            rows = wf._settle_session_titles(
                run, [absent, home], [t_a], why="leg-viii-absent")
        check("(viii) a DEFINITE-ABSENT first home (no state.db) falls through: the "
              "runner-home row is reached and settled — on origin/main the walk "
              "breaks on store_absent and the row stays revivable",
              rows == [{"title": t_a, "settled": True, "phase": "settled_after_dial"}],
              f"rows={rows}")
        # B. store_unopenable first base: same law, the other permanent shape.
        t_b = f"wf:{run.name}:nid:A9#a1"
        gw.seed("s1", t_b, running=False,
                pending=[{"admission_id": "a-n1", "status": "queued"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None):
            rows = wf._settle_session_titles(
                run, [unopen, home], [t_b], why="leg-viii-unopen")
        check("(viii) an UNOPENABLE first home (a file sqlite cannot read) falls "
              "through identically — definite absence is definite absence",
              rows == [{"title": t_b, "settled": True, "phase": "settled_after_dial"}],
              f"rows={rows}")
        # C. width pin: a home that ANSWERS (ambiguous_rows) stops the walk —
        # the runner-home copy of the title must stay untouched, and the
        # recorded phase stays the custody answer, not the second home's.
        amb = Path(td) / "home-amb"
        amb.mkdir()
        am = FakeGateway(amb, verbs={"session.interrupt"})   # no socket: none dialled
        t_c = f"wf:{run.name}:nid:A9#a2"
        am.seed("x0", t_c, running=False)
        am.seed("x1", t_c, running=False)                    # two rows: ambiguous
        gw.seed("s2", t_c, running=False,
                pending=[{"admission_id": "a-n2", "status": "queued"}])
        frames_before = len(gw.sock_frames)
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None):
            rows = wf._settle_session_titles(
                run, [amb, home], [t_c], why="leg-viii-amb")
        check("(viii) the cure is the ABSENCE family, not 'any failure': an "
              "ambiguous-rows answer is an ANSWER — the walk stops there, the "
              "runner-home row is never dialled",
              rows == [{"title": t_c, "settled": False, "phase": "ambiguous_rows"}]
              and len(gw.sock_frames) == frames_before
              and gw.sessions["s2"]["ended_at"] is None
              and gw.live_queue("s2") == [{"admission_id": "a-n2", "status": "queued"}],
              f"rows={rows} frames={gw.sock_frames[frames_before:]}")
        # D. every home definite-absent, no row anywhere: bounded (ONE try per
        # home) and honestly recorded — the last home's absence phase rides
        # the row, and no dial happened.
        t_d = f"wf:{run.name}:nid:A9#a3"
        gw.seed("s3", t_d, running=False,
                pending=[{"admission_id": "a-n3", "status": "queued"}])
        frames_before = len(gw.sock_frames)
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None):
            rows = wf._settle_session_titles(
                run, [absent, unopen], [t_d], why="leg-viii-none")
        check("(viii) all-absent homes stay bounded and honest: settled false, the "
              "final absence phase, zero dials (never an unbounded home walk)",
              rows == [{"title": t_d, "settled": False, "phase": "store_unopenable"}]
              or (rows == [{"title": t_d, "settled": False,
                            "phase": rows[0]["phase"]}]
                  and rows[0]["settled"] is False
                  and (rows[0]["phase"] == "store_absent"
                       or rows[0]["phase"].startswith("store_unopenable")))
              and len(gw.sock_frames) == frames_before
              and gw.live_queue("s3") != [],
              f"rows={rows}")


# ============================================================================
# (x) est-sy342.124 FU-C — the B2 terminal gate pays ONLY for `status`. The
# gate's sole read of the run is `run_state(run).get("status")`; the default
# telemetry=True additionally reads the clock ledger and folds a per-node
# clock/accounting payload that nobody on this path touches, and it runs on
# EVERY exit with open rows — SIGTERM included — before the first child
# signal. The leg spies the call, demands the flag, and pins the decision is
# unchanged by the flag: same terminal verdict under both reads (the fold
# provably does not feed `status` — run_state computes status BEFORE the
# telemetry branch), the settle still fires off it, and the queue still
# drains. Reversal: drop telemetry=False from the gate and check one reddens
# (calls=[{}]).
# ============================================================================
def leg_x():
    global GW
    with TemporaryDirectory(prefix="sy342-113-x-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNT2"
        home.mkdir(); run.mkdir()
        seed_terminal(run)
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        title = f"wf:{run.name}:nid:T1#a0"
        gw.seed("s0", title, running=False,
                pending=[{"admission_id": "a-q", "status": "queued"}])
        seen = []
        # wf spec-loads its wfcommon copy under a private name (sibling-
        # isolation, wf.py:38-58): patch THAT module, not a bare second import
        # (same law as tests/test_steer_truth_0924.py's door-side pin).
        wc = wf.wfcommon
        real = wc.run_state

        def spy(p, **kw):
            seen.append(dict(kw))
            return real(p, **kw)
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None), \
                patch.object(wc, "run_state", spy):
            wf._end_run_turns(meta_for(run), why="leg-x")
        check("(x) the B2 gate calls run_state exactly once and with telemetry=False: "
              "a status-only read must not pay for the clock ledger or the telemetry "
              "fold on an exit path that runs before the first child signal",
              len(seen) == 1 and seen[0].get("telemetry") is False,
              f"calls={seen}")
        check("(x) the flag changes nothing the gate reads: the terminal close was "
              "still derived (settle ran: one event, row settled, queue drained)",
              len(settle_events(run)) == 1
              and settle_events(run)[0]["rows"] == [
                  {"title": title, "settled": True, "phase": "settled_after_dial"}]
              and gw.live_queue("s0") == [],
              f"ev={settle_events(run)} q={gw.sessions['s0']['pending']}")
        st_on = real(Path(run))
        st_off = real(Path(run), telemetry=False)
        check("(x) direct readback: run_state's `status` is identical with the fold "
              "on and off (the telemetry branch only enriches node clocks — the "
              "gate's telemetry=False is a cost cut, not a decision change)",
              st_on is not None and st_off is not None
              and st_on["status"] == st_off["status"] == "failed",
              f"on={st_on and st_on.get('status')} off={st_off and st_off.get('status')}")
        gw.stop_socket()


# ============================================================================
# (ix) est-sy342.124 FU4 — the CANCEL-RAISES face, the shape mutation M5
# (delete the per-title belt) survived on #937: no leg ever made
# `cancel_attempts` raise, because `_gateway_turn_settle` catches that raise
# internally today and nothing forced a raise past it. Two layers, each
# pinned so its own removal reddens a check: (A) a raise inside the
# canonical dial is recorded INSIDE the settle leg (cancel_reason names the
# type; with no second channel the honest phase is no_channel; the row
# survives untouched), and (B) a raise that escapes the settle leg AT ALL is
# taken by the per-title belt in `_settle_session_titles` as
# `settle_fault:<Type>` — the pass never propagates, the event still rides.
# ============================================================================
def leg_ix():
    global GW
    class Boom(Exception):
        pass
    with TemporaryDirectory(prefix="sy342-113-ix-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNX"
        home.mkdir(); run.mkdir()
        seed_terminal(run)
        gw = GW = FakeGateway(home)        # the socket is NEVER started
        t_a = f"wf:{run.name}:nid:R1#a0"
        gw.seed("s0", t_a, running=True,
                pending=[{"admission_id": "a-x0", "status": "queued"}])

        def raiser(rows, h):
            raise Boom("cancel exploded")
        fake_wake = type("BoomMod", (), {
            "cancel_attempts": staticmethod(raiser), "SCHEMA": "boom"})()
        escaped = None
        rec = None
        with _env({"HERMES_HOME": str(home)}), wake_env(gw, home, wake=fake_wake):
            try:
                rec = wf._gateway_turn_settle(t_a, home)
            except Exception as exc:                          # noqa: BLE001
                escaped = exc
        check("(ix) a cancel that RAISES on the canonical channel never escapes the "
              "settle leg: no crash, settled false, the exception TYPE recorded as "
              "cancel_reason, no second channel answered — the honest no_channel, "
              "the row and its queue untouched",
              escaped is None and rec is not None and rec["settled"] is False
              and rec["phase"] == "no_channel"
              and rec.get("cancel_reason") == "Boom"
              and gw.sessions["s0"]["ended_at"] is None
              and gw.live_queue("s0") != [],
              f"escaped={escaped!r} rec={rec}")
        with _env({"HERMES_HOME": str(home)}), wake_env(gw, home, wake=fake_wake):
            rows = wf._settle_session_titles(run, [home], [t_a], why="leg-ix-raise")
        check("(ix) the raise face through the ONE settle pass: the unsettled row "
              "rides its session.settle event (a recorded fact, never a lie, "
              "never a hole in the event)",
              rows == [{"title": t_a, "settled": False, "phase": "no_channel"}]
              and len([e for e in settle_events(run)
                       if e.get("why") == "leg-ix-raise"]) == 1,
              f"rows={rows}")
        # B — the belt (M5's victim): a raise that escapes the settle LEG is
        # taken per title; deleting the belt walks the raise out of a
        # never-raises path and reddens exactly this check.
        t_b = f"wf:{run.name}:nid:R1#a1"

        def belt_hole(title, h):
            raise Boom("leg dead")
        escaped = None
        rows2 = None
        with _env({"HERMES_HOME": str(home)}), wake_env(gw, home, wake=fake_wake), \
                patch.object(wf, "_gateway_turn_settle", belt_hole):
            try:
                rows2 = wf._settle_session_titles(run, [home], [t_b],
                                                  why="leg-ix-belt")
            except Exception as exc:                          # noqa: BLE001
                escaped = exc
        check("(ix) the per-title belt turns ANY settle-leg raise into a recorded "
              "settle_fault row — the pass never propagates (M5: delete the belt "
              "and this check reddens; the raise leaves the pass and the row "
              "shape moves)",
              escaped is None and rows2 == [
                  {"title": t_b, "settled": False, "phase": "settle_fault:Boom"}],
              f"escaped={escaped!r} rows={rows2}")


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
    for leg in (leg_i, leg_ii, leg_iii, leg_iv, leg_v, leg_vi, leg_vii,
                leg_viii, leg_ix, leg_x, leg_wiring):
        try:
            leg()
        except AttributeError as exc:           # RED on origin/main, leg (ii)'s hook
            check(f"{leg.__name__}: present on origin/main (RED: missing symbol)",
                  False, str(exc))
        except Exception as exc:                # a crash is a failure, never a pass
            check(f"{leg.__name__}: completed", False, f"{type(exc).__name__}: {exc}")
    print(("ALL PASS" if fails == 0 else f"{fails}/{total} FAILED"))
    sys.exit(0 if fails == 0 else 1)
