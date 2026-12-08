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


class FakeGateway:
    """The fake gateway client placed BELOW the real wake_native.steer_push:
    records every RPC the transport actually fires (method, kwargs, and the
    graph-lock state at call time) and answers from a script. `sleep_s` makes
    the RPC outlive the caller's bound so the real timeout path runs."""
    def __init__(self, reply=None, sleep_s=0.0, lock_probe=None):
        self.reply = reply
        self.sleep_s = sleep_s
        self.lock_probe = lock_probe or (lambda: None)
        self.calls = []
    async def rpc(self, method, **kwargs):
        self.calls.append({"method": method,
                           "lock_free": self.lock_probe(),
                           **{k: v for k, v in kwargs.items()
                              if not k.startswith("_")},
                           "_timeout": kwargs.get("_timeout")})
        if self.sleep_s:
            await asyncio.sleep(self.sleep_s)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def under_gateway(name, rows, reply, marker=False, sleep_s=0.0, timeout=None):
    """Steer the live node of a run through the REAL door seam and the REAL
    wake_native transport, with a fake gateway client below it. `rows` seeds
    state.db as (sid, gen, ended) tuples under the run's launched title;
    marker=True swaps the proven child for the amended-away pre-Popen launch
    marker (steer targets that node). Returns (act_steer reply, gateway
    recorder, run dir)."""
    wipe_sessions()
    if marker:
        _rid, r, title = marker_child_run(name)
    else:
        _rid, r, title, _st = live_child_run(name)
    for sid, gen, ended in rows:
        seed_session(title, sid, gen, ended=ended)
    gw = FakeGateway(reply=reply, sleep_s=sleep_s,
                     lock_probe=lambda: lock_free(r))
    wn = door._wake_native()

    @contextlib.asynccontextmanager
    async def _connect(endpoint):
        yield gw
    p_to = (patch.object(door, "STEER_PUSH_TIMEOUT_S", timeout)
            if timeout is not None else contextlib.nullcontext())
    p1, p2 = RUNNING_PAIR()
    with p1, p2, patch.object(wn, "discover", lambda home: "gateway://fake"), \
            patch.object(wn, "_connect", _connect), p_to:
        out = door.act_steer({"run_id": r.name, "node": "c" if marker else "b",
                              "text": "under the wire"})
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

class Seam:
    """Replaces the door's ONE seam: records calls, answers from a script."""
    def __init__(self, answer):
        self.answer = dict(answer)
        self.calls = []
    def __call__(self, r, node_id, text):
        self.calls.append({"r": Path(r), "node_id": node_id, "text": text,
                           "lock_free": lock_free(Path(r))})
        return dict(self.answer)

def RUNNING_PAIR():
    return (patch.object(door, "runner_alive", lambda *a, **k: True),
            patch.object(door._common, "runner_alive", lambda *a, **k: True))

# ================= (a) live child, seam DELIVERS =================
wipe_sessions()
p1, p2 = RUNNING_PAIR()
with p1, p2:
    _, r, title, st = live_child_run("sy3426-a")
    check("setup: live-child node reads running",
          st["nodes"]["b"]["status"] == "running" and st["status"] == "running",
          json.dumps({k: v["status"] for k, v in st["nodes"].items()}))
    seed_session(title, "sess-sy3426-a", 77)
    seam = Seam({"delivered": True, "session_id": "sess-sy3426-a"})
    with patch.object(door, "_steer_push", seam):
        ans = door.act_steer({"run_id": r.name, "node": "b", "text": "push me"})
check("a: seam called exactly once for the live child", len(seam.calls) == 1, seam.calls)
check("a: the seam ran while the graph lock was free (R4)",
      seam.calls and seam.calls[0]["lock_free"] and seam.calls[0]["node_id"] == "b",
      seam.calls)
ev = steer_events(r)
check("a: steer.delivered event names node, chars and the session id",
      any(e["event"] == "steer.delivered" and e.get("node") == "b"
          and e.get("chars") == len("push me") and e.get("session_id") == "sess-sy3426-a"
          for e in ev), json.dumps(ev))
