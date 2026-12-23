#!/usr/bin/env python3
"""Native admission and legacy wake transport compatibility."""
import asyncio
import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
for _k in ("WF_WAKE_SINK_PORT", "API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
           "WF_RUNS_ROOT"):
    os.environ.pop(_k, None)  # hermetic: no inherited endpoint may steer the wake
FAKE_HOME = Path(tempfile.mkdtemp(prefix="wf-native-home-"))  # no config.yaml
os.environ["HERMES_HOME"] = str(FAKE_HOME)
import wf  # noqa: E402

checks = 0
failures = 0


def check(label, cond, detail=""):
    global checks, failures
    checks += 1
    if cond:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: {detail}")


posts = []
MODE = {"code": 202}


class _Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n)
        posts.append({"idem": self.headers.get("Idempotency-Key", ""),
                      "session": self.headers.get("X-Hermes-Session-Id", ""),
                      "body": json.loads(body.decode() or "{}")})
        self.send_response(MODE["code"])
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SINK_PORT = srv.server_address[1]

tmp = Path(tempfile.mkdtemp(prefix="wf-native-"))


def mk_run(run_id, platform):
    r = tmp / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "run.json").write_text(json.dumps(
        {"concurrency": 1, "node_timeout": 60,
         "owner": {"session_id": STORED_SID if platform in ("local", None) else f"{platform}-sid",
                   "ui_session_id": None, "platform": platform}}))
    return r


def ledger(r):
    p = r / "wake.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


STORED_SID = "local-native-wake-session"
ALLOWED_VERBS = {"session.resume", "prompt.submit", "prompt.receipt"}


class GatewayRPCError(Exception):
    """Duck of gateway_client.GatewayRPCError: str() is the bounded reason
    code. Named EXACTLY like the core class — wake_native._reason() gates the
    full-string branch on the typed source (zap review B1 on #749), so a
    credential-shaped message on an untyped exception must NOT become a
    reason; this duck is what carries a real code."""


CLIENTS = []


def _resume_params(clients):
    return [dict(p) for c in clients for m, p in c.calls if m == "session.resume"]


def _resumes_snapshot_only(clients):
    """est-sy342.115 FU-2: the pin runs over EVERY session.resume call, as the
    stop-cancel test does — a second resume site inside wake_native._admit (a
    redrive re-resume) must not dodge the calls[0]-only shape of the old pin."""
    ps = _resume_params(clients)
    return bool(ps) and all(p.get("omit_messages") is True
                             and set(p) == {"session_id", "omit_messages"}
                             for p in ps)


class FakeClient:
    """Scripted native transport: method -> dict result, Exception, or fn(method,
    params) -> result (may raise). Records every call EXCEPT the never-wire
    _timeout knob, exactly like the real client."""

    def __init__(self, script):
        self.script = script
        self.calls = []
        CLIENTS.append(self)  # est-sy342.115 FU-2: every client's calls face the aggregate pin

    async def rpc(self, method, **params):
        params.pop("_timeout", None)
        self.calls.append((method, dict(params)))
        action = self.script.get(method, {})
        if isinstance(action, BaseException):
            raise action
        if callable(action):
            return action(method, params)
        return action


def fake_connect(client, endpoints, tripwire=False):
    @contextlib.asynccontextmanager
    async def _ctx(endpoint):
        if tripwire:
            raise AssertionError("connect seam reached: absence must never attach/start")
        endpoints.append(endpoint)
        yield client
    return _ctx


def exact_sid_resume(store):
    def _resume(method, params):
        if params.get("session_id") != store:
            raise GatewayRPCError("not_found")
        return {"session_id": store, "stored_session_id": store, "subscription_id": "sub-1", "pending": []}
    return _resume


def use_sink():
    os.environ["WF_WAKE_SINK_PORT"] = str(SINK_PORT)


def kill_sink():
    os.environ.pop("WF_WAKE_SINK_PORT", None)


