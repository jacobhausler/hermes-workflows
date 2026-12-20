#!/usr/bin/env python3
"""est-orcj9.129: the core gateway's disconnect pair is a typed lifecycle fact.

RED on origin/main (5e04d8c3): both markers —
  DISCONNECTED: "Gateway disconnected; turn outcome is unknown. Resume the
      printed session ID ...; do not resend the work."
  NOT_SENT:     "Gateway disconnected before the request was sent; nothing
      was sent."
(verbatim core hermes_cli/gateway_client.py) — classified `unknown`: the word
"do not resend the work" erased into the same bucket as any prose death. The
real death capture is the core's oneshot failure line: gateway_chat.py's
launch_from_args catches GatewayClientError and failed() prints
"Error: " + message to stderr (rc=1) — the "hermes -z: agent failed:" prefix
occurs nowhere in the installed core, so the U legs run on the seat's real
captured bytes (FIELD_CAPTURE below, verbatim a seat run's node log), not on
a synthetic prefix. The banked
fixture on the bead (its durable fixture directory) measured the
disease at this head against a real gateway simulator: the Q4 ladder
re-drove while the prior gateway session still lived (3 spawns, 3 live
sessions), cancel commands to the gateway = 0 (the #61 quarantine walks the
dead viewer's PROCESS TREE only — the session lives in the gateway daemon,
outside every kill channel the runner holds).

GREEN here: the classifier SPLITS the pair; NOT_SENT (nothing was sent —
replay-safe, and the ladder's own affirmative api_calls==0 join still gates
it) joins the transient ladder, while DISCONNECTED is terminal at the first
attempt OUTSIDE every ladder and runs the settlement leg
`_gateway_turn_settle`: resolve the exact session through the spawn-title
join (ONE row under `<skey>#a<attempt>` — the #596 titled-row key, the same
custody authority #874's door-side snapshot demands), dial the session-level
cancel (canonical `wake_native.cancel_attempts` first — its receipt pair IS
terminal settlement; the control socket itself for the reaped-viewer shape
whose endpoint discovery can no longer answer), then wait BOUNDED
(`_GATEWAY_SETTLE_WAIT_S`, bounded and deliberately LONGER
than the 12 s cancel-verb budget — the terminal stamp is the gateway's last
commit and the fixture measures real drift past 15 s) for the row to
read terminal. The leg never raises: every failure mode rides the record as
settled:false plus a bounded phase/reason.

est-sy342.111 (the #913 follow-ups) rides the same file: the death WORDS type
only off the capture's TRAILING DEATH BLOCK (N1 — a mid-capture quote of the
core sentence is prose), a death line printed AFTER a machine marker outranks
that marker (N4 — the later line is the later fact), and the settlement leg
runs on EVERY face that commits the class — the generic rc≠0 death (E/E2), the
harvest-adopted partial (N2) and the adopted-death record (N2b, the #934
re-review's B1: the orphan re-adopted after a runner respawn, joined on its own
spawn title and profile home), whose drift twin N2c pins that the spawn title is
the LAUNCHED one rather than a re-derivation off the cumulative per-node spawn
counter (the #934 second hold: the two disagree on a transient re-drive, which is
ordinary, so an aligned fixture cannot tell the joins apart); the empty-log twin
documents why it owes none. N3 is the E2 leg: the runner-level LIVE-row shape,
where the dial itself — not just a settled readback — is what the leg asserts.

est-sy342.126 (the #942 MERGE follow-ups FU-A/FU-B/FU-C) rides the same file:
on the adopt face — where rc is unobservable — the disconnect class may only
come from core's REAL death print: a SUCCESS capture that quotes the
disconnect pair (last line, or inside its own fenced answer) stays `done`
(FU-A/S5/S6); a capture that really prints `Error:` + the paired clause keeps
the class AND dials the settlement on EVERY adopted return that reaches a
death, the harvest-partial twin of run_child's N2 face (FU-B/S2/S3, workdir
twin included) and the prose-death twin that today commits `failed schema`
over the death it printed (FU-C/S4). The reviewer's ported probe shapes
(hw-lanes/adoptpins/t/review/probe/probe_shapes.py) read at origin/main:
S5 `failed viewer_disconnect` + a dial against a completed turn, S6
`partial unknown`, S2/S3 `partial unknown` with no settlement, S4
`failed schema`.

est-sy342.119 (the #934 follow-ups) rides the same file: N2 seeds the row LIVE
so the harvest face asserts the DIAL, not just the join (F4); N2d pins the
RAW-RECORD (on_exit) face of the launched-title join — launched #a1 at
spawn_no=2, where the bare-`skey` mutant (M3) and a counter re-derivation both
join the wrong row; FU-2 pins the strict-id refusal that keeps `#` out of a
join base, which is what makes the last-#a split total; FU-3/N2f pin that a
corrupt truthy non-string `skey` answers an empty title and an honest
no_title settlement instead of raising TypeError; and N2e pins F2 — a
schemaless adoption never commits `done` over a disconnect capture.

Pure stdlib, hermetic temp homes only, no door verbs, no network.
Run: python3 tests/test_viewer_disconnect_orcj9129.py
"""
import contextlib
import json
import os
import sqlite3
import socket
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

DISCONNECTED = ("Gateway disconnected; turn outcome is unknown. Resume the printed "
                "session ID to check whether it completed or was interrupted; do not "
                "resend the work.")
NOT_SENT = ("Gateway disconnected before the request was sent; nothing was sent.")
# The core's REAL death bytes (gateway_chat.py failed() -> "Error: " + message,
# stderr, rc=1). FIELD_CAPTURE is verbatim this seat's
# workflows/20261201-002638-zap-restart-20261201-rec/logs/verify.a1.log (the
# sibling VER.a0.log differs only in the session id).
DISC_ERR = "Error: " + DISCONNECTED
NOTS_ERR = "Error: " + NOT_SENT
FIELD_CAPTURE = ("Session local-0555923f44af795e1d4ef069788079657671b7a776a653cb"
                 "3b6be71150daccbc found but has no messages. Starting fresh.\n"
                 + DISC_ERR + "\n\n"
                 "session_id: local-0555923f44af795e1d4ef069788079657671b7a776a65"
                 "3cb3b6be71150daccbc\n")