check("a: a delivered line is NOT written to the inbox (R3)", inbox_lines(r) == [],
      inbox_lines(r))
check("a: reply ok with the gateway-accepted delivery wording",
      ans.get("ok") is True and "accepted" in ans.get("delivery", "").lower()
      and "tool-result boundary" in ans.get("delivery", ""), json.dumps(ans))

# ===== (a2) R2 round 2: the pre-Popen launch marker is NOT a live child =====
# The runner writes a status=running record with no pid BEFORE Popen, and
# spawn_record_live intentionally exposes it for the kill law. It proves no
# process, so a steer must not ride it: with a matching open session row
# seeded under the marker's raw key, the push must not fire (hold comment
# 7507164470 finding 1) — the line takes the queue path.
out, gw, rM = under_gateway("sy3426-marker", [("sess-sy3426-mk", 77, None)],
                            {"status": "queued", "execution_generation": 77},
                            marker=True)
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

# ============ seam internals: the real door half vs the transport ============
class Transport:
    """Replaces only wake_native.steer_push: records the RPC half's inputs."""
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []
    def steer_push(self, session_id, text, execution_generation, home, timeout=None):
        self.calls.append({"session_id": session_id, "text": text,
                           "execution_generation": execution_generation,
                           "timeout": timeout})
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return dict(self.outcome)

def real_seam_run(transport_outcome, rows):
    """Live-child run + seeded session rows + transport recorder; runs the REAL
    door-half seam against act_steer and returns (reply, transport, run)."""
    wipe_sessions()
    p1, p2 = RUNNING_PAIR()
    with p1, p2:
        _, r2, title2, _st = live_child_run("sy3426-seam")
        for row in rows:
            seed_session(title2, *row)
        tr = Transport(transport_outcome)
        saved = door._WAKE_NATIVE
        door._WAKE_NATIVE = tr
        try:
            out = door.act_steer({"run_id": r2.name, "node": "b", "text": "gen fence"})
        finally:
            door._WAKE_NATIVE = saved
    return out, tr, r2

out, tr, r2 = real_seam_run({"delivered": True, "status": "queued"},
                            [("sess-sy3426-g", 77)])
check("seam: the RPC rides the session row's id and its runtime_generation (R2), 15s bound",
      len(tr.calls) == 1 and tr.calls[0]["session_id"] == "sess-sy3426-g"
      and tr.calls[0]["execution_generation"] == 77
      and tr.calls[0]["timeout"] == door.STEER_PUSH_TIMEOUT_S
      and door.STEER_PUSH_TIMEOUT_S <= 15, json.dumps(tr.calls))
check("seam: delivered rides the reply and no inbox line lands",
      out.get("ok") is True and "accepted" in out.get("delivery", "").lower()
      and inbox_lines(r2) == [], json.dumps(out))

out, tr, r2 = real_seam_run({"delivered": True, "status": "queued"}, [])
check("seam: zero open session rows -> no push, queued fallback names the row absence",
      tr.calls == [] and out.get("ok") is True and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued" and "session row" in str(e.get("push_reason", ""))
              for e in steer_events(r2)), json.dumps([tr.calls, out, steer_events(r2)]))

out, tr, r2 = real_seam_run({"delivered": True, "status": "queued"},
                            [("sess-sy3426-x1", 1), ("sess-sy3426-x2", 2)])
check("seam: two open rows -> no push (ambiguous), queued with the reason",
      tr.calls == [] and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued" and "ambiguous" in str(e.get("push_reason", ""))
              for e in steer_events(r2)), json.dumps([tr.calls, steer_events(r2)]))

out, tr, r2 = real_seam_run({"delivered": True, "status": "queued"},
                            [("sess-sy3426-nogen", None)])
check("seam: a row without runtime_generation is never steered (R2)",
      tr.calls == [] and any("runtime_generation" in str(e.get("push_reason", ""))
                             for e in steer_events(r2)
                             if e["event"] == "steer.queued"), json.dumps(steer_events(r2)))

out, tr, r2 = real_seam_run({"delivered": False, "reason": "transport_error"},
                            [("sess-sy3426-e", 9)])
