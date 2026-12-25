"""Deliver a stable workflow wake through an existing gateway admission."""
from __future__ import annotations

import asyncio
import re
import threading
from contextlib import asynccontextmanager, contextmanager

SCHEMA = "wake-native-admission/v1"
DISCOVER_TIMEOUT_S = 2.0
RPC_TIMEOUT_S = 30.0
ADMIT_DEADLINE_S = 60.0
ACCEPTED_STATES = frozenset({"queued", "started", "terminal"})
#: Every ``session.resume`` here reads only the snapshot's identity, fence and
#: queue fields (session_id, stored_session_id, execution_generation, running,
#: queue_held, pending), never the transcript. ``omit_messages`` (upstream
#: ``CanonicalResumeParams``) skips the owner's compression-lineage read and the
#: multi-MB reply. A full-history resume of a long owner session outlived
#: RPC_TIMEOUT_S under load, and each retry stacked another abandoned lineage
#: read on the owner (field 2026-12-09: 177 wake retries in 70 min; every
#: stop-cancel's 5 s first read timed out). Nothing else rides here: a resume
#: key a stock core does not declare is refused as invalid_params.
SNAPSHOT_ONLY = {"omit_messages": True}
REFUSAL_REASONS = frozenset({
    "permission_denied", "not_found", "unauthorized", "forbidden",
    "invalid_params", "session_locked", "ticket_denied", "principal_mismatch",
})


class NativeAdmissionError(Exception):
    def __init__(self, reason, retry=True):
        super().__init__(reason)
        self.reason = reason
        self.retry = retry


#: Discovery reason codes that PROVE a permission/identity/tenancy boundary:
#: the owner refused this client, serves another profile, parked it, runs it
#: elsewhere, or another user's lock holds the channel. A re-drive cannot
#: change one inside a wake attempt, so ONLY these coded verdicts stay
#: refused. Every other coded discovery verdict is a not-ready fact about a
#: moment — control_timeout (the 2 s control socket did not answer identify),
#: malformed-mid-boot control responses, invalid_runtime_*/api_origin/
#: supervisor, runtime_exited, the draining/incompatible vocabulary — and
#: becomes outcome retry riding its true code. The old line collapsed every
#: `inaccessible` verdict into `discovery_refused` with retry=False, so a
#: 2 s control-plane hiccup was recorded as a permanent refusal and core's
#: reason code was lost (est-sy342.58; wake.jsonl census 2026-12-07).
DISCOVERY_REFUSAL_REASONS = frozenset({
    "authorization", "profile_mismatch", "profile_parked",
    "profile_runs_elsewhere", "foreign_stale_lock", "unsafe_control_path",
    "unsafe_control_permissions", "unsafe_control_peer",
})


def _discovery_verdict(state, result):
    """NativeAdmissionError for one non-ready GatewayDiscovery verdict.

    Core's ``reason_code`` rides to the wake row when it is a bounded code;
    a refusal outcome requires a boundary-proving code (see
    DISCOVERY_REFUSAL_REASONS). A missing or unbounded code never smuggles
    core's ``detail`` prose onto the row (secret-leak law) and keeps the
    conservative legacy shape: ``inaccessible`` -> ``discovery_refused``
    refused; anything else -> ``discovery_not_ready`` retry.
    """
    code = getattr(result, "reason_code", None)
    code = code.strip() if isinstance(code, str) else ""
    if _BOUNDED_CODE.match(code):
        return NativeAdmissionError(code,
                                    retry=code not in DISCOVERY_REFUSAL_REASONS)
    if state == "inaccessible":
        return NativeAdmissionError("discovery_refused", retry=False)
    return NativeAdmissionError("discovery_not_ready", retry=True)


def discover(home):
    try:
        from hermes_cli.gateway_runtime import discover_gateway_endpoint
    except ImportError:
        return None
    try:
        result = discover_gateway_endpoint(str(home), timeout=DISCOVER_TIMEOUT_S)
    except Exception as exc:
        raise NativeAdmissionError("discovery_error") from exc
    state = getattr(result, "state", None)
    if state == "absent":
        return None
    if state != "ready":
        raise _discovery_verdict(state, result)
    endpoint = getattr(result, "endpoint", None)
    if endpoint is None:
        raise NativeAdmissionError("discovery_missing_endpoint")
    return endpoint


@asynccontextmanager
async def _connect(endpoint):
    if endpoint is None:
        raise NativeAdmissionError("refused_no_endpoint", retry=False)
    from hermes_cli.gateway_client import connect_gateway
    async with connect_gateway(endpoint=endpoint) as client:
        yield client


