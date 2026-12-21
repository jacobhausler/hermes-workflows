#!/usr/bin/env python3
"""est-sy342.139 FU-C — a lane kill of a MANAGED child must end the MANAGED turn.

The shape (from #948's MERGE review, probed live 2026-12-10 and re-read on
origin/main bf6f8bf8): `workflow kill` on a node running a managed child
(`python -m agent.managed_worker`) marked the node failed `killed` at
06:11:55Z, but the worker (pid 252986) and its `sleep 600` grandchild were
still alive 9 s later; the canonical gateway cancel answered `transport_error`,
the 06:12:26Z `session.settle` row read `settled:false, phase:cancel_dialled`,
and an operator `session_cancel.py` stop timed out before the worker went away
at ~06:12:50Z. A killed managed child kept acting for ~45 s.

The mechanism is structural, not a race: a managed worker is a child of the
GATEWAY, not of the runner. Every kill site's process-tree quiesce
(`_lane_kill_endtree`, est-2lcp8) walks the runner's OWN tree, so it cannot
reach that pid — and the plugin must not signal a gateway-owned process by pid
(gateway law: its lifecycle belongs to the gateway). The ONLY plugin-side
channel is the canonical #874 cancel verb for the node's admitted session,
which every OTHER kill site already dials — the wall-kill site
(`_end_lane_turns(why="wall_kill")`, est-sy342.5 G row), the adopt site
(`adopt_wall_kill`), the completeness gate (`tree_kill`), the runner-exit pass
(`_end_run_turns`). The LANE-KILL site was the one kill site with no owner-side
half: it quiesced the tree it owns, committed `killed`, and left the turn
running. Red here: at origin/main a lane kill dials NOTHING (zero cancel calls,
no node.turn_cancel, the row open).

This file pins the shipped half — dial at the kill site, attributed by the
attempt's own skey, bounded by `owner_turn_cancel_s`, verdict on the record —
and marks the unshippable half XFAIL: whether the GATEWAY ends the worker and
its tool subprocesses inside the kill note's ~2 s window is core's decision
(`agent/managed_worker.py` honours an interrupt only at a message seam, so one
long tool call runs to its own end; and `wake_native.cancel_attempts` reports
no worker pid, so the plugin cannot even name the process it is waiting on).
The proposal rides the PR body for est-sy342.139 FU-C and goes to the
performance session on #849.

Legs:
  K1 a lane kill dials the canonical #874 cancel for exactly this attempt's
     open row (attribution by the spawn record's skey: a sibling lane's open
     row and an already-ended row are untouched), the dial is bounded by the
     configured cancel budget, the verdict rides node.turn_cancel(why=
     lane_kill) AND the killed record, and a settled dial stamps NO draining
     claim (honest absence);
  K2 a dial that did not PROVE settlement records `turn_draining` naming the
     session it could not settle and the verb's own reason, and the record's
     error text says the turn is still draining instead of implying it ended;
  K3 no state.db = no canonical authority: the killed record keeps its exact
     pre-fix bytes (no turn_cancel, no turn_draining) — the honest-absence law
     every other kill site rides, and the pin that this cure costs a
     kill-without-a-gateway nothing;
  K4 (XFAIL, core) the gateway-owned worker is gone inside the kill contract;
  K6 (est-sy342.147 FU-1) the docs-truth pins: the XFAIL marker and the shipped
     #962 text say the leg DOCUMENTS the core gap and is re-measured when core
     changes — neither promises the leg reddens the moment core passes it,
     because this file fakes the gateway and no core landing can flip it. The
     post-fold fallback reads ONLY the folded #962 entry, never the whole
     CHANGELOG (no other entry can trip or satisfy the pin — HOLD
     7582165292 B1), and an unlocatable folded entry reddens the leg rather
     than passing vacuously;
  K7 (est-sy342.147 FU-2, renamed key by est-sy342.154 FU-D) the gateway-absent
     face: a dial that proves no endpoint answers is claimed as "not proven
     ended", never as a live drain (the re-drive gate's F4 draws the same
     distinction — an open row under an absent gateway may be a fossil the dead
     CLI left). The record key is `endpoint_absent`: it names only the absence
     the dial proved; `gateway_absent` stays the gate's absence-PLUS-staleness
     pass proof (one meaning per key);
  K8 (est-sy342.147 FU-4) a raising dial never uncommits the kill: the
     lane-kill site carries the same guard the wall-kill site already has;
  K9 (est-sy342.154 FU-A) the proven-absent stamp's predicate width: an EMPTY
     cancel receipt ({} or None, the shape _turn_dial's `res or {}` produces)
     proves nothing and must stamp no absence and claim no drain — only the
     endpoint field answering False earns endpoint_absent;
  K10 (est-sy342.154 FU-C) the two tree_kill sites inside the #61 completeness
     gate (_account_tree) carry the same guard, forced at both the proven-dead
     and the stuck face, with a control run pinning the guarded proven-dead
     site still dials (the stuck face's dial is not exercised by that control);
  K6b (est-sy342.154 FU-1/FU-2) the K6 locator's scoping self-tested on
     synthetic changelogs: sibling exclusion, banned-phrase exclusion, the
     miss detail (never a whole-file fallback), root-scoped post-fold reads,
     and the documented blank-line split of a folded bullet.
"""
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