ESCALATION = "hermes -z: agent failed: " + DISCONNECTED

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {detail[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


SCHEMA = ("create table sessions (id text primary key, title text, model text, "
          "billing_provider text, input_tokens int, output_tokens int, "
          "cache_read_tokens int, reasoning_tokens int, api_call_count int, "
          "tool_call_count int, estimated_cost_usd real, last_activity_at real, "
          "last_activity_description text, ended_at real, started_at real, "
          "expiry_finalized int default 0)")


def seed(db, sid, title, ended=None, api=1):
    c = sqlite3.connect(db)
    c.execute("insert into sessions (id,title,model,billing_provider,input_tokens,"
              "output_tokens,cache_read_tokens,reasoning_tokens,api_call_count,"
              "tool_call_count,estimated_cost_usd,last_activity_at,"
              "last_activity_description,ended_at,started_at) "
              "values (?,?,?,?,0,0,0,0,?,0,0.0,?,?,?,?)",
              (sid, title, "stub-model", "stub", api, time.time(), "admitted",
               ended, time.time()))
    c.commit()
    c.close()


class FakeGateway:
    """unix-socket control channel: records every frame it accepts and (when
    settle_after_dial) stamps the named session terminal on the cancel — the
    readback, not the ack, is what the settlement leg trusts."""

    def __init__(self, sock_path, db, settle_after_dial=True):
        self.db = db
        self.frames = []
        self.settle = settle_after_dial
        try:
            os.unlink(sock_path)
        except OSError:
            pass
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(sock_path))
        self.srv.listen(4)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            msg = json.loads(conn.recv(65536).decode())
            conn.sendall(b"{}")
        except Exception:
            conn.close()
            return
        conn.close()
        self.frames.append(msg)
        sid = msg.get("session_id") or (msg.get("params") or {}).get("session_id")
        if self.settle and msg.get("verb") == "session.interrupt":
            c = sqlite3.connect(self.db)
            c.execute("update sessions set ended_at=? where id=?", (time.time(), sid))
            c.commit()
            c.close()

    def stop(self):
        try:
            self.srv.close()
        except OSError:
            pass


class _env:
    """Patch exactly the leg-visible env: set what we name, force-unset the
    sibling channel vars so a developer's shell cannot leak in."""

    def __init__(self, assign):
        self.assign = assign

    def __enter__(self):
        self.saved = {}
        for k in ("HERMES_HOME", "HERMES_WF_GATEWAY_SOCK", "STUB_GW_SOCK",
                  "HERMES_TUI_GATEWAY_URL", "WORKFLOW_CHILD_MANAGED"):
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


def leg(home, title, wake=None, sock=None, wait=None):
    env = {"HERMES_HOME": str(home)}
    if sock is not None:
        env["HERMES_WF_GATEWAY_SOCK"] = str(sock)
    with _env(env), patch.object(wf, "_native_wake", return_value=wake), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", wait or 5.0):
        return wf._gateway_turn_settle(title, home)


# ---- U: the verbatim death words split into typed classes (RED at main: unknown) ----
# Driven from the REAL captured bytes: the installed core prints the death as
# "Error: " + marker sentence (gateway_chat.py failed()); a real node log
# shaped like FIELD_CAPTURE is the disease this lane must clear, and it read
# `unknown` at the held head. The bare-sentence and marker-prefix shapes are
# typed too: the sentences are the class, wherever they sit in the capture.
cls, marker = wf._classify_rc_output(FIELD_CAPTURE)
check("the four-line field capture (Error: + DISCONNECTED) classifies viewer_disconnect "
      "(not 'unknown')",
      cls == "viewer_disconnect", f"got {cls!r} marker={marker!r}")
cls_n, _ = wf._classify_rc_output("tool chatter before the death\n" + NOTS_ERR)
check("the core's Error: + NOT_SENT capture classifies not_sent (the split survives "
      "the real print path)",
      cls_n == "not_sent", f"got {cls_n!r}")
cls_b, _ = wf._classify_rc_output("Session local-x found but has no messages. Starting fresh.\n"
                                  "output line\n" + DISCONNECTED + "\n")
check("the DISCONNECTED sentence typed wherever it sits in the merged capture "
      "(no Error: prefix needed)",
      cls_b == "viewer_disconnect", f"got {cls_b!r}")
cls_m, _ = wf._classify_rc_output(ESCALATION)
check("the marker-line shape still splits (the -z escalation prefix, if a core "
      "ever prints it, keeps its rung)",
      cls_m == "viewer_disconnect", f"got {cls_m!r}")
cls2, _ = wf._classify_rc_output("hermes -z: agent failed: " + NOT_SENT)
check("the NOT_SENT marker line classifies not_sent (the core's split survives)",
      cls2 == "not_sent", f"got {cls2!r}")
cls_u, _ = wf._classify_rc_output("Error: something odd happened")
check("an unrelated Error: death still lands 'unknown' (no over-match)",
      cls_u == "unknown", f"got {cls_u!r}")
cls_l, _ = wf._classify_rc_output("Error: Gateway disconnected while the operator watched")
check("'gateway disconnected' alone (neither marker clause) stays 'unknown'",
      cls_l == "unknown", f"got {cls_l!r}")
# ---- N1 (est-sy342.111): the death words type only off the TRAILING DEATH ----
# BLOCK (the last `Error:` line onward; with no `Error:` line, the last line).
# A mid-capture QUOTE of the core sentence is prose: a reply restating an
# earlier gateway error, a receipt echoing the marker. Typing off every line
# made such a quote outrank the real death beneath it — terminal class plus a
# cancel dial against an unrelated crash. RED at the #913 head: viewer_disconnect.
_q1 = wf._classify_rc_output(
    "Notes from the last attempt:\n"
    "  the CLI replied: Gateway disconnected; turn outcome is unknown. Resume the "
    "printed session ID to check whether it completed or was interrupted; do not "
    "resend the work.\n"
    "Error: the sandbox vanished underneath the child\n")
check("N1 a QUOTE of the core sentence above a real Error: death is prose -> unknown "
      "(RED at the #913 head: viewer_disconnect)",
      _q1[0] == "unknown" and "sandbox vanished" in (_q1[1] or ""), f"got {_q1!r}")
_q2 = wf._classify_rc_output(
    "Reply: the gateway said Gateway disconnected; turn outcome is unknown. Resume "
    "the printed session ID to check whether it completed or was interrupted; do not "
    "resend the work.\n"
    "Provider said: Error code: 429 (rate_limit)\n")
check("N1 a quoted sentence in a reply body does not outrank the machine marker below it "
      "(RED at the #913 head: viewer_disconnect, which skips every ladder and never "
      "re-drives a rate limit)",
      _q2[0] == "transport", f"got {_q2!r}")
_q3 = wf._classify_rc_output(
    "tool chatter\n"
    "Error: an unrelated line quoting 'do not resend the work' from a ticket\n"
    + DISC_ERR + "\n")
check("N1 the LAST Error: line is the cause: a quote on an earlier Error: line stays "
      "prose while the real death line below it types",
      _q3[0] == "viewer_disconnect", f"got {_q3!r}")
check("N1 the bare phrase as the capture's LAST line still types (the core prints "
      "nothing else; the trailing-block rule is not a narrower net on real deaths)",
      wf._classify_rc_output("chatter\n" + DISCONNECTED)[0] == "viewer_disconnect")
# ---- N4 (est-sy342.111, the hold's F3): precedence between a machine marker ----
# and a death line printed AFTER it. The later line is the later fact: a child
# that recovered a 503 and then lost its viewer died terminal, not transient.
# RED at the #913 head: the marker won and the transient ladder re-drove a turn
# the gateway still held — the exact disease this bead exists for.
_p1 = wf._classify_rc_output(
    "Provider said: Error code: 503\n"
    + DISC_ERR + "\n")
check("N4 a 503 marker line followed by the real disconnect death line is "
      "viewer_disconnect (RED at the #913 head: transport, which re-drove)",
      _p1[0] == "viewer_disconnect", f"got {_p1!r}")
_p2 = wf._classify_rc_output(
    DISC_ERR + "\n"
    "Provider said: Error code: 503\n")
check("N4 the rule is ORDER, not class preference: the same pair reversed keeps the "
      "later marker's transient class (the death line did not outrank a later fact)",
      _p2[0] == "transport", f"got {_p2!r}")
_p3 = wf._classify_rc_output(
    "Reply: Gateway disconnected; turn outcome is unknown. Resume the printed session "
    "ID to check whether it completed or was interrupted; do not resend the work.\n"
    "Provider said: Error code: 503\n"
    "Error: the child segfaulted on the way out\n")
check("N4 with the quote ABOVE the marker and an unrelated death below, neither "
      "typing rule fires and the marker's class stands -> transport",
      _p3[0] == "transport", f"got {_p3!r}")
check("an EMPTY capture types nothing (the empty-log harvest face can never owe the "
      "settlement leg — why it carries none, est-sy342.111 N2's documented twin)",
      wf._classify_rc_output("")[0] == "unknown"
      and wf._classify_rc_output("")[1] is None)
check("not_sent rides the transient ladder (its own words prove nothing was sent)",
      "not_sent" in wf._RETRYABLE_CLASSES)
check("viewer_disconnect stays OUTSIDE every ladder ('do not resend the work')",
      "viewer_disconnect" not in wf._RETRYABLE_CLASSES
      and "viewer_disconnect" not in wf._BOUNDED_RETRY_CLASSES)
check("neither disconnect class claims the structural-zero excuse for a missing "
      "row (the #874 posture: a NOT_SENT no-row miss stays fail-closed)",
      wf._STRUCTURAL_ZERO_CLASSES == frozenset({"session_create_failed"}))

# ---- settlement leg: every phase, hermetic ----
with TemporaryDirectory(prefix="vd129-") as td:
    home = Path(td)
    db = home / "state.db"
    c0 = sqlite3.connect(db)
    c0.execute(SCHEMA)
    c0.commit()
    c0.close()

    check("no spawn title -> no_title, settled:false (nothing to prove)",
          leg(home, None)["phase"] == "no_title")
    r = leg(home, "wf:t:a:dead#a9")
    check("no row under the spawn title -> no_row, settled:false (honest miss; "
          "the leg never invents a session, and the class keeps the death out of "
          "every ladder regardless)",
          r["phase"] == "no_row" and r["settled"] is False)

    seed(db, "local-terminal", "wf:t:a:dead#a0", ended=time.time())
    r = leg(home, "wf:t:a:dead#a0")
    check("row already terminal at the gateway -> already_terminal, settled:true, "
          "no dial needed",
          r["phase"] == "already_terminal" and r["settled"] is True
          and r["session_id"] == "local-terminal")

    seed(db, "local-x1", "wf:t:a:dup#a0")
    seed(db, "local-x2", "wf:t:a:dup#a0")
    r = leg(home, "wf:t:a:dup#a0")
    check("two rows under one title -> ambiguous_rows (the #874 custody law: ONE "
          "row under the exact spawned title, never a guessed or recycled one)",
          r["phase"] == "ambiguous_rows" and r["settled"] is False)

    seed(db, "local-canonical", "wf:t:a:dead#a1")
    seen = {}

    def cancel_attempts(entries, h, budget_s=None):
        seen["entries"] = entries
        seen["home"] = h
        return {"schema": 1, "endpoint": True,
                "sessions": [{"title": entries[0]["title"],
                              "session_id": entries[0]["session_id"],
                              "outcome": "settled", "reason": "unknown_to_gateway",
                              "cancelled_admissions": [],
                              "interrupted_generations": []}]}

    fake_wn = types.SimpleNamespace(cancel_attempts=cancel_attempts)
    r = leg(home, "wf:t:a:dead#a1", wake=fake_wn)
    check("canonical #874 channel: settled receipt -> cancel_settled, settled:true, "
          "custody was the ONE (session_id, title) pair under the spawn title, "
          "against the attempt's own home — no socket dial, no wait (the receipt "
          "pair IS terminal settlement)",
          r["phase"] == "cancel_settled" and r["settled"] is True
          and seen.get("entries") == [{"session_id": "local-canonical",
                                       "title": "wf:t:a:dead#a1"}]
          and Path(str(seen.get("home", "/x"))) == home)

    # the reaped-viewer shape: the canonical endpoint cannot be discovered,
    # the control socket takes the core's own cancel envelope, and the row
    # readback (not the ack) settles the leg.
    seed(db, "local-direct", "wf:t:a:dead#a2")
    gw = FakeGateway(home / "ctl.sock", db)
    try:
        r = leg(home, "wf:t:a:dead#a2", wake=None, sock=home / "ctl.sock", wait=8.0)
        frame = gw.frames[0] if gw.frames else {}
        check("reaped viewer: undiscoverable endpoint -> direct control-socket "
              "session-level cancel in core's own envelope lands (the kill "
              "channel gateway-served seats never had) and the row reads "
              "terminal -> settled_after_dial, settled:true",
              r["phase"] == "settled_after_dial" and r["settled"] is True
              and frame.get("protocol") == 1
              and frame.get("verb") == "session.interrupt"
              and (frame.get("params") or {}).get("session_id") == "local-direct")
    finally:
        gw.stop()

    seed(db, "live-forever", "wf:t:a:dead#a3")
    gw2 = FakeGateway(home / "ctl2.sock", db, settle_after_dial=False)
    try:
        r = leg(home, "wf:t:a:dead#a3", wake=None, sock=home / "ctl2.sock", wait=1.0)
        check("cancel dialled, no terminal settlement inside the bounded wait -> "
              "cancel_dialled, settled:false (the death still commits on the "
              "runner's clock; the record carries the honest state a re-drive "
              "must read)",
              r["phase"] == "cancel_dialled" and r["settled"] is False
              and len(gw2.frames) == 1)
    finally:
        gw2.stop()

    seed(db, "local-orph", "wf:t:a:dead#a4")
    r = leg(home, "wf:t:a:dead#a4", wake=None, sock=None)
    check("open row, no discoverable endpoint, no named channel -> no_channel, "
          "settled:false (never raises, never guesses)",
          r["phase"] == "no_channel" and r["settled"] is False)

    # est-sy342.111 (F2): the ONLY socket knobs production reads are the seat's
    # HERMES_WF_GATEWAY_SOCK and core's own home/gateway.sock. A fixture that
    # points at a live socket through some other name must NOT be obeyed — the
    # leg below dials the same FakeGateway through the deleted seam name and
    # demands the honest `no_channel` answer (RED while the seam sat in
    # production: the runner silently took a test harness's channel).
    seed(db, "local-seam", "wf:t:a:dead#a6")
    gw4 = FakeGateway(home / "ctl4.sock", db, settle_after_dial=False)
    try:
        with _env({"HERMES_HOME": str(home), "STUB_GW_SOCK": str(home / "ctl4.sock")}) \
                , patch.object(wf, "_native_wake", return_value=None):
            r = wf._gateway_turn_settle("wf:t:a:dead#a6", home)
        check("a socket named ONLY through the deleted fixture seam is not a channel "
              "-> no_channel, and the FakeGateway saw no frame (F2)",
              r["phase"] == "no_channel" and r["settled"] is False
              and not gw4.frames)
    finally:
        gw4.stop()

    # a row that vanished from the table is also terminal (archive is terminal)
    seed(db, "local-gone", "wf:t:a:dead#a5")
    gw3 = FakeGateway(home / "ctl3.sock", db, settle_after_dial=False)
    gw3.stop()
    import threading as _th
    def _archive():
        time.sleep(0.3)
        c = sqlite3.connect(db)
        c.execute("delete from sessions where id='local-gone'")
        c.commit(); c.close()
    _th.Thread(target=_archive, daemon=True).start()
    gw4 = FakeGateway(home / "ctl3.sock", db, settle_after_dial=False)  # accepts, no stamp
    try:
        r = leg(home, "wf:t:a:dead#a5", wake=None, sock=home / "ctl3.sock", wait=8.0)
        check("row GONE at re-read (archived = terminal) -> settled_after_dial",
              r["phase"] == "settled_after_dial" and r["settled"] is True)
    finally:
        gw4.stop()

# ---- E: run_child end to end — the death branch is WIRED (the F1 pin) ----
# RED with `if eclass == "viewer_disconnect":` disabled in run_child: the
# record loses gateway_settlement entirely (the U/leg sections above stay
# green under that mutation — before this leg the wiring had NO in-repo
# test). The stub child prints the core's REAL death bytes (FIELD_CAPTURE,
# the four captured lines, rc=1) exactly as gateway_chat.py's failed() does;
# the gateway row under THIS attempt's title is already terminal (a drained
# turn — the fixture's P end-state), so custody resolves through the title
# join with no dial and no wait, and the decoys prove WHICH row the leg may
# touch: never the bare skey, never the prior attempt.
with TemporaryDirectory(prefix="vd129e-") as td:
    ehome = Path(td)
    edb = ehome / "state.db"
    ec = sqlite3.connect(edb)
    ec.execute(SCHEMA)
    ec.commit()
    ec.close()
    E_SID = ("local-0555923f44af795e1d4ef069788079657671b7a776a653cb3b6be71150daccbc")
    seed(edb, E_SID, "wf:e2e:work#a1", ended=time.time())     # THIS attempt: drained
    seed(edb, "local-e2e-bare", "wf:e2e:work", ended=None)    # bare-skey decoy
    seed(edb, "local-e2e-prior", "wf:e2e:work#a0", ended=None)  # prior attempt decoy
    estub = ehome / "hermes_viewer.py"
    estub.write_text("#!/usr/bin/env python3\n"
                     "import os, sys\n"
                     "a = sys.argv[1:]\n"
                     "if '--continue' not in a:\n"
                     "    sys.exit(0)   # capability-probe shape: harmless exit 0\n"
                     "open(os.environ['VD129_LEDGER'], 'a').write(\n"
                     "    a[a.index('--continue') + 1] + '\\n')\n"
                     "sys.stdout.write(" + json.dumps(FIELD_CAPTURE) + ")\n"
                     "sys.exit(1)\n")
    estub.chmod(0o755)
    eledger = ehome / "spawns.ledger"
    eledger.write_text("")
    os.environ["VD129_LEDGER"] = str(eledger)
    erun = ehome / "runs" / "e2e"
    (erun / "nodes").mkdir(parents=True)
    (erun / "gates").mkdir()
    enode = {"id": "work", "type": "agent", "goal": "disconnect lifecycle"}
    (erun / "graph.json").write_text(json.dumps({"name": "e2e", "nodes": [enode]}))
    emeta = {"_run": erun, "hermes_bin": str(estub), "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 15}
    with _env({"HERMES_HOME": str(ehome)}), patch.object(wf, "_native_wake", return_value=None):
        erec = wf.run_child(emeta, enode, {"work": enode}, "disconnect lifecycle", "",
                            None, attempt=1, skey="wf:e2e:work")
    espawns = [l for l in eledger.read_text().splitlines() if l.strip()]
    check("E: the real capture dies viewer_disconnect through run_child "
          "(the class, not 'unknown', on the committed record)",
          erec.get("status") == "failed"
          and erec.get("error_class") == "viewer_disconnect",
          str({k: erec.get(k) for k in ("status", "error_class")})
          + " :: " + str(erec.get("error", ""))[:200])
    check("E: exactly ONE spawn on the attempt key (outside every ladder; the "
          "death path does not re-drive)",
          espawns == ["wf:e2e:work#a1"], str(espawns))
    egs = erec.get("gateway_settlement") or {}
    check("E: the record carries gateway_settlement for THIS attempt's "
          "skey#a-attempt row — custody by title join, settled",
          egs.get("session_id") == E_SID and egs.get("settled") is True
          and egs.get("phase") == "already_terminal", str(egs))
    ec = sqlite3.connect(edb)
    elive = dict(ec.execute("select title, ended_at is not null from sessions "
                            "where title in ('wf:e2e:work','wf:e2e:work#a0')").fetchall())
    ec.close()
    check("E: the decoys stayed untouched — the bare-skey and prior-attempt rows "
          "keep their own state (the leg settles ONLY this attempt's row)",
          elive.get("wf:e2e:work") == 0 and elive.get("wf:e2e:work#a0") == 0,
          str(elive))
    check("E: the error text names the session and its settlement state for the "
          "re-drive to read",
          "wf:e2e:work#a1" in (erec.get("error") or "")
          and "settlement verified" in (erec.get("error") or ""),
          str(erec.get("error", ""))[:300])

# ---- E2 (est-sy342.111 N3): the runner-level leg on a LIVE row — the dial ----
# The E leg's row was already terminal, so the whole cancel leg could be absent
# and E would still pass (`phase: already_terminal`, no dial, no wait). Here the
# attempt's row is OPEN at the gateway and a FakeGateway control channel is the
# named route: the leg must show ONE spawn, ONE session.cancel frame, and the
# record reading cancel_dialled -> settled_after_dial. That is the runner-level
# proof the settlement leg actually runs (the out-of-repo fixture measured the
# re-drive-without-cancel disease; the repo had no leg for it).
with TemporaryDirectory(prefix="vd129e2-") as td2:
    h2 = Path(td2)
    db2 = h2 / "state.db"
    c2 = sqlite3.connect(db2)
    c2.execute(SCHEMA)
    c2.commit()
    c2.close()
    E2_SID = "local-" + "e2" * 24 + "00"
    seed(db2, E2_SID, "wf:e2live:work#a1", ended=None)        # LIVE turn at the gateway
    gw2 = FakeGateway(h2 / "gw.sock", db2, settle_after_dial=True)
    stub2 = h2 / "hermes_viewer.py"
    stub2.write_text("#!/usr/bin/env python3\n"
                     "import os, sys\n"
                     "a = sys.argv[1:]\n"
                     "if '--continue' in a:\n"
                     "    open(os.environ['VD129_LEDGER'], 'a').write(\n"
                     "        a[a.index('--continue') + 1] + '\\n')\n"
                     "    sys.stderr.write(" + json.dumps(FIELD_CAPTURE) + ")\n"
                     "    sys.exit(1)\n"
                     "sys.exit(0)\n")
    stub2.chmod(0o755)
    led2 = h2 / "spawns.ledger"
    led2.write_text("")
    os.environ["VD129_LEDGER"] = str(led2)
    run2 = h2 / "runs" / "e2live"
    (run2 / "nodes").mkdir(parents=True)
    (run2 / "gates").mkdir()
    node2 = {"id": "work", "type": "agent", "goal": "disconnect lifecycle"}
    (run2 / "graph.json").write_text(json.dumps({"name": "e2live", "nodes": [node2]}))
    meta2 = {"_run": run2, "hermes_bin": str(stub2), "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 15}
    with _env({"HERMES_HOME": str(h2), "HERMES_WF_GATEWAY_SOCK": str(h2 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):    # bounded, not the 30 s default
        rec2 = wf.run_child(meta2, node2, {"work": node2}, "disconnect lifecycle", "",
                            None, attempt=1, skey="wf:e2live:work")
    spawns2 = [l for l in led2.read_text().splitlines() if l.strip()]
    gs2 = rec2.get("gateway_settlement") or {}
    # The FakeGateway records each frame AFTER its ack, so give the handler thread
    # its moment — the leg asserts the frame's CONTENTS, and a race here would be
    # the test's own bug, not the runner's.
    for _ in range(50):
        if gw2.frames:
            break
        time.sleep(0.02)
    _f0 = gw2.frames[0] if gw2.frames else {}
    _sid0 = _f0.get("session_id") or (_f0.get("params") or {}).get("session_id")
    check("E2 (N3): a LIVE row through the runner still costs exactly ONE spawn "
          "(the class is outside every ladder — 'unknown' would have re-driven)",
          rec2.get("status") == "failed"
          and rec2.get("error_class") == "viewer_disconnect"
          and spawns2 == ["wf:e2live:work#a1"], str((rec2.get("error_class"), spawns2)))
    check("E2 (N3): the runner dialled session.cancel ONCE against this attempt's "
          "session on the named channel (the E leg's already-terminal row proved "
          "nothing about the dial)",
          len(gw2.frames) == 1
          and gs2.get("phase") == "settled_after_dial"
          and gs2.get("settled") is True and gs2.get("session_id") == E2_SID,
          str((len(gw2.frames), gs2)))
    check("E2 (N3): the cancel frame is core's OWN envelope and nothing else — the"
          " socket's private-verb gate refuses any key outside"
          " {protocol,verb,id,params}, so a fixture-shaped key here is a dial the"
          " real gateway would refuse (est-sy342.111 F2)",
          set(_f0) == {"protocol", "verb", "id", "params"}
          and _f0.get("verb") == "session.interrupt" and _sid0 == E2_SID
          and _f0.get("verb") == "session.interrupt", str(gw2.frames[:1]))
    check("E2 (N3): the error text names the dialled session and its settlement for "
          "the re-drive to read",
          "wf:e2live:work#a1" in (rec2.get("error") or "")
          and "settlement verified" in (rec2.get("error") or ""),
          str(rec2.get("error", ""))[:300])
    gw2.stop()

# ---- N2 (est-sy342.111): the harvest-ADOPTED face owes the SAME leg ----------
# A child that printed its fenced answer and then died on the marker line lands
# `partial` with the class — and before this it committed terminal with NO
# cancel and NO gateway_settlement, i.e. the re-drive read had been lost exactly
# where the answer happened to survive. Red at the #913 head: the field absent.
with TemporaryDirectory(prefix="vd129n2-") as td3:
    h3 = Path(td3)
    db3 = h3 / "state.db"
    c3 = sqlite3.connect(db3)
    c3.execute(SCHEMA)
    c3.commit()
    c3.close()
    N2_SID = "local-" + "n2" * 24 + "00"
    # est-sy342.119 F4: the row is LIVE (was: seeded already-terminal — that
    # proved the title join resolves but left the DIAL itself unpinned on this
    # face, so lifting _stamp_disconnect_settlement off the harvest path
    # changed nothing). A FakeGateway control channel is the named route, so
    # the leg asserts the cancel frame itself, like E2 does for run_child.
    seed(db3, N2_SID, "wf:n2adopt:work#a1", ended=None)          # LIVE turn
    gwn2 = FakeGateway(h3 / "gw.sock", db3, settle_after_dial=True)
    stub3 = h3 / "hermes_viewer.py"
    stub3.write_text("#!/usr/bin/env python3\n"
                     "import json, os, sys\n"
                     "a = sys.argv[1:]\n"
                     "print('```json'); print(json.dumps({'verdict': 'harvested'})); print('```')\n"
                     "if '--continue' in a:\n"
                     "    open(os.environ['VD129_LEDGER'], 'a').write(\n"
                     "        a[a.index('--continue') + 1] + '\\n')\n"
                     "    sys.stderr.write(" + json.dumps(DISC_ERR + "\n") + ")\n"
                     "    sys.exit(1)\n"
                     "sys.exit(0)\n")
    stub3.chmod(0o755)
    led3 = h3 / "spawns.ledger"
    led3.write_text("")
    os.environ["VD129_LEDGER"] = str(led3)
    run3 = h3 / "runs" / "n2adopt"
    (run3 / "nodes").mkdir(parents=True)
    (run3 / "gates").mkdir()
    node3 = {"id": "work", "type": "agent", "goal": "answer then die",
             "schema": {"type": "object", "required": ["verdict"]}}
    (run3 / "graph.json").write_text(json.dumps({"name": "n2adopt", "nodes": [node3]}))
    meta3 = {"_run": run3, "hermes_bin": str(stub3), "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 15}
    with _env({"HERMES_HOME": str(h3), "HERMES_WF_GATEWAY_SOCK": str(h3 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):    # bounded, not the 30 s default
        rec3 = wf.run_child(meta3, node3, {"work": node3}, "answer then die", "",
                            node3["schema"], attempt=1, skey="wf:n2adopt:work")
    spawns3 = [l for l in led3.read_text().splitlines() if l.strip()]
    gs3 = rec3.get("gateway_settlement") or {}
    for _ in range(50):                 # the FakeGateway records after its ack
        if gwn2.frames:
            break
        time.sleep(0.02)
    _f3 = gwn2.frames[0] if gwn2.frames else {}
    check("N2: the answer is still harvested on the adopted face (status partial, "
          "the fenced output rides)",
          rec3.get("status") == "partial"
          and (rec3.get("output") or {}).get("verdict") == "harvested", str(rec3)[:300])
    check("N2 (F4): the adopted partial carries the class AND the settlement DIAL — "
          "the LIVE row under this attempt's title is cancelled ONCE and reads "
          "terminal (RED if _stamp_disconnect_settlement is lifted off the harvest "
          "face; NOT because the old already-terminal seed could not see that "
          "mutation — it could, gateway_settlement is the stamp's own field — but "
          "because that seed could never see a dial that doesn't go out: its "
          "already_terminal read came from the seed itself, zero dial cost. This "
          "leg seeds a LIVE row, so the cancel must really fire)",
          rec3.get("error_class") == "viewer_disconnect"
          and gs3.get("session_id") == N2_SID and gs3.get("settled") is True
          and gs3.get("phase") == "settled_after_dial"
          and len(gwn2.frames) == 1
          and _f3.get("verb") == "session.interrupt"
          and (_f3.get("params") or {}).get("session_id") == N2_SID,
          str((gs3, gwn2.frames[:1])))
    check("N2: one spawn, and the partial's error names the session and its "
          "settlement state like the generic face does",
          spawns3 == ["wf:n2adopt:work#a1"]
          and "wf:n2adopt:work#a1" in (rec3.get("error") or "")
          and "settlement verified" in (rec3.get("error") or ""),
          str((spawns3, rec3.get("error", "")))[:300])
    gwn2.stop()

# ---- N2b (est-sy342.111, the #934 re-review's B1): the ADOPTED-DEATH face ----
# The third face of the same duty. A respawned runner ADOPTS a live orphan (its
# rc is unknowable), the orphan then dies on the core's real disconnect print
# while its gateway turn is still LIVE, and the capture's only fence is closed
# but unparseable — the one shape that reaches `_classify_rc_output` inside
# `_adopt_child` (a parseable fence harvests; prose falls back to {result:…}).
# At the held head eee1ba8c this record committed `viewer_disconnect` with
# `gateway_settlement` absent, 0 cancel frames and the row still live — the
# reviewer's own fixture (hw-lanes/pr934/t/review/probe_adopt.py, ev/adopt-*.json).
# Ported here as the committed leg. Like the F4-reworked N2 partial (which now
# seeds the row LIVE so the dial is asserted on that face too), this row is
# LIVE, so the leg asserts the DIAL itself, like E2: the leg goes red if
# the `_stamp_disconnect_settlement` call is removed from `_adopt_child`.
with TemporaryDirectory(prefix="vd129n2b-") as td4:
    h4 = Path(td4)
    db4 = h4 / "state.db"
    c4 = sqlite3.connect(db4)
    c4.execute(SCHEMA)
    c4.commit()
    c4.close()
    N2B_SID = "local-" + "n3" * 24 + "00"
    seed(db4, N2B_SID, "wf:n2adoptd:work#a1", ended=None)         # LIVE turn
    seed(db4, "local-n2b-bare", "wf:n2adoptd:work", ended=None)   # bare-skey decoy
    seed(db4, "local-n2b-prior", "wf:n2adoptd:work#a0", ended=None)  # prior attempt
    gwb = FakeGateway(h4 / "gw.sock", db4, settle_after_dial=True)
    run4 = h4 / "runs" / "n2adoptd"
    (run4 / "nodes").mkdir(parents=True)
    (run4 / "gates").mkdir()
    (run4 / "logs").mkdir()
    node4 = {"id": "work", "type": "agent", "goal": "orphan",
             "schema": {"type": "object", "required": ["verdict"]}}
    (run4 / "graph.json").write_text(json.dumps({"name": "n2adoptd", "nodes": [node4]}))
    lp4 = run4 / "logs" / "work.a1.log"
    lp4.write_text("Working...\n```json\n{verdict: half-written\n```\n"
                   + DISC_ERR + "\n\nsession_id: " + N2B_SID + "\n")
    _orph = subprocess.Popen(["true"])
    _orph.wait()                        # a pid that is already dead: the orphan died
    child4 = {"pid": _orph.pid, "log_path": str(lp4),
              "skey": "wf:n2adoptd:work#a1", "attempt": 1,
              "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    meta4 = {"_run": run4, "hermes_bin": "/bin/false", "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 20}
    with _env({"HERMES_HOME": str(h4), "HERMES_WF_GATEWAY_SOCK": str(h4 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
        rec4 = wf._adopt_child(meta4, node4, None, child4, node4["schema"])
    gs4 = rec4.get("gateway_settlement") or {}
    for _ in range(50):                 # the FakeGateway records after its ack
        if gwb.frames:
            break
        time.sleep(0.02)
    _f4 = gwb.frames[0] if gwb.frames else {}
    check("N2b (B1): the adopted death commits viewer_disconnect AND the settlement "
          "leg — gateway_settlement for this attempt's spawn-title row, dialled to "
          "terminal (RED at eee1ba8c: no settlement, 0 frames, row live)",
          rec4.get("status") == "failed"
          and rec4.get("error_class") == "viewer_disconnect"
          and str(rec4.get("error", "")).startswith("adopted child died (rc unobservable")
          and gs4.get("session_id") == N2B_SID and gs4.get("settled") is True
          and gs4.get("phase") == "settled_after_dial",
          str({k: rec4.get(k) for k in ("status", "error_class", "gateway_settlement")}))
    check("N2b (B1): exactly ONE cancel frame, core's own envelope, against THIS "
          "attempt's session — never the bare skey, never the prior attempt",
          len(gwb.frames) == 1
          and set(_f4) == {"protocol", "verb", "id", "params"}
          and _f4.get("verb") == "session.interrupt"
          and (_f4.get("params") or {}).get("session_id") == N2B_SID,
          str(gwb.frames[:1]))
    c4b = sqlite3.connect(db4)
    l4 = dict(c4b.execute("select title, ended_at from sessions").fetchall())
    c4b.close()
    check("N2b (B1): the error names the session and its settlement for the re-drive "
          "to read; the decoy rows (bare skey, prior attempt) stay live and untouched",
          "wf:n2adoptd:work#a1" in (rec4.get("error") or "")
          and "settlement verified" in (rec4.get("error") or "")
          and l4.get("wf:n2adoptd:work") is None
          and l4.get("wf:n2adoptd:work#a0") is None,
          str((str(rec4.get("error", ""))[:300], l4)))
    gwb.stop()

# ---- N2c (est-sy342.111 B1, hold 7561948598): the same adopted-death face ----
# under a DRIFTED identity. `child["attempt"]` is the CUMULATIVE per-(node,index)
# spawn counter (`_next_spawn_no`) and never resets; the launched title carries
# run_child's attempt PARAMETER, which restarts at 0 whenever a re-drive mints a
# fresh session key (`wfcommon._launched_title`, est-sy342.60). The two disagree
# on 233 of 2163 committed node records on this seat, so drift is the ordinary
# case. The identity below is NOT hand-seeded: the real `wf.write_spawn_record`
# writes a record at spawn_no=1 whose own argv continues `<base>#a0`, and the real
# `wfcommon._spawn_rec_identity` reads it back as {skey: <base>#a0, attempt: 1}.
# The aligned N2b leg above seeds `#a1` with attempt 1 — the one shape where the
# two counters AGREE — so it cannot tell the launched-title join from a
# re-derivation off the counter. This leg can. RED at a9d2555e, where the join is
# `skey_base + "#a" + child["attempt"]`: the dial lands on the counter-derived
# decoy row, the LIVE `#a0` turn is never cancelled, and the error names a session
# the child never carried. Ported from the reviewer's forcing
# (hw-lanes/classifyfu/t/review/probe_adopt2.py drift, ev/adopt-head-drift.json
# vs ev/adopt-mutjoin-drift.json).
with TemporaryDirectory(prefix="vd129n2c-") as td5:
    h5 = Path(td5)
    db5 = h5 / "state.db"
    c5 = sqlite3.connect(db5)
    c5.execute(SCHEMA)
    c5.commit()
    c5.close()
    N2C_BASE = "wf:n2drift:work"
    N2C_SID = "local-" + "n4" * 24 + "00"
    seed(db5, N2C_SID, N2C_BASE + "#a0", ended=None)                  # LIVE turn
    seed(db5, "local-n2c-decoy", N2C_BASE + "#a1", ended=None)        # counter-derived name
    seed(db5, "local-n2c-bare", N2C_BASE, ended=None)                 # bare-skey decoy
    gwc = FakeGateway(h5 / "gw.sock", db5, settle_after_dial=True)
    run5 = h5 / "runs" / "n2drift"
    (run5 / "nodes").mkdir(parents=True)
    (run5 / "gates").mkdir()
    (run5 / "logs").mkdir()
    node5 = {"id": "work", "type": "agent", "goal": "orphan",
             "schema": {"type": "object", "required": ["verdict"]}}
    (run5 / "graph.json").write_text(json.dumps({"name": "n2drift", "nodes": [node5]}))
    lp5 = run5 / "logs" / "work.a0.log"
    lp5.write_text("Working...\n```json\n{verdict: half-written\n```\n"
                   + DISC_ERR + "\n\nsession_id: " + N2C_SID + "\n")
    # A live child whose OWN argv is what Popen handed it — the launched title.
    _argv5 = [sys.executable, "-c", "import time; time.sleep(30)",
              "--continue", N2C_BASE + "#a0", "--create-if-missing"]
    _orph5 = subprocess.Popen(_argv5)
    time.sleep(0.3)                     # the exec lands before the identity read
    wf.write_spawn_record(run5, node5, {"work": node5}, None, 1, _argv5, lp5,
                          _orph5.pid, N2C_BASE)
    child5 = wf.wfcommon._spawn_rec_identity(
        json.loads((run5 / "nodes" / "work.json").read_text()))
    _orph5.kill(); _orph5.wait()        # the orphan dies on the disconnect print
    check("N2c (B1): the real spawn identity really drifts — launched title #a0, "
          "cumulative counter 1 (the shape the aligned leg cannot express)",
          isinstance(child5, dict) and child5.get("skey") == N2C_BASE + "#a0"
          and child5.get("attempt") == 1, str(child5)[:300])
    meta5 = {"_run": run5, "hermes_bin": "/bin/false", "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 20}
    with _env({"HERMES_HOME": str(h5), "HERMES_WF_GATEWAY_SOCK": str(h5 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
        rec5 = wf._adopt_child(meta5, node5, None, child5, node5["schema"])
    gs5 = rec5.get("gateway_settlement") or {}
    for _ in range(50):                 # the FakeGateway records after its ack
        if gwc.frames:
            break
        time.sleep(0.02)
    _f5 = gwc.frames[0] if gwc.frames else {}
    check("N2c (B1): the drifted adopted death settles the row under its LAUNCHED "
          "title — RED at a9d2555e, where the join names the counter-derived #a1 "
          "and this row is never resolved",
          rec5.get("status") == "failed"
          and rec5.get("error_class") == "viewer_disconnect"
          and gs5.get("session_id") == N2C_SID and gs5.get("settled") is True
          and gs5.get("phase") == "settled_after_dial",
          str({k: rec5.get(k) for k in ("status", "error_class", "gateway_settlement")}))
    check("N2c (B1): exactly ONE cancel frame, and it is the LIVE #a0 turn's SID — "
          "never the counter-derived #a1 decoy, never the bare skey",
          len(gwc.frames) == 1
          and _f5.get("verb") == "session.interrupt"
          and (_f5.get("params") or {}).get("session_id") == N2C_SID,
          str(gwc.frames[:2]))
    c5b = sqlite3.connect(db5)
    l5 = dict(c5b.execute("select title, ended_at from sessions").fetchall())
    c5b.close()
    check("N2c (B1): the operator error names the LAUNCHED title, so the re-drive "
          "watches a session that exists; the decoy rows stay live and untouched "
          "(RED at a9d2555e: the error names #a1 and the decoy is dialled)",
          N2C_BASE + "#a0" in (rec5.get("error") or "")
          and N2C_BASE + "#a1" not in (rec5.get("error") or "")
          and "settlement verified" in (rec5.get("error") or "")
          and l5.get(N2C_BASE) is None
          and l5.get(N2C_BASE + "#a1") is None
          and l5.get(N2C_BASE + "#a0") is not None,
          str((str(rec5.get("error", ""))[:300], l5)))
    gwc.stop()

# ---- N2d (est-sy342.119 item 2): the RAW-RECORD (on_exit) face of the ----------
# launched-title join. N2c drives the ACTIVE-CHILD identity, whose `skey`
# carries the launched title verbatim — so the mutant M3 (`str(child.get("skey")
# or "")` in place of `_launched_title(child)`) survives it at 47/0. The on_exit
# adoption hands _adopt_child the RAW nodes/<id>.json record, whose `skey` is
# the bare base and whose launched title rides ONLY in `spawn_cmd`. Force the
# shape the joins disagree on: launched #a1 at spawn_no=2, minted by the real
# write_spawn_record. M3 falls back to attempt 0 (the #a0 decoy); a counter
# re-derivation names #a2 (no row); only the argv read settles the LIVE #a1
# turn (PR #934 r3 FU-1).
with TemporaryDirectory(prefix="vd129n2d-") as td6:
    h6 = Path(td6)
    db6 = h6 / "state.db"
    c6 = sqlite3.connect(db6)
    c6.execute(SCHEMA)
    c6.commit()
    c6.close()
    N2D_BASE = "wf:n2raw:work"
    N2D_SID = "local-" + "n5" * 24 + "00"
    seed(db6, N2D_SID, N2D_BASE + "#a1", ended=None)                    # LIVE turn
    seed(db6, "local-n2d-prior", N2D_BASE + "#a0", ended=None)          # M3's target
    seed(db6, "local-n2d-bare", N2D_BASE, ended=None)                   # bare-skey decoy
    gwd = FakeGateway(h6 / "gw.sock", db6, settle_after_dial=True)
    run6 = h6 / "runs" / "n2raw"
    (run6 / "nodes").mkdir(parents=True)
    (run6 / "gates").mkdir()
    (run6 / "logs").mkdir()
    node6 = {"id": "work", "type": "agent", "goal": "raw record",
             "schema": {"type": "object", "required": ["verdict"]}}
    (run6 / "graph.json").write_text(json.dumps({"name": "n2raw", "nodes": [node6]}))
    lp6 = run6 / "logs" / "work.a1.log"
    lp6.write_text("Working...\n```json\n{verdict: half-written\n```\n"
                   + DISC_ERR + "\n\nsession_id: " + N2D_SID + "\n")
    _argv6 = [sys.executable, "-c", "import time; time.sleep(30)",
              "--continue", N2D_BASE + "#a1", "--create-if-missing"]
    _orph6 = subprocess.Popen(_argv6)
    time.sleep(0.3)                     # the exec lands before the record write
    wf.write_spawn_record(run6, node6, {"work": node6}, None, 2, _argv6, lp6,
                          _orph6.pid, N2D_BASE)
    child6 = json.loads((run6 / "nodes" / "work.json").read_text())    # the RAW record
    _orph6.kill(); _orph6.wait()        # the orphan dies on the disconnect print
    check("N2d (FU-1): the raw record really drifts — bare base `skey`, cumulative "
          "spawn_no 2, launched #a1 only in spawn_cmd (the shape N2c's identity "
          "cannot express)",
          child6.get("skey") == N2D_BASE and child6.get("attempt") == 2
          and N2D_BASE + "#a1" in (child6.get("spawn_cmd") or []),
          str({k: child6.get(k) for k in ("skey", "attempt", "spawn_cmd")})[:300])
    meta6 = {"_run": run6, "hermes_bin": "/bin/false", "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 20}
    with _env({"HERMES_HOME": str(h6), "HERMES_WF_GATEWAY_SOCK": str(h6 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
        rec6 = wf._adopt_child(meta6, node6, None, child6, node6["schema"])
    gs6 = rec6.get("gateway_settlement") or {}
    for _ in range(50):                 # the FakeGateway records after its ack
        if gwd.frames:
            break
        time.sleep(0.02)
    _f6 = gwd.frames[0] if gwd.frames else {}
    check("N2d (FU-1): the raw-record adopted death settles the row under the "
          "argv-read LAUNCHED title — RED under M3 (bare skey -> the #a0 decoy) "
          "and under a counter re-derivation (-> #a2, no row)",
          rec6.get("status") == "failed"
          and rec6.get("error_class") == "viewer_disconnect"
          and gs6.get("session_id") == N2D_SID and gs6.get("settled") is True
          and gs6.get("phase") == "settled_after_dial",
          str({k: rec6.get(k) for k in ("status", "error_class", "gateway_settlement")}))
    check("N2d (FU-1): exactly ONE cancel frame, and it is the LIVE #a1 turn's SID "
          "— never the #a0 decoy, never the bare skey",
          len(gwd.frames) == 1
          and _f6.get("verb") == "session.interrupt"
          and (_f6.get("params") or {}).get("session_id") == N2D_SID,
          str(gwd.frames[:2]))
    c6b = sqlite3.connect(db6)
    l6 = dict(c6b.execute("select title, ended_at from sessions").fetchall())
    c6b.close()
    check("N2d (FU-1): the operator error names the LAUNCHED #a1 title only; the "
          "#a0 and bare decoys stay live and untouched",
          N2D_BASE + "#a1" in (rec6.get("error") or "")
          and N2D_BASE + "#a0" not in (rec6.get("error") or "")
          and "settlement verified" in (rec6.get("error") or "")
          and l6.get(N2D_BASE) is None and l6.get(N2D_BASE + "#a0") is None
          and l6.get(N2D_BASE + "#a1") is not None,
          str((str(rec6.get("error", ""))[:300], l6)))
    gwd.stop()


# ---- FU-2 (est-sy342.119 item 3): '#' cannot reach a node id — the last-#a ----
# The last-#a split in _adopt_child (and every <skey>#a<attempt> join) differs
# from a first-#a split only when the join base itself can carry "#a". The base
# is <skey>, whose node segment is the node id — and the strict id validator
# (wfcommon.ID_OK: alnum start, [A-Za-z0-9_.-], <=64) refuses '#' outright, so
# the split is total and rpartition is defence-in-depth, never load-bearing on
# an admitted graph. This leg pins the refusal the split's safety rides.
# REVERSAL: widening ID_OK's class to include '#' makes the validator admit
# "work#a1", the error row disappears, and this leg goes red alone.
_f2errs = wf.wfcommon.validate_graph_errors(
    [{"id": "work#a1", "type": "agent", "goal": "hash in the id"}])
check("FU-2: a node id carrying '#a' is REFUSED by the id validator (no '#' in "
      "ID_OK) — no admitted graph can put a second '#a' in a join base, so the "
      "LAST-#a split cannot mis-slice",
      any(e.get("field") == "id" and "invalid node id" in str(e.get("msg", ""))
          for e in _f2errs), str(_f2errs)[:300])

# ---- FU-3 (est-sy342.119 item 4): a truthy non-string skey never raises ----
# A raw record whose `skey` is a truthy NON-string and which carries no usable
# `spawn_cmd` (legacy/foreign record shapes) has no launch title to read and
# none to rebuild. RED on origin/main: `"#a" in skey` dies TypeError.
try:
    _v3 = wf.wfcommon._launched_title({"skey": 123, "attempt": 2})
    _r3 = None
except TypeError as _e3:
    _v3, _r3 = None, str(_e3)
check("FU-3: _launched_title answers the empty title for a truthy non-string "
      "skey with no argv (no TypeError; RED on origin/main: argument of type "
      "'int' is not iterable)",
      _r3 is None and _v3 == "", f"raised={_r3!r} val={_v3!r}")

# ---- N2f (est-sy342.119 item 4 FU-3): the corrupt-skey caller face ----
# The same schemaless adoption with the record's `skey` a truthy NON-string and
# no spawn_cmd: the title is unreadable, so the settlement leg must answer the
# honest no_title miss — never a TypeError, and never a done commit (F2's gate
# is what lets this record reach the title block at all).
with TemporaryDirectory(prefix="vd129n2f-") as td8:
    h8 = Path(td8)
    db8 = h8 / "state.db"
    c8 = sqlite3.connect(db8)
    c8.execute(SCHEMA)
    c8.commit()
    c8.close()
    seed(db8, "local-n2f-any", "12345#a1", ended=None)   # no row under a bare number
    run8 = h8 / "runs" / "n2corrupt"
    (run8 / "nodes").mkdir(parents=True)
    (run8 / "gates").mkdir()
    (run8 / "logs").mkdir()
    node8 = {"id": "work", "type": "agent", "goal": "corrupt skey"}
    (run8 / "graph.json").write_text(json.dumps({"name": "n2corrupt", "nodes": [node8]}))
    lp8 = run8 / "logs" / "work.a1.log"
    lp8.write_text("Working on the task.\n" + DISC_ERR + "\n\nsession_id: local-n2f-x\n")
    _orph8 = subprocess.Popen(["true"])
    _orph8.wait()
    child8 = {"pid": _orph8.pid, "log_path": str(lp8),
              "skey": 12345, "attempt": 1,
              "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    meta8 = {"_run": run8, "hermes_bin": "/bin/false", "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 20}
    try:
        with _env({"HERMES_HOME": str(h8)}), \
                patch.object(wf, "_native_wake", return_value=None), \
                patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
            rec8 = wf._adopt_child(meta8, node8, None, child8, None)
        _r8 = None
    except TypeError as _e8:
        rec8, _r8 = {}, str(_e8)
    gs8 = rec8.get("gateway_settlement") or {}
    check("N2f (FU-3): the adopted death over a corrupt truthy non-string skey "
          "fails with the class and an honest no_title settlement — no TypeError "
          "out of _launched_title (RED at origin/main without the guard: the "
          "reached title block raised)",
          _r8 is None and rec8.get("status") == "failed"
          and rec8.get("error_class") == "viewer_disconnect"
          and gs8.get("phase") == "no_title" and gs8.get("settled") is False,
          str((rec8.get("status"), rec8.get("error_class"), gs8, _r8)))
# ---- N2e (est-sy342.119 item 5 F2): a schemaless adoption never commits DONE ----
# over a disconnect capture. With no node schema, extract_json's prose coercion
# validates trivially (errs == []) and the done branch fired BEFORE any rc
# classification: the viewer_disconnect death — the one class whose own words
# forbid a resend — committed as a finished answer, with no dial and no
# settlement fact (the shape the #934 verdict carried as F2, pre-existing on
# main). RED at origin/main: status done, gateway_settlement absent, 0 frames,
# the LIVE row untouched.
with TemporaryDirectory(prefix="vd129n2e-") as td7:
    h7 = Path(td7)
    db7 = h7 / "state.db"
    c7 = sqlite3.connect(db7)
    c7.execute(SCHEMA)
    c7.commit()
    c7.close()
    N2E_SID = "local-" + "n6" * 24 + "00"
    seed(db7, N2E_SID, "wf:n2nosch:work#a1", ended=None)              # LIVE turn
    gwe = FakeGateway(h7 / "gw.sock", db7, settle_after_dial=True)
    run7 = h7 / "runs" / "n2nosch"
    (run7 / "nodes").mkdir(parents=True)
    (run7 / "gates").mkdir()
    (run7 / "logs").mkdir()
    node7 = {"id": "work", "type": "agent", "goal": "orphan, no schema"}
    (run7 / "graph.json").write_text(json.dumps({"name": "n2nosch", "nodes": [node7]}))
    lp7 = run7 / "logs" / "work.a1.log"
    lp7.write_text("Working on the task.\n" + DISC_ERR + "\n\nsession_id: " + N2E_SID + "\n")
    _orph7 = subprocess.Popen(["true"])
    _orph7.wait()                       # a pid already dead: the orphan died
    child7 = {"pid": _orph7.pid, "log_path": str(lp7),
              "skey": "wf:n2nosch:work#a1", "attempt": 1,
              "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    meta7 = {"_run": run7, "hermes_bin": "/bin/false", "_spawn_n": {},
             "_procs_lock": threading.Lock(), "_procs": {},
             "_stop": threading.Event(), "node_timeout": 20}
    with _env({"HERMES_HOME": str(h7), "HERMES_WF_GATEWAY_SOCK": str(h7 / "gw.sock")}), \
            patch.object(wf, "_native_wake", return_value=None), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0):
        rec7 = wf._adopt_child(meta7, node7, None, child7, None)      # NO schema
    gs7 = rec7.get("gateway_settlement") or {}
    for _ in range(50):
        if gwe.frames:
            break
        time.sleep(0.02)
    _f7 = gwe.frames[0] if gwe.frames else {}
    check("N2e (F2): a schemaless adopted disconnect capture does NOT commit done — "
          "it fails with the class (RED at origin/main: status done, the coercion "
          "laundered the death)",
          rec7.get("status") == "failed"
          and rec7.get("error_class") == "viewer_disconnect",
          str({k: rec7.get(k) for k in ("status", "error_class", "gateway_settlement")}))
    check("N2e (F2): and the death settles — ONE session.interrupt frame against "
          "the LIVE row, settled_after_dial (no settlement at origin/main: the "
          "done commit never reached the leg)",
          gs7.get("session_id") == N2E_SID and gs7.get("settled") is True
          and gs7.get("phase") == "settled_after_dial" and len(gwe.frames) == 1
          and (_f7.get("params") or {}).get("session_id") == N2E_SID,
          str((gs7, gwe.frames[:1])))
    c7b = sqlite3.connect(db7)
    e7 = c7b.execute("select ended_at from sessions where id=?", (N2E_SID,)).fetchone()[0]
    c7b.close()
    check("N2e (F2): the row reads terminal in the gateway DB after the leg",
          e7 is not None, str(e7))
    gwe.stop()

# ---- est-sy342.126 FU-A/FU-B/FU-C: the adopt face types the disconnect only ----
# off core's REAL death print. One driver, six shapes, mirroring the reviewer's
# ported probe (hw-lanes/adoptpins/t/review/probe/probe_shapes.py S2-S6): every
# capture drives the real `_adopt_child` against a LIVE gateway row under the
# launched title, a prior-attempt decoy, and a FakeGateway control channel, so
# the legs assert status, class, settlement phase and the dial frame itself.
REQ = {"type": "object", "required": ["verdict"]}
FENCE_OK = 'Done.\n```json\n{"verdict": "ok"}\n```\n'


def _drive_adopt_shape(tag, capture, schema, answer_json=None, tclass=None):
    """Return (rec, frames, sidx, target_terminal, decoy_terminal) for one
    adopted capture. `started_ns` rides the child dict (the est-c4wx4 R4
    freshness anchor) so the workdir twin can harvest a fresh answer.json.
    `tclass` (est-sy342.148 item 1) forces `_typed_error_class`'s answer, which
    on a real capture only a core -Q turn report can produce — the way to pin
    the harvest returns' class ORDER without inventing a new capture shape."""
    with TemporaryDirectory(prefix="vd126fu-") as tdy:
        hx = Path(tdy)
        dbx = hx / "state.db"
        cx = sqlite3.connect(dbx)
        cx.execute(SCHEMA)
        cx.commit()
        cx.close()
        sidx = "local-" + tag.encode().hex()[:40]
        seed(dbx, sidx, f"wf:fu{tag}:work#a1", ended=None)             # LIVE turn
        seed(dbx, "local-fu-decoy", f"wf:fu{tag}:work#a0", ended=None)  # prior attempt
        gwx = FakeGateway(hx / "gw.sock", dbx, settle_after_dial=True)
        runx = hx / "runs" / f"fu{tag}"
        (runx / "nodes").mkdir(parents=True)
        (runx / "gates").mkdir()
        (runx / "logs").mkdir()
        nodex = {"id": "work", "type": "agent", "goal": "g"}
        if schema:
            nodex["schema"] = schema
        (runx / "graph.json").write_text(
            json.dumps({"name": f"fu{tag}", "nodes": [nodex]}))
        lpx = runx / "logs" / "work.a1.log"
        lpx.write_text(capture.replace("@SID@", sidx))
        if answer_json is not None:
            (runx / "work" / "work").mkdir(parents=True)
            (runx / "work" / "work" / "answer.json").write_text(answer_json)
        _opx = subprocess.Popen(["true"])
        _opx.wait()                       # an already-dead pid: the orphan died
        childx = {"pid": _opx.pid, "log_path": str(lpx),
                  "skey": f"wf:fu{tag}:work#a1", "attempt": 1,
                  "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "started_ns": time.time_ns() - 10**9}
        metax = {"_run": runx, "hermes_bin": "/bin/false", "_spawn_n": {},
                 "_procs_lock": threading.Lock(), "_procs": {},
                 "_stop": threading.Event(), "node_timeout": 20}
        _tcx = (contextlib.nullcontext() if tclass is None else
                patch.object(wf, "_typed_error_class",
                             lambda *a, **k: (tclass, f"forced {tclass}")))
        with _env({"HERMES_HOME": str(hx), "HERMES_WF_GATEWAY_SOCK": str(hx / "gw.sock")}), \
                patch.object(wf, "_native_wake", return_value=None), \
                patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0), _tcx:
            recx = wf._adopt_child(metax, nodex, None, childx, schema)
        frames = []
        for _ in range(50):             # the FakeGateway records after its ack
            if gwx.frames:
                break
            time.sleep(0.02)
        frames = list(gwx.frames)
        gwx.stop()
        cxb = sqlite3.connect(dbx)
        ends = dict(cxb.execute("select id, ended_at from sessions").fetchall())
        cxb.close()
        return (recx, frames, sidx,
                ends.get(sidx) is not None, ends.get("local-fu-decoy") is not None)


def _gs_of(rec):
    return rec.get("gateway_settlement") or {}


def _dialled_once(frames, sidx):
    return (len(frames) == 1
            and frames[0].get("verb") == "session.interrupt"
            and (frames[0].get("params") or {}).get("session_id") == sidx)


# FU-A (S5): schemaless SUCCESS whose LAST line quotes the pair (no Error:
# print). RED at origin/main: the trailing-block fallback typed the quote, the
# F2 gate demoted the clean verdict, and the dial cancelled a completed turn.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s5quote", "Review done. The capture said: gateway disconnected; do not "
               "resend the work. quoted\n", None)
check("FU-A (S5): a schemaless adopted success whose last line quotes the pair stays "
      "DONE with no settlement and no dial (RED at origin/main: failed "
      "viewer_disconnect + a cancel against an open completed turn)",
      _rec.get("status") == "done"
      and "do not resend the work" in str(_rec.get("output"))
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

# FU-A (S6): schema'd SUCCESS whose fenced answer quotes the pair AFTER an
# unrelated Error: line — the typed line sits INSIDE the last fenced block, so
# it is the answer, not a death block. RED at origin/main: partial unknown
# (demoted, harvest-path class).
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s6quote", 'Error: seen in the log below\n```json\n{"verdict": "Gateway '
               'disconnected; do not resend the work. quoted"}\n```\n', REQ)
check("FU-A (S6): a schema'd adopted success whose fence quotes the pair stays DONE "
      "(RED at origin/main: partial unknown — a quote inside the answer demoted a "
      "clean verdict)",
      _rec.get("status") == "done"
      and str((_rec.get("output") or {}).get("verdict", "")).endswith("quoted")
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "output")})[:300])

# FU-B (S2): schema'd node, VALID fenced answer printed, then the core's real
# disconnect print — the harvest partial must keep the class and dial, exactly
# like run_child's N2 face (wf.py:13779-13790). RED at origin/main: partial
# `unknown`, no gateway_settlement, the live row never dialled.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s2fence", FENCE_OK + DISC_ERR + "\n\nsession_id: @SID@\n", REQ)
check("FU-B (S2): the adopted harvest partial keeps viewer_disconnect AND dials — "
      "settled_after_dial, ONE session.interrupt frame, decoy untouched (RED at "
      "origin/main: partial unknown, settlement absent, row live)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "viewer_disconnect"
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _gs_of(_rec).get("settled") is True
      and _gs_of(_rec).get("session_id") == _sid
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False
      and "wf:fus2fence:work#a1" in str(_rec.get("error"))
      and "settlement verified" in str(_rec.get("error")),
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})[:300])

# FU-B (S3): the same capture on a SCHEMABLESS node — the prose coercion no
# longer launders it (F2's gate keeps the demotion), and the partial face owes
# the same class + dial. RED at origin/main: partial unknown, no settlement.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s3fence", FENCE_OK + DISC_ERR + "\n\nsession_id: @SID@\n", None)
check("FU-B (S3): the schemaless adopted harvest partial keeps the class and dials too "
      "(RED at origin/main: partial unknown, settlement absent)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "viewer_disconnect"
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})[:300])

# FU-B (hv_wd twin): schema'd node, prose capture with the real print, FRESH
# answer.json in the child work dir — the workdir harvest partial owes the
# same class + dial. RED at origin/main: partial unknown, no settlement.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s3wprose", "Working on the task.\n" + DISC_ERR + "\n\nsession_id: @SID@\n",
    REQ, answer_json='{"verdict": "ok"}')
check("FU-B (workdir twin): the adopted workdir-harvest partial over a real disconnect "
      "print keeps the class and dials (RED at origin/main: partial unknown, settlement "
      "absent — harvest.source must read workdir, the answer rode disk)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and (_rec.get("harvest") or {}).get("source") == "workdir"
      and _rec.get("error_class") == "viewer_disconnect"
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "harvest",
                                    "gateway_settlement")})[:300])

# FU-C (S4): schema'd node, PLAIN PROSE disconnect capture — the common real
# shape. The {result: prose} coercion misses the schema, and at origin/main
# that coercion outranked the death: failed `schema`, no settlement, no dial.
# The death prints in the capture, so it types FIRST and owes the leg.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s4prose", "Working on the task.\n" + DISC_ERR + "\n\nsession_id: @SID@\n", REQ)
check("FU-C (S4): a schema'd adopted prose disconnect capture commits viewer_disconnect "
      "with the settlement, not failed error_class schema (RED at origin/main: schema, "
      "no gateway_settlement, 0 frames, row live)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "viewer_disconnect"
      and str(_rec.get("error", "")).startswith("adopted child died (rc unobservable")
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _gs_of(_rec).get("settled") is True
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})[:300])

# ---- est-sy342.135 item 3 (the #950 review's FU-3/probe s11): path-invariance ----
# on the DECLINED-fence face. A schema'd adopted capture whose fenced answer
# parses but misses the node schema, followed by core's real disconnect print,
# commits viewer_disconnect WITH the settlement — exactly what run_child's
# rc!=0 twin does for the same capture (its answer_schema_invalid rung sits
# behind `if eclass == "unknown"`, so a typed death outranks the decline).
# RED at origin/main: failed answer_schema_invalid, gateway_settlement absent,
# 0 frames, the LIVE row never dialled (the decline returned before the death
# path could classify). REVERSAL: restoring `if _asi or not _disc_print:`
# reddens this leg alone.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s11decline", '```json\n{"x": 1}\n```\n' + DISC_ERR + "\n\nsession_id: @SID@\n", REQ)
check("item 3: an adopted DECLINED fence over core's real print commits "
      "viewer_disconnect with the settlement, not answer_schema_invalid (RED at "
      "origin/main: answer_schema_invalid, no settlement, 0 frames, row live)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "viewer_disconnect"
      and str(_rec.get("error", "")).startswith("adopted child died (rc unobservable")
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _gs_of(_rec).get("settled") is True
      and _gs_of(_rec).get("session_id") == _sid
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

# ---- est-sy342.135 item 4 (the #950 review's FU-4, probes s15/s16): sibling ----
# death words on the adopt face. F2 and FU-C cover viewer_disconnect; the same
# done/schema coercion launders the OTHER classes the trailing block types.
# run_child types them off _classify_rc_output before any schema bucket, so the
# adopt face must too: NOT_SENT's print commits failed not_sent (and NOT_SENT
# owes no settlement — its own words prove nothing was sent, so there is no
# in-flight turn to dial, exactly like the rc!=0 face), and the core's
# resume-policy refusal commits route_inexpressible, not `schema`. A valid
# fence surviving either print rides the harvest partial with the class kept —
# run_child's N2 law, adopted-face twin. RED at origin/main: the NOT_SENT
# captures commit done (the prose/valid-fence coercion validated), the refusal
# commits failed schema; 0 frames either way, the LIVE row never touched.
# REVERSAL: restoring `_d[0] == "viewer_disconnect"` in _f2_real_error_print
# (and the `eclass == "viewer_disconnect"` gate) reddens these three legs only.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s15notsent", "Working.\n" + NOTS_ERR + "\n\nsession_id: @SID@\n", None)
check("item 4: a schemaless adopted NOT_SENT print commits failed not_sent, not done "
      "(RED at origin/main: done — the coercion laundered the death), and owes no "
      "settlement (nothing was sent: no frame, no gateway_settlement, row stays live)",
      _rec.get("status") == "failed" and _rec.get("error_class") == "not_sent"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s14notfence", FENCE_OK + NOTS_ERR + "\n\nsession_id: @SID@\n", REQ)
check("item 4: a valid fence surviving the NOT_SENT print harvests as partial not_sent, "
      "not done (run_child's N2 law on the adopted face; RED at origin/main: done)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "not_sent"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "output")})[:200])

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s16refusal", "Working.\nError: Resume retains gateway session policy; creation "
                  "overrides are unsupported on resume.\n", REQ)
check("item 4: a schema'd adopted capture printing the core's resume-policy refusal "
      "commits route_inexpressible, not failed schema (RED at origin/main: schema), "
      "with no settlement and no dial (the refusal creates no in-flight turn)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "route_inexpressible"
      and str(_rec.get("error", "")).startswith("adopted child died (rc unobservable")
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)}")

# item 4 workdir face (HOLD 7579496057 B1): the same NOT_SENT print with the
# schema'd node's answer riding the child work dir instead of a stdout fence —
# the `if hv_wd is not None:` return is a separate hunk from the fence return
# s14notfence pins, and it owes the same law: the death's OWN class survives
# the harvest, and NOT_SENT still owes no settlement (the stamp stays
# viewer_disconnect's alone — this leg pins that no-stamp rule at this return
# too; s14notfence pins it only at the fence return). RED at origin/main:
# partial `unknown` — main's `_disc_print` typed only the disconnect, so the
# workdir return laundered the sibling word. RED under M4w: gating this one
# return back to viewer_disconnect reddens ONLY this leg (71/1) — s3wprose and
# s5wd keep viewer_disconnect at this return, and s14notfence/s2fence ride the
# other, unmuted return.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s17notwd", "Working.\n" + NOTS_ERR + "\n\nsession_id: @SID@\n", REQ,
    answer_json='{"verdict": "ok", "files": []}')
check("item 4 (workdir twin): a schema-declined NOT_SENT capture with a valid workdir "
      "answer.json rides partial not_sent from harvest.source=workdir (RED at "
      "origin/main: partial unknown; RED under an M4w gating of the hv_wd return to "
      "viewer_disconnect alone), with no settlement fact, no frame, and the LIVE row "
      "untouched",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and (_rec.get("harvest") or {}).get("source") == "workdir"
      and _rec.get("error_class") == "not_sent"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "harvest")})[:300])

# ---- est-sy342.135 item 1 (the #950 review's FU-A residual, probe s9): the ----
# gate must be EXACT, not trailing-block-wide. The core prints its death as
# `Error: ` + message on ONE line (gateway_chat.py failed()), so the typed line
# must BE that print — a quote of the pair on a LATER line under the trailing-
# block rule is prose the same way S5's quote is: `Error: unrelated trouble`
# followed by a closing line quoting both clauses is a success capture that
# mentions an error, and demoting it cancels a completed turn.
# RED at origin/main (and at bf6f8bf8's probe s9): failed viewer_disconnect +
# ONE session.interrupt dialled against the LIVE row.
# REVERSAL: dropping the typed-line-is-the-print check reddens this leg alone.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s9exact", "Error: unrelated tool hiccup was retried\nDone. The capture said: "
               "gateway disconnected; do not resend the work.\n", None)