@contextmanager
def _ticket_home(home):
    """Mint the session ticket under the gateway home we dialled, not the
    watcher process's HERMES_HOME. A tick armed in another profile's cron
    (shared runs_root) otherwise looks for that profile's gateway.sock.path
    (FileNotFoundError in gateway_client._session_ticket) although the record
    names the right home. Context-local and reset on exit; absent core API or
    any fault leaves the process's own home untouched."""
    token = reset = None
    try:
        from hermes_constants import set_hermes_home_override, reset_hermes_home_override
        if home:
            token = set_hermes_home_override(str(home))
            reset = reset_hermes_home_override
    except Exception:
        token = None
    try:
        yield
    finally:
        if token is not None and reset is not None:
            try:
                reset(token)
            except Exception:
                pass


def _caller_has_running_loop():
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _run_blocking(afn, timeout):
    """Await one async entrypoint from sync code — ALSO inside a running loop.

    The plugin door is called on the plugin host's own event loop (live
    2026-12-24: the desktop seat's `workflow stop` answered `canonical gateway
    cancel: 2 unresolved (transport_error:RuntimeError)`, which is exactly what
    `asyncio.run()` raises — "cannot be called from a running event loop" — from
    a loop thread; the same call on a plain thread settled). A private thread
    with its own loop is the one shape that works from both worlds: the
    calling loop is never asked to run this coroutine, and nothing about the
    caller's loop is touched. The join is bounded by `timeout` + a grace, so a
    wedged coroutine still ends the verb."""
    if not _caller_has_running_loop():
        return asyncio.run(afn())
    box, done = {}, threading.Event()

    def _work():
        try:
            box["value"] = asyncio.run(afn())
        except BaseException as exc:
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=_work, name="wf-wake-native", daemon=True).start()
    if not done.wait(timeout):
        raise TimeoutError("wake-native worker loop did not finish")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _same_session(snapshot, sid):
    return (isinstance(snapshot, dict)
            and snapshot.get("session_id") == sid
            and snapshot.get("stored_session_id") == sid)


# A bounded reason code: the exact shape gateway_client.rpc_error() enforces
# (alnum + underscore, <= 80 chars). Shape is necessary but NOT sufficient —
# only a string matching this shape AND listed in RPC_REASON_CODES below is
# ever returned by _reason or shipped as deliver()'s `reason` — raw exception
# prose (which may carry a bearer token) never becomes a reason (secret-leak
# law, unchanged; test_transport_error_does_not_retain_raw_secret pins it).
_BOUNDED_CODE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,79}$")

#: Codes the wake may re-drive in-call on a retry-cadence attempt — a named
#: try-later verdict whose truth is "the owner is not accepting right now"
#: (busy mid-turn / coordination), not "the transport is broken".
TRANSIENT_REFUSALS = frozenset({
    "session_busy", "runtime_coordination_required", "session_locked",
})

#: The CLOSED ALLOWLIST of wire reason codes a received GatewayRPCError may
#: echo into the durable ledger (zap review B1 round 2 on #749). Core's
#: rpc_error()/_bounded_reason bounds received text by SHAPE only, never by
#: vocabulary — an owner (or a proxy speaking for one) can hand us a PAT- or
#: AWS-ID-shaped alnum token as `error.message` and it survives the bound.
#: So the boundary is membership, not shape: the protocol's own refusal
#: classes plus core's two named floors — `request_failed` (rpc_error's
#: documented fallback: a bounded refusal with no name) and `unknown_method`
#: (JSON-RPC -32601, named by core's own client contract). Any other received
#: text yields "" from _reason and buckets honestly as transport_error:
#: retryable, never echoed, never persisted verbatim into wake.jsonl.
RPC_REASON_CODES = (REFUSAL_REASONS | TRANSIENT_REFUSALS
                    | frozenset({"request_failed", "unknown_method",
                                 # session_authority raises this named floor on
                                 # ANY control verb carrying a stale generation
                                 # — the cancel pass must be able to echo it
                                 # (est-orcj9.121).
                                 "stale_generation",
                                 # Canonical session-control refusals (the
                                 # gateway's own bounded AuthorityRefusal
                                 # vocabulary; a managed worker has no steer
                                 # seam and answers `unsupported_control`).
                                 "unsupported_control", "execution_not_ready",
                                 "session_idle", "steer_unavailable",
                                 "admission_started", "admission_conflict",
                                 "queue_full", "runtime_draining",
                                 "worker_control_backpressure",
                                 "managed_worker_lost",
                                 "managed_worker_stopped"}))