check("seam: an RPC-level not-delivered falls back to the queue with the reason",
      len(tr.calls) == 1 and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued" and e.get("push_reason") == "transport_error"
              for e in steer_events(r2)), json.dumps(steer_events(r2)))

out, tr, r2 = real_seam_run(RuntimeError("boom in the transport"),
                            [("sess-sy3426-r", 9)])
check("seam: a raising transport never escapes — queued with a reason (R4)",
      len(tr.calls) == 1 and "queued" in out.get("delivery", "")
      and any(e["event"] == "steer.queued" and str(e.get("push_reason", "")).startswith("push error")
              for e in steer_events(r2)), json.dumps(steer_events(r2)))

# ================= (b) seam answers not delivered =================
for label, reason, timed in (
        ("no session row", "no open session row for the launched title", False),
        ("two rows", "2 open session rows for the launched title (ambiguous)", False),
        ("RPC error", "not_found", False),
        ("timeout", "push timed out", True)):
    wipe_sessions()
    p1, p2 = RUNNING_PAIR()
    with p1, p2:
        _, r3, t3, _st = live_child_run("sy3426-b")
        seed_session(t3, "sess-sy3426-b", 5)
        seam = Seam({"delivered": False, "reason": reason,
                     **({"timed_out": True} if timed else {})})
        with patch.object(door, "_steer_push", seam):
            ans = door.act_steer({"run_id": r3.name, "node": "b", "text": "queue me"})
    lines = inbox_lines(r3)
    check(f"b/{label}: exactly one inbox line in today's shape",
          len(lines) == 1 and lines[0]["node"] == "b" and lines[0]["text"] == "queue me"
          and set(lines[0]) == {"node", "text", "at"}, json.dumps(lines))
    ev3 = steer_events(r3)
    good = any(e["event"] == "steer.queued" and e.get("node") == "b"
               and e.get("chars") == len("queue me") and e.get("push_reason") == reason
               and (e.get("push_timed_out") is True if timed else "push_timed_out" not in e)
               for e in ev3)
    check(f"b/{label}: steer.queued carries the reason"
          + (" and says the push timed out" if timed else ""), good, json.dumps(ev3))
    check(f"b/{label}: reply keeps the queue wording",
          ans.get("ok") is True and ans.get("delivery", "").startswith("queued"), json.dumps(ans))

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
p1, p2 = RUNNING_PAIR()
with p1, p2:
    ridA, rA = make_run("sy3426-e")
    titleA = f"wf:{ridA}:gone#a1"
    pidA = stub_child(titleA)
    (rA / "nodes" / "gone.json").write_text(json.dumps(
        {"status": "running", "pid": pidA, "skey": f"wf:{ridA}:gone", "attempt": 1,
         "log_path": "logs/gone.a1.log"}))
    graphA = json.loads((rA / "graph.json").read_text())
    graphA["nodes"] = [n for n in graphA["nodes"] if n["id"] != "c"]
    (rA / "graph.json").write_text(json.dumps(graphA))
    seam = Seam({"delivered": True, "session_id": "sess-sy3426-e"})
    with patch.object(door, "_steer_push", seam):
        ans = door.act_steer({"run_id": ridA, "node": "gone", "text": "amended-away push"})
    check("e: amended-away live child: a delivered push is the delivery",
          ans.get("ok") is True and "accepted" in ans.get("delivery", "").lower()
          and inbox_lines(rA) == [] and len(seam.calls) == 1, json.dumps(ans))
    seam = Seam({"delivered": False, "reason": "no open session row for the launched title"})
    with patch.object(door, "_steer_push", seam):
        ans = door.act_steer({"run_id": ridA, "node": "gone", "text": "amended-away queue"})
    check("e: a failed push leaves the inbox pull as the only channel (caveat intact)",
          ans.get("ok") is True and ans.get("delivery", "").startswith("queued")
          and "amended away" in ans.get("delivery", "")
          and "inbox pull" in ans.get("delivery", ""), json.dumps(ans))

for p in CHILDREN:
    p.terminate()
for p in CHILDREN:
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
