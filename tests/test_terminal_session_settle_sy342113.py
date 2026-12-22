#!/usr/bin/env python3
"""est-sy342.113: no boot may revive a workflow child turn that belongs to a
TERMINAL run or to a superseded attempt of a live run.

THE DISEASE (field, three instances on the 2026-12-09 14:19Z and 17:58Z gateway
boots): run 20990101-000082-fixturexxxxxx went terminal at 06:26:41Z (run.blocked,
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

est-sy342.125 (this file's follow-up lap on the #941 MERGE review): (viii) grows
a C-prime face that pins the LOCK width (a BEGIN EXCLUSIVE first home is an
answer — the walk stops; MB4 reddens exactly it); leg (i)'s queue claim moves to
a PRE-BOOT read (the boot's own replay also drains — a post-boot read is
vacuous under MA); the settle row grows per-home `phases` (review 6 — the first
home's absence stays on the record after a fall-through); (xi) pins the
_settle_superseded_spawns docstring law; (xii) captures the REAL read-failure
shape hermetically — 776 = SQLITE_READONLY_ROLLBACK, the code the field actually
shows, not the DBMOVED name #941 cited — and pins its classification (review
7); (xiii) bounds the socket-fallback wait with ONE shared deadline per settle
pass (FU1 — origin/main pays the window per row); (xiv) pins the run_child call
site BEHAVIOURALLY, ordering included (FU3 — the source-text pin alone cannot
see a call that does not happen or lands after Popen).

est-sy342.138 (this file's follow-up lap on the #951 MERGE verdict): the marker
leg's claim is narrowed to what it can observe (xv) — the child's read proves the
settle RAN and ended the prior row before the child looked, never the order
against `Popen` (only the seam spy orders that); the shared window moves to an
anchor set at the FIRST dial, so a row's own pre-dial work cannot eat the first
row's window (xvi); the row's own window is the CAP on every shared-deadline
face, absolute or lazily anchored (xvii); and the terminal gate takes its own
held-flock answer instead of spawning a lock-probe child, with the decision
identical on the held, released and renamed-lock faces (xviii).

est-sy342.149 FU-A (this lap): the (xix) leg pins that held-flock answer to
the INODE — this process's flock rides a renamed-away lock path and a fresh
uncontended file sits at the run's path (the #44 stranded-corpse face); the
`noinode` mutant — claim busy on any open fd — reddens (xix) alone (72/72 at
#965's head pinned nothing).

est-sy342.164 (this lap, #976's untaken follow-ups): (xv) FU-1(b) SKIPs with a
printed reason when an unpacked release ZIP has neither home of the #951 note,
and stays strict in a checkout (FU-R5); leg (xx) restores the POSITIVE default
$HERMES_HOME/gateway.sock dial that FU-5's explicit naming retired (FU-R4);
the SOCK_BIND_DIRS registry is auto-collected through a socket.bind wrap, so a
bind that skips registration cannot hide from the (wiring) FU-5 pin (FU-R3);
the (wiring) FU-γ label names the unset face as the module-top note does
(FU-R6).

est-sy342.172 (this lap, #19 review follow-ups): the (xv) FU-1(b) SKIP line
prints only OUTSIDE a checkout, so the checkout face that loses both #951 homes
FAILs without also claiming to be an unpacked release ZIP (FU-b); the
socket.bind wrap skips abstract-namespace AF_UNIX addresses (leading NUL),
whose `Path(...).parent` is `.` and would fail the FU-5 /tmp conjunct with a
confusing detail (FU-c). Both pinned.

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
# est-sy342.146 FU-γ: pin the managed-child env for THIS process, at module
# top, before any leg can read it. WORKFLOW_CHILD_MANAGED=0 is the ONLY off
# value (wf.py `_child_managed_requested`, ~L12894): UNSET means managed ON
# (auto — the measured capability decides). So a bare run with the variable
# unset reddens leg (xiv) exactly like a seat that exports 1 (this lane's
# host does; scripts/suite.py exports 0 for its children): the REAL
# _cli_help_probe fires before run_child's spawn does — popen_entry becomes
# [None, ts], the pre-spawn placeholder the hook never saw — and the leg
# reddens at ANY load (measured on origin/main's bytes: red 3/3 unset,
# 1/1 with =1 — FU-R1, HOLD 7583646865). The leg's own _env manages only the
# HERMES_*/WORKFLOW_* runtime keys, so it never covered this. The pin cures
# both cases and makes the file seat-independent; the (wiring) FU-γ check
# below refuses its removal.
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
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


# FU-5 (est-sy342.153): bind(2) caps an AF_UNIX path at ~108 bytes, and a lane
# may export a DEEP TMPDIR — the recorded deep-TMPDIR run of this file at
# #966's head reddened TWELVE legs with `OSError: AF_UNIX path too long`
# (w8-base-settle-deeptmp.log), only (viii)'s socket immune because FU-6 had
# given it a /tmp dir. Every bound path in this file therefore lives in a
# SHORT, fixed dir of the file's own — never a leg's TMPDIR-derived home — and
# the (wiring) FU-5 check below refuses a bound path that grows long or lands
# back under TMPDIR.
#
# FU-R3 (est-sy342.164): the registry is NOT opt-in. socket.bind is wrapped
# for this process, so every AF_UNIX bind records its directory in
# SOCK_BIND_DIRS automatically — a future leg that binds and forgets to
# register is still visible to the (wiring) FU-5 check (the HOLD's "invisible
# to FU-5" face is closed by the wrap, not by memory). The two sites that
# appended by hand (the fake gateway's start_socket and leg (iii)'s stale
# socket) now rely on the wrap, and the (wiring) FU-5 check binds its own
# never-registered probe socket to prove a forgetful bind cannot hide.
import itertools as _it
_SOCK_HOME_DIR = TemporaryDirectory(prefix="s", dir="/tmp")
_SOCK_N = _it.count()
SOCK_BIND_DIRS = []           # every dir this file ever bind()s a unix socket in

_REAL_BIND = socket.socket.bind


def _auto_register_bind(self, address):
    # FU-R3: registration at the bind seam itself, so the registry cannot
    # under-report; non-AF_UNIX binds pass through untouched.
    if self.family == socket.AF_UNIX:
        _addr = os.fsdecode(os.fspath(address))
        # FU-c (est-sy342.172): an abstract-namespace address (leading NUL)
        # names no filesystem path — Path("\0name").parent is "." — so it is
        # not a directory the FU-5 /tmp conjunct can judge. Skip it; a leg
        # that ever binds one stays out of SOCK_BIND_DIRS instead of poisoning
        # the all() conjunct with a bare ".".
        if not _addr.startswith("\0"):
            SOCK_BIND_DIRS.append(str(Path(_addr).parent))
    return _REAL_BIND(self, address)


socket.socket.bind = _auto_register_bind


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
        self.sock_path = Path(_SOCK_HOME_DIR.name) / f"gw-{next(_SOCK_N)}.sock"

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
        self._srv.bind(str(self.sock_path))    # FU-R3: the wrap registers the dir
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


def srow(title, settled, phase, phases):
    """The est-sy342.125 settle-row shape: every home's phase, in home order,
    plus the final phase the walk answered with."""
    return {"title": title, "settled": settled, "phase": phase,
            "phases": list(phases)}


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
            queue_at_exit = gw.live_queue("s0")
        gw.shutdown(time.time() + 60)
        revived = gw.boot(time.time() + 61)
        check("(i) a terminal run's un-ended #a0 leaves the settle pass NOT revivable: "
              "the boot starts no turn",
              revived == [] and gw.sessions["s0"]["turn_started"] == 0,
              f"revived={revived}")
        check("(i) the settle drains the pending queue AT THE EXIT — read BEFORE boot(): "
              "the boot's own revived turn also replays-and-drains the queue, so a "
              "post-boot read goes vacuous under mutation MA (est-sy342.125 review 4); "
              "the queue also stays drained across the restart",
              queue_at_exit == [] and gw.live_queue("s0") == [],
              f"queue_at_exit={queue_at_exit} after_boot={gw.sessions['s0']['pending']}")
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
              and se[0]["rows"] == [srow(title, True, "settled_after_dial",
                                         ["settled_after_dial"])],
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
                  rows == [srow(prior, True, "cancel_settled", ["cancel_settled"])],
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
        stale = Path(_SOCK_HOME_DIR.name) / "stale.sock"   # FU-5: short home, not the deep leg home
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(stale))                                  # FU-R3: the wrap registers the dir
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
              and se[0]["rows"][0]["phase"].startswith("cancel_dial_failed:")
              and se[0]["rows"][0]["phases"] == [se[0]["rows"][0]["phase"]],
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
              any(r == srow(ended, True, "already_terminal", ["already_terminal"])
                  for r in rows)
              and gw.rpc_calls == []
              and [f["params"]["session_id"] for f in gw.sock_frames] == ["s4"]
              and len(settle_events(run)) == 1
              and settle_events(run)[0]["rows"] == [
                  srow(ended, True, "already_terminal", ["already_terminal"]),
                  srow(marked_row, True, "settled_after_dial", ["settled_after_dial"])],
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
    # FU-6 (est-sy342.141, carried from est-sy342.133 FU-6): the gateway socket
    # gets its OWN short scratch dir. bind(2) caps an AF_UNIX path at ~108 bytes,
    # and the socket used to ride `home` — inside this leg's TemporaryDirectory,
    # i.e. under the CALLER's TMPDIR, which a lane may set to a deep worktree
    # path. Measured on origin/main with a 90-byte TMPDIR: 10 of this file's 25
    # checks died as `OSError: AF_UNIX path too long`, this leg among them
    # (`FAIL leg_viii: completed :: OSError: AF_UNIX path too long`). A socket is
    # a transport, not state, so it moves; `home` stays the HERMES_HOME and every
    # state.db assertion below is byte-identical. The other legs' sockets are the
    # same defect and are named in the PR body for est-sy342.138's lane.
    with TemporaryDirectory(prefix="sy342-113-viii-") as td, \
            TemporaryDirectory(prefix="hw113v-", dir="/tmp") as sock_home:
        absent = Path(td) / "home-absent"
        absent.mkdir()                       # a real dir, NO state.db
        unopen = Path(td) / "home-unopen"
        unopen.mkdir()
        (unopen / "state.db").write_bytes(b"not a database at all")
        home, run = Path(td) / "home-run", Path(td) / "RUNH"
        home.mkdir(); run.mkdir()
        seed_terminal(run)                   # terminal: the exit shape is legit
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.sock_path = Path(sock_home) / "gw.sock"
        gw.start_socket()
        check("(viii) FU-6: the gateway socket binds under a short directory the leg "
              "owns, NOT under the caller's TMPDIR — AF_UNIX caps the path at ~108 "
              "bytes, so a deep lane TMPDIR turned this leg red on the bind alone "
              "(reversal: drop the sock_path line and this check reddens anywhere, "
              "while a long TMPDIR additionally kills the leg)",
              gw.sock_path.parent == Path(sock_home)
              and not str(gw.sock_path).startswith(str(Path(td)))
              and len(os.fsencode(gw.sock_path)) < 60,
              f"sock={gw.sock_path} leg_scratch={td}")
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
              "breaks on store_absent and the row stays revivable; the event now "
              "keeps the FIRST home's phase too (est-sy342.125 review 6)",
              rows == [srow(t_a, True, "settled_after_dial",
                            ["store_absent", "settled_after_dial"])],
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
              "through identically — definite absence is definite absence — with "
              "ITS message on the phases record, never a bare label",
              len(rows) == 1 and rows[0]["title"] == t_b
              and rows[0]["settled"] is True and rows[0]["phase"] == "settled_after_dial"
              and len(rows[0]["phases"]) == 2
              and rows[0]["phases"][0].startswith("store_unopenable:")
              and rows[0]["phases"][0] != "store_unopenable"
              and rows[0]["phases"][1] == "settled_after_dial",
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
              rows == [srow(t_c, False, "ambiguous_rows", ["ambiguous_rows"])]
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
              "FINAL home's absence phase WITH its message (a bare 'store_unopenable' "
              "is not a reachable phase — est-sy342.125 review 3 dropped that dead "
              "disjunct, which ORed past every content check), every home's phase on "
              "the record (phases[0] is the first home's store_absent — review 6), "
              "zero dials (never an unbounded home walk), the row survives",
              rows == [srow(t_d, False, rows[0]["phase"],
                             ["store_absent", rows[0]["phase"]])]
              and rows[0]["phase"].startswith("store_unopenable:")
              and rows[0]["phase"] != "store_unopenable"
              and len(gw.sock_frames) == frames_before
              and gw.live_queue("s3") != [],
              f"rows={rows}")
        # C' (est-sy342.125 review 1): the LOCK width, pinned. A first home
        # whose store sits under a live BEGIN EXCLUSIVE writer answers
        # `read_failed:OperationalError` (sqlite "database is locked" — the
        # probe at lane t/probe/probe_shapes.py measured 5.01 s at timeout 5,
        # instant at the settle's own bounded read). A lock is an ANSWER: the
        # walk MUST stop there, and the row MUST record it, never the next
        # home's. MB4 (walk also on read_failed:*) reddens exactly this check.
        lock = Path(td) / "home-lock"
        lock.mkdir()
        ldb = lock / "state.db"
        lc = sqlite3.connect(ldb)
        lc.execute(SCHEMA)
        lc.execute("insert into sessions (id,title) values ('l','wf:x:other#z')")
        lc.commit()
        holder = sqlite3.connect(ldb)
        holder.execute("begin exclusive")          # held across the whole leg
        t_c2 = f"wf:{run.name}:nid:A9#a5"
        gw.seed("s5", t_c2, running=False,
                pending=[{"admission_id": "a-n5", "status": "queued"}])
        frames_before = len(gw.sock_frames)
        real_connect = sqlite3.connect

        def _leg_connect(*a, **k):
            # The production read uses the DEFAULT 5 s busy timeout (wf.py's
            # _title_rows comment); the leg shrinks only that wait, never the
            # shape: the ro read against the EXCLUSIVE holder still raises
            # OperationalError('database is locked'), just at 0.05 s.
            if a and isinstance(a[0], str) and "?mode=ro" in a[0]:
                k["timeout"] = 0.05
            return real_connect(*a, **k)
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None), \
                patch.object(sqlite3, "connect", _leg_connect), \
                patch.object(wf.time, "sleep", lambda s: None):
            rows = wf._settle_session_titles(
                run, [lock, home], [t_c2], why="leg-viii-lock")
        holder.close()
        check("(viii) C': a LOCKED first home is an answer, not an absence — the "
              "walk stops on read_failed:OperationalError, the locked home's phase "
              "is the recorded phase (never the second home's), zero dials, the "
              "runner-home row untouched (MB4: walking on read_failed reddens this)",
              rows == [srow(t_c2, False, "read_failed:OperationalError",
                            ["read_failed:OperationalError"])]
              and len(gw.sock_frames) == frames_before
              and gw.sessions["s5"]["ended_at"] is None
              and gw.live_queue("s5") == [{"admission_id": "a-n5", "status": "queued"}],
              f"rows={rows} frames={gw.sock_frames[frames_before:]}")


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
                  srow(title, True, "settled_after_dial", ["settled_after_dial"])]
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
              rows == [srow(t_a, False, "no_channel", ["no_channel"])]
              and len([e for e in settle_events(run)
                       if e.get("why") == "leg-ix-raise"]) == 1,
              f"rows={rows}")
        # B — the belt (M5's victim): a raise that escapes the settle LEG is
        # taken per title; deleting the belt walks the raise out of a
        # never-raises path and reddens exactly this check.
        t_b = f"wf:{run.name}:nid:R1#a1"

        def belt_hole(title, h, **kw):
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
                  srow(t_b, False, "settle_fault:Boom", ["settle_fault:Boom"])],
              f"escaped={escaped!r} rows={rows2}")


# ============================================================================
# (xi) est-sy342.125 review 2 — the `_settle_superseded_spawns` docstring
# promised "`no_row` retries once per remaining home" while the code (since
# est-sy342.124 FU-B, in-receipt) falls through the WHOLE definite-absence
# family. Prose that a mutation battery cannot see is a lie waiting to
# happen: pin the law the code enacts. Reversal: rename the family back to
# the lone `no_row` and this check reddens while every behavioural leg stays
# green — which is exactly the disease.
# ============================================================================
def leg_xi():
    doc = wf._settle_superseded_spawns.__doc__ or ""
    check("(xi) the superseded-spawn docstring names the definite-absence FAMILY "
          "as what retries, not the stale lone `no_row` (est-sy342.125 review 2)",
          "definite-absence family" in doc
          and "`no_row` retries once per remaining" not in doc,
          doc[:200])


# ============================================================================
# (xii) est-sy342.125 review 7 — the #941 body cited "SQLITE_READONLY_DBMOVED"
# on the estate core's fresh-DB shape UNPROVEN. Hermetic capture: a writer
# dies mid-transaction (os._exit: hot journal, no rollback) and the journal
# file cannot be read (chmod 000 — the crash-permissions face). The mode=ro
# read the settle path performs must then WRITE (roll the journal back) and
# cannot: OperationalError('attempt to write a readonly database'). What the
# field ACTUALLY carries is recorded as the answer: extended code 776
# (SQLITE_READONLY_ROLLBACK = 8 | 3<<8), NOT 1032 (SQLITE_READONLY_DBMOVED =
# 8 | 4<<8). The measured law, per the #951 re-review: 1032 IS producible — a
# long-lived rw connection that writes after its db file has been unlinked
# raises the same message — but it is NOT reachable on the settle's read path,
# which opens a fresh `mode=ro` connection per read and only SELECTs (journal
# readable: read OK; journal unlinked: read OK; journal unreadable: 776). The
# named-code claim is therefore DROPPED, and the classification holds either
# way, because 776 and 1032 carry the IDENTICAL message; what the pins read is
# the class, the message, and the classifier's decision — the code number
# itself is reported, not asserted: sqlite builds vary the extended-code face,
# the message is what the walk depends on.
# ============================================================================
def leg_xii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-xii-") as td:
        bhome = Path(td) / "home-b5"
        bhome.mkdir()
        db = bhome / "state.db"
        con = sqlite3.connect(db)
        con.execute(SCHEMA)
        con.execute("insert into sessions (id,title) values ('b1','wf:x:dead#z')")
        con.commit()
        con.close()
        subprocess.run([sys.executable, "-c",
                        "import sqlite3, os;"
                        f"c = sqlite3.connect({str(db)!r});"
                        "c.execute('begin');"
                        "c.execute(\"delete from sessions where id='b1'\");"
                        "os._exit(9)"])
        jn = bhome / (db.name + "-journal")
        check("(xii) the dead writer leaves a hot journal (the shape the capture builds on)",
              jn.exists(), str(list(bhome.iterdir())))
        jn.chmod(0o000)                    # unreadable: the reader must roll back, cannot
        err = None
        try:
            ro = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                ro.execute("select id, ended_at from sessions").fetchall()
            finally:
                ro.close()
        except sqlite3.Error as exc:
            err = exc
        check("(xii) capture: the mode=ro read over the un-readable hot journal RAISES — "
              "the real field shape is OperationalError('attempt to write a readonly "
              "database'); the recorded extended code on this seat is 776 = "
              "SQLITE_READONLY_ROLLBACK, not 1032 = SQLITE_READONLY_DBMOVED: the #941 "
              "named-code claim is dropped, the true shape captured (a readable journal "
              "and a vanished one both read — only the unreadable one raises)",
              err is not None and type(err) is sqlite3.OperationalError
              and "attempt to write a readonly database" in str(err),
              f"err={type(err).__name__ if err else None}: {err} "
              f"code={getattr(err, 'sqlite_errorcode', None) if err else None}")
        check("(xii) classification: the captured shape is NOT a named permanent "
              "absence — _store_unopenable says no, so the walk keeps the bounded "
              "retry ladder on it (read_failed), exactly the honesty the review "
              "demanded before citing",
              err is not None and wf._store_unopenable(err) is False,
              f"err={err!r}")
        # And the walk itself over the captured store: an ANSWER (read_failed)
        # stops the walk; the runner home's row stays untouched — a read failure
        # is no absence, so no fall-through.
        home, run = Path(td) / "home-run", Path(td) / "RUNL12"
        home.mkdir(); run.mkdir()
        seed_terminal(run)
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        t = f"wf:{run.name}:nid:DB#a0"
        gw.seed("s0", t, running=False,
                pending=[{"admission_id": "a-db", "status": "queued"}])
        with _env({"HERMES_HOME": str(home), "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None), \
                patch.object(wf.time, "sleep", lambda s: None):
            rows = wf._settle_session_titles(run, [bhome, home], [t],
                                             why="leg-xii-walk")
        check("(xii) the captured store through the walk: phase read_failed:OperationalError, "
              "settled false, walk stopped (no dial, row + queue untouched) — the review's "
              "predicted behaviour, now with the capture behind it",
              rows == [srow(t, False, "read_failed:OperationalError",
                            ["read_failed:OperationalError"])]
              and gw.sock_frames == [] and gw.live_queue("s0") != [],
              f"rows={rows} frames={gw.sock_frames}")
        gw.stop_socket()


# ============================================================================
# (xiii) est-sy342.125 FU1 — the exit-time socket-fallback wait was bounded
# PER ROW: a runner exit with N unconfirmed rows paid `_GATEWAY_SETTLE_WAIT_S`
# for every one of them (30 s each on the production default — three open
# rows at a Ctrl-C cost half a minute of exit-path before the first child
# signal was reaped). The pass now shares ONE readback deadline: the first
# row gets the window, a late row gets the remainder (zero after the window),
# and the dial stays fair — every row is dialled, the WAIT is what the
# deadline shortens, never the attempt. Fake-clock leg: count the wait ticks
# and the simulated elapsed; no wall-clock dependency.
# ============================================================================
def leg_xiii():
    global GW
    with TemporaryDirectory(prefix="sy342-113-xiii-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNFU1"
        home.mkdir(); run.mkdir()
        seed_terminal(run)
        gw = GW = FakeGateway(home, answer_socket=False)   # socket acks, never ends the row
        gw.start_socket()
        titles = [f"wf:{run.name}:nid:W{i}#a0" for i in (1, 2, 3)]
        for i, t in enumerate(titles):
            gw.seed(f"s{i}", t, running=False,
                    pending=[{"admission_id": f"a-{i}", "status": "queued"}])
        state = {"now": time.monotonic(), "ticks": 0}

        def fake_mono():
            return state["now"]

        def adv(s):                         # a tick that advances the fake clock
            state["ticks"] += 1             # exactly as the real sleep would:
            state["now"] += s               # every tick is one wait tick, and
        with _env({"HERMES_HOME": str(home),                   # the deadline is the
                   "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None, wait=2.0), \
                patch.object(wf.time, "monotonic", fake_mono), \
                patch.object(wf.time, "sleep", adv):
            t0 = time.monotonic()
            rows = wf._settle_session_titles(run, [home], titles, why="fu1:exit")
            elapsed = time.monotonic() - t0
        check("(xiii) FU1: every unconfirmed row is dialled once and recorded honestly "
              "(settled false, phase cancel_dialled + the ack) — the deadline shortens "
              "waits, not attempts",
              len(rows) == 3 and len(gw.sock_frames) == 3
              and all(r["settled"] is False and r["phase"] == "cancel_dialled"
                      and r["phases"] == ["cancel_dialled"] for r in rows),
              f"rows={rows} frames={gw.sock_frames}")
        check("(xiii) FU1 RED on origin/main: three rows × one window pay 6+ wait ticks "
              "and ~3 windows of real exit-path; the shared pass deadline caps the pass "
              "at one window (2.0 s here => <=5 ticks) regardless of row count",
              state["ticks"] <= 5 and elapsed <= 2.6,
              f"ticks={state['ticks']} elapsed={elapsed:.2f}")
        check("(xiii) FU1: the pass still rides exactly ONE session.settle event",
              len(settle_events(run)) == 1,
              f"ev={settle_events(run)}")
        gw.stop_socket()


# ============================================================================
# (xiv) est-sy342.125 FU3 — the spawn-seam settle is behavioural, not a
# source-text grep. The real `run_child` spawns a stub hermes over a
# FakeGateway whose state.db carries the ledger-vouched prior attempt row.
# TWO observations pin the call site, because the child's own marker cannot
# order the settle against Popen: the parent's settle beats the stub's
# interpreter start every time (measured — AFTERPOPEN, the call moved to just
# after Popen/register inside `_procs_lock`, left the marker leg green 5/5).
# (1) ORDER: a spy wraps `wf.subprocess.Popen`, reads the prior row's
# `ended_at` at CALL ENTRY (no process exists yet, so there is no race), and
# delegates to the real Popen. AFTERPOPEN reddens exactly this check — the
# ordering claim, observed synchronously. (2) OUTCOME AT THE SEAM: the STUB
# reads the same ended_at at its own start and writes the marker, and the pass
# records its session.settle event. Reversal M7DEL (drop the call) reddens all
# three while every direct-call leg stays green — precisely what the
# source-text pin could not see. The wiring text-pin is kept as the belt.
# ============================================================================
def leg_xiv():
    global GW
    with TemporaryDirectory(prefix="sy342-113-xiv-") as td:
        h = Path(td)
        gw = GW = FakeGateway(h, verbs={"session.interrupt"})
        gw.start_socket()
        gw.seed("s0", "wf:fu3:work#a0", running=False,
                pending=[{"admission_id": "a-hold", "status": "queued"}])
        gw.seed("s1", "wf:fu3:work#a1", running=False,
                pending=[{"admission_id": "a-next", "status": "queued"}])
        stub = h / "hermes_stub.py"
        stub.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sqlite3, sys\n"
            "a = sys.argv[1:]\n"
            "if '--continue' in a:\n"
            "    c = sqlite3.connect(os.environ['XIV_DB'])\n"
            "    e = c.execute('select ended_at from sessions where title=?',\n"
            "                  (os.environ['XIV_TITLE'],)).fetchone()\n"
            "    open(os.environ['XIV_MARKER'], 'w').write(\n"
            "        '1' if (e and e[0] is not None) else '0')\n"
            "    sys.exit(0)\n"
            "sys.exit(0)\n")
        stub.chmod(0o755)
        run = h / "runs" / "fu3"
        (run / "nodes").mkdir(parents=True)
        (run / "gates").mkdir()
        node = {"id": "work", "type": "agent", "goal": "fu3 lifecycle"}
        (run / "graph.json").write_text(json.dumps({"name": "fu3", "nodes": [node]}))
        seed_ledger(run, [{"ts": "t", "pid": 12, "role": "child", "node": "work",
                           "index": None, "skey": "wf:fu3:work", "attempt": 0,
                           "purpose": "workflow-runner"}])
        meta = {"_run": run, "hermes_bin": str(stub), "_spawn_n": {},
                "_procs_lock": threading.Lock(), "_procs": {},
                "_stop": threading.Event(), "node_timeout": 15}
        os.environ["XIV_DB"] = str(gw.db)
        os.environ["XIV_TITLE"] = "wf:fu3:work#a0"
        os.environ["XIV_MARKER"] = str(h / "marker.txt")
        popen_entry = []
        _real_popen = subprocess.Popen

        def _spy_popen(*args, **kwargs):
            # The ordering observation at the seam itself: at call entry the
            # child process does not exist, so what the prior row holds HERE
            # is a synchronous answer to "did the settle run BEFORE Popen".
            cmd = args[0] if args else kwargs.get("args")
            if isinstance(cmd, (list, tuple)) and cmd and str(cmd[0]) == str(stub):
                con = sqlite3.connect(str(gw.db))
                try:
                    r = con.execute("select ended_at from sessions where title=?",
                                    ("wf:fu3:work#a0",)).fetchone()
                finally:
                    con.close()
                popen_entry.append(r[0] if r else None)
            return _real_popen(*args, **kwargs)
        try:
            # FU-5 (est-sy342.153): this leg used to lean on the sock sitting
            # at the production DEFAULT endpoint ($HERMES_HOME/gateway.sock) —
            # exactly the TMPDIR-derived path that overflows bind(2) on a deep
            # lane TMPDIR. The endpoint is now named explicitly; the dial face
            # under test (spawn-seam settle over the fake gateway) is identical.
            with _env({"HERMES_HOME": str(h),
                       "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                    patch.object(wf, "_native_wake", return_value=None), \
                    patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0), \
                    patch.object(wf.subprocess, "Popen", _spy_popen):
                wf.run_child(meta, node, {"work": node}, "fu3 lifecycle", "",
                             None, attempt=1, skey="wf:fu3:work")
            marker = (h / "marker.txt").read_text() if (h / "marker.txt").exists() else ""
        finally:
            for k in ("XIV_DB", "XIV_TITLE", "XIV_MARKER"):
                os.environ.pop(k, None)
        check("(xiv) FU3: the settle ran BEFORE Popen, observed AT the Popen seam — the "
              "spy read the prior attempt's row at call entry, before the process "
              "existed, and it was already ended (ended_at set). Reversal AFTERPOPEN "
              "(the call moved to just after Popen/register inside _procs_lock) reddens "
              "THIS check deterministically, even on the run where the child's own "
              "marker still reads '1'",
              bool(popen_entry) and all(e is not None for e in popen_entry),
              f"popen_entry={popen_entry}")
        check("(xiv) FU3 + est-sy342.138 FU-1: the superseded settle RAN and ended the "
              "prior attempt's row BEFORE THE CHILD READ IT — the stub's own marker is "
              "'1'. That is the settle's OUTCOME at the seam, not its order against "
              "Popen (the marker is written seconds later, in the child's first "
              "seconds: AFTERPOPEN moved the call after Popen/register and this check "
              "stayed green 5/5); the ORDER is the seam spy's claim above. On a settle "
              "that does not run at all the child sees '0' and this leg reddens while "
              "every direct-call leg stays green (reversal M7DEL)",
              marker == "1", f"marker={marker!r}")
        se = [e for e in settle_events(run) if str(e.get("why", "")).startswith("superseded")]
        check("(xiv) FU3: the pass records its session.settle event at the seam with the "
              "settled row, and only the PRIOR attempt was dialled (the current #a1 row "
              "keeps its queued notice)",
              len(se) == 1
              and se[0]["why"] == "superseded node=work index=None attempt=1"
              and se[0]["rows"] == [srow("wf:fu3:work#a0", True, "settled_after_dial",
                                         ["settled_after_dial"])]
              and gw.live_queue("s1") == [{"admission_id": "a-next", "status": "queued"}],
              f"se={se} s1={gw.sessions['s1']['pending']}")
        gw.stop_socket()


# ============================================================================
# (xv) est-sy342.138 FU-1 — the ordering-claim WORDING, pinned mechanically.
# The child marker cannot order the settle against `Popen`: the #951 hold
# measured AFTERPOPEN (the call moved to just after Popen/register inside
# `_procs_lock`) and the marker stayed '1' on 5/5 runs, because the marker is
# written in the child's first seconds — always after the fork. Three shipped
# texts claimed more than that (the MERGE verdict's list): the (xiv) marker
# check, the release fragment, and this file's own header for leg (xii), which
# named the captured read failure by the DBMOVED name the capture disproved. A
# wording site has no behaviour to run, so it gets a text pin over the shipped
# sources: RED on origin/main, where the false claims sit.
# ============================================================================
def leg_xv():
    import re
    src = (ROOT / "tests" / "test_terminal_session_settle_sy342113.py").read_text(encoding="utf-8")
    # The fragment has two shipped homes over its life: `changelog.d/951.md`
    # until the release fold consumes it, then the folded `CHANGELOG.md` entry.
    # Pinning the fragment path alone would make the NEXT release PR red on an
    # introduced failure, so read whichever home exists. FU-R5 (est-sy342.164):
    # an UNPACKED RELEASE ZIP has neither home yet — pack.py ships no
    # changelog.d/ and no release fold has run since the #951 merge, so the leg
    # used to FAIL there (measured at forge/main 4970fcdb: the single red of
    # the ZIP face, 1/79, while the checkout face was 0/79). The folded home is
    # keyed on the entry's FIRST SENTENCE — a marker distinct from the two
    # claim needles below, so a fold that dropped a claim sentence still
    # reddens inside a checkout instead of laundering into a skip. Outside a
    # checkout the leg prints its SKIP reason; inside one, a tree with no home
    # is a FAIL, never a skip — the face under which the claim can expire.
    fp = ROOT / "changelog.d" / "951.md"
    cl = ROOT / "CHANGELOG.md"
    cl_txt = cl.read_text(encoding="utf-8") if cl.exists() else ""
    in_tree = fp.exists()
    folded_home = ("settle-lane follow-ups from the #941 review (est-sy342.125) land"
                   in " ".join(cl_txt.split()))
    frag = fp.read_text(encoding="utf-8") if in_tree else cl_txt
    # The CLAIM is the text, not its layout: flatten the wrapping, then close
    # the Python literal boundaries an adjacent-string claim is split by. And
    # the scanned text EXCLUDES this leg — a negative text pin that names its
    # own needle is a pin that can never move. The cut runs to the next
    # top-level statement, so it holds whatever order the legs land in (a
    # stage that has not added leg (xvi) yet must not break the pin).
    a = src.index("\ndef leg_xv(")
    nl = src.index("\n", a + 1)                        # past the def line
    m = re.search(r"^\S", src[nl + 1:], re.M)
    b = nl + 1 + (m.start() if m else len(src) - nl - 1)
    cut = src[:a] + src[b:]
    flat = " ".join((re.sub(r'"\s*"', "", " ".join(cut.split()))
                    .replace('"', "").replace("#", "")).split())
    ffrag = " ".join(frag.split())
    hdr = flat[:flat.index("def check(")]
    check("(xv) FU-1(c): the header names leg (xii)'s capture for the shape it recorded — the real read-failure code 776 = SQLITE_READONLY_ROLLBACK — and not the DBMOVED name #941 cited",
          "captures the REAL SQLITE_READONLY_DBMOVED shape" not in hdr
          and "776 = SQLITE_READONLY_ROLLBACK, the code the field actually shows" in hdr,
          f"hdr_tail={hdr[-300:]!r}")
    check("(xv) FU-1(a): the (xiv) marker check no longer claims that a settle which 'lands after Popen' would redden it; the marker records the settle's OUTCOME at the seam (it ran, and the prior row was ended before the child read it) and the seam spy owns the ORDER",
          "(or lands after Popen) the child sees" not in flat
          and "That is the settle's OUTCOME at the seam, not its order against Popen" in flat,
          f"tail={flat[flat.index('(xiv) FU3'):][:420]!r}")
    if in_tree or folded_home:
        check("(xv) FU-1(b): the #951 release note — the in-tree fragment today, the folded CHANGELOG entry after a release — reads the ORDER at the `Popen` seam and states plainly that the child's marker cannot order the settle against the spawn; no shipped text still credits the ordering to 'independently by the child observing it'",
              "independently by the child" not in ffrag
              and "the ORDER is read at the `Popen` seam itself" in ffrag
              and "cannot order the settle against the spawn" in ffrag,
              f"tail={ffrag[-300:]!r}")
    else:
        check("(xv) est-sy342.164 FU-R5: FU-1(b) takes its SKIP only OUTSIDE a checkout — a tree with .git that finds neither home (no changelog.d/951.md fragment, no folded #951 bullet in CHANGELOG.md) has lost the claim outside a release fold and must FAIL, not skip (reversal: delete changelog.d/951.md from a checkout of this head — no fold has consumed it — and THIS check reddens while the ZIP face prints the SKIP below)",
              not (ROOT / ".git").exists(),
              f"no #951 home inside a checkout: {ROOT}")
        # FU-b (est-sy342.172): the SKIP line is true only OUTSIDE a checkout.
        # Inside one, the check above already FAILed and "this is an unpacked
        # release ZIP" would misname the face that actually failed.
        if not (ROOT / ".git").exists():
            print("SKIP (xv) FU-1(b): neither home — changelog.d/951.md is not shipped and the shipped CHANGELOG.md carries no folded #951 entry yet: this is an unpacked release ZIP. The claim stays pinned in every checkout and in every ZIP cut after the release fold.", flush=True)
    # FU-b (est-sy342.172): the FU-1(b) SKIP line above is true only OUTSIDE a
    # checkout. Inside one, the FU-R5 check already FAILed; an unguarded print
    # told that checkout it was "an unpacked release ZIP". The guard has no
    # checkout-side behaviour to run (a checkout always takes the in-tree or
    # folded arm), so it is pinned over the source AST: the SKIP print call
    # must sit inside an `if not (ROOT / ".git").exists():`.
    import ast as _ast

    def _skip_print_guarded(source_text):
        # est-sy342.172 FU-b review: scope the scan to the guard's TRUE body
        # (`If.body`), never the else arm — walking the If itself accepted a
        # print in `else:` as guarded. The else-arm negative control below
        # keeps the scope honest.
        tree = _ast.parse(source_text)
        for _n in _ast.walk(tree):
            if (isinstance(_n, _ast.If)
                    and _ast.unparse(_n.test) == "not (ROOT / '.git').exists()"):
                for _stmt in _n.body:
                    for _i in _ast.walk(_stmt):
                        if (isinstance(_i, _ast.Call)
                                and isinstance(_i.func, _ast.Name)
                                and _i.func.id == "print" and _i.args
                                and isinstance(_i.args[0], _ast.Constant)
                                and isinstance(_i.args[0].value, str)
                                and _i.args[0].value.startswith("SKIP (xv) FU-1(b):")):
                            return True
        return False

    _b_guarded = _skip_print_guarded(src)
    _b_else_control = _skip_print_guarded(
        "if not (ROOT / \".git\").exists():\n"
        "    pass\n"
        "else:\n"
        "    print(\"SKIP (xv) FU-1(b): wrong arm\")\n")
    check("(xv) est-sy342.172 FU-b: the FU-1(b) SKIP line prints only OUTSIDE a checkout — the print call is nested under the TRUE body of `not (ROOT / \".git\").exists()`, so a checkout with neither #951 home FAILs the FU-R5 check and does NOT also claim to be an unpacked release ZIP (reversal: lift the print out of the guard or into its else arm and THIS check reddens)",
          _b_guarded and not _b_else_control,
          f"FU-1(b) SKIP print guarded={_b_guarded} else_control_rejected={not _b_else_control}")
    # The pin must also survive the fold: render the fragment exactly the way
    # the release assembler will, and read the same two claims out of the entry
    # it produces (once the fragment is gone the folded CHANGELOG is the source,
    # which is what `frag` already read). The assembler itself is SOURCE-ONLY
    # (a scripts/*.py row in pack.py's DENIED_PATHS) while this test ships, so the fold
    # face sits behind the checkout guard `script_deps` recognises — the
    # est-sy342.87 / #884 shape — otherwise an unpacked package dies at the
    # load and the sweep in tests/test_package_source_only_756.py reddens
    # (HOLD 7579869083 B1). The face keeps its teeth: CI and every local run
    # execute this file from a checkout, where the guard is true and the
    # frag951_main reversal still reddens it.
    if (ROOT / ".git").exists():
        import importlib.util as _il
        _sp = _il.spec_from_file_location("clga_for_fold", ROOT / "scripts" / "changelog_assemble.py")
        _cl = _il.module_from_spec(_sp)
        _sp.loader.exec_module(_cl)
        folded = _cl.entry(fp.read_text(encoding="utf-8")) if fp.exists() else frag
        ffold = " ".join(folded.split())
        check("(xv) FU-1(b)-fold: the claim survives the release fold — the entry the assembler renders from the fragment carries the same two sentences and still not the false one",
              "independently by the child" not in ffold
              and "the ORDER is read at the `Popen` seam itself" in ffold
              and "cannot order the settle against the spawn" in ffold,
              f"rendered={ffold[-320:]!r}")
    else:
        # est-sy342.149 FU-D: the skip is legitimate only OUTSIDE a checkout.
        # The predicate keys on the checkout guard's own shape — (ROOT / ".git")
        # present (the #956/#965 guard class) — plus the assembler, NOT on
        # changelog.d/965.md: this file's fragment dies at the next release
        # fold, so a fragment-keyed tooth expires there (FU-R2, HOLD
        # 7583646865); the assembler lives the life of the source tree. When
        # THIS branch fires on a tree that has .git AND
        # scripts/changelog_assemble.py, the guard above misfired — the
        # guard-never shape that went 0/0 silently at #965's head — and the
        # fold face must REDDEN, not vanish behind a printed SKIP. The scripts
        # join sits behind the guard operand so script_deps (B1) reads it as
        # reachable only where a checkout is present, the est-sy342.87/#884
        # shape — never by spelling the path non-literally to dodge the scan.
        shipped = ((ROOT / ".git").exists()
                   and (ROOT / "scripts" / "changelog_assemble.py").exists())
        check("(xv) est-sy342.149 FU-D: the fold face skipped OUTSIDE a checkout only — a tree whose .git AND source-only assembler are both present yet took this SKIP has a misfired checkout guard (the guard-never shape) and must fail, not SKIP silently (reversal: force the else inside a checkout and THIS check reddens; the tooth survives every release fold that consumes changelog.d/965.md)",
              not shipped,
              f"fold face skipped while .git and the assembler were present: {shipped}")
        print("SKIP (xv) FU-1(b)-fold: no .git — unpacked-ZIP run, the source-only "
              "assembler is not shipped and the folded CHANGELOG is already read "
              "by the (xv) FU-1(b) claim above", flush=True)
    check("(xv) FU-1: leg (xii)'s inline claim leans on the shape it captured (a read failure is no absence), not on the uncaptured family name",
          "DBMOVED family" not in flat
          and "no absence, so no fall-through" in flat,
          f"ctx={[l for l in src.splitlines() if 'no absence' in l]}")


# ============================================================================
# (xvi) est-sy342.138 FU-2 — the shared readback window was anchored at the
# settle walk's ENTRY, so the first row's OWN pre-dial work (the bounded
# store-read ladder, the #874 canonical cancel budget) was charged against the
# window that exists to give that row time: the hold's probe measured a 1.2 s
# canonical cancel leaving 0.8 s of a 2.0 s window. The window now anchors at
# the FIRST DIAL — the pass hands down a one-slot list and the leg that dials
# fills it with its own cap — which keeps est-sy342.125 FU1's law (ONE window
# of waiting per pass, every row still dialled once) and makes #951's fragment
# sentence "the first row gets the window, late rows the remainder" literally
# true. Fake clock, as (xiii): wait ticks and simulated elapsed, no wall clock.
# ============================================================================
def leg_xvi():
    global GW
    with TemporaryDirectory(prefix="sy342-138-xvi-") as td:
        home, run = Path(td) / "home", Path(td) / "RUNFU2"
        home.mkdir(); run.mkdir()
        seed_terminal(run)
        gw = GW = FakeGateway(home, answer_socket=False)   # acks, never ends the
        gw.start_socket()                                  # row: the wait is paid
        t1 = f"wf:{run.name}:nid:W1#a0"
        gw.seed("s1", t1, running=False,
                pending=[{"admission_id": "a-1", "status": "queued"}])
        st = {"now": 1000.0, "ticks": 0}

        def mono():
            return st["now"]

        def adv(s):                             # every tick is one wait tick, as
            st["ticks"] += 1                    # the real sleep would be
            st["now"] += s

        def costly(rows, h):                    # the canonical channel exists, is
            st["now"] += 1.2                    # used, costs 1.2 s and does NOT
            return {"sessions": [{"session_id": r["session_id"],             # settle
                                  "outcome": "not_delivered",
                                  "reason": "no receipt pair"} for r in rows]}
        wake_costly = type("Costly", (), {
            "cancel_attempts": staticmethod(costly),
            "SCHEMA": {"session_id", "outcome", "reason", "admission_id"}})()
        with _env({"HERMES_HOME": str(home),
                   "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=wake_costly, wait=2.0), \
                patch.object(wf.time, "monotonic", mono), \
                patch.object(wf.time, "sleep", adv):
            rows = wf._settle_session_titles(run, [home], [t1], why="fu2:one-row")
        check("(xvi) FU-2 RED on origin/main: a row whose canonical cancel cost 1.2 s of a 2.0 s window got 0.8 s of wait (2 ticks, the anchor at the walk's entry); the FIRST dial now anchors the window, so the row is waited its full window (4 ticks) and the pass still ends inside pre-dial cost + ONE window (simulated elapsed 3.2 s)",
              st["ticks"] == 4 and abs(st["now"] - 1003.2) < 1e-6,
              f"ticks={st['ticks']} now={st['now']:.2f} rows={rows}")
        check("(xvi) FU-2: shortening the wait never shortens the attempt — the row is dialled once, recorded honestly unsettled at the socket phase, and the canonical channel's own failure rides the record",
              rows == [srow(t1, False, "cancel_dialled", ["cancel_dialled"])]
              and len(gw.sock_frames) == 1
              and len(settle_events(run)) == 1,
              f"rows={rows} frames={len(gw.sock_frames)}")
        # The multi-row face: every row pays its own pre-dial cost, and the pass
        # still pays ONE window of waiting — anchored at the first dial.
        run2 = Path(td) / "RUNFU2B"
        run2.mkdir()
        seed_terminal(run2)
        titles = [f"wf:{run2.name}:nid:W{i}#a0" for i in (1, 2, 3)]
        for i, t in enumerate(titles):
            gw.seed(f"m{i}", t, running=False,
                    pending=[{"admission_id": f"a-{i}", "status": "queued"}])
        st.update(now=2000.0, ticks=0)
        with _env({"HERMES_HOME": str(home),
                   "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=wake_costly, wait=2.0), \
                patch.object(wf.time, "monotonic", mono), \
                patch.object(wf.time, "sleep", adv):
            rows3 = wf._settle_session_titles(run2, [home], titles, why="fu2:three")
        check("(xvi) FU-2 keeps est-sy342.125 FU1's law at the new anchor: three rows cost three dials and exactly ONE window of waiting (4 wait ticks), so the anchor moved the START of the budget and did not enlarge it (origin/main pays 2 ticks here — the window eaten by the first row's cancel)",
              st["ticks"] == 4 and len(gw.sock_frames) == 4
              and all(r["settled"] is False and r["phase"] == "cancel_dialled"
                      for r in rows3)
              and abs(st["now"] - 2005.6) < 1e-6,
              f"ticks={st['ticks']} now={st['now']:.2f} frames={len(gw.sock_frames)}")
        # The contract of the one-slot anchor itself, at the leg seam.
        t4 = f"wf:{run2.name}:nid:W4#a0"
        gw.seed("m4", t4, running=False,
                pending=[{"admission_id": "a-4", "status": "queued"}])
        st.update(now=3000.0, ticks=0)
        anchor = [None]
        with _env({"HERMES_HOME": str(home),
                   "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                wake_env(gw, home, wake=None, wait=2.0), \
                patch.object(wf.time, "monotonic", mono), \
                patch.object(wf.time, "sleep", adv):
            rec = wf._gateway_turn_settle(t4, home, wait_deadline=anchor)
        check("(xvi) FU-2: the anchor is filled by the leg that dials, with that leg's OWN deadline (dial instant + `_GATEWAY_SETTLE_WAIT_S`), so a later row in the pass is capped by it — on origin/main a list deadline is not a deadline at all (`float([None])` explodes or is ignored)",
              anchor == [3002.0] and rec["phase"] == "cancel_dialled"
              and rec["settled"] is False,
              f"anchor={anchor} rec={rec}")
        gw.stop_socket()


# ============================================================================
# (xvii) est-sy342.138 FU-3 — the `_cap` FLOOR on the shared deadline. origin/main
# already wrote `min(wait_deadline, _cap)`, but no leg pinned it: the hold's
# mutation UNCAPPED (drop the `min`) stayed green, so the guard that stops a
# caller-side deadline from resurrecting the unbounded wait was unprotected.
# These faces pin the floor on BOTH deadline shapes (an absolute float, and the
# lazily anchored one-slot list from (xvi)) plus the zero-wait face. Green on
# origin/main BY CONSTRUCTION (the behaviour is unchanged — this closes a
# coverage gap); red under UNCAPPED, and red under IGNORE-CALLER.
# ============================================================================
def leg_xvii():
    global GW
    with TemporaryDirectory(prefix="sy342-138-xvii-") as td:
        home = Path(td) / "home"
        home.mkdir()
        gw = GW = FakeGateway(home, answer_socket=False)
        gw.start_socket()
        t = "wf:xvii:nid:C1#a0"
        gw.seed("c1", t, running=False,
                pending=[{"admission_id": "a-c", "status": "queued"}])
        st = {"now": 1000.0, "ticks": 0}

        def mono():
            return st["now"]

        def adv(s):
            st["ticks"] += 1
            st["now"] += s
            if st["ticks"] > 40:            # an uncapped mutant would otherwise
                raise RuntimeError("UNCAPPED")   # spin the fake clock forever
        for label, wd, want_ticks in (
                ("absolute far-future deadline", st["now"] + 3600.0, 4),
                ("lazily anchored slot seeded 1000 s ahead", [2000.0], 4)):
            st.update(now=1000.0, ticks=0)
            st["err"] = None
            with _env({"HERMES_HOME": str(home),
                       "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                    wake_env(gw, home, wake=None, wait=2.0), \
                    patch.object(wf.time, "monotonic", mono), \
                    patch.object(wf.time, "sleep", adv):
                try:
                    rec = wf._gateway_turn_settle(t, home, wait_deadline=wd)
                except RuntimeError as exc:               # the UNCAPPED guard
                    st["err"], rec = str(exc), {}
            check(f"(xvii) FU-3: the row's own `_GATEWAY_SETTLE_WAIT_S` is the CAP on the {label}: the wait is 4 ticks / 2.0 s, never the caller's horizon (reversal UNCAPPED drops the `min` and pays 3600 s of exit path)",
                  st["err"] is None and st["ticks"] == want_ticks
                  and rec.get("phase") == "cancel_dialled"
                  and rec.get("settled") is False,
                  f"err={st['err']} ticks={st['ticks']} now={st['now']:.1f} rec={rec}")
            if isinstance(wd, list):
                check("(xvii) FU-3: a leg that could NOT use the shared anchor (its own window ended first) leaves the anchor as it found it — the pass keeps the earliest deadline, not the latest",
                      wd == [2000.0], f"anchor={wd}")
        # An expired deadline is a ZERO wait on both shapes — the row is still
        # dialled (the deadline shortens waits, never attempts) and the shared
        # anchor is not overwritten by a leg that could not use it.
        for label, wd in (("absolute", 999.0), ("lazily anchored slot", [999.0])):
            st.update(now=1000.0, ticks=0)
            with _env({"HERMES_HOME": str(home),
                       "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                    wake_env(gw, home, wake=None, wait=2.0), \
                    patch.object(wf.time, "monotonic", mono), \
                    patch.object(wf.time, "sleep", adv):
                rec = wf._gateway_turn_settle(t, home, wait_deadline=wd)
            check(f"(xvii) FU-3: an expired {label} deadline reads a zero wait with the honest dialled-but-unproven record (reversal IGNORE-CALLER waits the row's whole window and re-inflates the pass bound)",
                  st["ticks"] == 0 and rec["phase"] == "cancel_dialled"
                  and rec["settled"] is False,
                  f"ticks={st['ticks']} rec={rec}")
        gw.stop_socket()


# ============================================================================
# (xviii) est-sy342.138 FU-4 (est-sy342.125 item 5, the perf leg) — the B2
# terminal gate asks run_state for the run's own state, and the only liveness
# input to that read is the runner-lock probe: a `sys.executable -c` child
# (measured on this seat: ~49 ms of interpreter start, plus a /proc/locks read)
# spawned on EVERY terminal exit that owed a settle. When the caller IS the
# holder there is nothing to ask: the kernel refuses the probe's flock on the
# same inode, and `busy` is the only answer it can print. The gate now hands
# that answer in — guarded by the same dev/ino check `acquire_lock` uses, so a
# holder of a heal-stranded corpse says nothing. `live` feeds the `crashed:` ->
# failed flip, so the leg pins the decision on both faces: the precompute must
# never launder a live runner into a dead one, and must never claim certainty
# about a lock it does not hold.
# ============================================================================
def leg_xviii():
    global GW
    import fcntl as _fc
    wc = wf.wfcommon
    real_ls = wc.runner_lock_state
    with TemporaryDirectory(prefix="sy342-138-xviii-") as td:
        home = Path(td) / "home"
        home.mkdir()
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()

        def drive(run, title, sid, held, reason="blocked by failed: nid"):
            """One `_end_run_turns` over a terminal close, with `held` being the
            real thing: this process flocks the run's own runner.lock. Inside
            the same context, two reads of the SAME bytes — the probe's and the
            precompute's — are what the leg compares decisions on."""
            (run / "nodes").mkdir(parents=True, exist_ok=True)
            seed_terminal(run, reason=reason)
            gw.seed(sid, title, running=False,
                    pending=[{"admission_id": f"a-{sid}", "status": "queued"}])
            lock = run / "runner.lock"
            fd = os.open(str(lock), os.O_CREAT | os.O_RDWR, 0o644)
            if held:
                _fc.flock(fd, _fc.LOCK_EX)      # HELD, as the runner holds it at
            box = {"calls": []}                 # admission; else the lock is free

            def spy_ls(r):
                box["calls"].append(Path(str(r)))
                return real_ls(r)
            try:
                with _env({"HERMES_HOME": str(home),
                           "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                        wake_env(gw, home, wake=None), \
                        patch.object(wc, "runner_lock_state", spy_ls), \
                        patch.object(wf, "_LOCK_FD", fd if held else None):
                    wf._end_run_turns(meta_for(run), why="fu4")
                    box["gate_calls"] = len(box["calls"])
                    box["probe_status"] = (wc.run_state(Path(run), telemetry=False)
                                           or {}).get("status")
                    box["pre_status"] = (wc.run_state(
                        Path(run), telemetry=False,
                        lock_state=("busy", {"probe": "self-held"}))
                        or {}).get("status")
            finally:
                _fc.flock(fd, _fc.LOCK_UN)
                os.close(fd)
            box["events"] = settle_events(run)
            box["queue"] = gw.live_queue(sid)
            box["row_ended"] = gw.sessions[sid]["ended_at"] is not None
            return box

        run_a = Path(td) / "RUNFU4A"
        title_a = f"wf:{run_a.name}:nid:K1#a0"
        bx_a = drive(run_a, title_a, "k1", held=True)
        check("(xviii) FU-4 RED on origin/main: the terminal gate spawned a lock-probe child to learn that the flock this process is itself holding is held — the self-held answer needs no probe",
              bx_a["gate_calls"] == 0, f"probe_calls={bx_a['calls']}")
        check("(xviii) FU-4: the decision the probe would have given is the decision the gate took — the terminal close was derived, the row settled through the one path, its queue drained",
              bx_a["probe_status"] == bx_a["pre_status"] == "failed"
              and len(bx_a["events"]) == 1
              and bx_a["events"][0]["rows"] == [
                  srow(title_a, True, "settled_after_dial", ["settled_after_dial"])]
              and bx_a["queue"] == [],
              f"bx={bx_a}")
        run_b = Path(td) / "RUNFU4B"
        bx_b = drive(run_b, f"wf:{run_b.name}:nid:K2#a0", "k2", held=False)
        check("(xviii) FU-4: when this process does NOT hold the lock the gate asks — the probe lands on this run's lock path (gate_calls 1), and the settlement rides that face too (reversal ALWAYS-BUSY skips the probe on a lock it never held)",
              bx_b["gate_calls"] == 1
              and bx_b["calls"][0] == run_b
              and len(bx_b["events"]) == 1 and bx_b["queue"] == [],
              f"bx={bx_b}")
        # The `live`-fed shape the bead named: a `crashed:` close flips to failed
        # (terminal) ONLY while the runner is not live. Held → running → the gate
        # stands off; free → flipped → the settle runs. The precompute may not
        # move that line in either direction.
        run_c = Path(td) / "RUNFU4C"
        bx_c = drive(run_c, f"wf:{run_c.name}:nid:K3#a0", "k3", held=True,
                     reason="crashed: signal 11")
        check("(xviii) FU-4: a `crashed:` close with THIS runner holding the lock reads live, so the gate does NOT settle (B2: a live run's turns stand) and the precomputed read agrees with the probed one",
              bx_c["events"] == [] and bx_c["row_ended"] is False
              and bx_c["probe_status"] == bx_c["pre_status"] == "running"
              and bx_c["gate_calls"] == 0,
              f"bx={bx_c}")
        run_d = Path(td) / "RUNFU4D"
        bx_d = drive(run_d, f"wf:{run_d.name}:nid:K4#a0", "k4", held=False,
                     reason="crashed: signal 11")
        check("(xviii) FU-4: the same `crashed:` close with the lock FREE reads the flip (interrupted -> failed, terminal) and DOES settle — and on THAT face the precomputed 'busy' would have lied (it reads running, non-terminal), which is exactly why the answer is only handed in when the fd proves this process holds the lock",
              bx_d["probe_status"] == "failed" and bx_d["pre_status"] == "running"
              and len(bx_d["events"]) == 1 and bx_d["queue"] == []
              and bx_d["gate_calls"] == 1,
              f"bx={bx_d}")
        # The invariant the whole precompute stands on, in the shipped source:
        # no path leaves `_LOCK_FD` pointing at a flock it has released.
        wsrc = (ROOT / "wf.py").read_text(encoding="utf-8")
        orphans = []
        i = -1
        while True:
            i = wsrc.find("fcntl.flock(_LOCK_FD, fcntl.LOCK_UN)", i + 1)
            if i < 0:
                break
            if "_LOCK_FD = None" not in wsrc[i:i + 200]:
                orphans.append(wsrc[max(0, i - 120):i].count("\n"))
        check("(xviii) FU-4: every unlock of `_LOCK_FD` in wf.py clears the global within its own block, so `_LOCK_FD is not None` means HELD — the fact the gate now acts on",
              wsrc.count("fcntl.flock(_LOCK_FD, fcntl.LOCK_UN)") >= 1
              and orphans == [],
              f"unlocks={wsrc.count('fcntl.flock(_LOCK_FD, fcntl.LOCK_UN)')} orphan_lines={orphans}")
        gw.stop_socket()


# ============================================================================
# (xix) est-sy342.149 FU-A — the FU-4 self-held answer is INODE-pinned, and
# until this leg nothing pinned that. The mutant `noinode` (drop the dev/ino
# comparison under `_LOCK_FD is not None` — claim busy on any open fd) stayed
# 72/72 at #965's head: no shipped leg ever put THIS process's flock on a
# RENAMED-away lock path, which is exactly the stranded-corpse shape #44's law
# refuses to vouch for (the same dev/ino comparison `acquire_lock` uses
# against a heal-replaced path). Here the runner's fd holds the OLD inode and
# a FRESH, uncontended file sits at the run's lock path: the self-held claim
# would say busy, the kernel says the PATH is free. On a `crashed:` close
# live-ness flips the verdict, so the mutant reads running, skips the settle,
# and reddens this leg; at head the comparison falls through to the real
# probe (gate_calls 1), the close reads terminal, and the row settles.
# ============================================================================
def leg_xix():
    global GW
    import fcntl as _fc
    wc = wf.wfcommon
    real_ls = wc.runner_lock_state
    with TemporaryDirectory(prefix="sy342-149-xix-") as td:
        home = Path(td) / "home"
        home.mkdir()
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.start_socket()
        run = Path(td) / "RUNFU4E"
        (run / "nodes").mkdir(parents=True)
        seed_terminal(run, reason="crashed: signal 11")
        title_e = f"wf:{run.name}:nid:K5#a0"
        gw.seed("k5", title_e, running=False,
                pending=[{"admission_id": "a-k5", "status": "queued"}])
        lock = run / "runner.lock"
        fd = os.open(str(lock), os.O_CREAT | os.O_RDWR, 0o644)
        _fc.flock(fd, _fc.LOCK_EX)          # the OLD inode — this process's flock
        os.rename(str(lock), str(Path(td) / "corpse.lock"))
        fresh = os.open(str(lock), os.O_CREAT | os.O_RDWR, 0o644)
        os.close(fresh)                     # a FRESH inode at the path; nobody flocks it
        calls = []

        def spy_ls(r):
            calls.append(Path(str(r)))
            return real_ls(r)
        gate_calls = probe_status = pre_status = None
        try:
            with _env({"HERMES_HOME": str(home),
                       "HERMES_WF_GATEWAY_SOCK": str(gw.sock_path)}), \
                    wake_env(gw, home, wake=None), \
                    patch.object(wc, "runner_lock_state", spy_ls), \
                    patch.object(wf, "_LOCK_FD", fd):
                wf._end_run_turns(meta_for(run), why="fu4-e")
                gate_calls = len(calls)
                probe_status = (wc.run_state(Path(run), telemetry=False)
                                or {}).get("status")
                pre_status = (wc.run_state(
                    Path(run), telemetry=False,
                    lock_state=("busy", {"probe": "self-held"}))
                    or {}).get("status")
        finally:
            _fc.flock(fd, _fc.LOCK_UN)
            os.close(fd)
        ev = settle_events(run)
        check("(xix) est-sy342.149 FU-A: the stranded-corpse face — this process's flock rides a RENAMED-away lock path and a fresh uncontended file sits at the run's lock path — does NOT self-answer: the dev/ino comparison falls through to the real probe (gate_calls 1), the `crashed:` close reads terminal, and the row settles through the one path. The mutant noinode (comparison removed, busy claimed on any open fd) reddens THIS leg: the claimed busy reads running, skips the settle, and spawns no probe",
              gate_calls == 1 and calls[0] == run
              and len(ev) == 1
              and ev[0]["rows"] == [srow(title_e, True, "settled_after_dial",
                                         ["settled_after_dial"])]
              and gw.live_queue("k5") == [],
              f"calls={calls} gate={gate_calls} ev={ev} q={gw.live_queue('k5')}")
        check("(xix) est-sy342.149 FU-A: on that face the precomputed 'busy' would have lied — the probed status is failed, the forced-busy read is running — the same lie shape (xviii)'s run_d pins for the unlocked path, now pinned against the inode guard itself",
              probe_status == "failed" and pre_status == "running",
              f"probe={probe_status} pre={pre_status}")
        # FU-B (est-sy342.149): the FU-4 comment must state its own REACH —
        # the fence reasons that release the lock BEFORE atexit. Wording drift
        # (or #965's "every terminal exit" phrasing creeping back) reddens THIS
        # check while the two behavioural checks above stay green: they cannot
        # see a comment lie.
        wsrc = Path(wf.__file__).read_text(encoding="utf-8", errors="replace")
        _i = wsrc.index("# est-sy342.138 FU-4")
        blk = wsrc[_i:wsrc.index("_ls = None", _i)]
        check("(xix) est-sy342.149 FU-B: the FU-4 comment names the terminal-handoff fence and the fence reasons (`held at`, `blocked by`, `aborted by`, `graph stuck`) that release the lock BEFORE atexit, and admits #965's 'every terminal exit' overstated the reach — the wording's own removal redds THIS check (RED on origin/main: the block carries no reach sentence)",
              all(t in blk for t in ("terminal-handoff fence", "`held at`",
                                     "`blocked by`", "`aborted by`",
                                     "`graph stuck`", "overstated")))
        gw.stop_socket()


# ============================================================================
# (xx) est-sy342.164 FU-R4 — the DEFAULT control endpoint keeps a POSITIVE
# test. The (xiv) leg once leaned on the fake gateway sitting at core's own
# default, $HERMES_HOME/gateway.sock (see the FU-5 note inside leg (xiv));
# FU-5 (#966) named the endpoint explicitly and the default face lost its only
# dial. The hold asked whether another test still covers default-endpoint
# resolution and it does not: at forge/main 4970fcdb a mutant that deletes the
# `home / "gateway.sock"` candidate from wf.py's fallback tuple leaves this
# file ALL PASS and test_viewer_disconnect_orcj9129.py 87/87 — that file pins
# only the negative faces (no channel anywhere -> no_channel; a fixture-only
# env name is not obeyed). A production candidate no test dials is exactly the
# silent-face class. This leg pins the face at the settle's own seam. FU-5's
# length law is honoured: the home is built under a fixed short /tmp dir (never
# TMPDIR-derived), and the bind registers itself through the FU-R3 wrap.
# ============================================================================
def leg_xx():
    global GW
    with TemporaryDirectory(prefix="s", dir="/tmp") as td:   # FU-5: short, never TMPDIR
        home = Path(td) / "home"
        home.mkdir()
        gw = GW = FakeGateway(home, verbs={"session.interrupt"})
        gw.sock_path = home / "gateway.sock"    # core's OWN default endpoint
        gw.start_socket()
        gw.seed("s0", "wf:xx:nid#a0", running=False,
                pending=[{"admission_id": "a-q", "status": "queued"}])
        with _env({"HERMES_HOME": str(home)}), \
                patch.object(wf, "_native_wake", return_value=None), \
                patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
            r = wf._gateway_turn_settle("wf:xx:nid#a0", home)
        frame = gw.sock_frames[0] if gw.sock_frames else {}
        check("(xx) FU-R4: with the seat knob unset the settle resolves core's OWN default endpoint — the session.interrupt envelope lands on $HERMES_HOME/gateway.sock and the readback settles the row (reversal: delete the home/gateway.sock candidate from wf.py's fallback tuple and this check reddens to no_channel while every named-knob leg stays green — the exact mutant that was suite-invisible at 4970fcdb)",
              r["phase"] == "settled_after_dial" and r["settled"] is True
              and frame.get("protocol") == 1
              and frame.get("verb") == "session.interrupt"
              and (frame.get("params") or {}).get("session_id") == "s0"
              and len(gw.sock_frames) == 1,
              f"r={r} frames={gw.sock_frames}")
        check("(xx) FU-R4: the dial ran the fake core's one-shot semantics — the answering session.interrupt ENDED the row and took the queued notice terminal, so a boot finds no replay",
              gw.live_queue("s0") == [] and gw.sessions["s0"]["ended_at"] is not None,
              f"q={gw.live_queue('s0')} s={gw.sessions['s0']}")
        check("(xx) FU-R4 + FU-R3: the default-endpoint bind registered itself with no manual append — the leg home is in SOCK_BIND_DIRS, so a future TMPDIR-derived home here would surface in the (wiring) FU-5 all() conjunct (this one is a fixed short /tmp dir, so it passes that conjunct too)",
              str(home) in SOCK_BIND_DIRS,
              f"bound={sorted(set(SOCK_BIND_DIRS))}")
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
    # FU-5 (est-sy342.153): the AF_UNIX path-length pin. Every dir this file
    # bound a socket in sits in SOCK_BIND_DIRS; all of them must be short and
    # under /tmp — a TMPDIR-derived path is exactly what reddened twelve legs
    # on a deep-TMPDIR lane at #966's head (recorded: 12/38, every failure
    # `OSError: AF_UNIX path too long`). FU-R3 (est-sy342.164): the registry
    # is auto-collected by the module-top bind() wrap, so a bind that skips
    # registration cannot hide from this check — the probe below binds a fresh
    # directory with no manual append and demands the registry grew.
    # FU-c (est-sy342.172): an abstract-namespace AF_UNIX address (leading
    # NUL) has no filesystem parent — Path("\0name").parent is "." — so the
    # bind wrap must SKIP it. Recording "." would fail the FU-5 /tmp conjunct
    # below with a confusing detail naming no real directory. The probe binds
    # a process-unique abstract name BEFORE the FU-5 all() conjunct, so
    # dropping the leading-NUL skip reddens this check and FU-5 together.
    # Linux only: the abstract namespace is a Linux AF_UNIX feature.
    if sys.platform.startswith("linux"):
        _abs_before = len(SOCK_BIND_DIRS)
        _as = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        _as.bind(f"\0hw113-fu-c-{os.getpid()}")
        _as.close()
        check("(wiring) est-sy342.172 FU-c: an abstract-namespace AF_UNIX bind (leading NUL) records NO filesystem dir in SOCK_BIND_DIRS — Path(...).parent would be '.' and fail the FU-5 /tmp conjunct below (reversal: drop the leading-NUL skip and THIS check reddens, plus FU-5 on top)",
              len(SOCK_BIND_DIRS) == _abs_before and "." not in SOCK_BIND_DIRS,
              f"registered={SOCK_BIND_DIRS[_abs_before:]}")
    _probe_dir = Path(_SOCK_HOME_DIR.name) / "fu-r3-probe"
    _probe_dir.mkdir(exist_ok=True)
    _ps = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    _ps.bind(str(_probe_dir / "p.sock"))                    # never appended by hand
    _ps.close()
    check("(wiring) est-sy342.153 FU-5 + est-sy342.164 FU-R3: bind() is wrapped, so an unregistered probe bind is in SOCK_BIND_DIRS, and every unix socket this run bound sits in a SHORT (<60B) dir under /tmp of the file's own, never a leg's TMPDIR-derived home — so a deep TMPDIR cannot red these legs again and a future leg cannot bind invisibly (reversals: unwrap socket.socket.bind and the probe dir is missing from the registry — THIS check reddens; point a leg's bind at its TMPDIR-derived home and the length/prefix conjunct reddens on top of the deep-TMPDIR leg failures it retires)",
          getattr(socket.socket.bind, "__name__", "") == "_auto_register_bind"
          and str(_probe_dir) in SOCK_BIND_DIRS
          and bool(SOCK_BIND_DIRS)
          and all(len(os.fsencode(p)) < 60 and p.startswith("/tmp")
                  for p in SOCK_BIND_DIRS),
          f"bound_dirs={sorted(set(SOCK_BIND_DIRS))}")
    # FU-5 direct default probe (the length/prefix conjunct above is host-
    # bounded — on a SHORT-TMPDIR host a home-derived default path passes
    # them): construct a gateway over a deliberately long synthetic home and
    # demand its default endpoint refuse the home. This reddens the
    # revert-default mutant on EVERY host.
    _deep = TemporaryDirectory(prefix="hw113deep-")
    _home = Path(_deep.name) / ("nest-" * 8) / "home"
    _home.mkdir(parents=True)          # the ctor opens state.db eagerly
    _g = FakeGateway(_home, verbs=set())
    check("(wiring) est-sy342.153 FU-5: a FakeGateway's DEFAULT endpoint is home-independent — a deliberately long synthetic home cannot push the bound path toward the AF_UNIX limit (reversal: defaulting sock_path back to $home/gateway.sock reddens THIS check even on a short-TMPDIR host; the whole-file 87-byte-TMPDIR run is the end-to-end proof: 12/38 at origin/main bytes, ALL PASS here)",
          len(os.fsencode(str(_g.sock_path))) < 60
          and not str(_g.sock_path).startswith(str(_home)),
          f"sock={_g.sock_path} home={_home}")
    # est-sy342.146 FU-γ: the seat-independence pin itself, text-pinned.
    # FU-R6 (est-sy342.164): the label must frame the threat the way the
    # module-top note (corrected by FU-R1) does — a seat exporting 1 is only
    # half the face, since UNSET means managed-ON too and reddens leg (xiv)
    # exactly the same. The conjunct below pins the corrected framing on the
    # LABEL LINE ITSELF (an in-file needle that also sits on the conjunct's
    # own line can never move — leg (xv) FU-1(a)'s own law): reverting the
    # label to the exporting-1-only wording reddens THIS check.
    self_src = Path(__file__).read_text(encoding="utf-8")
    _anchor = 'os.environ["WORKFLOW_CHILD_MANAGED"] = "0"'
    _la = "FU-γ: the f" "ile pins"        # split literal: this line cannot self-match
    _lab = self_src[self_src.index(_la):]
    _lab = _lab[:_lab.index("\n")]
    check("(wiring) est-sy342.146 FU-γ: the file pins WORKFLOW_CHILD_MANAGED=0 at module top, before any leg runs — a seat exporting 1 OR LEAVING IT UNSET (managed-ON is the default; the measured capability decides) must not be able to redden leg (xiv) (removing the module-top assignment, or sinking it below a leg definition, reddens THIS check)",
          _anchor in self_src
          and self_src.index(_anchor) < self_src.index("def leg_i(")
          and "OR LEAVING IT UNSET" in _lab)


if __name__ == "__main__":
    for leg in (leg_i, leg_ii, leg_iii, leg_iv, leg_v, leg_vi, leg_vii,
                leg_viii, leg_ix, leg_x, leg_xi, leg_xii, leg_xiii,
                leg_xiv, leg_xv, leg_xvi, leg_xvii, leg_xviii, leg_xix,
                leg_xx, leg_wiring):
        try:
            leg()
        except AttributeError as exc:           # RED on origin/main, leg (ii)'s hook
            check(f"{leg.__name__}: present on origin/main (RED: missing symbol)",
                  False, str(exc))
        except Exception as exc:                # a crash is a failure, never a pass
            check(f"{leg.__name__}: completed", False, f"{type(exc).__name__}: {exc}")
    print(("ALL PASS" if fails == 0 else f"{fails}/{total} FAILED"))
    sys.exit(0 if fails == 0 else 1)