try:
    nw = getattr(wf, "_native_wake", lambda: None)()   # graceful at the pre-fix head
    check("adapter seam: wf._native_wake() loads wake_native.py", nw is not None,
          repr(nw))
    if nw is None:
        print(f"\n{checks} checks, {failures} failures (adapter missing at baseline)")
        sys.exit(1)
    for attr in ("discover", "deliver", "_connect", "_admit"):
        check(f"adapter surface: wake_native.{attr}", callable(getattr(nw, attr, None)),
              repr(getattr(nw, attr, None)))

    _real_discover, _real_connect = nw.discover, nw._connect

    use_sink()
    eps = []
    client = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": {"admission_id": "adm-1", "status": "queued"},
        "prompt.receipt": {"admission_id": "adm-1", "status": "queued", "ref": {"session_id": STORED_SID}},
    })
    nw.discover = lambda home: "EP-SENTINEL"
    nw._connect = fake_connect(client, eps)
    r1 = mk_run("nv-1", "local")
    out = wf.notify(r1, "gate.held", key="g1")
    rows = ledger(r1)
    check("notify: native admission reports delivered", out == "delivered", repr(out))
    check("row: delivered=true with native protocol fields",
          len(rows) == 1 and rows[0].get("delivered") is True
          and rows[0].get("protocol") == "wake-native-admission/v1"
          and rows[0].get("admission_id") == "adm-1"
          and rows[0].get("native_status") == "queued", str(rows))
    check("legacy sink untouched by a native admission", len(posts) == 0, str(posts))
    check("discover-only: connect dialed the DISCOVERED endpoint (never None)",
          eps == ["EP-SENTINEL"], str(eps))
    methods = [m for m, _ in client.calls]
    check("protocol order: resume -> submit -> receipt",
          methods == ["session.resume", "prompt.submit", "prompt.receipt"], str(methods))
    submit = dict(client.calls[1][1])
    check("prompt.submit carries exact owner SID + the stable input_id (=tid)",
          submit.get("session_id") == STORED_SID and submit.get("input_id") == rows[0].get("id"),
          str(submit))
    check("EVERY session.resume call this flow dialed asks for the snapshot only, "
          "with no key a stock core refuses",
          _resumes_snapshot_only([client]), str(_resume_params([client])))
    check("prompt.submit is queued=True unattended=False (no bypass flags)",
          submit.get("queued") is True and submit.get("unattended") is False, str(submit))
    check("receipt readback asked for the returned admission_id",
          client.calls[2][1].get("admission_id") == "adm-1", str(client.calls[2]))
    check("ONLY the three wake verbs were ever dialed (no respond/resolve/bypass)",
          set(methods) <= ALLOWED_VERBS, str(methods))
    before1 = len(client.calls)
    wf.notify(r1, "gate.held", key="g1")                 # respawn re-drive
    check("settled native row: re-drive costs zero verbs, zero rows",
          len(client.calls) == before1 and len(ledger(r1)) == 1,
          f"calls={len(client.calls)} rows={ledger(r1)}")

    eps2 = []
    client2 = FakeClient({"session.resume": exact_sid_resume("some-OTHER-session")})
    nw._connect = fake_connect(client2, eps2)
    r2 = mk_run("nv-2", "local")                          # stamp carries STORED_SID
    out = wf.notify(r2, "gate.held", key="g1")
    rows = ledger(r2)
    check("wrong owner SID: not delivered, typed native_refused",
          out == "undelivered" and len(rows) == 1 and rows[0].get("delivered") is False
          and rows[0].get("error_class") == "native_refused", str(rows))
    check("refused wake FAILS CLOSED: the live sink got zero bypass POSTs",
          len(posts) == 0, str(posts))
    check("refusal never reached prompt.submit (resume gate held)",
          [m for m, _ in client2.calls] == ["session.resume"], str(client2.calls))

    client3 = FakeClient({"session.resume": GatewayRPCError("permission_denied")})
    nw._connect = fake_connect(client3, [])
    r3 = mk_run("nv-3", "local")
    out = wf.notify(r3, "gate.held", key="g1")
    rows = ledger(r3)
    check("permission_denied: delivered=false + native_refused, sink untouched",
          out == "undelivered" and rows[0].get("delivered") is False
          and rows[0].get("error_class") == "native_refused" and len(posts) == 0,
          str(rows))

    attempts = {"n": 0}

    def flaky_submit(method, params):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise GatewayRPCError("connection failed; turn outcome is unknown")
        return {"admission_id": "adm-4", "status": "queued"}
    client4 = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": flaky_submit,
        "prompt.receipt": {"admission_id": "adm-4", "status": "queued", "ref": {"session_id": STORED_SID}},
    })
    nw._connect = fake_connect(client4, [])
    r4 = mk_run("nv-4", "local")
    os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"   # efps: the pre-fix one-shot shape
    out = wf.notify(r4, "gate.held", key="g1")
    rows = ledger(r4)
    check("ambiguous transport failure is try-later (false, native_retry) [one-shot shape]",
          out == "undelivered" and rows[0].get("delivered") is False
          and rows[0].get("error_class") == "native_retry", str(rows))
    out = wf.notify(r4, "gate.held", key="g1")
    rows = ledger(r4)
    submits = [p for m, p in client4.calls if m == "prompt.submit"]
    check("re-drive converges to delivered", out == "delivered"
          and rows[-1].get("delivered") is True, str(rows))
    check("retry reused the STABLE input_id (both submits, equal to the row id)",
          len(submits) == 2 and submits[0].get("input_id") == submits[1].get("input_id")
          == rows[-1].get("id"), str(submits))
    os.environ.pop("WF_WAKE_NATIVE_ATTEMPTS", None)

    # efps (bd_2026-11-13-efps): the IN-CALL ladder — a first-try drop lands
    # inside ONE notify() call under the same tid. A terminal wake has no next
    # event to piggyback, so waiting for the next boundary to re-drive was the
    # dead-drop; the ledger stamps the attempt count on the row.
    attempts2 = {"n": 0}

    def flaky_submit2(method, params):
        attempts2["n"] += 1
        if attempts2["n"] == 1:
            raise GatewayRPCError("connection failed; turn outcome is unknown")
        return {"admission_id": "adm-4b", "status": "queued"}
    client4b = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": flaky_submit2,
        "prompt.receipt": {"admission_id": "adm-4b", "status": "queued", "ref": {"session_id": STORED_SID}},
    })
    nw._connect = fake_connect(client4b, [])
    r4b = mk_run("nv-4b-incall", "local")
    os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "3"
    out = wf.notify(r4b, "gate.held", key="g1")
    rows = ledger(r4b)
    submits4b = [p for m, p in client4b.calls if m == "prompt.submit"]
    check("efps in-call redrive: first-try drop lands inside ONE notify",
          out == "delivered" and len(rows) == 1 and rows[0].get("delivered") is True
          and rows[0].get("wake_attempts") == 2, str(rows))
    check("efps in-call redrive reuses the STABLE input_id across internal attempts",
          len(submits4b) == 2 and submits4b[0].get("input_id") == submits4b[1].get("input_id")
          == rows[0].get("id"), str(submits4b))

    # efps fidelity: a NAMED refusal code rides its true code — the old
    # _reason() collapsed every non-REFUSAL exception into transport_error,
    # so the field census could not tell a busy session from a dead network.
    for code in ("session_busy", "runtime_coordination_required"):
        os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"
        clientF = FakeClient({
            "session.resume": exact_sid_resume(STORED_SID),
            "prompt.submit": GatewayRPCError(code),
        })
        nw._connect = fake_connect(clientF, [])
        rF = mk_run("nv-16-" + code, "local")
        out = wf.notify(rF, "gate.held", key="g1")
        rows = ledger(rF)
        check(f"efps fidelity: refusal rides its code (error names {code}, not transport_error)",
              out == "undelivered" and rows[0].get("delivered") is False
              and code in str(rows[0].get("error", ""))
              and "transport_error" not in str(rows[0].get("error", ""))
              and rows[0].get("error_class") == "native_retry", str(rows))
    os.environ.pop("WF_WAKE_NATIVE_ATTEMPTS", None)

    # efps fidelity: bare PROSE stays the honest transport bucket (no prose
    # fragment smuggled out as a code, no secret leaked as a reason).
    os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "1"
    clientP = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": GatewayRPCError("Connection refused by peer"),
    })
    nw._connect = fake_connect(clientP, [])
    rP = mk_run("nv-17-prose", "local")
    out = wf.notify(rP, "gate.held", key="g1")
    rows = ledger(rP)
    check("efps fidelity: prose exception stays native retry, keeping its exception class",
          out == "undelivered"
          and rows[0].get("error") == "native retry: transport_error:GatewayRPCError"
          and rows[0].get("error_class") == "native_retry", str(rows))
    os.environ.pop("WF_WAKE_NATIVE_ATTEMPTS", None)

    # efps refused NEVER re-drives in-call (fail-closed unchanged):
    os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "3"
    clientR = FakeClient({"session.resume": GatewayRPCError("permission_denied")})
    nw._connect = fake_connect(clientR, [])
    rR = mk_run("nv-18-refused-oneshot", "local")
    out = wf.notify(rR, "gate.held", key="g1")
    check("efps cadence: a refused wake is attempted ONCE even with the ladder armed",
          out == "undelivered" and [m for m, _ in clientR.calls] == ["session.resume"],
          str(clientR.calls))
    os.environ.pop("WF_WAKE_NATIVE_ATTEMPTS", None)

    client5 = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": {"admission_id": "adm-5", "status": "queued"},
        "prompt.receipt": {"admission_id": "adm-5", "status": "unknown", "ref": {"session_id": STORED_SID}},
    })
    nw._connect = fake_connect(client5, [])
    r5 = mk_run("nv-5", "local")
    out = wf.notify(r5, "gate.held", key="g1")
    rows = ledger(r5)
    check("submit queued but readback unknown: try-later, no delivered stamp",
          out == "undelivered" and rows[0].get("delivered") is False
          and rows[0].get("error_class") == "native_retry", str(rows))

    client6 = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": {"admission_id": "adm-6", "status": "started"},
        "prompt.receipt": {"admission_id": "adm-6", "status": "started", "ref": {"session_id": STORED_SID}},
    })
    nw._connect = fake_connect(client6, [])
    r6 = mk_run("nv-6", "local")
    out = wf.notify(r6, "gate.held", key="g1")
    rows = ledger(r6)
    check("started receipt readback = acceptance (not terminal completion)",
          out == "delivered" and rows[0].get("native_status") == "started", str(rows))

    client7 = FakeClient({
        "session.resume": lambda m, p: {"session_id": STORED_SID, "stored_session_id": STORED_SID, "subscription_id": "s",
                                        "pending": [{"prompt_id": "ap-1"}]},
        "prompt.submit": GatewayRPCError("session_busy"),
    })
    nw._connect = fake_connect(client7, [])
    r7 = mk_run("nv-7", "local")
    out = wf.notify(r7, "gate.held", key="g1")
    rows = ledger(r7)
    verbs = {m for m, _ in client7.calls}
    check("approval-pending session: wake stays try-later",
          out == "undelivered" and rows[0].get("delivered") is False
          and rows[0].get("error_class") == "native_retry", str(rows))
    check("no approval-response/resolve verb was ever dialed (not bypassed)",
          all(v in ALLOWED_VERBS for v in verbs) and "session.respond" not in verbs,
          str(sorted(verbs)))

    nw.discover = lambda home: None
    trip = fake_connect(FakeClient({}), [], tripwire=True)   # absence must not connect
    nw._connect = trip
    r8 = mk_run("nv-8-sink", "local")
    before8 = len(posts)
    out = wf.notify(r8, "gate.held", key="g1")
    rows = ledger(r8)
    check("no ready gateway + sink: legacy POST delivers (unchanged)",
          out == "delivered" and rows[0].get("delivered") is True
          and len(posts) == before8 + 1 and "protocol" not in rows[0], str(rows))
    check("absent gateway: zero connect attempts — nothing was started",
          posts[-1]["session"] == STORED_SID, str(posts[-1]))
    kill_sink()
    r9 = mk_run("nv-9-nowhere", "local")
    out = wf.notify(r9, "gate.held", key="g1")
    rows = ledger(r9)
    check("no gateway + no sink: nowhere-ever missing_endpoint (unchanged)",
          out is None and rows[0].get("delivered") is None
          and rows[0].get("error_class") == "missing_endpoint", str(rows))
    use_sink()

    nw.discover = lambda home: (_ for _ in ()).throw(
        AssertionError("native discover reached for an api_server owner"))
    r10 = mk_run("nv-10-apiserver", "api_server")
    before10 = len(posts)
    out = wf.notify(r10, "gate.held", key="g1")
    rows = ledger(r10)
    check("api_server owner: legacy route intact, native seam never consulted",
          out == "delivered" and rows[0].get("delivered") is True
          and len(posts) == before10 + 1, str(rows))

    # Desktop chats and WF_OWNER_SESSION launches stamp no platform. The live
    # API server refuses those sessions (409 permission_denied), so they must
    # take the gateway path, not the HTTP sink.
    unstamped = FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": {"admission_id": "adm-u", "status": "queued"},
        "prompt.receipt": {"admission_id": "adm-u", "status": "queued", "ref": {"session_id": STORED_SID}},
    })
    nw.discover = lambda home: "EP-SENTINEL"
    nw._connect = fake_connect(unstamped, [])
    r11 = mk_run("nv-11-unstamped", None)
    before11 = len(posts)
    out = wf.notify(r11, "node.action_required", key="n1", node="n1")
    rows = ledger(r11)
    check("unstamped owner: native admission delivers, legacy sink untouched",
          out == "delivered" and rows[0].get("protocol") == nw.SCHEMA
          and len(posts) == before11, str(rows))

    # A session the gateway does not know keeps the route it had before.
    nw._connect = fake_connect(FakeClient({"session.resume": exact_sid_resume("some-other-session")}), [])
    r12 = mk_run("nv-12-unstamped-unknown", None)
    before12 = len(posts)
    out = wf.notify(r12, "node.action_required", key="n1", node="n1")
    rows = ledger(r12)
    check("unstamped owner unknown to the gateway: legacy POST delivers",
          out == "delivered" and "protocol" not in rows[0]
          and len(posts) == before12 + 1 and posts[-1]["session"] == STORED_SID, str(rows))

    # not_found after an accepted submit: a turn may exist, so no second transport.
    nw._connect = fake_connect(FakeClient({
        "session.resume": exact_sid_resume(STORED_SID),
        "prompt.submit": {"admission_id": "adm-late", "status": "queued"},
        "prompt.receipt": GatewayRPCError("not_found"),
    }), [])
    r15 = mk_run("nv-15-unstamped-late-notfound", None)
    before15 = len(posts)
    out = wf.notify(r15, "node.action_required", key="n1", node="n1")
    rows = ledger(r15)
    check("unstamped owner, not_found after submit: no legacy POST, typed refusal",
          out == "undelivered" and len(posts) == before15
          and rows[0].get("error_class") == "native_refused", str(rows))

    nw.discover = lambda home: None
    nw._connect = fake_connect(FakeClient({}), [], tripwire=True)
    r13 = mk_run("nv-13-unstamped-nogateway", None)
    before13 = len(posts)
    out = wf.notify(r13, "node.action_required", key="n1", node="n1")
    rows = ledger(r13)
    check("unstamped owner, no gateway: legacy POST delivers",
          out == "delivered" and len(posts) == before13 + 1, str(rows))

    wf._WAKE_NATIVE = None
    wf._WAKE_NATIVE_TRIED = True
    r14 = mk_run("nv-14-unstamped-broken-module", None)
    before14 = len(posts)
    out = wf.notify(r14, "node.action_required", key="n1", node="n1")
    rows = ledger(r14)
    check("unstamped owner, unloadable adapter: legacy POST delivers",
          out == "delivered" and len(posts) == before14 + 1, str(rows))
    wf._WAKE_NATIVE = nw

    use_sink()
    before_broken = len(posts)
    wf._WAKE_NATIVE = None
    wf._WAKE_NATIVE_TRIED = True
    broken = mk_run("nv-broken-module", "local")
    broken_result = wf.notify(broken, "gate.held", key="g1")
    broken_rows = ledger(broken)
    check("unloadable native adapter cannot bypass through legacy HTTP",
          broken_result == "undelivered" and len(posts) == before_broken
          and broken_rows[0].get("error_class") == "native_retry", str(broken_rows))
    wf._WAKE_NATIVE = nw

    # efps terminal CADENCE: _notify_terminal re-drives ONLY an undelivered
    # verdict, bounded by WF_WAKE_TERMINAL_DELAYS — retry-on-next-event is not
    # a recovery path for a last event, so the runner's last word gets its own
    # bounded grace instead of a piggyback that never arrives.
    _real_notify = wf.notify
    try:
        def _ladder_notify(*a, **kw):
            calls.append("run")
            return script.pop(0) if script else "delivered"
        wf.notify = _ladder_notify
        calls, script = [], ["undelivered", "undelivered", "delivered"]
        os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0.01,0.01,0.01"
        v = wf._notify_terminal(Path("/nonexistent-run"), "run.done", [])
        check("efps terminal cadence: undelivered re-drives until it lands (bounded by the ladder)",
              v == "delivered" and len(calls) == 3, f"{v} {calls}")
        calls, script = [], ["skipped"]
        v = wf._notify_terminal(Path("/nonexistent-run"), "run.done", [])
        check("efps terminal cadence: a suppressed/skipped verdict never re-drives",
              v == "skipped" and len(calls) == 1, f"{v} {calls}")
        calls, script = [], ["delivered"]
        v = wf._notify_terminal(Path("/nonexistent-run"), "run.done", [])
        check("efps terminal cadence: a delivered first pass costs zero extra attempts",
              v == "delivered" and len(calls) == 1, f"{v} {calls}")
        calls, script = [], ["undelivered", "delivered"]
        os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0"
        v = wf._notify_terminal(Path("/nonexistent-run"), "run.done", [])
        check("efps terminal cadence: WF_WAKE_TERMINAL_DELAYS=0 disables the grace (one attempt)",
              v == "undelivered" and len(calls) == 1, f"{v} {calls}")
    finally:
        wf.notify = _real_notify
        os.environ.pop("WF_WAKE_TERMINAL_DELAYS", None)

    # ---- est-sy342.58: discovery verdicts ride their core reason code ----
    # The old discover() collapsed EVERY inaccessible verdict into
    # discovery_refused/retry=False, so a 2 s control-socket timeout (core's
    # control_timeout) was recorded as a permanent refusal and the code was
    # lost. The fix: a boundary-proving code stays refused (named); every
    # other coded verdict retries, riding its true code.
    import types as _types
    from types import SimpleNamespace as _NS

    _hc_saved = {k: sys.modules.get(k) for k in
                 ("hermes_cli", "hermes_cli.gateway_runtime")}

    def _install_core_discovery(fn):
        pkg = sys.modules.get("hermes_cli") or _types.ModuleType("hermes_cli")
        mod = _types.ModuleType("hermes_cli.gateway_runtime")
        mod.discover_gateway_endpoint = fn
        sys.modules["hermes_cli"] = pkg
        sys.modules["hermes_cli.gateway_runtime"] = mod

    nw.discover = _real_discover
    try:
        # Unit shape: coded verdicts at the discover() seam itself.
        _install_core_discovery(lambda home, timeout=2.0: _NS(
            state="inaccessible", reason_code="control_timeout", endpoint=None))
        try:
            nw.discover(FAKE_HOME)
            check("58: control_timeout must raise at the discover seam", False, "returned")
        except nw.NativeAdmissionError as exc:
            check("58: control_timeout rides its code as outcome retry",
                  exc.reason == "control_timeout" and exc.retry is True, repr(exc))
        for _code in ("authorization", "profile_mismatch", "profile_parked",
                      "profile_runs_elsewhere"):
            _install_core_discovery(lambda home, timeout=2.0, _c=_code: _NS(
                state="inaccessible", reason_code=_c, endpoint=None))
            try:
                nw.discover(FAKE_HOME)
                check(f"58: {_code} must raise", False, "returned")
            except nw.NativeAdmissionError as exc:
                check(f"58: boundary-proving {_code} stays refused, named by its code",
                      exc.reason == _code and exc.retry is False, repr(exc))
        # Uncoded verdicts keep the conservative legacy shape (secret-leak
        # law: core's detail prose never becomes a reason).
        _install_core_discovery(lambda home, timeout=2.0: _NS(
            state="inaccessible",
            reason_code="socket /run/user/0/hermes/gw.sock: Permission denied (uid 0)",
            endpoint=None))
        try:
            nw.discover(FAKE_HOME)
            check("58: prose reason_code must raise", False, "returned")
        except nw.NativeAdmissionError as exc:
            check("58: unbounded reason_code never leaks prose — legacy refused shape",
                  exc.reason == "discovery_refused" and exc.retry is False
                  and "denied" not in exc.reason, repr(exc))
        _install_core_discovery(lambda home, timeout=2.0: _NS(
            state="inaccessible", reason_code=None, endpoint=None))
        try:
            nw.discover(FAKE_HOME)
            check("58: uncoded inaccessible must raise", False, "returned")
        except nw.NativeAdmissionError as exc:
            check("58: uncoded inaccessible keeps refused",
                  exc.reason == "discovery_refused" and exc.retry is False, repr(exc))

        # Ladder (the row's acceptance 3): fake discovery inaccessible/
        # control_timeout then ready DELIVERS on the in-call ladder under the
        # same tid — one notify(), one ledger row, one submit, stable input_id.
        _seq = iter([
            _NS(state="inaccessible", reason_code="control_timeout", endpoint=None),
            _NS(state="ready", reason_code=None, endpoint="EP-58"),
        ])
        _discover_calls = {"n": 0}

        def _scripted(home, timeout=2.0):
            _discover_calls["n"] += 1
            return next(_seq)
        _install_core_discovery(_scripted)
        client58 = FakeClient({
            "session.resume": exact_sid_resume(STORED_SID),
            "prompt.submit": {"admission_id": "adm-58", "status": "queued"},
            "prompt.receipt": {"admission_id": "adm-58", "status": "queued",
                               "ref": {"session_id": STORED_SID}},
        })
        nw._connect = fake_connect(client58, [])
        r58 = mk_run("nv-58-control-timeout", "local")
        os.environ["WF_WAKE_NATIVE_ATTEMPTS"] = "3"
        out = wf.notify(r58, "gate.held", key="g1")
        rows = ledger(r58)
        submits58 = [p for m, p in client58.calls if m == "prompt.submit"]
        check("58 in-call ladder: control_timeout redrives and lands inside ONE notify",
              out == "delivered" and len(rows) == 1 and rows[0].get("delivered") is True
              and rows[0].get("wake_attempts") == 2 and _discover_calls["n"] == 2,
              f"out={out} rows={rows} discovers={_discover_calls['n']}")
        check("58 in-call ladder re-drives under the SAME tid (one submit, input_id = row id)",
              len(submits58) == 1 and submits58[0].get("input_id") == rows[0].get("id"),
              str(submits58))

        # Refused NEVER re-drives and the code names the refusal on the row
        # (not the collapsed discovery_refused), fail-closed with zero sink POSTs.
        _refused_calls = {"n": 0}

        def _always_authorization(home, timeout=2.0):
            _refused_calls["n"] += 1
            return _NS(state="inaccessible", reason_code="authorization", endpoint=None)
        _install_core_discovery(_always_authorization)
        nw._connect = fake_connect(FakeClient({"session.resume": exact_sid_resume(STORED_SID)}), [])
        rA = mk_run("nv-58-authorization", "local")
        beforeA = len(posts)
        out = wf.notify(rA, "gate.held", key="g1")
        rows = ledger(rA)
        check("58: authorization stays refused, refused-with-code, one discovery call, no sink",
              out == "undelivered" and rows[0].get("delivered") is False
              and rows[0].get("error_class") == "native_refused"
              and rows[0].get("error") == "native refused: authorization"
              and _refused_calls["n"] == 1 and len(posts) == beforeA, str(rows))
        os.environ.pop("WF_WAKE_NATIVE_ATTEMPTS", None)
    finally:
        for _k, _v in _hc_saved.items():
            if _v is None:
                sys.modules.pop(_k, None)
            else:
                sys.modules[_k] = _v

    # est-sy342.115 FU-2 (PR #935 verdict follow-up): the snapshot-only pin must
    # cover EVERY session.resume ever dialed — any site, any scripted scenario.
    # The old pin read client.calls[0] only, so a second resume site in
    # wake_native._admit firing on a retry path (a re-resume that drops
    # omit_messages or adds a non-stock key) never faced it. Reversal proof:
    # wrap the submit in `except Exception:` and re-resume WITHOUT
    # SNAPSHOT_ONLY — the pre-extension file stays green (the dodge) and this
    # leg reddens. The empty-list refusal is deliberate: a refactor that
    # reaches no resume at all must be a decision, not a silent pass.
    check("EVERY session.resume ever dialed (every site, every scenario) is "
          "snapshot-only — no second _admit site dodges the pin",
          _resumes_snapshot_only(CLIENTS), str(_resume_params(CLIENTS)))

finally:
    with contextlib.suppress(Exception):
        nw.discover, nw._connect = _real_discover, _real_connect
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(FAKE_HOME, ignore_errors=True)

print(f"\n{checks} checks, {failures} failures")
sys.exit(1 if failures else 0)
