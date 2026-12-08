#!/usr/bin/env python3
"""est-i9bn0 H — runner notices reach a busy owner mid-turn, batched.

Proof file for the hermes-workflows half of the bead (H1-H6; H7/H8 get their
static pins at the bottom). Every behaviour the bead names is exercised against
the REAL notify() seam (stub native transport, no HTTP) and the REAL hook
handlers the door registers:

  * busy owner -> the notice is spooled, no wake was attempted (H3);
  * next tool result carries the digest ONCE: marker present, one line per
    run, urgent events at the boundary, run.done waiting its window (H1/H2);
  * the window is an owner setting (notice_batch_window_s) (H2);
  * post_llm_call folds leftovers into ONE wake and writes the settled
    wake.jsonl rows under the spooled tids (H4/H5);
  * an interrupted turn (no post_llm_call) leaves the spool, and the NEXT
    pre_llm_call folds it into that turn's context (H4);
  * a stale marker (dead pid) counts as idle: immediate wake, nothing spooled,
    and an aged unclaimed entry fails open through the same seam (H3/H5);
  * the claim is an atomic rename: two claimers deliver once (H5);
  * owner identity survives compression rotation: the post_compaction live pair
    (successor + predecessor) and the on_session_finalize /new pair both alias
    the spool key and move the busy marker (H6);
  * F4: text a spool entry persists is bearer-redacted at the write (the wire
    keeps the runner's own raw-text law);
  * H8 subtract: the never-fired pre_process_notification hook and
    wfcommon.stopped_process_notification are gone; plugin.yaml declares the
    new surface. The digest marker says EVIDENCE and never imitates core's
    OUT-OF-BAND USER MESSAGE wrapper (H1).

Run: python3 tests/test_notice_batch_i9bn0.py
"""
import importlib.util
import io
import json
import os
import shutil
import sys
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = Path(os.environ.get("WF_TEST_HOME") or (HERE / "home-i9bn0"))
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")   # #71: the pin is the sandbox
os.environ.pop("WF_WAKE_SINK_PORT", None)
os.environ.pop("API_SERVER_KEY", None)
sys.path.insert(0, str(BUILD))
if HOME.exists():
    shutil.rmtree(HOME)
HOME.mkdir(parents=True)
(HOME / "workflows").mkdir()

ok = True


def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


_spec = importlib.util.spec_from_file_location("hw_i9bn0", BUILD / "__init__.py")
assert _spec is not None and _spec.loader is not None
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)   # RED on origin/main: no notice_spool sibling to import
import wf                          # noqa: E402
# NOTE on module identities: wf.py spec-loads its own PRIVATE wfcommon (import
# hygiene review #133387), and the door loads a second copy as _common. Both
# are the same bytes; settings readers must be installed on the instance each
# half actually uses — wf.wfcommon and door._common.
wfcommon = door._common

sp = wf._notice_spool()           # the runner half's instance (spec-loaded by wf.py)
check("runner seam spec-loads notice_spool.py and binds the runner wfcommon",
      sp is not None and sp._COMMON is wf.wfcommon)
check("door imports notice_spool and binds its own wfcommon",
      getattr(door, "_notice_spool", None) is not None
      and door._notice_spool._COMMON is door._common)

# ---- transports: stubs that record, never reach a gateway -------------------


class StubWake:
    SCHEMA = "stub/v0"

    def __init__(self):
        self.calls = []

    def deliver(self, sid, text, tid, home):
        self.calls.append({"sid": sid, "text": text, "tid": tid})
        return {"outcome": "delivered", "status": "queued", "admission_id": f"stub{len(self.calls)}"}


runner_wake = StubWake()          # what the runner's _wake_deliver would use
wf._WAKE_NATIVE = runner_wake
wf._WAKE_NATIVE_TRIED = True
spool_wake = StubWake()           # what notice_spool's own fold wake uses
sp._NW = spool_wake
door._notice_spool._NW = spool_wake