FAILS = []

# Sentinel for FakeGateway's `receipt` override (leg K9): absent means the
# verb answers with its normal session report; a passed value is returned
# verbatim after the dials are recorded — the empty-receipt face.
_NO_RECEIPT_OVERRIDE = object()

DDL = ("create table if not exists sessions (id text primary key,"
       " title text, model text, billing_provider text,"
       " input_tokens int, output_tokens int, cache_read_tokens int,"
       " reasoning_tokens int, api_call_count int, tool_call_count int,"
       " estimated_cost_usd real, last_activity_at real,"
       " last_activity_description text, ended_at real, started_at real,"
       " runtime_generation int, expired_at real)")

# The child CLI: advertises both capability answers, and on a KILL-NOW prompt it
# detaches a holder (the gateway-owned managed worker's shape: double-forked into
# its own session, so it is NOT this spawn's descendant at any watch sample) and
# then dies non-zero, which is what the lane-kill classification asks for.
FAKE_BIN = '''#!/usr/bin/env python3
import json, os, subprocess, sys, time
a = sys.argv[1:]
if a[:2] == ["chat", "--help"]:
    print("usage: fake chat [--query-file PATH]")
    print("  --managed               run the turn in a managed worker")
    print("  --display-title LABEL   display-only label")
    sys.exit(0)
q = open(a[a.index("--query-file") + 1]).read()
if "HOLDER" in q:
    code = ("import os,sys\\npid=os.fork()\\n"
            "if pid==0:\\n"
            "    os.setsid();pid2=os.fork()\\n"
            "    if pid2>0: os._exit(0)\\n"
            "    os.execv(sys.executable,[sys.executable]+sys.argv[1:])\\n"
            "os._exit(0)\\n")
    subprocess.run([sys.executable, "-c", code, os.environ["WF_HOLDER"],
                    os.environ["WF_HOLDER_PID"], os.environ.get("WF_HOLD_S", "40")],
                   check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(200):
        if os.path.exists(os.environ["WF_HOLDER_PID"]):
            break
        time.sleep(0.02)
if "KILL-NOW" in q:
    # the kill lands WHILE the turn acts: the door's node marker appears while this
    # spawn is live (the fake touches it itself so the leg has no thread race), and
    # the child dies on it — which is the shape the kill site classifies.
    with open(os.environ["WF_KILL_FILE"], "w") as f:
        f.write(json.dumps({"why": "operator"}))
    sys.exit(1)
print("```json\\n" + json.dumps({"result": "ok"}) + "\\n```")
sys.exit(0)
'''

HOLDER = '''#!/usr/bin/env python3
import os, sys, time
pid_file, hold_s = sys.argv[1], float(sys.argv[2])
with open(pid_file, "w") as f:
    f.write(str(os.getpid()))
t0 = time.time()
while time.time() - t0 < hold_s:
    time.sleep(0.1)
'''


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail if not cond else "")
    if not cond:
        FAILS.append(name)


def xfail(name, cond, reason, detail=""):
    """The honest xfail: a leg that is RED for a reason this repo cannot fix is
    XFAIL (expected), and a leg that PASSES with the marker still on is a FAIL —
    the marker must come off, or the claim was never the one that needed core."""
    if not cond:
        print("XFAIL", name, "—", reason, detail)
    else:
        print("XPASS", name, "— the marker is stale, remove it (see the reason below)")
        print("      reason:", reason)
        FAILS.append(name + " (XPASS)")


def put_row(db, title, sid, ended=None, api=3):
    c = sqlite3.connect(str(db))
    c.execute("insert or replace into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid, title, "fake", "fake", 0, 0, 0, 0, api, 1, 0.0,
               time.time(), "", ended, time.time() - 5, 1, None))
    c.commit()
    c.close()


def get_row(db, title):
    c = sqlite3.connect(str(db))
    try:
        r = c.execute("select ended_at, api_call_count from sessions where title=?",
                      (title,)).fetchone()
    finally:
        c.close()
    return r


class FakeGateway:
    """The #874 verb's seam (`wake_native.cancel_attempts`), as the estate probe
    answered it: reachable or not, and either settling the row on the readback or
    naming the reason it could not. Records every dial and every budget it was
    given — the bounded wait is part of the contract."""
    SCHEMA = "wake-native-admission/v1"
    CANCEL_SCHEMA = "wake-native-cancel/v1"

    def __init__(self, db, settle=True, reason="readback_idle", endpoint=True,
                 receipt=_NO_RECEIPT_OVERRIDE):
        self.db, self.settle, self.reason = Path(db), settle, reason
        # wake_native's absent-gateway shape: discover() found nothing, every
        # session comes back unresolved with reason no_endpoint, and the report
        # itself answers `endpoint: False` (K7).
        self.endpoint = endpoint
        # K9 (est-sy342.154 FU-A): the empty-receipt face — the verb saw the
        # entries and brought back {} (or None) and nothing else.
        self.receipt = receipt
        self.dials, self.budgets = [], []

    def deliver(self, sid, text, tid, home):
        return {"outcome": "unavailable"}

    def cancel_attempts(self, entries, home, budget_s=None):
        self.budgets.append(budget_s)
        for e in entries:
            self.dials.append(e.get("session_id"))
        if self.receipt is not _NO_RECEIPT_OVERRIDE:
            return self.receipt
        sess = []
        for e in entries:
            if self.settle:
                c = sqlite3.connect(str(self.db), timeout=2.0)
                c.execute("update sessions set ended_at=? where id=? and ended_at is null",
                          (time.time(), e.get("session_id")))
                c.commit()
                c.close()
                sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                             "outcome": "settled", "reason": self.reason,
                             "cancelled_admissions": []})
            else:
                sess.append({"session_id": e.get("session_id"), "title": e.get("title"),
                             "outcome": "unresolved", "reason": self.reason,
                             "cancelled_admissions": []})
        return {"schema": self.CANCEL_SCHEMA, "endpoint": self.endpoint, "sessions": sess}