check("item 1: a schemaless adopted capture whose unrelated Error: line is followed by "
      "a QUOTING line stays done with no dial (RED at origin/main: failed "
      "viewer_disconnect + a cancel against a completed turn)",
      _rec.get("status") == "done"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

# the fence twin of the same exactness law, est-sy342.135 item 2 (probe s10
# family): _f2_real_error_print must LOCATE the fenced blocks (opener paired
# with a later closer) instead of toggling on every ``` line from the capture
# start — an ODD fence count before a real print used to hide that print and
# bring back F2's done laundering. (a) the print after a closed block plus one
# stray ``` line: 3 fence lines before it, toggle says inside, the print is
# real. RED at origin/main: done, no dial, row live.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s10parity", "Here is the log:\n```\nError: boot notice\n```\n```\n"
                 + DISC_ERR + "\n\nsession_id: @SID@\n", None)
check("item 2: an odd fence count BEFORE the real print does not hide it — the death "
      "commits viewer_disconnect with the settlement (RED at origin/main: done — the "
      "line-wise toggle claimed the print sat inside a block)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "viewer_disconnect"
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _gs_of(_rec).get("settled") is True
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

# (b) the counter-pin: a print INSIDE the last PAIRED fenced block stays the
# answer (the #950 probe s10 shape) — this guards the item-2 cure from
# over-swinging to "always visible". Green at origin/main (the toggle hid it
# too); RED under a cure that stops checking paired containment entirely.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s10inside", "Here is the log:\n```\n" + DISC_ERR
                 + "\n```\nAll fine, finished.\n", None)
