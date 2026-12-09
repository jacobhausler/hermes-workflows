#!/usr/bin/env python3
"""est-orcj9.129: the core gateway's disconnect pair is a typed lifecycle fact.

RED on origin/main (5e04d8c3): both markers —
  DISCONNECTED: "Gateway disconnected; turn outcome is unknown. Resume the
      printed session ID ...; do not resend the work."
  NOT_SENT:     "Gateway disconnected before the request was sent; nothing
      was sent."
(verbatim core hermes_cli/gateway_client.py; reaching the runner as the
oneshot escalation line, rc=1) — classified `unknown`: the word "do not
resend the work" erased into the same bucket as any prose death. The banked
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

Pure stdlib, hermetic temp homes only, no door verbs, no network.
Run: python3 tests/test_viewer_disconnect_orcj9129.py
"""
import json
import os
import sqlite3
import socket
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
        if (self.settle and msg.get("cmd") == "session.cancel"
                and msg.get("verb", "session.interrupt") == "session.interrupt"):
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


def leg(home, title, wake=None, sock=None, wait=None):
    env = {"HERMES_HOME": str(home)}
    if sock is not None:
        env["HERMES_WF_GATEWAY_SOCK"] = str(sock)
    with _env(env), patch.object(wf, "_native_wake", return_value=wake), \
            patch.object(wf, "_GATEWAY_SETTLE_WAIT_S", wait or 5.0):
        return wf._gateway_turn_settle(title, home)


# ---- U: the verbatim death words split into typed classes (RED at main: unknown) ----
cls, marker = wf._classify_rc_output(ESCALATION)
check("the DISCONNECTED marker line classifies viewer_disconnect (not 'unknown')",
      cls == "viewer_disconnect", f"got {cls!r} marker={marker!r}")
cls2, _ = wf._classify_rc_output("hermes -z: agent failed: " + NOT_SENT)
check("the NOT_SENT marker line classifies not_sent (the core's split survives)",
      cls2 == "not_sent", f"got {cls2!r}")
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
              "terminal -> settled_after_cancel, settled:true",
              r["phase"] == "settled_after_cancel" and r["settled"] is True
              and frame.get("cmd") == "session.cancel"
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
        check("row GONE at re-read (archived = terminal) -> settled_after_cancel",
              r["phase"] == "settled_after_cancel" and r["settled"] is True)
    finally:
        gw4.stop()

print(f"TOTAL {total - fails} PASS, {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