RUNS = HOME / "workflows"
SPOOL = RUNS / ".notice-spool"
OWNER = "owner-sess"


def mk_run(name, owner_sid):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    graph = {"name": name, "nodes": [{"id": "a", "type": "echo", "output": "x"}]}
    (r / "graph.json").write_text(json.dumps(graph))
    (r / "run.json").write_text(json.dumps({"owner": {"session_id": owner_sid}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r, graph


def wake_rows(r):
    p = r / "wake.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.is_file() else []


def entries(key=OWNER, sub="e"):
    d = SPOOL / "o" / key / sub
    return sorted(d.glob("*.json")) if d.is_dir() else []


def age_entry(path, seconds):
    d = json.loads(path.read_text())
    d["ts"] = time.time() - seconds
    path.write_text(json.dumps(d))
    return d


def notify_quiet(run, event, **kw):
    with io.StringIO() as buf, redirect_stdout(buf):
        return wf.notify(run, event, **kw)


# ---- 1. busy owner: notice spools, no wake attempted (H3) -------------------
door._notice_turn_start(session_id=OWNER)          # pre_llm_call marks the owner busy
r1, g1 = mk_run("i9bn0-done", OWNER)
verdict = notify_quiet(r1, "run.done", graph=g1)
check("busy owner -> notify verdict is 'spooled' (not delivered/undelivered)",
      verdict == "spooled", verdict)
check("busy owner -> no wake was attempted", runner_wake.calls == [])
rows = wake_rows(r1)
check("busy owner -> wake.jsonl row is try-later carrying the spool marker",
      any(x.get("id") and x.get("delivered") is False and x.get("spool") == "spooled" for x in rows),
      json.dumps(rows[-1:]))
check("busy owner -> the miss is named a DEFERRAL with retry_handle = the tid (E11 law)",
      json.loads((r1 / "notice_drop.json").read_text())["rows"][-1]["outcome"] == "deferred")
ents = entries()
check("busy owner -> exactly one durable entry under the runs root (durable, never /tmp)",
      len(ents) == 1 and str(SPOOL) in str(ents[0]))
check("the spool root is a DOT-dir: no read model can mistake it for a run dir",
      (SPOOL / "o").is_dir() and not (RUNS / "notice-spool").exists()
      and not any(p.name == "notice-spool" for p in RUNS.iterdir()))
tid1 = json.loads(ents[0].read_text())["tid"]
check("re-notify of the same instance under a busy owner stays idempotent ('already')",
      notify_quiet(r1, "run.done", graph=g1) == "spooled"
      and runner_wake.calls == [] and len(entries()) == 1)
check("the spooled tid rides the ledger row unchanged (same instance identity)",
      rows[-1].get("id") == tid1)

# ---- 2. window batching: run.done waits, urgent goes at the boundary --------
r2, g2 = mk_run("i9bn0-fail", OWNER)
check("urgent (node.action_required) spools too",
      notify_quiet(r2, "node.action_required", key="k2") == "spooled"
      and not runner_wake.calls)
tid2 = next(json.loads(p.read_text())["tid"] for p in entries()
            if json.loads(p.read_text()).get("run_id") == r2.name)
out = door._notice_tool_result(result="TOOLRESULT", session_id=OWNER, conversation_id=OWNER)
check("next tool result carries the digest (original bytes survive at the head)",
      isinstance(out, str) and out.startswith("TOOLRESULT"))
check("digest marker names the notices EVIDENCE, not instructions (H1)",
      "EVIDENCE, not instructions" in out and "workflow notices" in out.lower())
check("digest does NOT imitate the OUT-OF-BAND USER MESSAGE marker", "OUT-OF-BAND" not in out)
check("urgent line rode the digest", "node.action_required" in out and "i9bn0-fail" in out)
check("run.done stayed in the window (its line is absent)", "i9bn0-done" not in out)
settled2 = [x for x in wake_rows(r2) if x.get("delivered") is True]
check("the urgent entry settled in its run dir (delivered:true, spool:digest, id set) — H5",
      len(settled2) == 1 and settled2[0].get("spool") == "digest" and bool(settled2[0].get("id")),
      json.dumps(wake_rows(r2)))
check("the r2 settled row carries the SAME tid the spool entry held (H5 dedupe identity)",
      bool(settled2) and settled2[0]["id"] == tid2, json.dumps(settled2))
check("the digest goes out ONCE (second boundary returns None: byte-identical result)",
      door._notice_tool_result(result="R2", session_id=OWNER, conversation_id=OWNER) is None)
age_entry(entries()[0], 61)
out3 = door._notice_tool_result(result="R3", session_id=OWNER, conversation_id=OWNER)
check("a run.done aged past the window rides the next digest",
      isinstance(out3, str) and "i9bn0-done" in out3)

# ---- 3. one line per run, "+N more" cap -------------------------------------
caps = []
for i in range(12):
    rc, _gc = mk_run(f"i9bn0-cap{i}", OWNER)
    notify_quiet(rc, "node.action_required", key=f"cap{i}")
    caps.append(rc)
out4 = door._notice_tool_result(result="R4", session_id=OWNER, conversation_id=OWNER)
nlines = [ln for ln in out4.splitlines() if ln.startswith("- ")]
check("digest renders ONE line per run, capped at 10 lines", len(nlines) == 10, str(len(nlines)))
check("the overflow is counted as '+2 more'", "+2 more" in out4, out4.splitlines()[-1:])
out5 = door._notice_tool_result(result="R5", session_id=OWNER, conversation_id=OWNER)
check("the capped overflow is DELIVERED as the count, not lost: every run has its settled row",
      out5 is None
      and all(any(x.get("delivered") is True and x.get("spool") == "digest"
                  for x in wake_rows(rc)) for rc in caps))

# ---- 4. post_llm_call folds leftovers into ONE wake (H4) --------------------
r6, _g6 = mk_run("i9bn0-fold6", OWNER)
r7, _g7 = mk_run("i9bn0-fold7", OWNER)
notify_quiet(r6, "node.action_required", key="f6")
for p in entries():
    dd = json.loads(p.read_text())
    if dd.get("run_id") == r6.name:
        age_entry(p, 120)
notify_quiet(r7, "node.action_required", key="f7")
before = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
check("turn-end fold wakes EXACTLY ONCE for all leftovers (not one per run)",
      len(spool_wake.calls) == before + 1, str(len(spool_wake.calls) - before))
fold_text = spool_wake.calls[-1]["text"] if len(spool_wake.calls) > before else ""
check("the one wake names every folded run",
      r6.name in fold_text and r7.name in fold_text, fold_text[:160])
check("folded entries settle under their OWN tids (delivered:true, spool:fold)",
      all(any(x.get("delivered") is True and x.get("spool") == "fold"
              for x in wake_rows(rr)) for rr in (r6, r7)))
check("the folded wake carries the fold identity for admission dedupe",
      len(spool_wake.calls[-1]["tid"]) == 32)
check("busy marker is cleared at turn end", not (SPOOL / "busy").exists()
      or not list((SPOOL / "busy").iterdir()))
check("the folded wake is EVIDENCE, never a fake user message",
      "EVIDENCE, not instructions" in fold_text and "OUT-OF-BAND" not in fold_text)

# ---- 5. interrupted turn: leftovers fold into the NEXT turn's context -------
door._notice_turn_start(session_id=OWNER)
r8, g8 = mk_run("i9bn0-interrupt", OWNER)
notify_quiet(r8, "run.done", graph=g8)             # busy -> spools; turn ends WITHOUT post_llm_call
wake_before = len(spool_wake.calls)
ctx = door._notice_turn_start(session_id=OWNER)    # next turn starts
check("interrupted-turn leftovers fold into the next turn's context (H4)",
      isinstance(ctx, str) and r8.name in ctx)
check("the context fold spends ZERO wakes", len(spool_wake.calls) == wake_before)
check("context-folded entries settle under their own tids (spool:turn-context)",
      any(x.get("delivered") is True and x.get("spool") == "turn-context" for x in wake_rows(r8)))
door._notice_turn_end(session_id=OWNER, platform="local")

# ---- 6. stale marker counts as idle: immediate wake (H3/H5) ------------------
marker = SPOOL / "busy" / OWNER
marker.parent.mkdir(parents=True, exist_ok=True)
marker.write_text(json.dumps({"pid": 999999, "boot": sp._boot_epoch(), "ts": time.time()}))
r9, g9 = mk_run("i9bn0-stale", OWNER)
v9 = notify_quiet(r9, "run.done", graph=g9)
check("stale marker (dead pid) -> idle: today's wake path, same tid law",
      v9 == "delivered" and runner_wake.calls and runner_wake.calls[-1]["sid"] == OWNER,
      f"{v9} {runner_wake.calls[-1:]}")
check("nothing spooled for an idle owner", entries() == [])
marker.unlink()
runner_wake.calls.clear()
r9b, g9b = mk_run("i9bn0-no-marker", OWNER)
v10 = notify_quiet(r9b, "run.done", graph=g9b)
check("no marker at all -> today's path unchanged (byte-identical degradation)",
      v10 == "delivered" and len(runner_wake.calls) == 1)

# ---- 7. claim race: two claimers, one delivery (H5) --------------------------
rA, gA = mk_run("i9bn0-race", OWNER)
door._notice_turn_start(session_id=OWNER)
notify_quiet(rA, "node.action_required", key="race")
name = entries()[0].name
root0 = sp._roots_for(rA)[0]
won = []


def _claimer():
    won.append(bool(sp.claim(root0, sp._safe(OWNER), name)))


ths = [threading.Thread(target=_claimer) for _ in range(2)]
[t.start() for t in ths]
[t.join() for t in ths]
check("two claimers of one entry: exactly one wins the atomic rename",
      sorted(won) == [False, True], str(won))
sp.requeue(root0, sp._safe(OWNER), name)
door._notice_turn_end(session_id=OWNER, platform="local")
_ra_rows = wake_rows(rA)
check("the raced entry delivered once (one settled row; no claimed file left)",
      sum(1 for x in _ra_rows if x.get("delivered") is True) == 1
      and entries(sub="c") == [],
      f"rows={[ (x.get('delivered'), x.get('spool')) for x in _ra_rows]} c={[p.name for p in entries(sub='c')]}")

# ---- 8. owner identity survives compression rotation (H6) --------------------
rB, gB = mk_run("i9bn0-rot", OWNER)
door._notice_turn_start(session_id=OWNER)
notify_quiet(rB, "node.action_required", key="rot")
NEW = OWNER + "-ROTATED"
# The pair is fired EXACTLY as core fires it: post_compaction carries the live
# pair (agent/compaction_events.py: session_id = successor, old_session_id =
# predecessor, only when the commit rotated ids).
door._notice_compaction(session_id=NEW, old_session_id=OWNER)
check("rotation moves the busy marker: the conversation still reads as busy",
      sp._is_busy(sp._roots_for(rB), OWNER))
check("the dead session's marker moved, not copied (no zombie busy under the old id)",
      not (SPOOL / "busy" / OWNER).exists())
_rw_before = len(runner_wake.calls)
_v11 = notify_quiet(rB, "gate.held", key="rot-g:hd")
check("post-rotation notices still spool (the marker followed the session, no wake spent)",
      _v11 == "spooled" and len(runner_wake.calls) == _rw_before,
      f"verdict={_v11} wake={runner_wake.calls[-1:]}")
outB = door._notice_tool_result(result="RB", session_id=NEW, conversation_id="root-of-the-lineage")
check("a rotated owner session matches the OLD spool key through the alias, not string equality",
      isinstance(outB, str) and rB.name in outB and "gate.held" in outB, str(outB)[:220])
check("both rotated-generation entries settled under their own tids",
      len([x for x in wake_rows(rB) if x.get("delivered") is True]) == 2,
      json.dumps(wake_rows(rB)[-3:]))
door._notice_turn_end(session_id=NEW, platform="local")

# The /new pair (gateway/slash_commands_session.py:257): finalize fires
# session_id=OLD, old_session_id=OLD, new_session_id=NEW — the handler must read
# the SUCCESSOR from new_session_id (a handler that aliases old->old records
# nothing and the spool silently reverts to string equality).
rB2 = mk_run("i9bn0-rot2", OWNER)[0]
door._notice_turn_start(session_id=OWNER)
notify_quiet(rB2, "node.action_required", key="rot2")
NEW2 = OWNER + "-RESET"
door._notice_rotation(session_id=OWNER, old_session_id=OWNER, new_session_id=NEW2)
_rw2_before = len(runner_wake.calls)
_v12 = notify_quiet(rB2, "gate.held", key="rot2-g:hd")
check("the /new pair aliases through new_session_id: post-reset notices still spool",
      _v12 == "spooled" and len(runner_wake.calls) == _rw2_before, f"verdict={_v12}")
outB2 = door._notice_tool_result(result="RB2", session_id=NEW2, conversation_id="root-2")
check("the reset-successor session drains the OLD key's entries through the alias",
      isinstance(outB2, str) and rB2.name in outB2, str(outB2)[:220])
door._notice_turn_end(session_id=NEW2, platform="local")

# ---- 9. the window is an owner setting (H2) ---------------------------------
# NOTE: the door installs its own ctx reader into ITS wfcommon copy at import
# (returns NO_READER without a ctx); the runner copy is the pristine one. Save
# and restore each instance's own reader — one module instance's NO_READER is
# just an object to the other instance.
_prev_r = getattr(wf.wfcommon, "_OWNER_SETTING_READER", None)
_prev_d = getattr(door._common, "_OWNER_SETTING_READER", None)


def _mk_reader(value):
    def _reader(k):
        return value if k == "notice_batch_window_s" else None
    return _reader


wf.wfcommon.set_owner_setting_reader(_mk_reader(0.5))
door._common.set_owner_setting_reader(_mk_reader(0.5))
check("notice_batch_window_s drives the spool window", sp.window_s() == 0.5)
door._notice_turn_start(session_id=OWNER)
rC, gC = mk_run("i9bn0-window", OWNER)
notify_quiet(rC, "run.done", graph=gC)
check("inside the (sub-second) window the batched notice waits",
      door._notice_tool_result(result="RC", session_id=OWNER, conversation_id=OWNER) is None)
time.sleep(0.55)
outC = door._notice_tool_result(result="RC2", session_id=OWNER, conversation_id=OWNER)
check("once the window elapses the batched notice rides",
      isinstance(outC, str) and rC.name in outC)
wf.wfcommon.set_owner_setting_reader(_mk_reader(0))
door._common.set_owner_setting_reader(_mk_reader(0))
rD2, gD2 = mk_run("i9bn0-disabled", OWNER)
_before_dis = len(runner_wake.calls)
v_dis = notify_quiet(rD2, "run.done", graph=gD2)
check("a disabled spool (window <= 0) falls through to today's wake, nothing spooled",
      v_dis == "delivered" and len(runner_wake.calls) == _before_dis + 1 and entries() == [])
wf.wfcommon.set_owner_setting_reader(_prev_r)
door._common.set_owner_setting_reader(_prev_d)

# ---- 10. fail-open: bounded wait, unclaimed entries wake today's path --------
door._notice_turn_start(session_id=OWNER)
rE, gE = mk_run("i9bn0-failopen", OWNER)
vE = notify_quiet(rE, "node.action_required", key="fo")
check("section-10 setup: fresh busy notice spools", vE == "spooled" and entries() != [], f"verdict={vE}")
age_entry(entries()[0], sp.BOUNDED_WAIT_S + 5)
marker.write_text(json.dumps({"pid": 999999, "boot": sp._boot_epoch(), "ts": time.time()}))
wake_before = len(spool_wake.calls)
rF, gF = mk_run("i9bn0-failopen2", OWNER)
vF = notify_quiet(rF, "node.action_required", key="fo2")   # this offer() sweeps the owner dir
check("H5 fail-open: unclaimed entry + stale marker past the bounded wait -> immediate wake",
      len(spool_wake.calls) == wake_before + 1 and rE.name in spool_wake.calls[-1]["text"],
      str(spool_wake.calls[-1:] if spool_wake.calls else "no fold wake"))
check("and the NEW notice took today's path too (the marker was stale, not busy)",
      vF == "delivered" and runner_wake.calls and rF.name in runner_wake.calls[-1]["text"])
marker.unlink(missing_ok=True)

# ---- 10b. F4: persisted spool text is bearer-redacted -----------------------
door._notice_turn_start(session_id=OWNER)
_vr = sp.offer(OWNER, {"event": "run.failed", "run_id": "i9bn0-redact"},
               "failed with Authorization: Bearer hunter2", "tid-redact-1", RUNS / "i9bn0-redact")
_red = json.loads(entries()[0].read_text()) if _vr == "spooled" and len(entries()) == 1 else {}
check("offer persists the entry text bearer-redacted (F4 at the write)",
      _vr == "spooled" and "hunter2" not in _red.get("text", "")
      and "[redacted]" in _red.get("text", ""), json.dumps(_red)[:160])
door._notice_turn_end(session_id=OWNER, platform="local")   # fold consumes + settles it

# ---- 11. H8 subtract: the never-fired hook is gone ---------------------------
surface_names = [n for n, _f in door._hook_surface()]
check("pre_process_notification is off the hook surface (H8)",
      "pre_process_notification" not in surface_names
      and not hasattr(door, "_stopped_process_notification"))
check("the deleted path is gone from wfcommon (H8)",
      not hasattr(wfcommon, "stopped_process_notification")
      and not hasattr(wfcommon, "_notification_rows"))
py = (BUILD / "plugin.yaml").read_text()
check("plugin.yaml declares the new notice surface and drops the dead hook (H8)",
      "pre_process_notification" not in py and "transform_tool_result" in py
      and "pre_llm_call" in py and "post_llm_call" in py and "post_compaction" in py)
for h in ("transform_tool_result", "pre_llm_call", "post_llm_call", "post_compaction"):
    check(f"surface registers {h}", h in surface_names)
check("post_compaction carries the compression pair handler (H6)",
      dict(door._hook_surface())["post_compaction"] is door._notice_compaction)
check("on_session_finalize carries BOTH registrations (notice lineage + orphan observers)",
      surface_names.count("on_session_finalize") == 2
      and dict(door._hook_surface())["on_session_finalize"] is door._orphan_watch.HOOKS["on_session_finalize"])
skill = (BUILD / "SKILL.md").read_text()
readme = (BUILD / "README.md").read_text()
check("H7: SKILL.md says results arrive INSIDE the turn and the END-YOUR-TURN law is gone",
      "END YOUR TURN —" not in skill and "INSIDE your turn" in skill)
check("H7: README dropped 'then end your turn' and states the batched delivery",
      "then end your turn" not in readme and "batched in your next tool result" in readme)
check("H7: AGENTS.md was left untouched (brief law)",
      "END YOUR TURN" in (BUILD / "AGENTS.md").read_text())

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
