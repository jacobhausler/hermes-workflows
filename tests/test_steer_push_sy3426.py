#!/usr/bin/env python3
"""est-sy342.6 — steer PUSH: a steer to a verified live child DELIVERS through
session.steer instead of only queueing text the child must pull.

The defect: act_steer only appended to inbox.jsonl and promised "the running
child will pull it at its next inbox call" — a child parked in a long tool
call, or one that never calls the inbox, never saw the line. The gateway
control that reaches a live session is the RPC session.steer(session_id, text,
execution_generation); this row pins the door using it.

Pinned contract (operator rulings R1-R5 on the bead):
  R1 every existing refusal (unknown cmd, no such node, gate node, terminal
     run, settled node, stale graph revision) runs before any delivery and
     delivers nothing;
  R2 push only on a live spawn identity (spawn_record_live) AND exactly one
     open (ended_at null) state.db session row under that launched title;
     execution_generation is that row's runtime_generation, never absent;
  R3 one mechanism per line: delivered => NO inbox row; not delivered =>
     queued exactly as today (same shape, same lock, same revision check);
  R4 the RPC runs outside the graph lock, bounded; any error/timeout/missing
     endpoint/unknown answer means not delivered, never raises; a timed-out
     push says so on the event;
  R5 a delivered line logs steer.delivered (node, chars, session id) and the
     reply says delivered; a queued line keeps steer.queued and names why a
     tried push did not deliver.

Rows: (a) delivered — seam called once, steer.delivered, no inbox line, reply
delivered; (b) seam not delivered (no row / two rows / RPC error / timeout) —
one inbox line in today's shape, steer.queued with the reason, queue wording;
(c) every refusal calls the seam zero times and writes no steer surface;
(d) pending node queues without touching the seam; (e) the graph lock is free
while the seam runs; plus seam-internal rows pinning the generation fence, the
zero/two-row fences and the never-raises law against the real door half.

Isolation like test_amend_reset_semantics_sy34238: a real stub child whose
argv carries the launched title verifies under the ONE spawn-record law; a
seeded state.db under the sandboxed HERMES_HOME serves the session lookup.
Run: cd tests && python3 test_steer_push_sy3426.py
"""
import asyncio
import contextlib
import fcntl
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE)
ROOT = BUILD.parent
os.environ["HERMES_HOME"] = str(BUILD / "home-sy3426")
os.environ["WF_RUNS_ROOT"] = str(BUILD / "home-sy3426" / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(BUILD / "fake")
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("hw3426", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso
_iso.install(door)
import wfcommon  # same path re-imported; used for the pure efp() fingerprint

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond

HOME68 = Path(os.environ["HERMES_HOME"])
if HOME68.exists():
    shutil.rmtree(HOME68)
HOME68.mkdir(parents=True)

NODE = lambda i, **kw: dict({"id": i, "type": "agent", "goal": "x"}, **kw)
CHILDREN = []

def make_run(name, node_recs=None):
    """Create the run dir through the door with the runner spawn suppressed,
    then stamp node records by hand (efp-valid, like the 0924 twin)."""
    nodes = [NODE("a"), NODE("b", after=["a"]), NODE("c")]
    with patch.object(door, "_spawn_runner", lambda *args, **k: None):
        res = door.act_run({"graph": {"name": name, "nodes": nodes}})
    r = HOME68 / "workflows" / res["run_id"]
    assert (r / "graph.json").exists(), res
    if node_recs:
        graph = json.loads((r / "graph.json").read_text())
        byid = {n["id"]: n for n in graph["nodes"]}
        for nid, rec in node_recs.items():
            rec.setdefault("efp", wfcommon.efp(byid, byid[nid]))
            rec.setdefault("fp_rule_version", wfcommon.FP_RULE_VERSION)
            (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return res["run_id"], r

def stub_child(title):
    """A live non-zombie process whose argv carries the launched title — the
    one verification the spawn-record law demands (sy34238 orphan-row shape)."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", title])
    CHILDREN.append(p)
    return p.pid

def seed_session(title, sid, gen, ended=None, extra=()):
    """Seed the seat's state.db with the columns the lookup reads. `ended`
    carries an ISO timestamp to close the row (ended_at set: NOT open)."""
    db = HOME68 / "state.db"
    c = sqlite3.connect(str(db))
    try:
        c.execute("create table if not exists sessions (id text primary key, title text, "
                  "started_at text default '2099-12-08T00:00:00', ended_at text, "
                  "runtime_generation integer)")
        c.execute("insert into sessions (id, title, ended_at, runtime_generation) "
                  "values (?,?,?,?)", (sid, title, ended, gen))
        for row in extra:
            c.execute("insert into sessions (id, title, ended_at, runtime_generation) "
                      "values (?,?,?,?)", row)
        c.commit()
    finally:
        c.close()

def wipe_sessions():
    db = HOME68 / "state.db"
    if not db.exists():
        return
    c = sqlite3.connect(str(db))
    try:
        c.execute("delete from sessions")
        c.commit()
    except sqlite3.OperationalError:
        pass
    finally:
        c.close()

def live_child_run(name):
    """A run reading `running` with a verified live child under node b: the
    committed running record + a stub process carrying the launched title.
    The door sees the runner alive through the RUNNING patch (0924 (c) twin)."""
    rid, r = make_run(name, node_recs={"a": {"status": "done", "output": {"ok": True}}})
    (r / "events.jsonl").write_text(json.dumps({"event": "run.started"}) + "\n")
    title = f"wf:{rid}:b#a1"
    pid = stub_child(title)
    graph = json.loads((r / "graph.json").read_text())
    byid = {n["id"]: n for n in graph["nodes"]}
    (r / "nodes" / "b.json").write_text(json.dumps({
        "status": "running", "pid": pid, "skey": f"wf:{rid}:b", "attempt": 1,
        "log_path": "logs/b.a1.log", "spawn_cmd": ["fake", title],
        "efp": wfcommon.efp(byid, byid["b"]),
        "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    st = door._common.run_state(r)
    return rid, r, title, st

def marker_child_run(name):
    """A run whose node c carries the runner's PRE-POPOP launch marker: a
    status=running record with no pid and the raw spawn key (not the attempt
    title), on a node an amend already removed from the graph — the exact
    shape spawn_record_live intentionally counts live for the KILL law
    (bd_2026-11-13-oaro O-9: the kill is refused at the child's launch seam).
    It proves no PROCESS. Returns (run_id, run, the raw key the marker
    exposes); the steer targets node c."""
    rid, r = make_run(name, node_recs={"a": {"status": "done", "output": {"ok": True}}})
    (r / "events.jsonl").write_text(json.dumps({"event": "run.started"}) + "\n")
    (r / "nodes" / "c.json").write_text(json.dumps({
        "status": "running", "pid": None, "skey": f"wf:{rid}:c", "attempt": 1,
        "log_path": "logs/c.a1.log"}))
    graph = json.loads((r / "graph.json").read_text())
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] != "c"]
    (r / "graph.json").write_text(json.dumps(graph))
    return rid, r, f"wf:{rid}:c"


def gone_child_run(name):
    """Amend removed node 'gone' from the graph while its child record stays
    running with a PROVEN pid (O-9 handle: the steer targets a node absent
    from graph.json and the kill/steer law still owns the lane). Returns
    (run_id, run, the launched attempt title the record exposes)."""
    rid, r = make_run(name, node_recs={"a": {"status": "done", "output": {"ok": True}}})
    (r / "events.jsonl").write_text(json.dumps({"event": "run.started"}) + "\n")
    title = f"wf:{rid}:gone#a1"
    pid = stub_child(title)
    (r / "nodes" / "gone.json").write_text(json.dumps({
        "status": "running", "pid": pid, "skey": f"wf:{rid}:gone", "attempt": 1,
        "log_path": "logs/gone.a1.log"}))
    graph = json.loads((r / "graph.json").read_text())
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] != "c"]
    (r / "graph.json").write_text(json.dumps(graph))
    return rid, r, title


class FakeGateway:
    """The fake gateway client placed BELOW the real wake_native.steer_push:
    records every RPC the transport actually fires (method, kwargs, and the
    graph-lock state at call time) and answers from a script. `sleep_s` makes
    the RPC outlive the caller's bound so the real timeout path runs.
    `on_call` runs synchronously inside the RPC, after the call is recorded —
    the seam for forcing an interleaving (an amend landing mid-push,
    est-sy342.81 item 1)."""
    def __init__(self, reply=None, sleep_s=0.0, lock_probe=None, on_call=None):
        self.reply = reply
        self.sleep_s = sleep_s
        self.lock_probe = lock_probe or (lambda: None)
        self.on_call = on_call
        self.calls = []
    async def rpc(self, method, **kwargs):
        self.calls.append({"method": method,
                           "lock_free": self.lock_probe(),
                           **{k: v for k, v in kwargs.items()
                              if not k.startswith("_")},
                           "_timeout": kwargs.get("_timeout")})
        if self.on_call is not None:
            self.on_call()
        if self.sleep_s:
            await asyncio.sleep(self.sleep_s)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def under_gateway(name, rows, reply, mode="live", sleep_s=0.0, timeout=None,
                  revision=None, on_call=None):
    """Steer the run's eligible node through the REAL door seam and the REAL
    wake_native transport, with a fake gateway client below it. `rows` seeds
    state.db as (sid, gen, ended) tuples under the run's launched title;
    mode "marker" swaps the proven child for the amended-away pre-Popen launch
    marker, mode "gone" steers a proven child whose graph entry an amend
    removed; `revision` sends a graph_revision CAS token ("auto" = the run's
    current head, so an amend landing mid-push is the one that moves it);
    `on_call` runs inside the fake RPC with the run dir (forces an
    interleaving, est-sy342.81 item 1). Returns (act_steer
    reply, gateway recorder, run dir)."""
    wipe_sessions()
    if mode == "marker":
        _rid, r, title = marker_child_run(name)
        node = "c"
    elif mode == "gone":
        _rid, r, title = gone_child_run(name)
        node = "gone"
    else:
        _rid, r, title, _st = live_child_run(name)
        node = "b"
    for sid, gen, ended in rows:
        seed_session(title, sid, gen, ended=ended)
    if revision == "auto":
        revision = door._graph_revision(r)
    gw = FakeGateway(reply=reply, sleep_s=sleep_s,
                     lock_probe=lambda: lock_free(r),
                     on_call=(lambda: on_call(r)) if on_call else None)
    wn = door._wake_native()

    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        yield gw
    p_to = (patch.object(door, "STEER_PUSH_TIMEOUT_S", timeout)
            if timeout is not None else contextlib.nullcontext())
    p1, p2 = RUNNING_PAIR()
    args = {"run_id": r.name, "node": node, "text": "under the wire"}
    if revision is not None:
        args["graph_revision"] = revision
    with p1, p2, patch.object(wn, "discover", lambda home: "gateway://fake"), \
            patch.object(wn, "_connect", _connect), p_to:
        out = door.act_steer(args)
    return out, gw, r


def steer_events(r):
    p = r / "events.jsonl"
    if not p.exists():
        return []
    return [e for e in (json.loads(l) for l in p.read_text().splitlines() if l.strip())
            if str(e.get("event", "")).startswith("steer.")]

def inbox_lines(r):
    p = r / "inbox.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]

def lock_free(r):
    """Non-blocking proof the run's graph.lock is not held (R4/row (e))."""
    with (r / "graph.lock").open("a+b") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(lk, fcntl.LOCK_UN)
        return True

def RUNNING_PAIR():
    return (patch.object(door, "runner_alive", lambda *a, **k: True),
            patch.object(door._common, "runner_alive", lambda *a, **k: True))

# ================= (a) live child DELIVERS through the real transport =================
# Every transport row runs the REAL wake_native.steer_push against a fake
# gateway client placed BELOW it (hold comment 7507164470 item 3): the RPC
# method, target, generation and bound are asserted at the wire, the graph
# lock state is probed from inside the call, and the closed-row / timeout
# paths are exercised for real — not against a stub above the seam.
p1, p2 = RUNNING_PAIR()
with p1, p2:
    _, r0, title0, st = live_child_run("sy3426-setup")
check("setup: live-child node reads running",
      st["nodes"]["b"]["status"] == "running" and st["status"] == "running",
      json.dumps({k: v["status"] for k, v in st["nodes"].items()}))
out, gw, r = under_gateway("sy3426-a", [("sess-sy3426-a", 77, None)],
                           {"status": "queued", "execution_generation": 77})
check("a: exactly one RPC — method session.steer, the row's session id, its runtime_generation, 15s bound (R2/R4)",
      len(gw.calls) == 1 and gw.calls[0]["method"] == "session.steer"
      and gw.calls[0]["session_id"] == "sess-sy3426-a"
      and gw.calls[0]["execution_generation"] == 77
      and gw.calls[0]["_timeout"] == door.STEER_PUSH_TIMEOUT_S
      and door.STEER_PUSH_TIMEOUT_S <= 15, json.dumps(gw.calls))
# est-sy342.81 item 2 (reviewer): the accepted path pinned method, target,
# generation and bound at the wire but never the PAYLOAD — a push that dropped
# or mangled the steering text stayed green (only the queue rows pinned inbox
# text). Pin the outgoing text itself at the fake gateway.
check("a: the RPC carries the steering text verbatim (est-sy342.81 item 2)",
      gw.calls and gw.calls[0].get("text") == "under the wire", json.dumps(gw.calls))
check("a: the RPC ran while the graph lock was free (R4)",
      gw.calls and gw.calls[0]["lock_free"] is True, json.dumps(gw.calls))
ev = steer_events(r)
check("a: steer.delivered event names node, chars and the session id",
      any(e["event"] == "steer.delivered" and e.get("node") == "b"
          and e.get("chars") == len("under the wire")
          and e.get("session_id") == "sess-sy3426-a"
          for e in ev), json.dumps(ev))
check("a: a delivered line is NOT written to the inbox (R3)", inbox_lines(r) == [],
      inbox_lines(r))
check("a: reply ok with the gateway-accepted delivery wording",
      out.get("ok") is True and "accepted" in out.get("delivery", "").lower()
      and "tool-result boundary" in out.get("delivery", ""), json.dumps(out))

# ===== (a2) R2 round 2: the pre-Popen launch marker is NOT a live child =====
# The runner writes a status=running record with no pid BEFORE Popen, and
# spawn_record_live intentionally exposes it for the kill law. It proves no
# process, so a steer must not ride it: with a matching open session row
# seeded under the marker's raw key, the push must not fire (hold comment
# 7507164470 finding 1) — the line takes the queue path.
out, gw, rM = under_gateway("sy3426-marker", [("sess-sy3426-mk", 77, None)],
                            {"status": "queued", "execution_generation": 77},
                            mode="marker")
check("marker: a pid-less launch marker makes ZERO RPC calls even with a matching open row",
      gw.calls == [], json.dumps(gw.calls))
check("marker: the line queues — exactly one inbox row",
      len(inbox_lines(rM)) == 1, json.dumps(inbox_lines(rM)))
check("marker: steer.queued names the missing live spawn identity",
      any(e["event"] == "steer.queued" and e.get("push_reason") == "no live spawn identity"
          for e in steer_events(rM)), json.dumps(steer_events(rM)))
check("marker: the reply keeps the queue wording",
      out.get("ok") is True and out.get("delivery", "").startswith("queued"),
      json.dumps(out))

# ===== (a3) R4/R5 round 2: accept ONLY the answer session.steer itself gives =====
# The gateway handler answers with a `status` field: 'queued' when the running
# turn took the text (it reaches the agent at that turn's NEXT TOOL-RESULT
# BOUNDARY; the same 'queued' also covers text latched for a turn not yet
# built), 'rejected' when nothing live took it. 'redirected' belongs to
# session.redirect and is never a valid answer here. A push is delivered only
# on 'queued' WITH the sent generation echoed back; every other answer queues
# the line with the bounded reason recorded (hold comment 7507164470 finding
# 2). Nothing here claims the plugin saw the text being read.
out, gw, rA = under_gateway("sy3426-ack-ok", [("sess-sy3426-ack", 77, None)],
                            {"status": "queued", "execution_generation": 77})
evA = steer_events(rA)
check("ack/queued+gen: delivered and steer.delivered carries the gateway's ack",
      out.get("ok") is True and inbox_lines(rA) == [] and any(
          e["event"] == "steer.delivered" and e.get("ack") == "queued"
          and e.get("session_id") == "sess-sy3426-ack" for e in evA),
      json.dumps([out, evA]))
check("ack/queued+gen: reply says the gateway ACCEPTED for the running turn and "
      "names the tool-result boundary — never that the plugin saw it read",
      "accepted" in out.get("delivery", "").lower()
      and "tool-result boundary" in out.get("delivery", "")
      and "lands" not in out.get("delivery", ""), json.dumps(out))
for key, label, ack, reason in (
        ("rej", "rejected", {"status": "rejected", "execution_generation": 77}, "ack_rejected"),
        ("redir", "redirected (a session.redirect answer)",
         {"status": "redirected", "execution_generation": 77}, "ack_redirected"),
        ("gen", "different generation", {"status": "queued", "execution_generation": 78},
         "ack_generation_mismatch"),
        ("nogen", "generation absent", {"status": "queued"}, "ack_generation_mismatch"),
        ("voice", "voice-stop reply (no status)", {"stopped": True, "was_voice": True},
         "ack_missing"),
        ("intstat", "non-string status", {"status": 7}, "unknown_ack"),
        ("nonmap", "non-mapping ack", "queued", "unknown_ack")):
    out, gw, rr = under_gateway(f"sy3426-ack-{key}", [("sess-sy3426-nq", 77, None)], ack)
    lines = inbox_lines(rr)
    check(f"ack/{label}: NOT delivered — the RPC fires once and the line queues",
          len(gw.calls) == 1 and gw.calls[0]["method"] == "session.steer"
          and len(lines) == 1 and lines[0]["text"] == "under the wire",
          json.dumps([gw.calls, lines]))
    check(f"ack/{label}: steer.queued records the bounded reason ({reason})",
          any(e["event"] == "steer.queued" and e.get("push_reason") == reason
              and "push_timed_out" not in e for e in steer_events(rr)),
          json.dumps(steer_events(rr)))
    # est-sy342.81 item 3 (operator): the reason rode ONLY events.jsonl — the
    # running-child queue reply still just promised an inbox pull, so the
    # caller could not see why the live path was not taken without opening
    # the ledger. The reply now carries it.
    check(f"ack/{label}: the queued reply carries the push reason "
          f"(est-sy342.81 item 3)",
          out.get("ok") is True and out.get("delivery", "").startswith("queued")
          and f"push_reason: {reason}" in out.get("delivery", ""),
          json.dumps(out))
    # est-sy342.98 F3 (surviving mutation): the NON-timeout queued wording was
    # never pinned — routing every tried miss through the timeout branch left
    # this file ALL PASS (74/74 at the #901 squash, 80/80 even with the F1/F2
    # legs). These acks are refusals, not timeouts: the reply must say the push
    # was tried and not delivered, and must not carry the may-have-landed
    # hedge a timeout alone earns.
    check(f"ack/{label}: the queued reply says 'push tried, not delivered' and carries "
          f"no 'may have reached' hedge (est-sy342.98 F3)",
          "push tried, not delivered" in out.get("delivery", "")
          and "may have reached" not in out.get("delivery", ""),
          json.dumps(out))

# ===== (b) the row fence and the transport's failure modes, below the wire =====
out, gw, r2 = under_gateway("sy3426-norows", [],
                            {"status": "queued", "execution_generation": 77})
check("b/zero rows: no push, queued fallback names the row absence",
      gw.calls == [] and out.get("ok") is True and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued"
              and e.get("push_reason") == "no open session row for the launched title"
              for e in steer_events(r2)), json.dumps([gw.calls, out, steer_events(r2)]))

out, gw, r2 = under_gateway("sy3426-tworows",
                            [("sess-sy3426-x1", 1, None), ("sess-sy3426-x2", 2, None)],
                            {"status": "queued", "execution_generation": 77})
check("b/two open rows: no push (ambiguous), queued with the reason",
      gw.calls == [] and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued" and "ambiguous" in str(e.get("push_reason", ""))
              for e in steer_events(r2)), json.dumps([gw.calls, steer_events(r2)]))

out, gw, r2 = under_gateway("sy3426-nogen", [("sess-sy3426-nogen", None, None)],
                            {"status": "queued", "execution_generation": 77})
check("b/row without runtime_generation is never steered (R2)",
      gw.calls == [] and any("runtime_generation" in str(e.get("push_reason", ""))
                             for e in steer_events(r2)
                             if e["event"] == "steer.queued"), json.dumps(steer_events(r2)))

out, gw, r2 = under_gateway("sy3426-ended", [("sess-sy3426-closed", 77,
                                              "2026-12-07T00:00:00+00:00")],
                            {"status": "queued", "execution_generation": 77})
check("b/closed row only (ended_at set): excluded from the lookup — no push, queue",
      gw.calls == [] and len(inbox_lines(r2)) == 1
      and any(e["event"] == "steer.queued"
              and e.get("push_reason") == "no open session row for the launched title"
              for e in steer_events(r2)), json.dumps([gw.calls, steer_events(r2)]))

out, gw, r2 = under_gateway("sy3426-endedtwin",
                            [("sess-sy3426-closed", 5, "2026-12-07T00:00:00+00:00"),
                             ("sess-sy3426-open", 77, None)],
                            {"status": "queued", "execution_generation": 77})
check("b/ended + open twin: the closed row is NOT counted (no ambiguity) — push the OPEN row",
      len(gw.calls) == 1 and gw.calls[0]["session_id"] == "sess-sy3426-open"
      and gw.calls[0]["execution_generation"] == 77
      and inbox_lines(r2) == [], json.dumps([gw.calls, inbox_lines(r2)]))

out, gw, r2 = under_gateway("sy3426-raises", [("sess-sy3426-e", 9, None)],
                            RuntimeError("boom in the transport — never rides out"))
check("b/a raising client never escapes: queued with a bounded reason (R4, secret-leak law)",
      len(gw.calls) == 1 and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued"
              and e.get("push_reason") == "transport_error:RuntimeError"
              for e in steer_events(r2)), json.dumps(steer_events(r2)))

# est-sy342.81 item 4: the operator's live proof (wrong generation ->
# transport_error) predates #874's allowlist entry. session_authority raises
# the stale-generation refusal on ANY control verb carrying a stale
# generation, so steer_push must surface the NAMED code — the steer face of
# the closed-allowlist law was never pinned. _reason() recognizes core's type
# by the class NAME in its MRO (the stdlib-only suite cannot import core
# here), and str() IS the bounded code (gateway_client.rpc_error contract).
class GatewayRPCError(Exception):
    pass


out, gw, r2 = under_gateway("sy3426-stalegen", [("sess-sy3426-sg", 9, None)],
                            GatewayRPCError("stale_generation"))
check("b/a stale-generation refusal arrives named, not as the generic "
      "transport_error (est-sy342.81 item 4)",
      len(gw.calls) == 1 and out.get("ok") is True
      and out.get("delivery", "").startswith("queued")
      and any(e["event"] == "steer.queued" and e.get("push_reason") == "stale_generation"
              and "push_timed_out" not in e for e in steer_events(r2)),
      json.dumps([out, steer_events(r2)]))
check("b/the stale-generation reason reaches the caller's reply, not only "
      "events.jsonl (est-sy342.81 item 4 x item 3)",
      "push_reason: stale_generation" in out.get("delivery", ""),
      json.dumps(out))
out, gw, r2 = under_gateway("sy3426-rpc-unlisted", [("sess-sy3426-ru", 9, None)],
                            GatewayRPCError("rq9XpatShaped7token"))
check("b/an RPC refusal carrying an UNLISTED code stays the class bucket — "
      "membership, not shape (closed-allowlist law, steer face)",
      len(gw.calls) == 1
      and any(e["event"] == "steer.queued"
              and e.get("push_reason") == "transport_error:GatewayRPCError"
              for e in steer_events(r2)),
      json.dumps([out, steer_events(r2)]))

out, gw, r2 = under_gateway("sy3426-unsupported", [("sess-sy3426-uc", 9, None)],
                            GatewayRPCError("unsupported_control"))
check("b/a managed-worker steer refusal arrives named, never transport_error", 
      len(gw.calls) == 1 and out.get("ok") is True
      and any(e["event"] == "steer.queued" and e.get("push_reason") == "unsupported_control"
              for e in steer_events(r2))
      and "push_reason: unsupported_control" in out.get("delivery", ""),
      json.dumps([out, steer_events(r2)]))

out, gw, r2 = under_gateway("sy3426-timeout", [("sess-sy3426-t", 9, None)],
                            {"status": "queued", "execution_generation": 77},
                            sleep_s=0.8, timeout=0.3)
lines = inbox_lines(r2)
check("b/real timeout in the client: queued fallback, exactly one inbox line in today's shape",
      len(gw.calls) == 1 and len(lines) == 1 and lines[0]["node"] == "b"
      and lines[0]["text"] == "under the wire" and set(lines[0]) == {"node", "text", "at", "steer_line_id"}
      and len(lines[0]["steer_line_id"]) == 32,
      json.dumps([gw.calls, lines]))
check("b/real timeout: steer.queued says so (push_timed_out) and the reply keeps queue wording",
      any(e["event"] == "steer.queued" and e.get("push_reason") == "push timed out"
          and e.get("push_timed_out") is True and len(lines) == 1
          and e.get("steer_line_id") == lines[0]["steer_line_id"] for e in steer_events(r2))
      and out.get("ok") is True and out.get("delivery", "").startswith("queued"),
      json.dumps([out, steer_events(r2)]))
# est-sy342.81 B1 (verdict 7540452481): the appended reply text on a TIMED-OUT
# push must not claim the line vanished — wake_native.steer_push's contract
# (wake_native.py:268), act_steer's R4 comment, and this PR's own item-1 note
# all say a timeout may also have landed. "push tried, not delivered" is false
# here; the timeout wording names the may-have-landed possibility instead.
check("b/real timeout: the reply names 'may have reached the live child' and never says "
      "'not delivered' (steer_push timeout contract)",
      "may have reached the live child" in out.get("delivery", "")
      and "push tried, not delivered" not in out.get("delivery", "")
      and " not delivered" not in out.get("delivery", "")
      # est-sy342.98 F4 (surviving mutation): the timeout reply's push_reason
      # was unpinned — dropping it left this file ALL PASS (87/87, measured).
      # The bounded code is part of the timeout contract: the caller must be
      # able to tell 'push timed out' from any other tried-miss reason.
      and "push_reason: push timed out" in out.get("delivery", ""),
      json.dumps(out))

# ================= (c) every refusal: seam zero calls, nothing written =================
CALLED = []
with patch.object(door, "_steer_push", lambda *a, **k: CALLED.append(a)):
    ans = door.act_steer({"run_id": "anything", "node": "b", "text": "t", "cmd": "bogus"})
    check("c/unknown-cmd: refused", ans.get("ok") is False, json.dumps(ans))
    _, r4 = make_run("sy3426-c", node_recs={"a": {"status": "done", "output": {"ok": True}}})
    ans = door.act_steer({"run_id": r4.name, "node": "zz", "text": "t"})
    check("c/no-such-node: refused", "no such node" in str(ans.get("error", "")), json.dumps(ans))
    rid5, r5 = make_run("sy3426-gate")
    nodes5 = json.loads((r5 / "graph.json").read_text())["nodes"]
    (r5 / "graph.json").write_text(json.dumps({
        "name": "sy3426-gate", "nodes": nodes5 + [{"id": "g", "type": "gate", "question": "?"}]}))
    ans = door.act_steer({"run_id": rid5, "node": "g", "text": "t"})
    check("c/gate: refused", ans.get("ok") is False and "gate" in ans.get("error", "").lower(),
          json.dumps(ans))
    _, r6 = make_run("sy3426-terminal", node_recs={"a": {"status": "done", "output": {"ok": True}}})
    (r6 / "events.jsonl").write_text(json.dumps({"event": "run.stopped"}) + "\n")
    ans = door.act_steer({"run_id": r6.name, "node": "b", "text": "t"})
    check("c/terminal-run: refused", ans.get("ok") is False and "stopped" in ans.get("error", ""),
          json.dumps(ans))
    _, r7 = make_run("sy3426-settled", node_recs={"a": {"status": "done", "output": {"ok": True}}})
    ans = door.act_steer({"run_id": r7.name, "node": "a", "text": "t"})
    check("c/settled-node: refused", ans.get("ok") is False and "done" in ans.get("error", ""),
          json.dumps(ans))
    _, r8 = make_run("sy3426-stale")
    (r8 / "graph.lock").touch()  # the lock file is today's side effect, not this row's write
    snap = {p.name: p.read_bytes() for p in r8.iterdir() if p.is_file()}
    ans = door.act_steer({"run_id": r8.name, "node": "b", "text": "t",
                          "graph_revision": "999:deadbeefdeadbeef"})
    after = {p.name: p.read_bytes() for p in r8.iterdir() if p.is_file()}
    check("c/stale-revision: refused and nothing written",
          ans.get("error") == "graph_revision_stale" and snap == after,
          json.dumps([sorted(snap), sorted(after)]))
check("c: no refusal reached the seam", CALLED == [], CALLED)
for rr in (r4, r5, r6, r7):
    check(f"c: no steer surface written under {rr.name}",
          inbox_lines(rr) == [] and steer_events(rr) == [])

# ===== (c2) stale graph revision on a node ELIGIBLE for a real push =====
# The (c) stale row steers a run with no live child; it passes even without
# the pre-push gate. This one puts a proven live child AND its open session
# row in place, so only the revision check can stop the RPC: the refusal must
# make zero RPC calls and write nothing (mutation 1 catcher).
out, gw, rS = under_gateway("sy3426-stale-live", [("sess-sy3426-sl", 77, None)],
                            {"status": "queued", "execution_generation": 77},
                            revision="999:deadbeefdeadbeef")
check("stale-live: refused graph_revision_stale on a push-eligible node",
      out.get("error") == "graph_revision_stale", json.dumps(out))
check("stale-live: the refusal made ZERO RPC calls", gw.calls == [], json.dumps(gw.calls))
check("stale-live: nothing written",
      inbox_lines(rS) == [] and steer_events(rS) == []
      and not (rS / "restart.request").exists(), json.dumps(steer_events(rS)))

# ===== (c3) an amend landing mid-push: the stale reply says what may have landed =====
# est-sy342.81 item 1 (the operator-owned interleaving set aside in the #862
# hold ruling): act_steer checks the revision, releases the lock, pushes under
# a bound. An amend that lands inside that window must still refuse the write
# (the CAS law holds), but the bare refusal hid the one inference the caller
# needs: a timed-out push MAY already have reached the live child, and the
# line was NOT queued to pull it back. Force the interleaving: the fake RPC
# amends the run mid-call and then outlives the caller's bound.
AMENDED = []
def _amend_c(rdir):
    g = json.loads((rdir / "graph.json").read_text())
    g["nodes"] = [dict(n, goal="revised mid-push") if n["id"] == "c" else n
                  for n in g["nodes"]]
    AMENDED.append(door.act_amend({"run_id": rdir.name, "graph": g}))
out, gw, rT = under_gateway("sy3426-stale-midpush", [("sess-sy3426-smp", 77, None)],
                            {"status": "queued", "execution_generation": 77},
                            revision="auto", on_call=_amend_c,
                            sleep_s=0.8, timeout=0.3)
check("c3/amend: the mid-push amend itself landed",
      AMENDED and all("error" not in a for a in AMENDED)
      and (rT / "amends.jsonl").exists(), json.dumps(AMENDED))
check("c3: refused graph_revision_stale with the CAS fields intact, and the reply "
      "names what may have landed and that the line was not queued",
      out.get("error") == "graph_revision_stale" and "yours" in out and "head" in out
      and "may have reached the live child" in json.dumps(out)
      and "not queued" in json.dumps(out).lower(), json.dumps(out))
check("c3: the refusal dict carries the bounded push_reason as a field, not only "
      "in the note's prose (est-sy342.98 F2)",
      out.get("push_reason") == "push timed out", json.dumps(out))
check("c3: the push did fire exactly one RPC before the refusal",
      len(gw.calls) == 1 and gw.calls[0]["method"] == "session.steer",
      json.dumps(gw.calls))
check("c3: the refusal writes no inbox line and no steer event",
      inbox_lines(rT) == [] and steer_events(rT) == [],
      json.dumps([inbox_lines(rT), steer_events(rT)]))

# ===== (c3 twin) est-sy342.98 F1/F2: the NON-timeout branch of the same
# interleaving. F1 (carried from hold 7540452481): item 1's non-timeout branch
# ("... the push did not deliver") is never forced — the leg above drives only
# the timed-out push. Here the fake RPC amends the run mid-call and then
# refuses with a NAMED transient code (session_busy): the note must name the
# non-delivery and must NOT carry the may-have-landed hedge, which only a
# timeout earns. F2: the refusal dict itself carries the bounded push_reason
# the note paraphrases — pinned on both legs.
out, gw, rT2 = under_gateway("sy3426-stale-midpush-busy",
                             [("sess-sy3426-smp2", 77, None)],
                             GatewayRPCError("session_busy"),
                             revision="auto", on_call=_amend_c)
check("c3-twin/amend: the mid-push amend itself landed",
      "error" not in AMENDED[-1] and (rT2 / "amends.jsonl").exists(),
      json.dumps(AMENDED[-1]))
check("c3-twin: refused graph_revision_stale; the note names a non-delivery and "
      "the refusal carries no 'may have reached' hedge (est-sy342.98 F1)",
      out.get("error") == "graph_revision_stale" and "yours" in out and "head" in out
      and "the push did not deliver" in out.get("note", "")
      and "may have reached" not in json.dumps(out), json.dumps(out))
check("c3-twin: the refusal dict carries the bounded push_reason as a field "
      "(est-sy342.98 F2)", out.get("push_reason") == "session_busy", json.dumps(out))
check("c3-twin: the push did fire exactly one RPC before the refusal",
      len(gw.calls) == 1 and gw.calls[0]["method"] == "session.steer",
      json.dumps(gw.calls))
check("c3-twin: the refusal writes no inbox line and no steer event",
      inbox_lines(rT2) == [] and steer_events(rT2) == [],
      json.dumps([inbox_lines(rT2), steer_events(rT2)]))

# ================= (d) pending node: queues without the seam =================
p1, p2 = RUNNING_PAIR()
with p1, p2:
    CALLED.clear()
    rid9, r9 = make_run("sy3426-d")
    with patch.object(door, "_steer_push", lambda *a, **k: CALLED.append(a)):
        ans = door.act_steer({"run_id": rid9, "node": "b", "text": "later"})
    check("d: pending node queues without calling the seam",
          ans.get("ok") is True and "queued" in ans.get("delivery", "") and CALLED == [],
          json.dumps([ans, CALLED]))
    check("d: inbox gained exactly one line; event carries no push_reason",
          len(inbox_lines(r9)) == 1
          and all("push_reason" not in e for e in steer_events(r9)), json.dumps(steer_events(r9)))

# ================= (e) the amended-away caveat stays truthful =================
# A PROVEN live child whose graph entry an amend removed (O-9 handle): the
# delivered push is the delivery; a failed push leaves the inbox pull as the
# only channel. Both below the real transport.
out, gw, rA = under_gateway("sy3426-gone-ok", [("sess-sy3426-gone", 77, None)],
                            {"status": "queued", "execution_generation": 77},
                            mode="gone")
check("e: amended-away live child: a delivered push is the delivery",
      out.get("ok") is True and "accepted" in out.get("delivery", "").lower()
      and inbox_lines(rA) == [] and len(gw.calls) == 1, json.dumps([out, gw.calls]))
out, gw, rA = under_gateway("sy3426-gone-queue", [],
                            {"status": "queued", "execution_generation": 77},
                            mode="gone")
check("e: a failed push leaves the inbox pull as the only channel (caveat intact)",
      out.get("ok") is True and out.get("delivery", "").startswith("queued")
      and "amended away" in out.get("delivery", "")
      and "inbox pull" in out.get("delivery", "")
      and gw.calls == [] and len(inbox_lines(rA)) == 1, json.dumps([out, gw.calls]))

# ===== (f) shipped help text matches the delivery truth (item 4) =====
# The operator-facing sentences for steer must state what the door now does:
# a VERIFIED live child gets the text through the gateway (it joins that
# running turn at its next tool-result boundary); otherwise the text is
# queued and baked into the next spawn. The stale claim that a running child
# has to PULL the inbox is gone from both the action enum help and the node
# param help — and the registered schema stays inside its shipped budget.
_props = door.WORKFLOW_SCHEMA["parameters"]["properties"]
_act = _props["action"]["description"]
_node = _props["node"]["description"]
_steer_clause = next(c for c in _act.split("; ") if c.startswith("steer="))
check("f/action: no stale queue-pull claim for a running child",
      "queue steering text" not in _steer_clause, _steer_clause)
check("f/action: live child rides the gateway; the miss queues and bakes",
      "verified live child" in _steer_clause and "gateway" in _steer_clause
      and "queued" in _steer_clause and "baked" in _steer_clause
      and "tool-result boundary" in _steer_clause, _steer_clause)
check("f/action: the cmd=kill parenthetical survived",
      "cmd=kill" in _steer_clause, _steer_clause)
check("f/node: no stale pull-at-seam claim",
      "next seam" not in _node and "pulls it" not in _node, _node)
check("f/node: gateway delivery + queue-and-bake fallback, kill pointer intact",
      "verified live child" in _node and "gateway" in _node
      and "tool-result boundary" in _node and "baked" in _node
      and "action=kill" in _node, _node)
_schema_bytes = len(json.dumps(door.WORKFLOW_SCHEMA).encode("utf-8"))
check("f/schema: the hint stays inside the shipped budget (<=32,000 chars)",
      len(_act) <= 3900 and _schema_bytes <= 32_000,
      json.dumps({"action": len(_act), "schema": _schema_bytes}))

for p in CHILDREN:
    p.terminate()
for p in CHILDREN:
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