def _reason(exc):
    """The STRUCTURED reason code for one admission exception, or "" when the
    exception carries no code.

    ``gateway_client`` normalizes every received refusal into a
    ``GatewayRPCError`` whose ``str()`` IS the bounded reason code, and every
    owner-unavailability into a ``GatewayUnavailableError`` whose
    ``reason_code`` attribute names the state verdict. The old implementation
    took the first token of ``str(exc)``: a real code like
    ``runtime_coordination_required`` (the busy-session refusal measured live
    2026-11-28) collapsed into the ``transport_error`` bucket, and prose
    messages yielded nonsense heads like ``Gateway``. Structured-first returns
    the true code; a bare prose exception yields "" and the caller buckets it
    as transport honestly (bd_2026-11-13-efps).

    The code-carrying branches key on the SOURCE and on MEMBERSHIP, never on
    shape alone (zap review B1 on #749, round 2): `str()` counts as a code
    only on `GatewayRPCError` (core's `rpc_error()` contract: "only bounded
    reason codes, never raw remote diagnostics") AND only when it names a
    code in RPC_REASON_CODES — core bounds the received text by shape, not by
    vocabulary, so a PAT-shaped `error.message` passes the shape and must
    still fail membership. `reason_code` counts only on
    `GatewayUnavailableError` (the core type whose attribute names the state
    verdict; that value is minted locally by the adapter's discovery, never
    echoed off the wire, so it stays shape-bounded). A bare prose exception —
    or a typed RPC error carrying an unlisted token — yields "" and the caller
    buckets it as transport honestly: retryable, never persisted verbatim
    (bd_2026-11-13-efps).
    """
    s = str(exc).strip()
    names = {c.__name__ for c in type(exc).__mro__}
    if "GatewayRPCError" in names and s in RPC_REASON_CODES:
        return s
    rc = getattr(exc, "reason_code", None)
    if ("GatewayUnavailableError" in names and isinstance(rc, str)
            and _BOUNDED_CODE.match(rc.strip())):
        return rc.strip()
    head = s.split(":", 1)[0].strip()
    if _BOUNDED_CODE.match(head) and (head in REFUSAL_REASONS
                                      or head in TRANSIENT_REFUSALS):
        return head
    return ""


def _unclassified_reason(exc):
    """Transport bucket that KEEPS the real exception class (never prose).

    The class name is an identifier, so it cannot carry a credential or remote
    diagnostic prose; an unknown failure still reads as a transport error while
    an operator can tell RuntimeError from ImportError (est-pz7hm)."""
    name = type(exc).__name__
    return f"transport_error:{name}" if _BOUNDED_CODE.match(name) else "transport_error:Exception"


async def _admit(client, sid, text, input_id):
    try:
        snapshot = await client.rpc("session.resume", session_id=sid, _timeout=RPC_TIMEOUT_S,
                                    **SNAPSHOT_ONLY)
    except Exception as exc:
        if _reason(exc) == "not_found":
            raise NativeAdmissionError("session_unknown", retry=False) from exc
        raise
    if not _same_session(snapshot, sid):
        raise NativeAdmissionError("session_identity_mismatch", retry=False)
    receipt = await client.rpc("prompt.submit", session_id=sid, text=text,
                               input_id=input_id, queued=True, unattended=False,
                               _timeout=RPC_TIMEOUT_S)
    admission_id = receipt.get("admission_id") if isinstance(receipt, dict) else None
    if not isinstance(admission_id, str) or not admission_id:
        raise NativeAdmissionError("invalid_submit_receipt")
    readback = await client.rpc("prompt.receipt", session_id=sid,
                                admission_id=admission_id, _timeout=RPC_TIMEOUT_S)
    if not isinstance(readback, dict) or readback.get("admission_id") != admission_id:
        raise NativeAdmissionError("admission_identity_mismatch", retry=False)
    ref = readback.get("ref")
    if not isinstance(ref, dict) or ref.get("session_id") != sid:
        raise NativeAdmissionError("receipt_session_mismatch", retry=False)
    return {"admission_id": admission_id, "submit_status": receipt.get("status"),
            "status": readback.get("status")}


def deliver(sid, text, tid, home):
    async def admit(endpoint):
        async with _connect(endpoint) as client:
            return await _admit(client, sid, text, tid)

    try:
        endpoint = discover(home)
        if endpoint is None:
            return {"outcome": "unavailable"}
        async def _admit_run():
            return await asyncio.wait_for(admit(endpoint), timeout=ADMIT_DEADLINE_S)
        result = _run_blocking(_admit_run, ADMIT_DEADLINE_S + 2.0)
    except NativeAdmissionError as exc:
        return {"outcome": "retry" if exc.retry else "refused", "reason": exc.reason}
    except Exception as exc:
        code = _reason(exc)
        if code in REFUSAL_REASONS:
            return {"outcome": "refused", "reason": code}
        if code:
            # A NAMED code that is not a terminal class (session_busy,
            # runtime_coordination_required — the busy-mid-turn refusals
            # measured live): stays try-later but rides its true code.
            # The old bucket collapsed every one of them into
            # "transport_error", so an operator triaging a lost wake read a
            # guessed transport verdict where the gateway had actually
            # answered (bd_2026-11-13-efps).
            return {"outcome": "retry", "reason": code}
        return {"outcome": "retry", "reason": _unclassified_reason(exc)}
    if result.get("status") in ACCEPTED_STATES:
        return {"outcome": "delivered", "schema": SCHEMA, **result}
    return {"outcome": "retry", "reason": "receipt_not_accepted"}