def setup(home, with_db=True, extra_env=None):
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    run = home / "workflows" / "k1"
    # exist_ok: K9/K10 re-setup inside one leg to get a fresh meta between
    # sub-runs (the tracked-pid set lives in meta memory)
    (run / "nodes").mkdir(parents=True, exist_ok=True)
    (run / "gates").mkdir(exist_ok=True)
    (run / "kill").mkdir(exist_ok=True)
    (run / "run.json").write_text(json.dumps({"name": "k1", "node_timeout": 30,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    binp = home / "fake_cli.py"
    binp.write_text(FAKE_BIN)
    binp.chmod(0o755)
    db = home / "state.db"
    if with_db:
        c = sqlite3.connect(str(db))
        c.execute(DDL)
        c.commit()
        c.close()
    for k in ("FAKE_DT_PROBE_LOG", "FAKE_ARGV_LOG", "WORKFLOW_CHILD_MANAGED"):
        os.environ.pop(k, None)
    meta = {"_run": run, "hermes_bin": str(binp), "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {}, "_stop": threading.Event(),
            "node_timeout": 30, "owner_turn_cancel_s": 0.3,
            "proctree_hold_s": 0.05, "proctree_kill_proof_s": 1.0}
    meta.update(extra_env or {})
    return home, run, db, meta


def drive_kill(run, home, nid, goal, skey):
    """One spawn whose kill marker appears WHILE the child acts: the fake CLI
    touches `<run>/kill/<nid>.json` itself and dies non-zero, which is the shape
    the post-wait kill site classifies (a marker standing at entry would take the
    pre-spawn branch and never reach the site under test)."""
    os.environ["WF_KILL_FILE"] = str(run / "kill" / f"{nid}.json")
    node = {"id": nid, "type": "agent", "goal": goal, "display_title": "lane-kill probe"}
    with patch.object(wf, "hermes_home", lambda: Path(home)):
        return wf.run_child(dict(_META), node, {nid: node}, goal, "", None,
                            attempt=0, skey=skey)


def events(run, kind):
    p = Path(run) / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()
            and json.loads(l)["event"] == kind]


def row_K1_settling_dial(home):
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-" + "wf:k1:n1#a0"
    sib, sib_sid = "wf:k1:n2#a0", "s-wf:k1:n2#a0"
    done_t, done_sid = "wf:k1:n3#a0", "s-wf:k1:n3#a0"
    put_row(db, title, sid)
    put_row(db, sib, sib_sid)
    put_row(db, done_t, done_sid, ended=time.time() - 1)
    gw = FakeGateway(db, settle=True)
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
    check("K1 the killed lane's turn was dialled through the canonical #874 verb "
          "(RED at origin/main: zero dials at the lane-kill site)",
          gw.dials == [sid], repr(gw.dials))
    check("K1 the dial stayed inside the configured cancel budget",
          all(isinstance(b, (int, float)) and b <= 0.3 for b in gw.budgets),
          repr(gw.budgets))
    evs = events(run, "node.turn_cancel")
    check("K1 the kill-site dial is on the record, why=lane_kill",
          len(evs) == 1 and evs[0].get("why") == "lane_kill"
          and evs[0].get("dialed") == [title], json.dumps(evs[:1]))
    check("K1 the killed record carries the verdict it dialled",
          (rec.get("turn_cancel") or {}).get("dialed") == [title],
          json.dumps({k: rec.get(k) for k in ("status", "error_class")}))
    check("K1 the verdict is the terminal PROOF the verb returned, not a hope",
          [r.get("outcome") for r in ((rec.get("turn_cancel") or {}).get("cancel")
                                      or {}).get("sessions", [])] == ["settled"],
          json.dumps(rec.get("turn_cancel"))[:300])
    check("K1 a settled dial stamps NO draining claim (honest absence)",
          "turn_draining" not in rec, json.dumps(rec.get("turn_draining")))
    check("K1 the row reads terminal (the kill contract's own evidence)",
          get_row(db, title)[0] is not None, repr(get_row(db, title)))
    check("K1 a sibling lane's open turn is untouched (attribution by the skey)",
          get_row(db, sib)[0] is None and sib_sid not in gw.dials, repr(gw.dials))
    check("K1 an already-ended row is never dialled", done_sid not in gw.dials)
    check("K1 the death keeps its terminal class",
          rec.get("status") == "failed" and rec.get("error_class") == "killed",
          json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")}))


def row_K2_unsetting_dial(home):
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    put_row(db, title, sid)
    gw = FakeGateway(db, settle=False, reason="transport_error")   # the probe's answer
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
    check("K2 an unsettling dial still dials the lane's own row",
          gw.dials == [sid], repr(gw.dials))
    dr = rec.get("turn_draining") or {}
    check("K2 the killed record says the managed turn is STILL DRAINING, naming the "
          "session the verb could not settle and the reason it gave (RED at "
          "origin/main: no such claim exists at this site)",
          dr.get("sessions") == [sid] and dr.get("reasons") == ["transport_error"],
          json.dumps(dr))
    check("K2 the draining claim names the pid the runner DID own (the viewer it "
          "reaped), never a gateway-owned pid it only guessed",
          isinstance(dr.get("viewer_pid"), int) and dr["viewer_pid"] > 0,
          json.dumps(dr))
    check("K2 the error text says so, so a reader of the record is not told the "
          "turn ended",
          "still draining" in (rec.get("error") or ""), json.dumps(rec.get("error")))
    check("K2 the dialled rows ride the claim too (the title the operator greps)",
          dr.get("dial") == [title], json.dumps(dr))
    check("K2 the death keeps its terminal class either way",
          rec.get("status") == "failed" and rec.get("error_class") == "killed")


def row_K3_no_authority(home):
    home, run, db, meta = setup(home, with_db=False)
    global _META
    _META = meta
    gw = FakeGateway(db, settle=True)
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
    check("K3 no state.db = no canonical authority: nothing dialled, nothing claimed",
          gw.dials == [] and "turn_cancel" not in rec and "turn_draining" not in rec,
          json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")}))
    check("K3 the killed record keeps its pre-fix bytes",
          rec.get("error") == "killed by lane kill (action=kill)",
          json.dumps(rec.get("error")))


def row_K5_mirror_is_not_proof(home):
    """The no-channel face: the authority is there (state.db) but the cancel
    channel is not. Nothing is dialled and nothing is stamped — the row stays
    open. Est-sy342.147 stopped the pre-fix `killed` from implying the lane had
    ended; est-sy342.154 FU-B corrects the claim IT makes: nothing was dialled
    or proven here, so the honest statement is NOT PROVEN ENDED, naming the
    missing receipt — never a live drain (the drain wording belongs to a face
    whose report spoke, leg K2)."""
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    put_row(db, title, sid)
    with patch.object(wf, "_WAKE_NATIVE", None), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
    dr = rec.get("turn_draining") or {}
    check("K5 a mirrored row is not reported as a settled cancel: the claim names "
          "the missing receipt", dr.get("reasons") == ["no_cancel_receipt"]
          and dr.get("sessions") == [] and dr.get("dial") == [title], json.dumps(dr))
    check("K5 with no channel the row is NOT stamped by the runner (no proof, no "
          "stamp — the honest shape of a turn nobody settled)",
          get_row(db, title)[0] is None, repr(get_row(db, title)))
    err5 = rec.get("error") or ""
    check("K5 the error text claims the end NOT PROVEN, never a drain (est-sy342.154 FU-B: RED at origin/main — this face said 'gateway turn still draining' although nothing was dialled or proven)",
          "not proven ended" in err5 and "still draining" not in err5
          and "no gateway endpoint" not in err5 and "no cancel receipt" in err5,
          json.dumps(err5))


def row_K4_core_worker(home):
    """XFAIL (core): the gateway-owned worker, not the row. The holder is
    double-forked into its own session, so no part of the runner's tree quiesce
    can reach it — exactly the estate probe's `agent.managed_worker` + its
    `sleep 600`. The kill contract is the note's ~2 s.

    This marker DOCUMENTS THE CORE GAP; it does not track core, and it must be
    RE-MEASURED WHEN CORE CHANGES. The leg fakes the gateway in-process —
    FakeGateway.cancel_attempts writes only sqlite and the file imports no core
    module — so a core landing can never flip this leg by itself (the XPASS
    branch below only fires if the FAKE's shape drifts). Removing the marker is
    a live-gateway re-measurement, not a green run here (est-sy342.147 FU-1)."""
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    pid_file = Path(home) / "holder.pid"
    holder = Path(home) / "holder.py"
    holder.write_text(HOLDER)
    holder.chmod(0o755)
    os.environ["WF_HOLDER"] = str(holder)
    os.environ["WF_HOLDER_PID"] = str(pid_file)
    os.environ["WF_HOLD_S"] = "40"
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    put_row(db, title, sid)
    gw = FakeGateway(db, settle=True)
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW HOLDER", "wf:k1:n1")
    gone = False
    t0 = time.monotonic()
    try:
        hp = int(pid_file.read_text())
    except (FileNotFoundError, ValueError):
        hp = None
        check("K4 the child reported its gateway-owned holder", False, str(pid_file))
    if hp is not None:
        while time.monotonic() - t0 < 2.0:
            try:
                os.kill(hp, 0)
            except ProcessLookupError:
                gone = True
                break
            time.sleep(0.05)
        check("K4 the row the kill dialled reads terminal (the plugin half holds)",
              get_row(db, title)[0] is not None, repr(get_row(db, title)))
        xfail("K4 the gateway-owned managed worker is gone inside the kill contract",
              gone,
              "core: agent/managed_worker.py honours an interrupt only at a message "
              "seam, so one long tool call runs to its own end, and "
              "wake_native.cancel_attempts reports no worker pid, so the plugin can "
              "neither end that process nor name it. Cure belongs in Hermes core "
              "(end the in-flight tool and the worker's own process group on a "
              "cancel; report worker_pid/birth on the cancel receipt) — the route is "
              "the performance session on #849, per this bead's instruction.")
        try:
            os.kill(hp, signal.SIGKILL)
            os.waitpid(hp, 0)
        except (ProcessLookupError, ChildProcessError):
            pass
    check("K4 the plugin half still typed the death killed",
          rec.get("error_class") == "killed", json.dumps(rec.get("error_class")))


def _k6_shipped_962_text(text=None, root=None):
    """(text, miss_detail) — the shipped #962 entry ALONE: the live fragment
    while it exists, else the folded CHANGELOG.md bullet(s) carrying both
    '(est-sy342.139)' and 'xfail leg'. The post-fold scoping is the HOLD
    7582165292 B1 cure: reading the whole changelog let the folded #968 entry
    itself trip the banned-phrase check, and let ANY later entry satisfy the
    re-measure check. text is None only when the folded entry cannot be
    located — the leg then FAILS with the detail, never passes vacuously.

    est-sy342.154 FU-1: `text` forces the scan on a caller-supplied
    CHANGELOG body and `root` re-anchors the fragment/CHANGELOG lookups, so
    leg K6b can self-test the scoping on synthetic trees (the shipped
    behavior at the defaults is byte-identical). FU-2 robustness note: the
    fold renders a blank fragment line as whitespace-only, and the
    continuation test below requires line.strip(), so a folded #962 entry
    HAND-EDITED into two paragraphs SPLITS at the blank line and only the
    first paragraph is read. Today's fragment is one paragraph, and a split
    that strands a locator or claim word turns the leg RED with a miss
    detail or a failed re-measure check — loud, never a vacuous pass; leg
    K6b pins this truncation shape.
    """
    root = Path(root) if root is not None else ROOT
    if text is None:
        frag = root / "changelog.d" / "962.md"
        if frag.exists():
            return frag.read_text(), None
        text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    blocks = []
    cur = []
    for line in text.splitlines():
        if line[:2] in ("- ", "* "):
            if cur:
                blocks.append("\n".join(cur))
            cur = [line]
        elif line[:1].isspace() and line.strip() and cur:
            cur.append(line)
        else:
            if cur:
                blocks.append("\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n".join(cur))
    hits = [b for b in blocks
            if "(est-sy342.139)" in b
            and "xfail leg" in " ".join(b.split()).lower()]
    if not hits:
        return None, (f"no CHANGELOG.md bullet carries both '(est-sy342.139)' "
                      f"and 'xfail leg' ({len(blocks)} top-level bullets scanned)")
    return "\n".join(hits), None


def row_K6_docs_truth(home):
    """FU-1 (est-sy342.147): the shipped text may not promise that the XFAIL
    tracks core. This file fakes the gateway (FakeGateway.cancel_attempts
    writes only sqlite; no core module is imported), so no core landing can
    redden or XPASS the leg by itself — the honest claims are 'documents the
    core gap' and 're-measure when core changes'. Reads the fragment while it
    exists and, once the release fold deletes it, ONLY the folded #962 entry
    — never the whole changelog, so no other entry can trip or satisfy the
    pin (HOLD 7582165292 B1) — and an unlocatable folded entry reddens the
    leg instead of passing vacuously (the same rule #904's HOLD filed, at
    its sturdier form)."""
    k4_doc = " ".join((row_K4_core_worker.__doc__ or "").split()).lower()
    check("K6 the K4 docstring says the marker documents the core gap and is re-measured when core changes (RED at origin/main: the leg was sold as a core tracker)",
          "documents the core gap" in k4_doc and "re-measure" in k4_doc,
          k4_doc[:240])
    text, miss = _k6_shipped_962_text()
    if text is None:
        check("K6 the folded #962 entry is locatable post-fold (RED when the bullet carrying '(est-sy342.139)' and 'xfail leg' is absent from CHANGELOG.md: the pin fails outright, never passes vacuously)",
              False, miss)
        return
    norm = " ".join(text.split()).lower()
    check("K6 the shipped #962 text does not promise the leg reddens the moment core makes it pass (RED at origin/main: it does)",
          "reddens the moment core makes it pass" not in norm,
          norm[norm.find("xfail leg"):][:200])
    check("K6 the shipped #962 text states the re-measure law instead",
          "documents the core gap" in norm and "re-measure" in norm,
          norm[norm.find("xfail leg"):][:200])


def row_K6b_locator_scope(home):
    """FU-1 + FU-2 (est-sy342.154): the locator's scoping, self-tested. On the
    unfolded tree and the plain fold, mutant mB (the locator without the
    (est-sy342.139) conjunct) and mutant mA (whole-CHANGELOG fallback on a
    miss) both stayed green — only a reviewer editing the real CHANGELOG by
    hand caught them. This leg feeds SYNTHETIC changelogs through the same
    code the shipped leg uses and forces each scoping claim: (1) a sibling
    carrying the locator words plus the re-measure words but not the bead id
    is EXCLUDED (mB dies here); (2) the banned phrase in a sibling is IGNORED
    (the banned-phrase sibling also carries 'xfail leg' without the bead id,
    so a locator without the (est-sy342.139) conjunct admits it and this check
    itself fails under mB; any match-broadening dies here); (3) no #962
    bullet at all yields the MISS detail, not the whole file (mA dies here);
    (4) the post-fold branch
    reads the CHANGELOG.md under the ROOT IT IS GIVEN (a root-ignoring
    fallback dies on the nonce); (5) FU-2: a fold-blank line (rendered
    two spaces) inside the bullet SPLITS it — only the first paragraph is
    read, so a hand-edited two-paragraph folded entry strands the words past
    the blank and the shipped leg goes red loudly rather than reading half a
    bullet vacuously (the lenient-continuation mutant dies here)."""
    header = "# Changelog\n\n## 99.0.0 - synthetic\n\n"
    real = ("- Real (est-sy342.139) nonce-k6b-7f3a: the xfail leg documents the\n"
            "  core gap and is re-measured when core changes.\n")
    sib_mB = ("- Sibling mB (est-sy342.7): the xfail leg needs its own re-measure note.\n")
    sib_banned = ("- Sibling banned (est-sy342.8): the xfail leg reddens the moment core makes it pass.\n")
    body_a = header + real + sib_mB + sib_banned
    text_a, miss_a = _k6_shipped_962_text(text=body_a)
    check("K6b the locator hits the #962 bullet and EXCLUDES a sibling carrying the locator+re-measure words without the bead id (RED under mutant mB: dropping the (est-sy342.139) conjunct lets the sibling in)",
          miss_a is None and isinstance(text_a, str)
          and "nonce-k6b-7f3a" in text_a and "est-sy342.7" not in text_a,
          json.dumps({"miss": miss_a, "text": (text_a or "")[:200]}))
    check("K6b the banned phrase in a sibling is IGNORED — the returned text is scoped to the located entry (RED under mutant mB: this sibling carries 'xfail leg' and the banned phrase without the bead id, so a locator without the (est-sy342.139) conjunct admits it here; RED under any matcher that widens past the locator conjuncts)",
          "reddens the moment core makes it pass" not in " ".join((text_a or "").split()).lower(),
          json.dumps((text_a or "")[:200]))
    text_b, miss_b = _k6_shipped_962_text(text=header + sib_mB + sib_banned)
    check("K6b a changelog with no #962 bullet yields the MISS detail naming the locator, never the whole file (RED under mutant mA: a whole-CHANGELOG fallback on a miss re-opens HOLD 7582165292 B1)",
          text_b is None and isinstance(miss_b, str) and "est-sy342.139" in miss_b,
          json.dumps({"text": (text_b or "")[:120], "miss": (miss_b or "")[:160]}))
    fold_root = Path(home) / "fold"
    (fold_root / "changelog.d").mkdir(parents=True)     # no 962.md: the post-fold shape
    (fold_root / "CHANGELOG.md").write_text(body_a, encoding="utf-8")
    text_c, miss_c = _k6_shipped_962_text(root=fold_root)
    check("K6b the post-fold branch reads the CHANGELOG.md under the GIVEN root (RED if the scan ignores `root` and re-anchored lookups drift to the real repo tree — the synthetic nonce proves the read)",
          miss_c is None and "nonce-k6b-7f3a" in (text_c or "")
          and "est-sy342.7" not in text_c,
          json.dumps({"miss": miss_c, "text": (text_c or "")[:160]}))
    split = (header + "- Real (est-sy342.139): the xfail leg documents the core gap.\n"
             "  \n"
             "  RE-MEASURE when core changes nonce-k6b-7f3d.\n")
    text_d, miss_d = _k6_shipped_962_text(text=split)
    check("K6b a fold-blank line (two spaces) inside the bullet SPLITS it — only the first paragraph is read, documenting why the folded #962 entry must stay one paragraph (RED under a lenient-continuation mutant; under a stranding hand-edit the shipped leg fails its re-measure check, loud, not vacuous)",
          miss_d is None and isinstance(text_d, str) and "core gap" in text_d
          and "nonce-k6b-7f3d" not in text_d,
          json.dumps({"miss": miss_d, "text": (text_d or "")[:200]}))


def row_K7_endpoint_absent_wording(home):
    """FU-2 (est-sy342.147) + FU-D (est-sy342.154): the gateway-absent face.
    wake_native's no-endpoint shape (endpoint: False, every session unresolved
    with reason no_endpoint) PROVES no owner process answers — the same proof
    the re-drive gate's F4 (wf.py `_owner_turn_gate`) skips on. A killed lane's
    open row under an absent gateway may be a fossil the dead CLI left, so the
    record must claim the end NOT PROVEN, never a live drain. FU-D renamed the
    record key to `endpoint_absent`: it claims the absence the dial itself
    proved, while `gateway_absent` names only the gate's stronger
    absence-PLUS-staleness pass proof."""
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    put_row(db, title, sid)
    gw = FakeGateway(db, settle=False, reason="no_endpoint", endpoint=False)
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
        rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
    dr = rec.get("turn_draining") or {}
    err = rec.get("error") or ""
    check("K7 an endpoint:False dial stamps the claim endpoint_absent (est-sy342.154 FU-D: one meaning per key; RED at origin/main: the record reused the gate's gateway_absent name) and still names the no_endpoint reason (RED at origin/main: the face is indistinguishable from a live drain)",
          dr.get("endpoint_absent") is True and "gateway_absent" not in dr
          and dr.get("reasons") == ["no_endpoint"]
          and dr.get("dial") == [title], json.dumps(dr))
    check("K7 the error text words the claim 'not proven ended' and does NOT say the turn is draining (RED at origin/main: it says still draining)",
          "not proven ended" in err and "still draining" not in err,
          json.dumps(err))
    check("K7 the death keeps its terminal class either way",
          rec.get("status") == "failed" and rec.get("error_class") == "killed",
          json.dumps({k: rec.get(k) for k in ("status", "error_class")}))


def row_K8_dial_raise_never_uncommits(home):
    """FU-4 (est-sy342.147): the wall-kill site wraps its `_end_lane_turns`
    call in a bare guard ('a failed dial never changes the timeout verdict');
    the lane-kill site had none. `_turn_dial` swallows the verb's own errors
    today, so the forcing patches the dial seam itself — the guard is for the
    SITE, whatever raises inside the owner-side half."""
    home, run, db, meta = setup(home)
    global _META
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    put_row(db, title, sid)
    raised = None
    rec = None

    def _boom(*a, **k):
        raise RuntimeError("probe: the dial blew up")

    with patch.object(wf, "_WAKE_NATIVE", FakeGateway(db, settle=True)), \
         patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "_turn_dial", _boom):
        try:
            rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
        except RuntimeError as e:
            raised = e
    check("K8 a raising dial never escapes the lane-kill site (RED at origin/main: the unguarded site propagates the RuntimeError out of run_child and the killed record never commits)",
          raised is None and rec is not None, repr(raised))
    if rec is not None:
        check("K8 the kill still commits: terminal class kept, and with the dial dead nothing is claimed (honest absence, the pre-fix bytes)",
              rec.get("status") == "failed" and rec.get("error_class") == "killed"
              and "turn_cancel" not in rec and "turn_draining" not in rec
              and rec.get("error") == "killed by lane kill (action=kill)",
              json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")}))


def row_K9_empty_receipt_is_not_proof(home):
    """FU-A (est-sy342.154): width pin on the proven-absent predicate.
    `_turn_dial` maps a None cancel to {} (`res or {}`), so an empty receipt
    reaches the record's stamp check as {} — indistinguishable from a report
    that carries no endpoint field at all. The stamp must key on the ENDPOINT
    field ANSWERING `False`: an empty receipt proves nothing, so it claims
    neither an absence (no endpoint_absent stamp) nor a drain (the FU-B
    no-cancel-receipt wording), only that the receipt is missing. Both faces:
    a cancel_attempts that returns {} and one that returns None. Without this
    leg the `is False` predicate width is unpinned — a mutant reading "no
    endpoint key" as "endpoint: False" stays green on every other leg."""
    global _META
    for receipt in ({}, None):
        tag = "dict" if isinstance(receipt, dict) else "None"
        home, run, db, meta = setup(home)
        _META = meta
        title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
        put_row(db, title, sid)
        gw = FakeGateway(db, settle=False, reason="transport_error",
                         receipt=receipt)
        # clear the previous sub-run's kill marker: a marker standing at entry
        # would take run_child's pre-spawn branch and never reach the site
        (run / "kill" / "n1.json").unlink(missing_ok=True)
        with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True):
            rec = drive_kill(run, home, "n1", "KILL-NOW", "wf:k1:n1")
        dr = rec.get("turn_draining") or {}
        err = rec.get("error") or ""
        check(f"K9[{tag}] the dial reaches the verb and an empty receipt is reported as the missing proof it is",
              gw.dials == [sid] and dr.get("reasons") == ["no_cancel_receipt"]
              and dr.get("sessions") == [] and dr.get("dial") == [title],
              json.dumps({"dials": gw.dials, "dr": dr}))
        check(f"K9[{tag}] an empty receipt stamps NO absence claim (RED under an is-not-True / key-absence mutant: the stamp would read the missing endpoint field as proof it answered False)",
              "endpoint_absent" not in dr and "gateway_absent" not in dr,
              json.dumps(dr))
        check(f"K9[{tag}] the wording on this face is the missing-receipt claim, not a drain and not the proven-absent claim",
              "not proven ended" in err and "still draining" not in err
              and "no gateway endpoint" not in err and "no cancel receipt" in err,
              json.dumps(err))
        check(f"K9[{tag}] an unsettled empty receipt leaves the row open and the death keeps its class",
              get_row(db, title)[0] is None and rec.get("status") == "failed"
              and rec.get("error_class") == "killed",
              json.dumps({k: rec.get(k) for k in ("status", "error_class")}))


def row_K10_account_tree_sites_guarded(home):
    """FU-C (est-sy342.154): the two tree_kill sites inside the #61
    completeness gate (`_account_tree`) dialled UNGUARDED — the same shape
    FU-4 cured at the lane-kill site (leg K8). Force the dial seam to raise
    at both faces that reach a site (proven-dead, stuck), driving the gate
    itself; the RuntimeError must not escape and the kill verdict must be
    byte-faithful to the un-raised shape. A control run with the real dial
    pins the PROVEN-DEAD site is live — a guard must never hide a removed
    call (the leg-K3-of-the-wallkill-file contract, drawn for the guards); the
    stuck face's dial is NOT exercised by that control — leg K10 only forces
    the guard at the stuck face."""
    global _META
    home, run, db, meta = setup(home)
    _META = meta
    title, sid = "wf:k1:n1#a0", "s-wf:k1:n1#a0"
    (run / "nodes" / "n1.json").write_text(json.dumps(
        {"status": "running", "skey": "wf:k1:n1", "profile_home": str(home)}))

    def _boom(*a, **k):
        raise RuntimeError("probe: the dial blew up at the tree_kill site")

    outs = {}
    for face in ("dead", "stuck"):
        # fresh meta per face: the tracked-pid set is run-memory and a reaped
        # face-1 child would otherwise fail the face-2 pgid walk closed
        home, run, db, meta = setup(home)
        _META = meta
        put_row(db, title, sid)
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                 start_new_session=True)
        with patch.object(wf, "_WAKE_NATIVE", FakeGateway(db, settle=True)), \
             patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
             patch.object(wf, "_turn_dial", _boom), \
             patch.object(wf, "_tree_quiesce",
                          lambda known, pgid, hold, proof, _f=face, _c=child.pid:
                          (_f, [_c])):
            raised, verdict = None, "ESCAPED"
            try:
                verdict = wf._account_tree(meta, {"id": "n1"}, None, 0, child.pid,
                                           set(), False)
            except RuntimeError as e:
                raised = e
        outs[face] = (raised, verdict)
        child.kill()
        child.wait()
    for face in ("dead", "stuck"):
        raised, verdict = outs[face]
        check(f"K10[{face}] a raising dial never escapes the tree_kill site (RED at origin/main: the unguarded site propagates the RuntimeError out of the completeness gate)",
              raised is None, repr(raised))
        if face == "dead":
            check(f"K10[{face}] the guard changes no verdict: the proven-dead face still fails the exit-0 record and names the descendants",
                  isinstance(verdict, tuple) and verdict[0] == "failed"
                  and verdict[1].get("tree_proof") == "dead"
                  and isinstance(verdict[1].get("tree_descendants"), list)
                  and len(verdict[1]["tree_descendants"]) >= 1,
                  json.dumps(verdict, default=str)[:300])
        else:
            check(f"K10[{face}] the guard changes no verdict: the stuck face still fails typed left_live_descendants",
                  isinstance(verdict, tuple) and verdict[0] == "fail"
                  and (verdict[1] or {}).get("error_class") == "left_live_descendants",
                  json.dumps(verdict, default=str)[:300])
    # control: without the boom the gate still dials this lane's row and
    # stamps the verdict — the guard never silences the live dial.
    home, run, db, meta = setup(home)
    _META = meta
    put_row(db, title, sid)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                             start_new_session=True)
    gw = FakeGateway(db, settle=True)
    with patch.object(wf, "_WAKE_NATIVE", gw), patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
         patch.object(wf, "_tree_quiesce",
                      lambda known, pgid, hold, proof, _c=child.pid: ("dead", [_c])):
        wf._account_tree(meta, {"id": "n1"}, None, 0, child.pid, set(), False)
    child.kill()
    child.wait()
    check("K10 control the guarded proven-dead site still dials: one node.turn_cancel why=tree_kill naming this lane's title (a guard must not hide a dead call; the stuck face's dial is not exercised by this control)",
          gw.dials == [sid]
          and [(e.get("why"), e.get("dialed")) for e in events(run, "node.turn_cancel")]
              == [("tree_kill", [title])],
          json.dumps({"dials": gw.dials}) + " " + json.dumps(events(run, "node.turn_cancel"))[:200])


def main():
    for fn in (row_K1_settling_dial, row_K2_unsetting_dial, row_K3_no_authority,
               row_K5_mirror_is_not_proof, row_K4_core_worker,
               row_K6_docs_truth, row_K7_endpoint_absent_wording,
               row_K8_dial_raise_never_uncommits,
               row_K6b_locator_scope,
               row_K9_empty_receipt_is_not_proof,
               row_K10_account_tree_sites_guarded):
        home = Path(tempfile.mkdtemp(prefix="wf-sy342-139-"))
        try:
            fn(home / "seat")
        finally:
            shutil.rmtree(home, ignore_errors=True)
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS
                  else "est-sy342.139 FU-C: all legs green (one XFAIL stands)"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