check("item 2 counter-pin: a print inside a PAIRED fenced block is still the answer — "
      "done, no dial (green at origin/main; reddens only if paired containment dies)",
      _rec.get("status") == "done"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)}")

# the workdir twin of the same law, est-sy342.135 item 5 (review probe s5wd):
# the same item-3 capture MINUS the fence with a valid <child_work_dir>/
# answer.json. run_child's rc!=0 harvest branch commits the workdir twin with
# the death's OWN class and the stamp (`error_class: eclass`, stamped under
# `eclass == "viewer_disconnect"`) for every harvest source — the adopt face
# must be the same capture classified the same way (est-2ek.1.541 R8
# path-invariance). REGRESSION PIN, green at origin/main: #950's own FU-B rung
# already keeps the class and the stamp at this return, so this leg never
# reddened on main — it guards that rung against a later re-laundering (the
# re-drive must not be able to read the row as an ordinary schema miss while
# the live turn sits undialled). est-sy342.148 item 2 fixes the earlier claim
# ("RED at origin/main") and drops this leg's dead `time.sleep(0.0)` anchor.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "s5wd", '{"note": "progress so far"}\n' + DISC_ERR + "\n\nsession_id: @SID@\n",
    REQ, answer_json='{"verdict": "ok", "files": []}')