#: est-sy342.6: the steer-push seam. Bounded so a push can never hold the door
#: longer than the operator's steering call should wait; the caller falls back
#: to the queue on any non-delivery.
STEER_TIMEOUT_S = 15.0
#: session.steer answers with a `status` field: 'queued' when the running turn
#: took the text (it reaches the agent at that turn's next tool-result
#: boundary; the same 'queued' also covers text latched for a turn that has
#: not built its agent yet), 'rejected' when nothing live took it.
#: 'redirected' belongs to session.redirect and is NEVER a valid answer to
#: session.steer (R4/R5 round-2 ruling, hold comment 7507164470). The push is
#: delivered ONLY on that 'queued' with the sent execution_generation echoed
#: back — a status without its generation does not name the turn this steer
#: fenced against. Every other answer (rejected, redirected, a voice-stop
#: reply, a missing or non-string status, a non-mapping, a different
#: generation) is not delivered: the caller queues the line and the bounded
#: reason rides the event.
STEER_ACCEPTED_STATUS = "queued"


def steer_push(session_id, text, execution_generation, home, timeout=STEER_TIMEOUT_S):
    """Push one steering line into a LIVE session through session.steer.

    The transport half of the door's steer-push (est-sy342.6): the door has
    proven a live child and the session row's generation; this fires the RPC
    and reports. The shape mirrors deliver(): synchronous, discovery through
    the owner endpoint, ONE event loop with a bounded wait_for — the door's
    handler runs on a worker thread (same law as the route ping's subprocess
    wall), so the gateway's event loop never waits on it. NEVER raises: every
    failure maps to delivered=False with a bounded reason code (secret-leak
    law: raw exception prose never rides out), so the caller's queue fallback
    is the honest degradation. A timeout is the one outcome that may ALSO have
    landed — timed_out says so (a repeated steer line is harmless, a lost one
    is not), and the caller must not claim the line vanished from the push."""
    async def _push(endpoint):
        async with _connect(endpoint) as client:
            return await client.rpc("session.steer", session_id=session_id,
                                    text=text,
                                    execution_generation=execution_generation,
                                    _timeout=timeout)
    try:
        endpoint = discover(home)
        if endpoint is None:
            return {"delivered": False, "reason": "no_endpoint"}
        async def _push_run():
            return await asyncio.wait_for(_push(endpoint), timeout=timeout)
        ack = _run_blocking(_push_run, timeout + 2.0)
    except (asyncio.TimeoutError, TimeoutError):
        return {"delivered": False, "reason": "push_timeout", "timed_out": True}
    except NativeAdmissionError as exc:
        # reason is minted locally (discovery verdict or refused_no_endpoint):
        # bounded by construction, never remote prose.
        return {"delivered": False, "reason": exc.reason}
    except Exception as exc:
        code = _reason(exc)
        return {"delivered": False,
                "reason": code or _unclassified_reason(exc)}
    if not isinstance(ack, dict):
        return {"delivered": False, "reason": "unknown_ack"}
    status = ack.get("status")
    if status == STEER_ACCEPTED_STATUS:
        if ack.get("execution_generation") == execution_generation:
            return {"delivered": True, "status": STEER_ACCEPTED_STATUS}
        return {"delivered": False, "reason": "ack_generation_mismatch"}
    s = str(status or "missing")
    return {"delivered": False,
            "reason": f"ack_{s}" if _BOUNDED_CODE.match(s) else "unknown_ack"}


#: est-orcj9.121: the gateway-cancellation seam for a stopped/killed lane.
#: A child PID disappearing is not a stopped gateway TURN — the turn lives in
#: the gateway, which keeps running it after its CLI died (field shape
#: 2026-12-08: CLI died, gateway turn ran on past stop). One pass per verb:
#: ONE event loop, ONE total wall budget across every session (the caller
#: passes its own cap), per-RPC timeout bounded by the remaining budget, and
#: NEVER a raise — every failure is a bounded reason on the report, so the
#: door's reply stays truthful even against a wedged gateway. Reports cover
#: ONLY admissions this pass explicitly observed; hold_queue is a temporary
#: shield (the repro revived on a queued automation prompt), so nothing here
#: claims anything about future arrivals.
#:
#: SEND, NOT ANSWER (live 2026-12-24, two managed workers each in a terminal
#: command of 12 s): the gateway answers session.interrupt only once the tool
#: call in progress has ended, so an awaited interrupt is not the interrupt.
#: Every session is now dialled at the same time, each interrupt is recorded as
#: SENT the moment its frame is issued, and the pass then polls ALL of them
#: until idle or the bound. Ordering across attempts is the caller's: it passes
#: the sessions that never got their interrupt first (entry order is ask
#: order). An entry may carry `generation` (a follow-up pass after the runner
#: is gone): only that exact turn is interrupted, and a session that now runs
#: another generation reads stale / generation_moved and is left alone.
CANCEL_BUDGET_S = 12.0
CANCEL_RPC_TIMEOUT_S = 5.0
CANCEL_POLL_S = 0.25
CANCEL_SCHEMA = "wake-native-cancel/v1"