check("item 5 (regression pin): a schema-declined capture with the real print and a "
      "valid workdir twin rides partial viewer_disconnect with the settlement (green "
      "at origin/main — #950 FU-B's rung; reddens if that rung is lifted, per mutant "
      "M5), not a laundered schema class",
      _rec.get("status") == "partial"
      and _rec.get("error_class") == "viewer_disconnect"
      and _gs_of(_rec).get("phase") == "settled_after_dial"
      and _gs_of(_rec).get("settled") is True
      and _dialled_once(_fr, _sid) and _term is True and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

# ---- est-sy342.148 items 4 and 5: the N4 cross-check on the ADOPT face ------
# The reviewer's mutant MN4 deletes the `_death_print != eclass` cross-check
# (est-sy342.135's equality guard) and the focused file stayed green: every
# existing N4 leg drives `_classify_rc_output` directly and never reaches
# `_adopt_child`, so the guard could die unnoticed. Item 4 supplies the missing
# adopt-face leg; item 5 closes the divergence the same capture exposes.
#
# The capture is the reviewer's probe n4b: a VALID fenced answer, core's real
# disconnect print, and a LATER machine marker (`Provider said: HTTP 503`)
# beneath it. N4 ranks by POSITION, so the classifier answers the marker's
# class — `transport` — while the print's own class is `viewer_disconnect`.
# That leaves three possible adopt-face verdicts: `done` (the guard nulls the
# print and the clean verdict survives — origin/main), the print's OWN class
# (what mutant MN4 commits, against the later-fact law), or the CLASSIFIER's
# class (what run_child's rc!=0 face commits, because it can see rc). Item 4
# pins the first two apart; item 5 rules the third.
MARKER_503 = "Provider said: HTTP 503 upstream unavailable"
N4B_CAPTURE = FENCE_OK + DISC_ERR + "\n" + MARKER_503 + "\n"
N4A_CAPTURE = "Working.\n" + DISC_ERR + "\n" + MARKER_503 + "\n"


def _drive_run_child_shape(tag, capture, schema, tclass=None, answer_json=None):
    """Return (rec, frames, sidx, target_terminal, spawns) for the rc-OBSERVABLE twin of
    an adopt-face capture: the same bytes, but the child exits 1 so run_child
    sees rc. The stub dies on the FIRST spawn (no tool progress => the transient
    ladder never re-drives, pinned by the spawn count the leg asserts), and the
    gateway row is seeded LIVE so a missing dial is an observation, not a seed."""
    with TemporaryDirectory(prefix="vd148n4-") as tdz:
        hz = Path(tdz)
        dbz = hz / "state.db"
        cz = sqlite3.connect(dbz)
        cz.execute(SCHEMA)
        cz.commit()
        cz.close()
        sidx = "local-" + tag.encode().hex()[:40]
        seed(dbz, sidx, f"wf:n4z{tag}:work#a1", ended=None)             # LIVE turn
        seed(dbz, "local-n4z-decoy", f"wf:n4z{tag}:work#a0", ended=None)
        gwz = FakeGateway(hz / "gw.sock", dbz, settle_after_dial=True)
        stubz = hz / "hermes_n4.py"
        stubz.write_text("#!/usr/bin/env python3\nimport os, sys\n"
                         "open(os.environ['VD148_LEDGER'], 'a').write('spawn\\n')\n"
                         "sys.stdout.write(" + json.dumps(
                             capture.replace("@SID@", sidx)) + ")\n"
                         "sys.exit(1)\n")
        stubz.chmod(0o755)
        ledz = hz / "spawns.ledger"
        ledz.write_text("")
        os.environ["VD148_LEDGER"] = str(ledz)
        runz = hz / "runs" / f"n4z{tag}"
        (runz / "nodes").mkdir(parents=True)
        (runz / "gates").mkdir()
        nodez = {"id": "work", "type": "agent", "goal": "answer then die"}
        if schema:
            nodez["schema"] = schema
        (runz / "graph.json").write_text(
            json.dumps({"name": f"n4z{tag}", "nodes": [nodez]}))
        metaz = {"_run": runz, "hermes_bin": str(stubz), "_spawn_n": {},
                 "_procs_lock": threading.Lock(), "_procs": {},
                 "_stop": threading.Event(), "node_timeout": 15}
        if answer_json is not None:            # the workdir twin, one rung earlier
            (runz / "work" / "work").mkdir(parents=True)
            (runz / "work" / "work" / "answer.json").write_text(answer_json)
        _tcz = (contextlib.nullcontext() if tclass is None else
                patch.object(wf, "_typed_error_class",
                             lambda *a, **k: (tclass, f"forced {tclass}")))
        # est-sy342.174 item 2: this helper COUNTS stub invocations to prove the
        # ONE spawn; the `chat --help` capability probe is a measurement, not a
        # spawn, and the stub would count it (spawns=2 solo). suite.py pins the
        # knob for every case (est-sy342.127, H1); a solo run must be
        # deterministic too, so pin the operator off-switch here exactly like
        # every other stub-counting file. The probe's own law is pinned by
        # tests/test_child_managed_sy342_127.py.
        with _env({"HERMES_HOME": str(hz), "HERMES_WF_GATEWAY_SOCK": str(hz / "gw.sock"),
                   "WORKFLOW_CHILD_MANAGED": "0"}), \
                patch.object(wf, "_native_wake", return_value=None), \
                patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", 5.0), _tcz:
            recz = wf.run_child(metaz, nodez, {"work": nodez}, "answer then die", "",
                                nodez.get("schema"), attempt=1, skey=f"wf:n4z{tag}:work")
        for _ in range(50):             # the FakeGateway records after its ack
            if gwz.frames:
                break
            time.sleep(0.02)
        frames = list(gwz.frames)
        gwz.stop()
        czb = sqlite3.connect(dbz)
        ends = dict(czb.execute("select id, ended_at from sessions").fetchall())
        czb.close()
        spawns = len([l for l in ledz.read_text().splitlines() if l.strip()])
        return (recz, frames, sidx, ends.get(sidx) is not None, spawns)


# Item 4 — the guard has an effect on this face: the print's OWN class may not
# reach the record over a later machine marker, and it may not dial a turn the
# marker says the child already reported. Item 5 rules the remaining choice:
# the adopt face may not answer `done` either, because a real `Error: ` print
# is death evidence whatever rc says and run_child's rc!=0 face types the same
# capture `transport` — so the leg asserts the CLASSIFIER's class, and the two
# faces meet. Both reversals redden this one leg: at origin/main it is `done`
# (the cross-check nulled the print), under MN4 it is `viewer_disconnect` +
# ONE dial + settled_after_dial (the print's own class won the contest that N4
# had already judged).
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape("n4bguard", N4B_CAPTURE, REQ)
check("items 4+5 (N4 + the face divergence, adopt face): a real disconnect print UNDER "
      "a later machine marker is demoted to the CLASSIFIER's class — partial, the "
      "harvested fence rides, error_class transport, no gateway_settlement, 0 frames, "
      "the LIVE row untouched (RED at origin/main: done with no class at all; RED "
      "under mutant MN4: partial viewer_disconnect + ONE session.interrupt + "
      "settled_after_dial)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "transport"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

_recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape("n4bmarker", N4B_CAPTURE, REQ)
check("item 4 twin (rc observable): the SAME capture run by run_child spawns ONCE and "
      "commits the marker's class `transport` with no settlement fact and no dial — "
      "the reference verdict the adopt face is measured against (green at origin/main; "
      "the spawn count pins that no transient re-drive hides behind it)",
      _spawnsz == 1 and _recz.get("status") == "partial"
      and _recz.get("error_class") == "transport"
      and (_recz.get("output") or {}).get("verdict") == "ok"
      and "gateway_settlement" not in _recz and not _frz
      and _termz is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

# Item 5, schemaless twin (reviewer probe n4a): the same capture with no node
# schema, so nothing is harvestable — the generic adopted-death return, where
# run_child commits `failed transport` and origin/main's adopt face committed
# `done`. REVERSAL: the MAINBYTES mutant (main's `_death_print != eclass` ->
# None restored on the head tree) reddens this leg alone.
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape("n4aguard", N4A_CAPTURE, None)
check("item 5 (schemaless twin, adopt face): the same print-plus-marker capture with no "
      "harvestable answer commits failed transport with the settlement duty unowed — "
      "no gateway_settlement, 0 frames, the LIVE row untouched (RED at origin/main: "
      "done; RED under MAINBYTES)",
      _rec.get("status") == "failed" and _rec.get("error_class") == "transport"
      and str(_rec.get("error", "")).startswith("adopted child died (rc unobservable")
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

_recz2, _frz2, _sidz2, _termz2, _spawnsz2 = _drive_run_child_shape(
    "n4amarker", N4A_CAPTURE, None)
check("item 5 twin (rc observable, schemaless): the same capture exits 1 as failed "
      "transport, ONE spawn, no settlement fact and no dial — so the two faces now "
      "read the same death the same way (green at origin/main: this face always "
      "typed it right; the leg is the other half of the pair)",
      _spawnsz2 == 1 and _recz2.get("status") == "failed"
      and _recz2.get("error_class") == "transport"
      and "gateway_settlement" not in _recz2 and not _frz2
      and _termz2 is False,
      str({k: _recz2.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz2} frames={len(_frz2)} term={_termz2}")

# est-sy342.148 item 3 — the untaken branch of the item-2 fence rule, the review's
# hold probe i2c (`i2c_noschema_stray_print_laterfence`, verbatim): a paired fence
# block, a STRAY opener, core's real print, then a closer that pairs with the stray.
# Measured at 8f85e569 the print IS hidden — not by parity toggling (the disease
# item 2 cured) but because the stray opener legitimately pairs with the later
# closer, so the print sits inside a paired block. The adopt face therefore commits
# `done` while run_child, which does not consult the print gate at all (rc is
# visible), commits `partial viewer_disconnect` WITH the settlement duty. The cure
# that would close the divergence (stop pairing) is the cure that makes
# s10inside's quoted log vanish — measured, with this file's final legs against
# origin/main's production bytes: both containment mutants (NOCONTAIN = drop the
# containment scan; I2CFIX = pair fences locally) redden s10inside AND this leg,
# nothing else (logs/r12_NOCONTAIN_mainfinal.log, logs/r12_I2CFIX_mainfinal.log:
# 79/4, the two extra reds being the item-5 legs, which are red at main by
# design). So the matcher stays at origin/main's bytes, changelog.d/964.md's
# claim narrows (it said any single stray fence line; true only for a stray that
# never gets a closer), and BOTH faces of the residual are pinned here: the adopt
# leg is green at origin/main and at this head (a change detector — it reddens
# under either containment mutant, and under nothing else), and the twin leg
# records what the rc face does with the same bytes.
I2C = "```\na\n```\n```\n" + DISC_ERR + "\n```\nmore\n```\n"
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape("i2chide", I2C, None)
check("item 3 (probe i2c, adopt face): a stray opener that pairs with a later closer "
      "still hides the print inside that block — done, no error_class, no dial, the "
      "LIVE row untouched (the narrowed claim; RED under the NOCONTAIN mutant, which is "
      "the reading that would close the divergence and break s10inside)",
      _rec.get("status") == "done" and "error_class" not in _rec
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

_recy, _frY, _sidy, _termy, _spawnsy = _drive_run_child_shape("i2chide", I2C, None)
check("item 3 twin (probe i2c, rc observable): the SAME capture exits 1 as failed "
      "viewer_disconnect WITH the settlement duty and one dial, ONE spawn — the "
      "divergence recorded on the reference face (green at origin/main; this face never "
      "consults the print-suppression gate, so no fence mutant can move it: the "
      "divergence is one-sided by construction)",
      _spawnsy == 1 and _recy.get("status") == "failed"
      and _recy.get("error_class") == "viewer_disconnect"
      and (_recy.get("gateway_settlement") or {}).get("settled") is True
      and _dialled_once(_frY, _sidy) and _termy is True,
      str({k: _recy.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsy} frames={len(_frY)} term={_termy}")

# est-sy342.148 item 1 — the harvest returns' class ORDER, pinned with a forced
# `_typed_error_class` (the review's i5 kit). On a real capture tclass comes only
# from the child's core -Q turn report, so the co-occurrence of a turn-budget
# verdict and a real death print is reachable; which one names the record is a law,
# and #964 shipped it as `death print first` on BOTH harvest returns while
# run_child's rc!=0 harvest arm runs `tclass first`. Both orders are pinned here
# (three adopt legs, two run twins), so neither side can silently flip: the death's
# class survives the harvest (a budget verdict must not launder a live turn — the
# stamp and the dial ride the class), and the reference face keeps its own order.
# REVERSAL: the TCFIRST mutant swaps the adopt order (`(tclass or _death_print or
# "unknown")`) and reddens exactly the three adopt legs (74/3, logs/r7b_tcfirst.log).
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "i5afence", FENCE_OK + DISC_ERR + "\n\nsession_id: @SID@\n", REQ, tclass="cap_exhausted")
check("item 1 (i5a, second harvest return): a forced cap_exhausted tclass may not "
      "launder the real print — partial viewer_disconnect, the fenced verdict riding, "
      "WITH the settlement duty and one dial (RED under TCFIRST; green at origin/main "
      "as a pin of the shipped order)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "viewer_disconnect"
      and (_rec.get("gateway_settlement") or {}).get("settled") is True
      and _dialled_once(_fr, _sid) and _term is True,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "i5bnotsent", FENCE_OK + "Error: Gateway disconnected; nothing was sent.\n"
                  "\n\nsession_id: @SID@\n", REQ, tclass="cap_exhausted")
check("item 1 widened by item 4 (i5b): the NOT_SENT print keeps its own class under a "
      "forced cap_exhausted too — partial not_sent, UNSTAMPED (nothing was sent, no "
      "duty), no frames, the LIVE row untouched (RED under TCFIRST)",
      _rec.get("status") == "partial" and _rec.get("error_class") == "not_sent"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" gs={'gateway_settlement' in _rec} frames={len(_fr)} term={_term}")

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "i5cworkdir", "Working on the task.\n" + DISC_ERR + "\n\nsession_id: @SID@\n", REQ,
    answer_json='{"verdict": "ok"}', tclass="cap_exhausted")
check("item 1 (i5c, FIRST harvest return — the workdir twin): the same order holds one "
      "rung earlier — partial viewer_disconnect harvested from the workdir, class kept, "
      "stamped, one dial (RED under TCFIRST; the s5wd twin of the same law)",
      _rec.get("status") == "partial" and _rec.get("error_class") == "viewer_disconnect"
      and (_rec.get("gateway_settlement") or {}).get("settled") is True
      and _dialled_once(_fr, _sid) and _term is True,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

_recz, _frz2, _sidz2, _termz2, _spawnsz2 = _drive_run_child_shape(
    "i5atcap", FENCE_OK + DISC_ERR + "\n\nsession_id: @SID@\n", REQ, tclass="cap_exhausted")
check("item 1 reference face (i5a): run_child's rc!=0 harvest arm keeps ITS order — the "
      "budget verdict names the record (partial cap_exhausted, unstamped, no dial) — the "
      "documented reverse of the adopt order, pinned so the two laws cannot be merged by "
      "accident (green at origin/main)",
      _spawnsz2 == 1 and _recz.get("status") == "partial"
      and _recz.get("error_class") == "cap_exhausted"
      and "gateway_settlement" not in _recz and not _frz2 and _termz2 is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz2} frames={len(_frz2)} term={_termz2}")

_recz3, _frz3, _sidz3, _termz3, _spawnsz3 = _drive_run_child_shape(
    "i5ctcap", "Working on the task.\n" + DISC_ERR + "\n\nsession_id: @SID@\n", REQ,
    answer_json='{"verdict": "ok"}', tclass="cap_exhausted")
check("item 1 reference face (i5c): the rc face answers the SAME shape differently again "
      "— failed cap_exhausted, unstamped, no dial: its turn-budget rung sits BEFORE the "
      "workdir-twin harvest, so a budget verdict outranks disk (the adopt face has no "
      "budget rung to lose, which is why the two orders differ; green at origin/main)",
      _spawnsz3 == 1 and _recz3.get("status") == "failed"
      and _recz3.get("error_class") == "cap_exhausted"
      and "gateway_settlement" not in _recz3 and not _frz3 and _termz3 is False,
      str({k: _recz3.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz3} frames={len(_frz3)} term={_termz3}")

# est-sy342.148 B1 (the re-review's U2/U3): the item-5 retype may not promote a
# marker with NO typed class — `_classify_rc_output` answers `unknown` for
# `Provider said: …`, and `"unknown"` is truthy, so a truthy retype lets the
# declined-fence branch fall through and the generic death launder the
# declined-answer fact (the validate errors) into `failed unknown`. The cure is
# run_child's own `eclass == "unknown"` rung (wf.py:14403): a death print whose
# class contest resolved to `unknown` is death EVIDENCE (`_dead`) but not a
# class — the decline rung below it still answers `answer_schema_invalid`, and
# the harvest rung keeps a typed turn-budget verdict instead of `unknown`.
MARKER_UNK = "Provider said: the model refused the request body"
U2_CAPTURE = 'Done.\n```json\n{"other": 1}\n```\n' + DISC_ERR + "\n" + MARKER_UNK + "\n"
U3_CAPTURE = FENCE_OK + DISC_ERR + "\n" + MARKER_UNK + "\n"

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape("u2declined", U2_CAPTURE, REQ)
check("B1 (U2, adopt face): a declined fence + real print + later untyped marker keeps "
      "the decline's own rung — failed answer_schema_invalid carrying the validate "
      "errors, no death class, no settlement, no dial (RED at 13d56a6e: failed unknown)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "answer_schema_invalid"
      and "schema validation" in str(_rec.get("error"))
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "error")})[:300]
      + f" frames={len(_fr)} term={_term}")

_recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape("u2declined", U2_CAPTURE, REQ)
check("B1 twin (U2, rc observable): the SAME bytes exit 1 as failed "
      "answer_schema_invalid, ONE spawn, no settlement, no dial — the reference the "
      "adopt leg must match (green at origin/main: run_child's unknown rung already "
      "kept the decline's fact; the head is what lost it)",
      _spawnsz == 1 and _recz.get("status") == "failed"
      and _recz.get("error_class") == "answer_schema_invalid"
      and "gateway_settlement" not in _recz and not _frz
      and _termz is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "u3fencecap", U3_CAPTURE, REQ, tclass="cap_exhausted")
check("B1 (U3, adopt face): a valid fence + real print + untyped marker under a forced "
      "cap_exhausted keeps the TYPED verdict the harvest carries — partial "
      "cap_exhausted, the fenced verdict riding, unstamped, no dial (RED at 13d56a6e: "
      "partial unknown — the truthy retype outranked the turn report)",
      _rec.get("status") == "partial"
      and _rec.get("error_class") == "cap_exhausted"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

_recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape(
    "u3fencecap", U3_CAPTURE, REQ, tclass="cap_exhausted")
check("B1 twin (U3, rc observable): the SAME bytes commit partial cap_exhausted with "
      "the verdict riding, no dial — run_child's documented tclass-first harvest order "
      "(green at origin/main; the death-first twin is the i5a pair)",
      _spawnsz == 1 and _recz.get("status") == "partial"
      and _recz.get("error_class") == "cap_exhausted"
      and (_recz.get("output") or {}).get("verdict") == "ok"
      and "gateway_settlement" not in _recz and not _frz
      and _termz is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

# ---- est-sy342.163 item 1 (the #972 MERGE follow-up, surviving mutant M1): ----
# the decline gate's `(not _dead or _asi)` conjunct is pinned by U5: prose
# transcript (NO fence, so no declined answer either), core's real print, and a
# later UNtyped marker, on a schema'd node. The print is demoted (the unknown
# marker outranks it by position and `unknown` is not a class), `_dead` stays
# death evidence, and the prose coercion is not a fenced answer — so the gate
# may not decline: the fall-through commits the classifier's class, `failed
# unknown`, exactly what run_child's rc!=0 twin commits for the same bytes (no
# fence, so its answer_schema_invalid rung stays behind the fenced-only accept
# rule). MEASURED: reverting the conjunct to bare `not _death_print` (mutant
# M1) keeps forge/main's file at 87/0 — the only shape that moves the term is
# this one (logs in the receipt). REVERSAL: mutant M1 reddens the adopt leg
# alone (it commits `failed schema`, the pre-#972 value); the rc twin never
# consults the print gate. The twin's claim inverts under mutant SERRANY (the
# rc face's `if serr:` accept rule widened past the fenced-only law), which
# reddens the twin leg alone.
U5_CAPTURE = "Working on the task.\n" + DISC_ERR + "\n" + MARKER_UNK + "\n"

_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape("u5prose", U5_CAPTURE, REQ)
check("item 1 (U5, adopt face): prose + real print + later untyped marker on a schema'd "
      "node commits failed unknown through the death path — the decline gate's "
      "(not _dead or _asi) conjunct pinned (RED under mutant M1: failed schema)",
      _rec.get("status") == "failed"
      and _rec.get("error_class") == "unknown"
      and str(_rec.get("error", "")).startswith("adopted child died (rc unobservable")
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "error")})[:300]
      + f" frames={len(_fr)} term={_term}")

_recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape("u5prose", U5_CAPTURE, REQ)
check("item 1 twin (U5, rc observable): the SAME bytes exit 1 as failed unknown, ONE "
      "spawn, no settlement, no dial — the reference the adopt leg must match (green "
      "at forge/main; RED under mutant SERRANY, the unfenced-coercion laundering of "
      "the rc face)",
      _spawnsz == 1 and _recz.get("status") == "failed"
      and _recz.get("error_class") == "unknown"
      and "gateway_settlement" not in _recz and not _frz
      and _termz is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

# ---- est-sy342.163 item 2 (the #972 MERGE follow-up's face split): the decline ----
# rung vs a turn-budget verdict. The reviewer's X1/X6 measured forge/main: a
# declined fence under a cap_exhausted turn report commits `answer_schema_invalid`
# on the adopt face (the decline rung sits BEFORE the `tclass == "cap_exhausted"`
# rung) while run_child commits `cap_exhausted` (its budget rung sits before
# every harvest rung). The third face — the `schema` bucket: unfenced prose, no
# death print at all (X7) — splits identically. (Prose WITH a real print does
# NOT split even at forge/main: `_dead` with no fenced answer already refuses
# the decline there — the conjunct this file's item-1 legs pin.) Cure: the
# decline may not outrank a TYPED turn-budget verdict — the loop's own reason
# names the death, and an unharvestable answer is expected collateral of a
# capped turn — so the decline return falls through to the cap_exhausted rung
# when (and only when) the turn report typed cap_exhausted. RED at forge/main:
# the three adopt legs commit answer_schema_invalid / answer_schema_invalid /
# schema; the three rc twins pin the reference order and are green at
# forge/main by construction (the rung already precedes there). REVERSAL:
# mutant TC-ALIGN (the new `tclass != "cap_exhausted"` conjunct dropped from
# the head tree) reddens exactly the three adopt legs.
X6_CAPTURE = 'Done.\n```json\n{"other": 1}\n```\n\nsession_id: @SID@\n'
X7_CAPTURE = "Working on the task.\n" + MARKER_UNK + "\n"

for _tag, _cap in (("x1declcap", U2_CAPTURE), ("x6declcap", X6_CAPTURE),
                   ("x7prosecap", X7_CAPTURE)):
    _rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(_tag, _cap, REQ,
                                                        tclass="cap_exhausted")
    check(f"item 2 ({_tag}, adopt face): a declined answer under a forced cap_exhausted "
          "turn report commits failed cap_exhausted — the decline may not outrank the "
          "loop's own budget verdict (RED at forge/main: the decline rung returned the "
          "answer-quality class first; mutant TC-ALIGN, the conjunct dropped, redds "
          "exactly these three adopt legs)",
          _rec.get("status") == "failed"
          and _rec.get("error_class") == "cap_exhausted"
          and str(_rec.get("error", "")).startswith("adopted child hit its turn budget")
          and "gateway_settlement" not in _rec and not _fr
          and _term is False and _dterm is False,
          str({k: _rec.get(k) for k in ("status", "error_class", "error")})[:300]
          + f" frames={len(_fr)} term={_term}")

for _tag, _cap in (("x1declcap", U2_CAPTURE), ("x6declcap", X6_CAPTURE),
                   ("x7prosecap", X7_CAPTURE)):
    _recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape(_tag, _cap, REQ,
                                                                  tclass="cap_exhausted")
    check(f"item 2 twin ({_tag}, rc observable): the SAME bytes exit 1 as failed "
          "cap_exhausted, ONE spawn, no dial — run_child's documented budget-first "
          "order is the reference the adopt face now meets (green at forge/main: the "
          "rung already precedes on this face)",
          _spawnsz == 1 and _recz.get("status") == "failed"
          and _recz.get("error_class") == "cap_exhausted"
          and "gateway_settlement" not in _recz and not _frz
          and _termz is False,
          str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
          + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

# est-sy342.174 item 1 (the #23 follow-up's probe p1): the LAST turn-budget face
# divergence. A valid fence plus a TYPED cap_exhausted turn report with NO death
# print. At origin/main the adopt done gate never read tclass and committed
# `done`, while run_child's cap_exhausted rung harvests the same bytes as
# `partial cap_exhausted`. The done gate now reads tclass too, so both faces
# commit the same partial with the fenced verdict riding, unstamped, no dial.
# REVERSAL: deleting the `tclass != "cap_exhausted"` conjunct from the done gate
# reddens the adopt leg (the rc twin stays green at origin/main).
P1_CAPTURE = FENCE_OK + "\nsession_id: @SID@\n"
_rec, _fr, _sid, _term, _dterm = _drive_adopt_shape(
    "p1fencecap", P1_CAPTURE, REQ, tclass="cap_exhausted")
check("est-sy342.174 item 1 (p1, adopt face): a valid fence under a forced "
      "cap_exhausted turn report and no death print commits partial "
      "cap_exhausted with the fenced verdict riding, unstamped, no dial "
      "(RED at origin/main: done with no class at all)",
      _rec.get("status") == "partial"
      and (_rec.get("output") or {}).get("verdict") == "ok"
      and _rec.get("error_class") == "cap_exhausted"
      and "gateway_settlement" not in _rec and not _fr
      and _term is False and _dterm is False,
      str({k: _rec.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" frames={len(_fr)} term={_term}")

_recz, _frz, _sidz, _termz, _spawnsz = _drive_run_child_shape(
    "p1fencecap", P1_CAPTURE, REQ, tclass="cap_exhausted")
check("est-sy342.174 item 1 twin (p1, rc observable): the SAME bytes exit 1 as "
      "partial cap_exhausted, ONE spawn, verdict riding, no dial — the reference "
      "the adopt face now meets (green at origin/main)",
      _spawnsz == 1 and _recz.get("status") == "partial"
      and (_recz.get("output") or {}).get("verdict") == "ok"
      and _recz.get("error_class") == "cap_exhausted"
      and "gateway_settlement" not in _recz and not _frz
      and _termz is False,
      str({k: _recz.get(k) for k in ("status", "error_class", "gateway_settlement")})
      + f" spawns={_spawnsz} frames={len(_frz)} term={_termz}")

print(f"TOTAL {total - fails} PASS, {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