def cancel_attempts(entries, home, budget_s=CANCEL_BUDGET_S):
    """Interrupt + drain the canonical sessions of stopped workflow lanes.

    ``entries``: [{"session_id": ..., "title": ...}] — the session_id half of
    the custody was read from gateway authority by the caller (state.db, ONE
    open row under the SPAWNED title; never a guessed or recycled one). A
    running turn is interrupted
    with ``hold_queue=True`` (temporary shielding only); every queued
    admission the pass observes is explicitly cancelled — the field revival
    rode one — and accounted BY ITS RECEIPT, BOTH FIELDS: the installed
    gateway tallies a real cancellation as the pair status ``terminal`` +
    outcome ``cancelled`` (there is no status ``cancelled`` on this wire);
    terminal with any other outcome = already terminal, started = claim race
    ruled by the started-row readback, refusal or a missing status =
    unresolved; the handler returns the current admission receipt for the
    already-terminal and claim-race cases too). Settled requires affirmative
    idle readback — ``running`` explicitly false AND ``pending`` explicitly
    present — plus a drained post-action queue and no lost cancel evidence;
    every re-read is terminal authority. A later generation may be
    interrupted a second time ONLY when independently attributable to this
    same attempt: the admission running under it was in the admission snapshot
    taken BEFORE the first interrupt. Post-action reads are readback only —
    they never expand that snapshot. Anything else about a later generation is
    reported ``revival_unattributed`` and left alone. Outcomes per session:
    ``settled`` (idle readback),
    ``revived_settled`` (attributable revival, re-interrupted, idle readback),
    ``stale`` (the gateway named our generation stale: the turn had already
    moved — we touched nothing past the fence), ``unresolved`` (with the
    bounded reason: identity_mismatch, no_generation, no_endpoint,
    revival_unattributed, queue_not_drained, settlement_unproven,
    cancel_failed, cancel_unverified, budget_exhausted, a named
    refusal, or transport_error). The return is the whole truth the door may
    report:
    ``{"schema", "endpoint": bool, "sessions": [reports...]}``.

    Ask-first (HOLD 2026-12-24, 24-worker case): `session.interrupt` carries the
    generation of the caller's own state.db row (`entries[i]["row_generation"]`)
    and is SENT to every session before any `session.resume` is queued; the
    gateway fences that generation itself (`stale_generation`), and on that
    refusal the snapshot's own generation is used as before. Core serves
    `session.resume` one at a time per socket: at most ONE read is in flight,
    a read that timed out is asked again until the budget ends (a queued lane
    is not a verdict on this session), and no poll starts before every session
    had its first read."""
    reports = [{"title": e.get("title"), "session_id": e.get("session_id"),
                "outcome": "unresolved", "reason": "not_dialled",
                "cancelled_admissions": [], "interrupted_generations": [],
                "row_generation": e.get("row_generation")}
               for e in entries]
    by_sid = {r["session_id"]: r for r in reports}
    #: the read lane (one session.resume in flight), the ask-first barrier (no
    #: read before every interrupt frame has left), and the first-read barrier
    #: (no poll before every session's first read has answered).
    ctx = {"lane": asyncio.Semaphore(1), "early": asyncio.Event(),
           "first": asyncio.Event(),
           "early_left": {r["session_id"] for r in reports},
           "first_left": {r["session_id"] for r in reports}}

    def _mark(key, event_key, sid):
        left = ctx[key]
        if sid in left:
            left.discard(sid)
            if not left:
                ctx[event_key].set()

    def _consume(task):
        """Let an abandoned interrupt answer land without an unretrieved-exception log."""
        if task is not None and not task.cancelled():
            task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)

    async def _cancel_one(client, entry, deadline, loop):
        rep = by_sid[entry["session_id"]]

        async def _rpc(method, **kw):
            if method != "session.resume":
                left = deadline - loop.time()
                if left <= 0.05:
                    raise NativeAdmissionError("budget_exhausted")
                return await client.rpc(method, _timeout=min(CANCEL_RPC_TIMEOUT_S, left), **kw)
            # ONE read in flight per socket; a read that timed out was queued
            # behind the lane — it is asked again, never this session's verdict.
            while True:
                async with ctx["lane"]:
                    left = deadline - loop.time()
                    if left <= 0.05:
                        raise NativeAdmissionError("budget_exhausted")
                    try:
                        return await client.rpc(method, _timeout=min(CANCEL_RPC_TIMEOUT_S, left), **kw)
                    except (asyncio.TimeoutError, TimeoutError):
                        pass
                    except NativeAdmissionError:
                        raise

        def _rows(s):
            return {row["admission_id"]: row.get("status")
                    for row in (s.get("pending") or [])
                    if isinstance(row, dict) and isinstance(row.get("admission_id"), str)
                    and row["admission_id"]}

        sid = entry["session_id"]
        #: A follow-up pass (the watchdog, after the runner is gone) names the
        #: EXACT generation its original custody saw. A session that now carries
        #: another generation was started again for something else: it reads
        #: stale / generation_moved and is never interrupted.
        _g = entry.get("generation")
        fence = _g if isinstance(_g, int) and not isinstance(_g, bool) else None
        #: The admission snapshot taken BEFORE the first interrupt — the ONLY set
        #: trusted for re-interruption. A post-action read is readback only (HOLD
        #: 7526403707 item 1): an admission first seen on a read after that
        #: interrupt is not this attempt's work, so no later read may expand it.
        pre_interrupt = set()
        acted = set()   # queued admissions this pass has already sent prompt.cancel for

        def _bucket(key, aid):
            rep[key] = (rep.get(key) or []) + [aid]

        async def _interrupt_rpc(gen):
            left = deadline - loop.time()
            return await client.rpc("session.interrupt", session_id=sid,
                                    execution_generation=gen, hold_queue=True,
                                    _timeout=min(CANCEL_RPC_TIMEOUT_S, max(0.05, left)))

        async def _send_interrupt(gen):
            """SEND one session.interrupt and record the SENT generation NOW.

            The gateway answers session.interrupt only once the tool call in
            progress has ended (live 2026-12-24: in a terminal command of 12 s
            the answer arrived after the 5 s RPC timeout, and a sequential pass
            spent its whole 12 s budget on the first worker's answer while the
            second worker was never asked at all). So the SEND is the act this
            pass records; the answer is collected beside the poll, and only a
            failed answer is read (_check_interrupt)."""
            task = asyncio.create_task(_interrupt_rpc(gen))
            task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
            rep["interrupted_generations"].append(gen)
            await asyncio.sleep(0)          # let the frame leave before the next RPC
            return task

        def _check_interrupt(task):
            """Read an interrupt answer that already landed. True = stop this
            session now (a refusal, or the gateway named our generation stale)."""
            if task is None or not task.done():
                return False
            if task.cancelled():
                rep["interrupt_error"] = "interrupt_cancelled"
                return False
            exc = task.exception()
            if exc is None:
                return False
            code = _reason(exc) or _unclassified_reason(exc)
            if code == "stale_generation":
                rep.update(outcome="stale", reason="stale_generation")
                return True
            if code == "transport_error:TimeoutError":
                # No answer inside the RPC window: the tool call in progress has
                # not ended yet, so the interrupt can still land. Keep polling.
                rep["interrupt_answer"] = code
                return False
            rep.update(outcome="unresolved", reason=code)
            return True

        async def _cancel_queued(rows):
            # Explicitly cancel every queued admission this pass has observed and
            # has not yet attempted — the field revival rode one. BOOKKEEPING
            # RIDES THE RECEIPT, not the transport ok: the canonical handler
            # returns the current admission receipt (already-terminal and
            # claim-race cases included), and the installed gateway's real
            # cancelled-queued-admission receipt is the field PAIR status
            # "terminal" + outcome "cancelled" — asdict(AdmissionReceipt) has
            # no status "cancelled" at all (gateway/session_contract.py,
            # session_authority::_receipt, persistence/authority/admissions.py
            # outcome vocabulary). So BOTH fields are read: terminal +
            # cancelled = this pass cancelled it; terminal + anything else
            # (completed, interrupted, absent) = already terminal, nothing
            # cancelled by us; started = claim race, ruled by the started-row
            # readback, never tallied as cancelled; any other or missing status
            # is missing evidence. A refusal, missing evidence or budget
            # exhaustion never becomes success.
            for aid in sorted(a for a, st in rows.items()
                              if st == "queued" and a not in acted):
                acted.add(aid)
                pre_interrupt.add(aid)
                try:
                    rcpt = await _rpc("prompt.cancel", session_id=sid, admission_id=aid)
                except NativeAdmissionError:
                    raise
                except Exception:
                    _bucket("cancel_failed", aid)
                    continue
                rs = rcpt.get("status") if isinstance(rcpt, dict) else None
                oc = rcpt.get("outcome") if isinstance(rcpt, dict) else None
                if rs == "terminal" and oc == "cancelled":
                    rep["cancelled_admissions"].append(aid)
                elif rs == "terminal":
                    _bucket("already_terminal_admissions", aid)
                elif rs == "started":
                    _bucket("cancel_raced", aid)
                else:
                    _bucket("cancel_unverified", aid)

        try:
            # ASK FIRST: every session's interrupt leaves BEFORE any read is
            # queued. The generation is the caller's own state.db row one and
            # the gateway fences it itself (stale_generation, on the interrupt
            # lane, which the serial read lane cannot block).
            # A pass with SEVERAL sessions asks first: the gateway's serial read
            # lane is what starved the later sessions' first read. One session
            # has no queue to lose its interrupt to — its read is first in an
            # empty lane and answers at once, so the snapshot's own generation
            # stays the fence there (the single-session behavior unchanged).
            row_gen = entry.get("row_generation")
            early_gen = (row_gen if fence is None and len(entries) > 1 and isinstance(row_gen, int)
                         and not isinstance(row_gen, bool) else None)
            early = await _send_interrupt(early_gen) if early_gen is not None else None
            _mark("early_left", "early", sid)
            await ctx["early"].wait()
            snap = await _rpc("session.resume", session_id=sid, **SNAPSHOT_ONLY)
            if not _same_session(snap, sid):
                rep.update(outcome="unresolved", reason="identity_mismatch")
                return
            pre_interrupt |= set(_rows(snap))
            rep["generation_seen"] = snap.get("execution_generation")
            gen = snap.get("execution_generation")
            intr = None
            # A fenced follow-up pass touches ONLY the exact turn it named:
            # a moved generation is stale and never dialled; an already-idle
            # first read is settled AT ONCE (the first-read barrier must not
            # throw away reads that already answered before the budget ends).
            if fence is not None and gen != fence:
                _consume(early)
                rep.update(outcome="stale", reason="generation_moved")
                return
            if fence is not None and not snap.get("running"):
                _consume(early)
                if snap.get("running") is not False or not isinstance(snap.get("pending"), list):
                    rep.update(outcome="unresolved", reason="settlement_unproven")
                    return
                rep.update(outcome="settled", reason="readback_idle")
                return
            if early is not None and early.done() and not early.cancelled():
                exc = early.exception()
                if exc is not None and _reason(exc) == "stale_generation":
                    # The gateway refused the row's generation: this pass read
                    # the snapshot and fences it the same way it always did.
                    try:
                        rep["interrupted_generations"].remove(early_gen)
                    except ValueError:
                        pass
                    early = None
            if snap.get("running"):
                if fence is not None and gen != fence:
                    rep.update(outcome="stale", reason="generation_moved")
                    return
                if not isinstance(gen, int) or isinstance(gen, bool):
                    rep.update(outcome="unresolved", reason="no_generation")
                    return
                if early is not None and gen == early_gen:
                    intr = early
                else:
                    _consume(early)
                    intr = await _send_interrupt(gen)
                if _check_interrupt(intr):
                    return
            elif early is not None:
                _consume(early)
            _mark("first_left", "first", sid)
            await ctx["first"].wait()     # no poll before every session was read once
            if fence is None:
                # A fenced follow-up pass touches ONLY the exact turn it named:
                # an admission queued now may belong to somebody else's work.
                await _cancel_queued(_rows(snap))
            while True:
                if intr is not None and intr.done():
                    if _check_interrupt(intr):
                        return
                    intr = None
                snap = await _rpc("session.resume", session_id=sid, **SNAPSHOT_ONLY)
                if not _same_session(snap, sid):
                    rep.update(outcome="unresolved", reason="identity_mismatch")
                    return
                rep["queue_held_final"] = snap.get("queue_held")
                rows = _rows(snap)
                g2 = snap.get("execution_generation")
                if snap.get("running"):
                    if fence is not None:
                        if g2 != fence:
                            # The session was started again: another turn owns it.
                            rep.update(outcome="stale", reason="generation_moved")
                            return
                        left = deadline - loop.time()
                        if left <= CANCEL_POLL_S * 2:
                            raise NativeAdmissionError("budget_exhausted")
                        await asyncio.sleep(min(CANCEL_POLL_S, left))
                        continue
                    if (rep["interrupted_generations"] and isinstance(g2, int)
                            and g2 not in rep["interrupted_generations"]):
                        started = {a for a, st in rows.items() if st == "started"}
                        if started and started <= pre_interrupt:
                            intr = await _send_interrupt(g2)
                            if _check_interrupt(intr):
                                return
                            continue
                        rep.update(outcome="unresolved", reason="revival_unattributed",
                                   revival_generation=g2)
                        return
                    left = deadline - loop.time()
                    if left <= CANCEL_POLL_S * 2:
                        raise NativeAdmissionError("budget_exhausted")
                    await asyncio.sleep(min(CANCEL_POLL_S, left))
                    continue
                # IDLE IS NOT QUEUE DRAIN, AND AN ABSENT FIELD IS NOT PROOF
                # (HOLD 7524578894 blocker 3): settled requires AFFIRMATIVE
                # authority evidence — running explicitly false AND pending
                # explicitly present. The post-action read only ASSESSES: an
                # admission first seen after the interrupt is read to assess
                # settlement but never cancelled (no attempt attribution), and
                # a refused or unverified cancel survives into the reply as
                # unresolved instead of vanishing behind an idle-looking
                # queue — never report settled over a live queue or over
                # missing evidence.
                if snap.get("running") is not False or not isinstance(snap.get("pending"), list):
                    rep.update(outcome="unresolved", reason="settlement_unproven")
                    return
                if fence is not None:
                    # The fenced turn is over. The pending queue was never this
                    # pass's to cancel, so its state is not a settlement claim.
                    rep.update(outcome="settled", reason="readback_idle")
                    return
                stuck = sorted(a for a, st in rows.items()
                               if st != "terminal" and st != "cancelled")
                if stuck:
                    rep.update(outcome="unresolved", reason="queue_not_drained")
                    return
                gap = "+".join(k for k in ("cancel_failed", "cancel_unverified")
                               if rep.get(k))
                if gap:
                    rep.update(outcome="unresolved", reason=gap)
                    return
                rep.update(outcome=("revived_settled"
                                    if len(rep["interrupted_generations"]) > 1
                                    else "settled"),
                           reason="readback_idle")
                return
        except NativeAdmissionError as exc:
            rep.update(outcome="unresolved", reason=exc.reason)
            return
        except Exception as exc:
            code = _reason(exc)
            if code == "not_found":
                # The authority does not know this session: no canonical turn
                # can live under an authority that never heard of it.
                rep.update(outcome="settled", reason="unknown_to_gateway")
                return
            rep.update(outcome="unresolved",
                       reason=code or _unclassified_reason(exc))
            return

    async def _one(client, entry, deadline, loop):
        try:
            await _cancel_one(client, entry, deadline, loop)
        finally:
            _mark("early_left", "early", entry["session_id"])
            _mark("first_left", "first", entry["session_id"])

    async def _pass(endpoint):
        with _ticket_home(home):
            async with _connect(endpoint) as client:
                loop = asyncio.get_running_loop()
                deadline = loop.time() + budget_s
                # Every session is dialled AT THE SAME TIME (live 2026-12-24: one
                # worker's slow interrupt answer cost the next worker its interrupt):
                # each mutates only its own report dict, and the client answers by
                # request id. Entry order is the ask order. The two barriers inside
                # `_cancel_one` order the wire: asks first, then one read at a time.
                await asyncio.gather(*[_one(client, e, deadline, loop)
                                       for e in entries], return_exceptions=True)

    try:
        endpoint = discover(home)
        if endpoint is None:
            for rep in reports:
                rep.update(outcome="unresolved", reason="no_endpoint")
            return {"schema": CANCEL_SCHEMA, "endpoint": False, "sessions": reports}
        async def _pass_run():
            return await asyncio.wait_for(_pass(endpoint), timeout=budget_s + 1.0)
        _run_blocking(_pass_run, budget_s + 3.5)
    except (asyncio.TimeoutError, TimeoutError):
        for rep in reports:
            if rep.get("reason") == "not_dialled":
                rep["reason"] = "budget_exhausted"
    except Exception as exc:
        code = _reason(exc) or _unclassified_reason(exc)
        for rep in reports:
            if rep.get("reason") == "not_dialled":
                rep["reason"] = code
    return {"schema": CANCEL_SCHEMA, "endpoint": True, "sessions": reports}
