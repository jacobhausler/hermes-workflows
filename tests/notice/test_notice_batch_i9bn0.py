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

est-sy342.92 (the #893 re-review follow-ups) rides at the bottom of this file:
  * a FORCED worker/forced-drain offer interleave asserts exactly one spool
    entry per tid (offer's check->write is one critical section; RED on
    origin/main: two entries);
  * the composition seams the reviewer's mutations M1/M2/M3 must die on: the
    drain settles a spooled cascade record, the hold-entry strike ignores a
    spooled verdict, the terminal ladder exempts the spooled carried tid;
  * a grouped digest line (2+ notices from one run) carries the newest
    terminal notice's text, so dead_end/failed_delta pointers survive the
    grouping (RED on origin/main: the grouped line drops them);
  * the offer-time sweep's fold-delivery is hard-bounded (OFFER_FOLD_DEADLINE_S),
    so a slow transport cannot pin the drain worker past its join bound —
    the fold re-drives fail-open and settles exactly once (RED on origin/main:
    offer blocks the whole transport attempt and the entry settles inline).

est-sy342.96 (the #908 follow-ups) rides after it:
  * 12g — the LATE NATIVE ADMISSION. An offer-seam fold whose deadline expires
    keeps its claim and settles from the landing's done-callback, so the tid has
    exactly one delivered row and the next door seam presents the notice NO
    further time (RED on origin/main: the running future is discarded, the
    landing settles nothing, the entry stays pending under e/ and re-folds);
  * 12h — the drain-join bound counts the offer-seam fold budget, so a scan that
    pays the fold deadline inside each attempt is not join-timed-out mid-fold;
  * 12i — a partial `enabled_hooks` allow-list cannot keep the notice STAMPER
    without a drain hook (FU5: a stamp with no drain strands entries).
  * 12a/12f additionally shed their wall: the interleave releases A as soon as B
    is seen waiting at the offer lock (was: A waits out its own 5 s timeout), and
    12f polls for the landing instead of sleeping past it.

est-sy342.117 (the #930 follow-ups) rides as legs 13:
  * 13a — the turn_end PLATFORM precedence pin (#893 FU8): a non-empty hook
    platform outranks the runner's stamp; an empty wire platform falls back to
    it. RED under a precedence reversal.
  * 13b — item 2 (#893 FU3 bullet 2), conditioned by the r943-refix HOLD
    (comment 7571632201): the digest settles AT ITS RETURN when this plugin is
    the ONLY transform_tool_result registrant (main's exactly-once), and goes
    RE-OFFERABLE — stamped `digest_offered`, settled at the next seam — only
    when core's registrant set shows another registrant at that boundary
    (core's own `next(r for r in hook_results if isinstance(r, str))` first-
    string-wins can discard the placement a settle already paid for). The leg
    forces the competing shape and drives both boundaries through core's own
    picking, exactly as `_apply_transform_tool_result_hook` does. RED under a
    settle-at-return-always cure (the swallowed digest dies settled, 13b-1/2)
    and under a re-offer-always cure (sections 2/3 ONCE legs).
  * 13c — a notice for a run OUTSIDE the door's scan roots is SPOOLED under a
    scanned root (offer writes only where the door reads), so the door digests
    it. RED on origin/main: the entry lands beside the run dir and is invisible.
  * 12h (rewritten) — the drain-join bound is pinned to the LIVE arithmetic
    (wake_native.DISCOVER/ADMIT, WAKE_NATIVE_RETRY_DELAYS, the offer-seam fold,
    and the render margin the comment claims), equality, not a floor.
  * 14 — the CLAIM_STALE_S crash net stays strictly above one bounded fold's
    worst-case wall (DISCOVER + ADMIT + FOLD_WAKE_TIMEOUT), read live.

est-sy342.11 item 1 residual rides as leg 15: a gate.held notice spooled
while the owner was mid-turn is re-checked AT THE FOLD against the run's own
record — released -> delivered marked superseded with the release time,
closed -> marked run_terminal with the close time, live/unprovable -> worded
live unchanged (fail open). RED on origin/main: the fold words history as a
live hold. The M2 leg additionally pins that a `held at <gate>` runner_exit
is a LIVE park and must NOT fold-mark (est-sy342.11 item 1 / B1, HOLD
7577320839; red at ba6e2e80). Leg 16 pins the same re-check at the RE-OFFER
seam (mutation MR: delete the `_fold_stale_mark` call in `_digest_offers`).
Leg 17 pins the production bind of the FU-3 order rule through `register()`
itself (mutation MB: that bind call replaced by `pass`).

est-sy342.144 (the #959 follow-ups) rides as legs 15b and 18 plus two
strengthenings inside 13b: leg 15b adds the terminal faces ONLY
`_exit_reason_terminal` can name (reason `stopped` + a tail ending
`run.stopped`; reason `crashed: ...` + no events tail) so mutant MX (never
terminal) goes red; leg 18 pins the mirror's LOCKSTEP with `wf._terminal_status`
(AST predicate-constant equality plus behavioural parity over every
`write_runner_exit` literal); the FU-a leg pins the not-in-snapshot arm on a
NON-EMPTY readable set (the zero case cannot separate the arm from the
`len >= 2` fallback); the FU-b strengthening makes the post-settle boundary
assert OUR OWN return is None (the competitor-placed string made the
not-shown conjunct vacuous). The render-point sibling of the fold re-check
(`wf._gate_hold_staleness`) was folded onto the same reason law — pinned in
tests/test_gate_hold_stale_render_sy342_11.py legs 6/7.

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
BUILD = HERE.parents[1]      # hwsep-awr: this family lives one level down (tests/notice/)
HOME = Path(os.environ.get("WF_TEST_HOME") or (HERE / "home-i9bn0"))
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")   # #71: the pin is the sandbox
os.environ.pop("WF_WAKE_SINK_PORT", None)
os.environ.pop("API_SERVER_KEY", None)
sys.path.insert(0, str(BUILD))
# AGENTS.md 4c rule 7 + the suite skip contract (hwsep-awr): the legs that drive
# core's REAL plugin manager (13b/17) import hermes_cli.plugins at their use
# site; on a core-less checkout or an unpacked ZIP that was a mid-file
# ModuleNotFoundError crash (exit 1), not a decline. Guard it ONCE, before any
# leg runs, so the case is a truthful whole-file skip with its reason printed —
# a partial run followed by a decline would read as a partial skip, which the
# suite does not treat as one.
try:
    import hermes_cli.plugins as _hp_guard  # noqa: F401
except Exception as _guard_exc:  # ImportError today; any import-time break declines
    print(f"SKIP-reason: hermes_cli.plugins is not importable here "
          f"({type(_guard_exc).__name__}); est-i9bn0 legs drive core's real "
          "plugin manager and cannot run without it (suite-runs-without-core case)")
    raise SystemExit(0)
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
check("the digest goes out ONCE (second boundary returns None: byte-identical result) — "
      "13b condition: this process's core registry shows NO second transform_tool_result "
      "registrant, the single-registrant path (RED under a re-offer-always cure: the "
      "second boundary returns the digest again)",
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
check("the capped overflow is DELIVERED as the count, not lost: every run has its settled row; "
      "out5 is None (13b condition: single-registrant path — RED under a re-offer-always cure)",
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
check("both rotated-generation entries settled under their own tids (single-registrant: at their own return)",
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
               "failed with Authorization: Bearer ***", "tid-redact-1", RUNS / "i9bn0-redact")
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
if (BUILD / ".git").exists() or not (BUILD / "SHA256SUMS").is_file():
    check("H7: AGENTS.md was left untouched (brief law)",
          "END YOUR TURN" in (BUILD / "AGENTS.md").read_text())

# ---- 12. est-sy342.92: offer race, drain-seam composition, fold bound, ------
# ----      grouped digest pointers                                            ----

def _quiet(fn, *a, **kw):
    with io.StringIO() as b, redirect_stdout(b):
        return fn(*a, **kw)


class _LockWitness:
    """est-sy342.96 item 4: a stand-in for `notice_spool._OFFER_LOCK` that lets a
    leg SEE a second acquirer arrive. `blocked` is set from the waiting thread's
    own acquire call, before it blocks, so a leg can wait for the interleave to
    be forced instead of sleeping or timing it out. Delegates everything else."""
    def __init__(self, inner):
        self._inner = inner
        self.blocked = threading.Event()

    def acquire(self, blocking=True, timeout=-1):
        if blocking and self._inner.locked():
            self.blocked.set()
        return self._inner.acquire(blocking, timeout)

    def release(self):
        return self._inner.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


# 12a. FORCED worker/forced-drain interleave at the module's own seam. Both
# offers ride the spool path, so #898's notify-level tid guard does not cover
# them once it fail-opens (wait timeout / same-thread re-entry) — the race is
# forced here, deterministically: thread A parks inside its FIRST _tid_present
# (holding the offer lock under the fix); thread B offers the same tid and is
# then SEEN waiting at that lock, and only then is A released. B's read is
# therefore forced to happen after A's write. The leg dies the moment the
# check->write stops being one critical section (the pre-#908 shape): both
# readers see "not yet present" and the spool holds two entries for one tid.
# est-sy342.96 item 4: B used to be offered on the MAIN thread, so it blocked on
# the lock A held and the leg paid out A's whole _release.wait(5.0) bound.
door._notice_turn_start(session_id=OWNER)
_gap, _release = threading.Event(), threading.Event()
_orig_tid_present = sp._tid_present
_orig_offer_lock = sp._OFFER_LOCK
_witness = _LockWitness(_orig_offer_lock)
_spied = []


def _spy_tid_present(root, key, tid):
    r = _orig_tid_present(root, key, tid)
    _spied.append(tid)
    if len(_spied) == 1:
        _gap.set()
        _release.wait(5.0)
    return r


def _offer_race_into(out):
    out.append(sp.offer(
        OWNER, {"event": "node.action_required", "run_id": "i9bn0-offer-race"},
        "OFFER RACE", "tid-race-92", RUNS / "i9bn0-offer-race"))


sp._tid_present = _spy_tid_present
sp._OFFER_LOCK = _witness
_rA, _rB = [], []
_tA = threading.Thread(target=_offer_race_into, args=(_rA,), name="offer-A")
_tB = threading.Thread(target=_offer_race_into, args=(_rB,), name="offer-B")
_tA.start()
assert _gap.wait(5.0), "offer thread never reached _tid_present"
_tB.start()
_seen_blocked = _witness.blocked.wait(5.0)
_release.set()
_tA.join(10)
_tB.join(10)
sp._tid_present = _orig_tid_present
sp._OFFER_LOCK = _orig_offer_lock
_race_ents = [p for p in entries() if p.name.endswith("-tid-race-92.json")]
check("forced worker/forced-drain interleave: EXACTLY ONE spool entry per tid, "
      "verdicts one 'spooled' + one 'already', B proven to wait at the offer lock "
      "(dies if the check->write is not one critical section)",
      len(_race_ents) == 1 and sorted(_rA + _rB) == ["already", "spooled"]
      and _seen_blocked,
      f"entries={len(_race_ents)} verdicts={sorted(_rA + _rB)} blocked_at_lock={_seen_blocked}")
door._notice_turn_end(session_id=OWNER, platform="local")   # fold + clear the race entry

# 12b. Composition seam M1: the drain worker settling a SPOOLED cascade record.
# Under mutation M1 (drain treats "spooled" as undelivered) the record stays
# open and every boundary re-offers it — the first leg goes RED on the record
# flag alone.
rM1, gM1 = mk_run("i9bn0-m1-drain", OWNER)
door._notice_turn_start(session_id=OWNER)
_casc_key = json.dumps({"node": "a", "efp": "e1", "skey": "s1", "attempts": 1,
                        "graph": "gfp", "rev": 0},
                       sort_keys=True, separators=(",", ":"))
(rM1 / "notices").mkdir()
(rM1 / "notices" / "cascade.json").write_text(json.dumps(
    {"a": {"root": "a", "error_class": "crashed", "first_at": time.time(),
           "members": [], "notified": False, "key": _casc_key}}))
_w0, _s0 = len(runner_wake.calls), len(spool_wake.calls)
wf._notice_drain_request(rM1, graph=gM1)
wf._notice_drain_join(rM1)
_casc = json.loads((rM1 / "notices" / "cascade.json").read_text())["a"]
_m1_ents = entries()
check("M1 seam: the drain worker settles a SPOOLED cascade record (notified=true, "
      "one entry, zero wakes spent) — RED under M1 (spooled-as-undelivered keeps "
      "the record open and re-offering forever)",
      _casc.get("notified") is True and len(_m1_ents) == 1
      and len(runner_wake.calls) == _w0 and len(spool_wake.calls) == _s0,
      f"notified={_casc.get('notified')} entries={len(_m1_ents)} "
      f"wakes={len(runner_wake.calls) - _w0}/{len(spool_wake.calls) - _s0}")
_m1_tid = json.loads(_m1_ents[0].read_text())["tid"] if _m1_ents else ""
door._notice_turn_end(session_id=OWNER, platform="local")
_m1_settled = [x for x in wake_rows(rM1) if x.get("delivered") is True]
check("M1 seam: the spooled cascade instance settles exactly once under its tid",
      len(_m1_settled) == 1 and _m1_settled[0].get("id") == _m1_tid,
      json.dumps(_m1_settled)[:200])

# 12c. Composition seam M2: the hold-entry strike clock. A spooled verdict is
# NOT a dispatcher failure (est-i9bn0 law, mirrored in the strike-feed line).
# Under mutation M2 (strike counts "spooled") three busy-owner hold entries
# settle the park — legs RED on strikes, the settle event and the held result.
rM2 = RUNS / "i9bn0-m2-hold"
(rM2 / "nodes").mkdir(parents=True)
(rM2 / "gates").mkdir()
_gM2 = {"name": rM2.name, "nodes": [{"id": "approve", "type": "gate",
                                     "question": "ship?", "options": ["yes", "no"]}]}
(rM2 / "graph.json").write_text(json.dumps(_gM2))
(rM2 / "run.json").write_text(json.dumps(
    {"name": rM2.name, "hermes_bin": "/bin/true",
     "owner": {"session_id": OWNER, "platform": "local"}}))
(rM2 / "wake_protocol").write_text("runner-authored/v1")
door._notice_turn_start(session_id=OWNER)
_w0 = len(runner_wake.calls)
_res = [_quiet(wf.main, rM2.name) for _ in range(3)]
_hm = json.loads((rM2 / "gates" / "approve.held.json").read_text())
_we = ([ln for ln in (rM2 / "events.jsonl").read_text().splitlines()
        if '"gate.watchdog_settled"' in ln] if (rM2 / "events.jsonl").is_file() else [])
check("M2 seam: three hold entries under a BUSY owner accrue ZERO park-watchdog "
      "strikes (spooled is not a dispatch failure; the hold stays a legitimate "
      "park) — RED under M2 (the 3rd entry settles the park)",
      all("held at approve" in str(x) for x in _res)
      and int(_hm.get("watch", {}).get("strikes", -1)) == 0 and not _we,
      f"res={[str(x)[:28] for x in _res]} strikes={_hm.get('watch', {}).get('strikes')} "
      f"settled_evs={len(_we)}")
_gh = sorted({x["id"] for x in wake_rows(rM2)
              if x.get("event") == "gate.held" and x.get("spool")})
check("M2 seam: announce + three hold entries of one instance = ONE spool entry, "
      "zero runner wakes spent",
      len(_gh) == 1
      and len([p for p in entries() if p.name.endswith("-" + _gh[0] + ".json")]) == 1
      and len(runner_wake.calls) == _w0, f"tids={_gh}")
# B1 (est-sy342.11 item 1, HOLD 7577320839): a plain hold gate parks and the
# runner EXITS with `held at <gate>` — runner_exit.json sits beside a LIVE
# hold, so the fold of THIS entry must carry no staleness mark. RED at
# ba6e2e80: _gate_held_history counted the file alone and worded the live
# hold as run_terminal.
_p0m2 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
_txm2 = spool_wake.calls[-1]["text"] if len(spool_wake.calls) > _p0m2 else None
check("M2 seam: the fold of a hold entry whose runner wrote runner_exit.json "
      "reason 'held at approve' while the gate is still pending carries NO "
      "gate_hold_stale — a 'held at' exit is not terminal under the same law "
      "as wf._terminal_status (RED at ba6e2e80: the fold worded a live hold "
      "run_terminal)",
      _txm2 is not None and "gate_hold_stale" not in _txm2, str(_txm2)[:240])

# 12d/12e. Composition seam M3 + the grouped digest pointer. A busy owner's
# terminal ladder returns "spooled" and must EXEMPT the carried instance: no
# retry_exhausted tombstone (the spool holds the notice; the settle row will
# land under that same tid). Under mutation M3 the ladder closes it anyway —
# the first leg is RED on exactly that row.
rM3, gM3 = mk_run("i9bn0-m3-terminal", OWNER)
door._notice_turn_start(session_id=OWNER)
_w0 = len(runner_wake.calls)
_DE = [{"pruned": ["b"], "decided_by": ["a"]}]
_out = _quiet(wf._notify_terminal, rM3, "run.failed", graph=gM3, dead_end=_DE)
_rows = wake_rows(rM3)
check("M3 seam: busy-owner terminal ladder returns 'spooled', spends no wake, and "
      "exempts the spooled carried tid (no retry_exhausted close) — RED under M3",
      _out == "spooled"
      and not any(x.get("error_class") == "retry_exhausted" for x in _rows)
      and len(runner_wake.calls) == _w0,
      f"out={_out} rows={[(x.get('delivered'), x.get('error_class')) for x in _rows]}")
_ents3 = [json.loads(p.read_text()) for p in entries()]
check("M3 seam: the spooled terminal entry carries the dead_end rows in its text",
      len(_ents3) == 1 and "dead_end" in _ents3[0].get("text", ""),
      json.dumps(_ents3)[:220])
notify_quiet(rM3, "gate.held", key="m3g:hd")           # second notice, same run
_outD = door._notice_tool_result(result="M3D", session_id=OWNER, conversation_id=OWNER)
check("grouped digest line (notices=2 for one run) carries the newest TERMINAL "
      "notice's text — the dead_end pointer survives the grouping (RED on "
      "origin/main: the grouped line drops every per-notice field)",
      isinstance(_outD, str) and "notices=2" in _outD and "latest=" in _outD
      and "dead_end" in _outD, str(_outD)[:300])
check("both grouped entries settled under their own tids (single-registrant: at their own return)",
      len([x for x in wake_rows(rM3) if x.get("delivered") is True]) == 2,
      json.dumps(wake_rows(rM3))[-260:])
door._notice_turn_end(session_id=OWNER, platform="local")


def _wait_until(pred, bound_s, step=0.05):
    """est-sy342.96 item 4: a bounded poll in place of a fixed sleep — True the
    instant pred() holds, False once bound_s has passed. A sleep past a known
    landing costs the file its wall every run and still does not prove the
    landing happened before it woke."""
    end = time.monotonic() + bound_s
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(step)
    return bool(pred())


# 12f. The offer-time fold is hard-bounded. Setup mirrors section 10 (aged
# unclaimed entry + stale marker), but the fold's transport SLEEPS for longer
# than the offer-seam deadline: offer returns inside the bound with the notice
# neither settled nor dropped — at head the claim is HELD IN FLIGHT and the
# landing itself writes the settle row (est-sy342.96 item 1); on the pre-#908
# shape offer blocked the whole attempt and settled inline, and on #908's own
# shape the entry was requeued and re-presented by the next door seam.
class _SlowStub:
    SCHEMA = "stub/v0"

    def __init__(self, secs):
        self.secs, self.calls = secs, []

    def deliver(self, sid, text, tid, home):
        self.calls.append(tid)
        time.sleep(self.secs)
        return {"outcome": "delivered", "status": "queued", "admission_id": "slow"}


door._notice_turn_start(session_id=OWNER)
rSlow, gSlow = mk_run("i9bn0-foldslow", OWNER)
check("12f setup: aged-entry notice spools",
      notify_quiet(rSlow, "node.action_required", key="slow") == "spooled"
      and len(entries()) == 1)
_slow_tid = json.loads(entries()[0].read_text())["tid"]
_slow = _SlowStub(2.0)
sp._NW = _slow
age_entry(entries()[0], sp.BOUNDED_WAIT_S + 5)
marker.write_text(json.dumps({"pid": 999999, "boot": sp._boot_epoch(), "ts": time.time()}))
_prev_deadline = getattr(sp, "OFFER_FOLD_DEADLINE_S", None)
try:
    sp.OFFER_FOLD_DEADLINE_S = 0.5
except Exception:
    pass                                        # origin/main: knob absent
rSlow2, gSlow2 = mk_run("i9bn0-foldslow2", OWNER)
_t0 = time.monotonic()
vSlow = notify_quiet(rSlow2, "run.done", graph=gSlow2)
_elapsed = time.monotonic() - _t0
_held_after = [p.name for sub in ("e", "c") for p in entries(sub=sub)
               if p.name.endswith("-" + _slow_tid + ".json")]
if _prev_deadline is not None:
    sp.OFFER_FOLD_DEADLINE_S = _prev_deadline
sp._NW = spool_wake
check("offer-time fold is bounded: a transport slower than OFFER_FOLD_DEADLINE_S "
      "does not pin offer() (RED on origin/main: offer blocks the whole attempt)",
      _elapsed < 1.5, f"offer wall {_elapsed:.2f}s (bound 0.5s + slack)")
check("the bounded fold neither settles nor drops: the spool still holds the entry "
      "(claimed in flight; requeued pending on the pre-item-1 shape) and the new "
      "notice took today's path (RED on origin/main: it settled inline)",
      len(_held_after) == 1 and vSlow == "delivered"
      and rSlow2.name in runner_wake.calls[-1]["text"],
      f"held={_held_after} verdict={vSlow}")
_landed_itself = _wait_until(lambda: any(x.get("delivered") is True and x.get("id") == _slow_tid
                                         for x in wake_rows(rSlow)), 4.0)
door._notice_turn_start(session_id=OWNER)        # the seam that must find nothing left
check("the bounded fold settles EXACTLY ONCE and BY ITSELF (the settle row is there "
      "before any further seam runs: one delivered row, one POST landing, spool "
      "drained) — RED on origin/main: the landing settles nothing and only a later "
      "door seam presents the notice a second time",
      _landed_itself
      and len([x for x in wake_rows(rSlow)
               if x.get("delivered") is True and x.get("id") == _slow_tid]) == 1
      and len(_slow.calls) == 1 and entries() == [],
      f"settled_by_landing={_landed_itself} "
      f"settled={len([x for x in wake_rows(rSlow) if x.get('delivered') is True])} "
      f"slow_posts={len(_slow.calls)} left={len(entries())}")
marker.unlink(missing_ok=True)
door._notice_turn_end(session_id=OWNER, platform="local")

# 12g. est-sy342.96 item 1 — THE LATE NATIVE ADMISSION (acceptance: a leg where
# the admission lands after the deadline settles exactly once and the notice is
# presented once). This drives the seam the reviewer's probe drove: one aged
# entry forced through sweep_owner with a tightened fold deadline, and a native
# transport that lands after that deadline. est-obiqe: the landing is gated by
# the test's own release (not a sleep), and the fold bound is judged by ORDER —
# the sweep returned while the delivery was still in flight — never by the
# clock. On origin/main _run_off_loop
# DISCARDS the running future, so the landing settles nothing: the entry stays
# pending under e/ and the next seam renders it again — the owner is told twice
# about one admission.
class _LateStub:
    SCHEMA = "stub/v0"

    def __init__(self):
        self.calls = []
        self.entered = threading.Event()   # deliver() is inside the transport
        self.release = threading.Event()   # the test lets the admission land
        self.landed = []                   # set once deliver() has returned

    def deliver(self, sid, text, tid, home):
        self.calls.append(tid)
        self.entered.set()
        self.release.wait(60)              # the late landing waits for the test
        self.landed.append(tid)
        return {"outcome": "delivered", "status": "queued", "admission_id": "late"}


door._notice_turn_start(session_id=OWNER)
rLate, gLate = mk_run("i9bn0-late-admission", OWNER)
check("12g setup: busy-owner notice spools",
      notify_quiet(rLate, "gate.held", key="late:hd") == "spooled" and len(entries()) == 1)
_late_tid = json.loads(entries()[0].read_text())["tid"]
age_entry(entries()[0], sp.ENTRY_MAX_AGE_S + 5)     # past the forced age-out: fold now
_late = _LateStub()                                 # lands only when the test releases it
sp._NW = _late
_sweep_out = {}


def _do_late_sweep():
    sp.sweep_owner(sp._roots_for(rLate)[0], sp._safe(OWNER), fold_deadline=0.5)
    _sweep_out["returned"] = True


_th = threading.Thread(target=_do_late_sweep, daemon=True)
_th.start()
_late.entered.wait(10.0)
_th.join(5.0)
# est-obiqe: the bound is judged by ORDER / WORK DONE, not by the clock. The
# sweep must return its fold while the delivery is still held in flight in the
# transport — not landed yet. On origin/main the sweep blocks on the delivery
# and cannot return until this test releases it; under load the sweep's own
# pre-fold filesystem work made the old wall bound (`sweep < 1.0 s`) charge
# 1.14 s to the fold and turn a green engine red.
_bounded_order = (bool(_sweep_out.get("returned")) and not _th.is_alive()
                  and not _late.landed)
_late.release.set()                                # the admission lands late
_th.join(10.0)
_wait_until(lambda: any(x.get("delivered") is True and x.get("id") == _late_tid
                        for x in wake_rows(rLate)), 4.0)
_late_settled = [x for x in wake_rows(rLate)
                 if x.get("delivered") is True and x.get("id") == _late_tid]
_held_late = [p.name for sub in ("e", "c") for p in entries(sub=sub)
              if p.name.endswith("-" + _late_tid + ".json")]
check("12g: the fold stays bounded AND the late admission settles the entry EXACTLY "
      "ONCE by itself (one delivered row under the spooled tid, nothing left held) — "
      "RED on origin/main: the landing settles nothing, 0 rows, the entry stays pending",
      _bounded_order and len(_late.calls) == 1 and len(_late_settled) == 1
      and not _held_late,
      f"bounded={_bounded_order} sweep_returned={_sweep_out.get('returned')} "
      f"landed_before_return={bool(_late.landed)} posts={len(_late.calls)} "
      f"rows={len(_late_settled)} held={_held_late}")
_ctx_late = door._notice_tool_result(result="AFTER-LATE", session_id=OWNER,
                                     conversation_id=OWNER)      # the NEXT seam
check("12g: the next seam presents the landed notice NO further time (no re-fold, no "
      "re-presentation) — RED on origin/main: the still-pending entry is claimed and "
      "rendered into this turn's digest, so the owner is told twice",
      _ctx_late is None, str(_ctx_late)[:200])
check("12g: one settle row for the tid survives the extra seam (still exactly once) "
      "and the spool holds nothing for it",
      len([x for x in wake_rows(rLate)
           if x.get("delivered") is True and x.get("id") == _late_tid]) == 1
      and not [p for sub in ("e", "c") for p in entries(sub=sub)
               if p.name.endswith("-" + _late_tid + ".json")],
      json.dumps(wake_rows(rLate))[-200:])
sp._NW = spool_wake
door._notice_turn_end(session_id=OWNER, platform="local")

# 12h. est-sy342.96 item 2 — the drain-join bound must COUNT the offer-seam fold.
# Every ladder attempt goes through offer(), and offer's own owner sweep can pay
# OFFER_FOLD_DEADLINE_S on BOTH rungs (the native rung, then the legacy rung)
# before it returns. The bound is attempts x per-attempt ceiling + the in-call
# delay ladder + the render margin, so a bound that omits any term joins short of
# a scan that is legitimately inside a fold, times out fail-open, and forces an
# inline re-send. est-sy342.117 item 5: this leg is a DRIFT PIN, not a restatement
# — it reads every term LIVE (wake_native.DISCOVER_TIMEOUT_S, ADMIT_DEADLINE_S,
# wf.WAKE_NATIVE_ATTEMPTS_DEFAULT, wf.WAKE_NATIVE_RETRY_DELAYS, the spool's
# OFFER_FOLD_DEADLINE_S) and pins EQUALITY with the arithmetic the wf.py comment
# claims, the 5 s render margin included. Widen any knob (or shrink the bound)
# and this leg goes RED until the constant and its comment are re-ruled together.
# No leg drives a real drain join across an in-flight fold (#930 receipt note):
# that stays a live-probe item; this leg is the static half of that promise.
_wn_spec = importlib.util.spec_from_file_location("wn_12h", BUILD / "wake_native.py")
assert _wn_spec is not None and _wn_spec.loader is not None
wn = importlib.util.module_from_spec(_wn_spec)
_wn_spec.loader.exec_module(wn)
_spool_fold = float(getattr(sp, "OFFER_FOLD_DEADLINE_S", 0.0))
_attempts = int(wf.WAKE_NATIVE_ATTEMPTS_DEFAULT)
_per_attempt = wn.DISCOVER_TIMEOUT_S + wn.ADMIT_DEADLINE_S + 2 * _spool_fold
_delay_ladder = sum(wf.WAKE_NATIVE_RETRY_DELAYS)
_render_margin = 5.0                    # the margin the wf.py comment claims
_join_need = _attempts * _per_attempt + _delay_ladder + _render_margin
check("12h: _NOTICE_DRAIN_JOIN_TIMEOUT_S EQUALS the arithmetic its comment claims — "
      "attempts x (live DISCOVER + live ADMIT + 2x the live offer-seam fold budget) + "
      "the full live retry-delay ladder + the 5 s render margin (drift pin: any knob "
      "moves this leg RED until the bound moves with it; RED on origin/main: the "
      "render margin was claimed but never added, and every term was a hardcoded "
      "restatement of the constant it was checking)",
      abs(wf._NOTICE_DRAIN_JOIN_TIMEOUT_S - _join_need) < 1e-9,
      f"bound={wf._NOTICE_DRAIN_JOIN_TIMEOUT_S}s arithmetic={_join_need}s "
      f"(attempts={_attempts} per_attempt={_per_attempt}s ladder={_delay_ladder}s "
      f"fold={_spool_fold}s margin={_render_margin}s)")
check("12h: the crash net stays above one bounded fold's worst-case wall — "
      "CLAIM_STALE_S > DISCOVER + ADMIT + FOLD_WAKE_TIMEOUT_S (a live worker must "
      "never be requeued out from under its landing; est-sy342.117 item 6 pins the "
      "margin the sweep_owner docstring claims, read live)",
      sp.CLAIM_STALE_S > wn.DISCOVER_TIMEOUT_S + wn.ADMIT_DEADLINE_S
      + sp.FOLD_WAKE_TIMEOUT_S,
      f"CLAIM_STALE_S={sp.CLAIM_STALE_S} worst_wall="
      f"{wn.DISCOVER_TIMEOUT_S + wn.ADMIT_DEADLINE_S + sp.FOLD_WAKE_TIMEOUT_S}s")

# 12i. est-sy342.96 item 3 / #893 FU5 — a partial `enabled_hooks` allow-list must
# not keep the notice STAMPER without a DRAIN. pre_llm_call alone stamps the owner
# busy and nothing in that process ever reads the spool back, so every notice
# behind that marker waits the full MARKER_TTL_S (FU1's stranding, widened by
# config). The rule narrows the surface and never widens it.
_prev_d_i = getattr(door._common, "_OWNER_SETTING_READER", None)


def _mk_hooks_reader(value):
    def _reader(k):
        return value if k == "enabled_hooks" else None
    return _reader


try:
    door._common.set_owner_setting_reader(_mk_hooks_reader(["pre_llm_call"]))
    check("12i FU5: an allow-list keeping the stamper but no drain hook drops the "
          "stamper (a busy marker nobody drains strands the spool) — RED on "
          "origin/main: pre_llm_call registers alone",
          door._hook_allowlist() == [], json.dumps(door._hook_allowlist()))
    door._common.set_owner_setting_reader(
        _mk_hooks_reader(["pre_llm_call", "post_llm_call"]))
    check("12i FU5: the stamper plus a drain still registers both (the narrowing is "
          "per-unit, never a new blanket)",
          sorted(door._hook_allowlist()) == ["post_llm_call", "pre_llm_call"],
          json.dumps(door._hook_allowlist()))
    door._common.set_owner_setting_reader(
        _mk_hooks_reader(["pre_llm_call", "transform_tool_result"]))
    check("12i FU5: the mid-turn digest counts as a drain (the shipped-subset pin in "
          "test_sprint101_D-surface keeps its meaning: transform_tool_result alone "
          "still registers)",
          sorted(door._hook_allowlist()) == ["pre_llm_call", "transform_tool_result"],
          json.dumps(door._hook_allowlist()))
finally:
    door._common.set_owner_setting_reader(_prev_d_i)

# ---- 13. est-sy342.117 (#930 follow-ups): platform precedence, re-offer -----
# ----      settle, scanned-root writes, live drain-join arithmetic -----------

# 13a. #893 FU8 — turn_end PLATFORM precedence. The post_llm_call wire carries
# the HOOK's agent.platform; the spool entry carries the platform the RUNNER
# stamped from run.json. The shipped intent (notice_spool.turn_end's docstring):
# a non-empty hook platform WINS; an empty one ("None as ''" on the wire) must
# not outvote the runner's stamp. Where the two differ the fold legitimately
# takes a different transport rung than the runner would — this leg pins which
# rung, so a silent precedence flip in either direction goes RED here.
_RP_JSON = json.dumps({"owner": {"session_id": OWNER, "platform": "local"}})
rP8 = RUNS / "i9bn0-fu8-platform"
(rP8 / "nodes").mkdir(parents=True)
(rP8 / "gates").mkdir()
(rP8 / "graph.json").write_text(json.dumps({"name": rP8.name, "nodes": []}))
(rP8 / "run.json").write_text(_RP_JSON)      # the RUNNER stamped local
(rP8 / "wake_protocol").write_text("runner-authored/v1")
door._notice_turn_start(session_id=OWNER)
check("13a setup: local-stamped notice spools under a busy owner",
      notify_quiet(rP8, "run.failed", key="fu8") == "spooled" and len(entries()) == 1)
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="cli")   # the HOOK's platform
check("13a FU8: a non-empty hook platform OUTVOTES the runner's stamp — the fold ran "
      "the 'cli' rung (no native POST spent; the legacy lane has no endpoint here, so "
      "the entry came back pending UNSETTLED, which is exactly the different rung the "
      "runner would not have taken)",
      len(spool_wake.calls) == _p0 and len(entries()) == 1
      and not any(x.get("delivered") is True for x in wake_rows(rP8)),
      f"posts={len(spool_wake.calls) - _p0} pending={len(entries())}")
door._notice_turn_end(session_id=OWNER, platform="")      # wire sends None as ""
check("13a FU8: an EMPTY hook platform falls back to the runner's stamp — the fold "
      "took the native lane (one stub POST, one spool:fold settle row)",
      len(spool_wake.calls) == _p0 + 1
      and sum(1 for x in wake_rows(rP8)
              if x.get("delivered") is True and x.get("spool") == "fold") == 1
      and entries() == [],
      f"posts={len(spool_wake.calls) - _p0} rows={json.dumps(wake_rows(rP8))[-200:]}")

# 13b. est-sy342.117 item 2 (#893 FU3 bullet 2) — THE SWALLOWED DIGEST, per
# the r943-refix HOLD (comment 7571632201, shape b), REWRITTEN per
# est-sy342.132 FU-2 (review MERGE 7573477625): the old leg patched
# `_competitor_present` to a constant and re-implemented core's
# first-string-wins picking in-test (`_core_place_13`), and its one-shot
# `_digest_offers` window patch was inert (mutation MG survived 100/0). This
# version seeds core's REAL plugin-manager registrant list and drives every
# boundary through tools.calls._apply_transform_tool_result_hook — the picking
# itself — with NO patching: the door callback IS the real registrant
# (door._notice_tool_result), bound as ours through the production seam
# (`register()`'s bind_own_registrant call site, invoked directly here). The
# shapes are the review's probes:
# single / comp_first / comp_after. FU-3: the re-offer keys on registrant
# ORDER — a callback ordered AFTER ours can never swallow our placement, so
# the after-ordered shape presents exactly once (the presence rule `len >= 2`
# re-offered there and presented each digest twice: probe comp_after, one
# presentation on main, two at #943's head). FU-1: the fail-toward arm (an
# unreadable registrant set) is pinned directly — the old battery never
# reached the except arm (the zero case passes through the len arithmetic), so
# the `except: return True` mutation MG survived the whole battery
# (the fail-toward-registrant case).
door._notice_turn_start(session_id=OWNER)
_ns13 = door._notice_spool
_bind13 = getattr(_ns13, "bind_own_registrant", None)   # absent at origin/main:
# the reader keeps its presence rule there, so the FU-3 legs go RED as ordinary
# check failures at leg level instead of crashing the file.
import inspect as _insp13
import hermes_cli.plugins as _hp13
from tools.calls import _apply_transform_tool_result_hook as _apply13
from tools.calls import CallIds as _CallIds13

_mgr13 = _hp13.get_plugin_manager()
_prev_hooks_13 = {k: list(v) for k, v in _mgr13._hooks.items()}
_prev_disc_13 = getattr(_mgr13, "_discovered", False)
_mgr13._discovered = True                      # no discovery: the registry = the seed
_ci_params_13 = list(_insp13.signature(_CallIds13).parameters)


def _mk_ids_13():
    kw = {p: OWNER for p in _ci_params_13 if p in ("session_id", "conversation_id")}
    try:
        return _CallIds13(**kw)
    except TypeError:
        return _CallIds13(**{k: v for k, v in kw.items() if k == "session_id"})


_COMP13 = {"say": True}


def _competitor_13(result=None, **_kw):          # the security-guidance shape
    return (result + "\n\n[competitor: flagged write pattern]") if _COMP13["say"] else None


def _seed13(*callbacks):
    _mgr13._hooks["transform_tool_result"] = list(callbacks)


def _boundary13(tag):                            # one boundary through core's seam
    return _apply13("terminal", {"command": "true"}, "RESULT-" + tag, 1, _mk_ids_13())


def _shown13(r, s):
    return isinstance(s, str) and r.name in s


if _bind13 is not None:
    _bind13(door._notice_tool_result)            # register()'s own seam, called directly
_seed13(door._notice_tool_result)
_solo13 = _ns13._competitor_present()
_seed13(_competitor_13, door._notice_tool_result)
_first13 = _ns13._competitor_present()
_seed13(door._notice_tool_result, _competitor_13)
_after13 = _ns13._competitor_present()
_seed13()
_zero13 = _ns13._competitor_present()
check("13b: the re-offer read is LIVE at the boundary and keyed on ORDER — ours ALONE "
      "settles at return; a registrant BEFORE ours re-offers; a registrant AFTER ours "
      "settles at return (it can never swallow our placement — RED on origin/main's "
      "presence rule, which answers True for the after-ordered shape); an empty set fails "
      "toward settle-at-return. Watching the answer follow a re-seed is the "
      "never-cached-at-import proof",
      _solo13 is False and _first13 is True and _after13 is False and _zero13 is False,
      f"solo={_solo13} first={_first13} after={_after13} zero={_zero13}")

# FU-1 (est-sy342.132): the UNREADABLE arm must fail toward settle-at-return,
# never toward the duplicate-prone re-offer. Seed a shape that would answer
# True if the set were readable, then break the accessor two ways.
_ACC13 = _hp13.iter_hook_callbacks


def _boom13(_name):
    raise RuntimeError("registry read fault")


_seed13(_competitor_13, door._notice_tool_result)
_hp13.iter_hook_callbacks = _boom13
_raises13 = _ns13._competitor_present()
del _hp13.iter_hook_callbacks                    # a floor core WITHOUT the accessor
_missing13 = _ns13._competitor_present()
_hp13.iter_hook_callbacks = _ACC13
check("13b FU-1: an accessor that RAISES and a core that LACKS the accessor both fail "
      "toward settle-at-return (RED under the review's mutation MG 'except: return True': "
      "the digest re-offers and its settle moves a seam later)",
      _raises13 is False and _missing13 is False,
      f"raises={_raises13} missing={_missing13}")

# FU-a (est-sy342.144): the not-in-snapshot arm on a NON-EMPTY readable set.
# The HOLD (7577320839) measured MN ('that arm answers presence') as surviving
# the file; on fresh origin/main the rewritten zero case already reddens MN
# (empty set + bound own walks the arm). What the zero case CANNOT separate is
# the arm from the fallback arithmetic — `len(snapshot) >= 2` also answers
# False on an empty set. This seeds the force-reload-midpoint face the
# docstring names (own absent, two other registrants present): the arm answers
# False, the len-based sibling answers True, so MN dies here on BOTH shapes.
_stub_a18b = lambda result=None, **_kw: None       # a second, silent registrant
_seed13(_competitor_13, _stub_a18b)                 # NON-EMPTY, ours ABSENT
_absent18b = _ns13._competitor_present()
_seed13(_competitor_13, door._notice_tool_result)   # restore the comp-first shape
check("13b FU-a: our bound callback absent from a NON-EMPTY readable set answers False — "
      "the force-reload-midpoint face; RED under mutation MN (arm answers presence) AND "
      "under the fallback-arithmetic sibling that re-adopts len >= 2, which the empty-seed "
      "zero case cannot tell apart",
      _absent18b is False, f"absent={_absent18b}")

rS8 = mk_run("i9bn0-swallowed", OWNER)[0]
check("13b setup: notice spools", notify_quiet(rS8, "run.failed", key="sw") == "spooled")
_COMP13["say"] = True
_seed13(_competitor_13, door._notice_tool_result)         # competitor ordered FIRST
_p1 = _boundary13("S1")
check("13b: boundary-1 at core's REAL seam places the first-ordered competitor's string — "
      "our digest is swallowed — and NOTHING settles (RED under a settle-at-return-always "
      "cure: a delivered:true row while the placed string carries no digest line)",
      isinstance(_p1, str) and "[competitor" in _p1 and not _shown13(rS8, _p1)
      and not any(x.get("delivered") is True for x in wake_rows(rS8)),
      json.dumps(wake_rows(rS8))[-160:])
_COMP13["say"] = False
_p2 = _boundary13("S2")
check("13b: the next boundary RE-OFFERS the swallowed digest before settling it — placed-2 "
      "carries the digest and it settles exactly once (RED under a settle-at-return-always "
      "cure: boundary-2 is byte-identical None, the notice is gone unheard)",
      _shown13(rS8, _p2) and len([x for x in wake_rows(rS8) if x.get("delivered") is True
                                  and x.get("spool") == "digest"]) == 1,
      str(_p2)[:160])
_COMP13["say"] = True
_p3 = _boundary13("S3")
_d3 = door._notice_tool_result(result="S3", session_id=OWNER, conversation_id=OWNER)
check("13b: after settling, a further boundary carries no digest inline (one settle row, "
      "no duplicate — RED under a re-offer-always cure). FU-b (est-sy342.144): the direct "
      "None read is the load-bearing conjunct — with the competitor ordered first and "
      "speaking, the placed string is the competitor's whatever ours returns, so the "
      "not-shown conjunct alone cannot see an UNSETTLED inline re-presentation",
      _d3 is None
      and not _shown13(rS8, _p3)
      and sum(1 for x in wake_rows(rS8) if x.get("delivered") is True) == 1,
      str(_d3)[:160])
# The turn-end leg: a claim a competing boundary left offered must ride the
# coalesced fold WAKE (a POST placement cannot be outvoted) instead of dying as
# an offered claim.
rS9 = mk_run("i9bn0-swallowed2", OWNER)[0]
check("13b setup: a second notice spools",
      notify_quiet(rS9, "run.failed", key="sw2") == "spooled")
_COMP13["say"] = True
_seed13(_competitor_13, door._notice_tool_result)
_o1b = _boundary13("S4")
check("13b: boundary-4 offers under the competitor and settles nothing (offered claim held)",
      not _shown13(rS9, _o1b)                              # the competitor's string is placed
      and not any(x.get("delivered") is True for x in wake_rows(rS9)),
      json.dumps(wake_rows(rS9))[-160:])
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
check("13b: the turn-end fold WAKE re-presents the offered digest (a POST placement cannot "
      "be outvoted) and settles it once — RED under a settle-at-return-always cure: the "
      "entry settled at boundary-4, so the fold is empty and the notice is gone unheard",
      len(spool_wake.calls) == _p0 + 1 and rS9.name in spool_wake.calls[-1]["text"]
      and sum(1 for x in wake_rows(rS9) if x.get("delivered") is True) == 1
      and any(x.get("delivered") is True and x.get("spool") == "fold" for x in wake_rows(rS9))
      and entries() == [] and entries(sub="c") == [],
      f"posts={len(spool_wake.calls) - _p0} rows={json.dumps(wake_rows(rS9))[-200:]}")
# FU-3 pinned shape (probe comp_after): the competitor ordered AFTER ours
# cannot swallow — exactly ONE presentation at the boundary that earned it, no
# re-offer, no fold share. RED on origin/main: the presence rule answered
# True, the claim was never settled at return, and the digest presented TWICE
# (boundaries A1 and A2).
door._notice_turn_start(session_id=OWNER)                  # busy again (turn_end cleared)
rAft = mk_run("i9bn0-comp-after", OWNER)[0]
check("13b setup: a third notice spools",
      notify_quiet(rAft, "run.failed", key="sw3") == "spooled")
_COMP13["say"] = True
_seed13(door._notice_tool_result, _competitor_13)          # ordered AFTER ours
_q1 = _boundary13("A1")
_q2 = _boundary13("A2")
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
_posts13 = len(spool_wake.calls) - _p0
check("13b FU-3: with the competitor ordered AFTER ours the digest presents exactly ONCE — "
      "placed at boundary A1 and settled at its return; A2 carries no digest and the fold "
      "adds no POST (probe comp_after: 1 presentation on main, 2 at #943's head; RED on "
      "origin/main's presence rule: the claim stayed offered and A2 re-presented it)",
      _shown13(rAft, _q1) and not _shown13(rAft, _q2) and _posts13 == 0
      and sum(1 for x in wake_rows(rAft) if x.get("delivered") is True) == 1,
      f"a1={_shown13(rAft, _q1)} a2={_shown13(rAft, _q2)} posts={_posts13}")
_mgr13._hooks.clear()
_mgr13._hooks.update(_prev_hooks_13)
_mgr13._discovered = _prev_disc_13
if _bind13 is not None:
    _bind13(None)              # later sections run the unbound presence fallback

# 13c. est-sy342.117 item 3 (#893 FU2) — SECOND SPOOL ROOT. offer() led with
# run.parent/.notice-spool; the door's hooks scan only the resolved runs root
# and the launch root. A run dir OUTSIDE both (a relocated/re-driven run —
# est-sy342.132 FU-A: the runner fixes its env at launch, so this is
# relocation, not a `WF_RUNS_ROOT` edit after it) got entries the door never
# digested. The cure: the spool writes only under a scanned root. This drives
# the REAL notify seam with an out-of-root run dir.
ELSE = HOME / "elsewhere"
rX = ELSE / "i9bn0-outruns"
(rX / "nodes").mkdir(parents=True)
(rX / "gates").mkdir()
(rX / "graph.json").write_text(json.dumps({"name": rX.name, "nodes": []}))
(rX / "run.json").write_text(json.dumps({"owner": {"session_id": OWNER}}))
(rX / "wake_protocol").write_text("runner-authored/v1")
door._notice_turn_start(session_id=OWNER)
_vX = notify_quiet(rX, "run.failed", key="x3")
check("13c FU2: an out-of-root notice spools UNDER A SCANNED ROOT — no spool dir is "
      "created beside the run, the entry lands under the runs root the door reads "
      "(RED on origin/main: entries/<...>/elsewhere/.notice-spool holds it)",
      _vX == "spooled" and len(entries()) == 1 and not (ELSE / ".notice-spool").exists(),
      f"verdict={_vX} spool={len(entries())} beside={list(ELSE.glob('.notice-spool*'))}")
_outX = door._notice_tool_result(result="X1", session_id=OWNER, conversation_id=OWNER)
check("13c: the door DIGESTS the out-of-root notice (RED on origin/main: the door "
      "scans roots only, so it returns None and the notice waits on FU1's strand)",
      isinstance(_outX, str) and rX.name in _outX, str(_outX)[:160])
door._notice_tool_result(result="X2", session_id=OWNER, conversation_id=OWNER)   # re-offer settles
check("13c: the settle row lands in the run's OWN dir wherever it lives, exactly once",
      sum(1 for x in wake_rows(rX) if x.get("delivered") is True) == 1
      and (ELSE / ".notice-spool").is_dir() is False,
      json.dumps(wake_rows(rX))[-160:])
door._notice_turn_end(session_id=OWNER, platform="local")

# ---- 15. est-sy342.11 item 1 residual — FOLD-TIME staleness re-check -------
# A gate.held notice is a fact at OFFER time. Spooled behind a busy owner's
# turn it can reach the fold AFTER its gate released or its run went terminal,
# and origin/main delivers it worded as a live hold (the #890 drop sits at the
# RUNNER's notify render point; it never sees an already-spooled entry). The
# cure re-reads the run's own record at the spool CLAIM seam: an efp-valid
# answer -> delivered marked superseded with the release time; a committed
# terminal verdict -> marked run_terminal with the close time; live or
# unprovable -> unchanged (fail open, the render point's own law).
GATE15 = {"id": "remit", "type": "gate", "question": "Ship the cut?",
          "options": ["ship", "hold"]}
BYID15 = {"remit": GATE15}
EFP15 = wf.efp(BYID15, GATE15)
REL_AT15 = "2026-12-09T20:11:12+00:00"
EXIT_AT15 = "2026-12-09T20:14:03+00:00"


def mk_gate_run(name):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": [GATE15]}))
    (r / "run.json").write_text(json.dumps({"owner": {"session_id": OWNER}}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    (r / "gates" / "remit.held.json").write_text(json.dumps(
        {"since": time.time() - 30, "_def": EFP15,
         "fp_rule_version": wf.FP_RULE_VERSION}))
    return r


door._notice_turn_start(session_id=OWNER)                 # owner mid-turn
rSt15 = mk_gate_run("i9bn0-fold-stale")
check("15 setup: a LIVE gate.held spools under the busy owner (no answer, no close at offer time)",
      notify_quiet(rSt15, "gate.held", key="remit:h1", node="remit") == "spooled"
      and len(entries()) == 1 and entries(sub="c") == [])
(rSt15 / "gates" / "remit.json").write_text(json.dumps(
    {"answer": "ship", "_def": EFP15, "fp_rule_version": wf.FP_RULE_VERSION,
     "at": REL_AT15}))                                    # released mid-turn
_d15 = door._notice_tool_result(result="F1", session_id=OWNER, conversation_id=OWNER)
check("15: the released hold reaches the fold marked SUPERSEDED with the release time, not worded as a live hold (RED on origin/main: the digest carries the live-hold wording with no supersession)",
      isinstance(_d15, str) and rSt15.name in _d15
      and f"gate_hold_stale=superseded_at_{REL_AT15}" in _d15,
      str(_d15)[:240])
check("15: the settle row mirrors the marked text — the ledger tells the owner what was actually said (RED on origin/main: the row words it live)",
      any(x.get("delivered") is True and "gate_hold_stale=superseded_at_" in str(x.get("text"))
          for x in wake_rows(rSt15)),
      json.dumps(wake_rows(rSt15))[-160:])
rTm15 = mk_gate_run("i9bn0-fold-terminal")
check("15 setup: a second live gate.held spools",
      notify_quiet(rTm15, "gate.held", key="remit:h1", node="remit") == "spooled")
(rTm15 / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in (
    {"event": "run.started", "ts": "2026-12-09T20:01:00+00:00"},
    {"event": "run.done", "ts": EXIT_AT15})))
(rTm15 / "runner_exit.json").write_text(json.dumps(
    {"reason": "done", "at": EXIT_AT15}))                 # the durable close stamp
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")  # the fold goes as a WAKE
check("15: the terminal face reaches the owner's fold WAKE marked RUN_TERMINAL with the close time (RED on origin/main: the POST reads as a live hold of a dead run)",
      len(spool_wake.calls) == _p0 + 1
      and f"gate_hold_stale=run_terminal_at_{EXIT_AT15}" in spool_wake.calls[-1]["text"]
      and any(x.get("delivered") is True and x.get("spool") == "fold"
              and "gate_hold_stale=run_terminal_at_" in str(x.get("text"))
              for x in wake_rows(rTm15)),
      f"posts={len(spool_wake.calls) - _p0} last={spool_wake.calls[-1]['text'][:160] if len(spool_wake.calls) > _p0 else None}")
# The live control: an ALWAYS-mark reversal (fabricated supersession) dies here.
door._notice_turn_start(session_id=OWNER)
rLv15 = mk_gate_run("i9bn0-fold-live")
check("15 setup: a third gate.held spools",
      notify_quiet(rLv15, "gate.held", key="remit:h1", node="remit") == "spooled")
_d15b = door._notice_tool_result(result="F2", session_id=OWNER, conversation_id=OWNER)
check("15: a gate.held whose hold is STILL live at the fold keeps its live wording unchanged (RED under an always-mark reversal: a fabricated supersession on a live hold; an unreadable store passes the same way)",
      isinstance(_d15b, str) and rLv15.name in _d15b
      and "gate_hold_stale" not in _d15b, str(_d15b)[:240])
door._notice_turn_end(session_id=OWNER, platform="local")

# ---- 15b. est-sy342.144 FU-f — the faces ONLY the exit-reason helper can
# name. Leg 15's terminal face seeds runner_exit.json `reason: done` BESIDE a
# run.done events line, so mutant MX (_exit_reason_terminal never terminal)
# leaves the file green: the events tail names that face either way (MERGE
# 7577811739, faces F2/F3). The faces here carry no
# run.done/run.failed/run.partial line at all — `run.stopped` is in neither
# tail list, and the crashed face has no events tail — so only the helper can
# mark them, and MX goes RED on both.
ST_AT15B = "2026-12-09T20:31:07+00:00"
CR_AT15B = "2026-12-09T20:33:44+00:00"
door._notice_turn_start(session_id=OWNER)
rSt15b = mk_gate_run("i9bn0-fold-stopped")
check("15b setup: a live gate.held spools",
      notify_quiet(rSt15b, "gate.held", key="remit:h1", node="remit") == "spooled")
(rSt15b / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in (
    {"event": "run.started", "ts": "2026-12-09T20:28:00+00:00"},
    {"event": "run.stopped", "ts": ST_AT15B})))            # NO run.* verdict line
(rSt15b / "runner_exit.json").write_text(json.dumps(
    {"reason": "stopped", "at": ST_AT15B}))
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
check("15b FU-f: a `reason: stopped` exit beside a tail ending run.stopped folds marked "
      "RUN_TERMINAL with the close time (RED under MX: the tail names neither verdict "
      "nor life — only _exit_reason_terminal can mark this face)",
      len(spool_wake.calls) == _p0 + 1
      and f"gate_hold_stale=run_terminal_at_{ST_AT15B}" in spool_wake.calls[-1]["text"]
      and any(x.get("delivered") is True and x.get("spool") == "fold"
              and f"gate_hold_stale=run_terminal_at_{ST_AT15B}" in str(x.get("text"))
              for x in wake_rows(rSt15b)),
      f"posts={len(spool_wake.calls) - _p0} last={spool_wake.calls[-1]['text'][:160] if len(spool_wake.calls) > _p0 else None}")
door._notice_turn_start(session_id=OWNER)
rCr15b = mk_gate_run("i9bn0-fold-crashed")
check("15b setup: a second live gate.held spools",
      notify_quiet(rCr15b, "gate.held", key="remit:h1", node="remit") == "spooled")
(rCr15b / "runner_exit.json").write_text(json.dumps(
    {"reason": "crashed: graph invalid", "at": CR_AT15B}))  # NO events.jsonl at all
_p0 = len(spool_wake.calls)
door._notice_turn_end(session_id=OWNER, platform="local")
check("15b FU-f: a `crashed: ...` exit with no run.* verdict line in the tail folds "
      "marked RUN_TERMINAL with the close time (RED under MX: with an empty tail the "
      "helper is the ONLY fact that can name this face)",
      len(spool_wake.calls) == _p0 + 1
      and f"gate_hold_stale=run_terminal_at_{CR_AT15B}" in spool_wake.calls[-1]["text"]
      and any(x.get("delivered") is True and x.get("spool") == "fold"
              and f"gate_hold_stale=run_terminal_at_{CR_AT15B}" in str(x.get("text"))
              for x in wake_rows(rCr15b)),
      f"posts={len(spool_wake.calls) - _p0} last={spool_wake.calls[-1]['text'][:160] if len(spool_wake.calls) > _p0 else None}")

# ---- 16. est-sy342.11 item 1 (B2, HOLD 7577320839) — the RE-OFFER seam ----
# Leg 15 pins the claim seam (mutation MC turns those assertions red); the
# re-offer seam was unpinned: MR (delete the `_fold_stale_mark(e)` call in
# `_digest_offers`) left the whole file green. This drives the swallowed
# shape: a competitor-first boundary offers a LIVE gate.held and swallows the
# digest, the gate releases mid-turn, and the NEXT boundary re-offers — the
# re-offer must carry superseded_at_<release at>. RED under MR: the re-offer
# words the released hold live.
REL16 = "2026-12-09T21:02:44+00:00"
r16 = mk_gate_run("i9bn0-reoffer-stale")
door._notice_turn_start(session_id=OWNER)                 # busy again
check("16 setup: a live gate.held spools",
      notify_quiet(r16, "gate.held", key="remit:h1", node="remit") == "spooled")
_COMP13["say"] = True
_seed13(_competitor_13, door._notice_tool_result)         # competitor FIRST
_o16a = _boundary13("R1")
check("16: boundary-1 offers the live hold and the competitor swallows it (nothing settles)",
      isinstance(_o16a, str) and "[competitor" in _o16a and not _shown13(r16, _o16a)
      and not any(x.get("delivered") is True for x in wake_rows(r16)),
      json.dumps(wake_rows(r16))[-160:])
(r16 / "gates" / "remit.json").write_text(json.dumps(
    {"answer": "ship", "_def": EFP15, "fp_rule_version": wf.FP_RULE_VERSION,
     "at": REL16}))                                        # released mid-turn
_COMP13["say"] = False
_o16b = _boundary13("R2")
check("16: the release lands BETWEEN the seams — the re-offer at boundary-2 carries "
      "superseded_at_<release at> in the placed digest and in the settle row, and "
      "settles exactly once (RED under MR: the re-check is gone at the re-offer "
      "seam and the re-offer words the released hold live)",
      _shown13(r16, _o16b)
      and f"gate_hold_stale=superseded_at_{REL16}" in _o16b
      and sum(1 for x in wake_rows(r16) if x.get("delivered") is True) == 1
      and any(x.get("delivered") is True
              and f"gate_hold_stale=superseded_at_{REL16}" in str(x.get("text"))
              for x in wake_rows(r16)),
      str(_o16b)[:240])
_COMP13["say"] = True
_seed13()
door._notice_turn_end(session_id=OWNER, platform="local")

# ---- 17. est-sy342.132 FU-3 production wiring (B3, HOLD 7577320839) --------
# 13b binds through the seam called DIRECTLY (`bind_own_registrant(...)`), so
# the register-loop call site itself was unpinned: MB (that call replaced by
# `pass`) left the file green and production fell back to main's presence
# rule — comp_after presents twice again. This drives door.register(ctx) with
# a stub ctx (the test_sprint101_D-surface.py / test_card_backend_080.py
# harness shape) and asserts the spool's bound registrant IS the callable
# handed to ctx.register_hook("transform_tool_result", ...). RED under MB.
class _Ctx17:
    def __init__(self):
        self.hooks = {}

    def register_skill(self, *a, **k): pass
    def register_tool(self, *a, **k): pass
    def register_command(self, *a, **k): pass
    def register_hook(self, name, fn): self.hooks[name] = fn


_c17 = _Ctx17()
_prev_ctx17 = getattr(door, "_CTX", None)
_prev_own17 = _ns13._OWN_REGISTRANT
_ns13._OWN_REGISTRANT = None                        # unbound = MB's observable
try:
    door.register(_c17)
finally:
    _own17 = _ns13._OWN_REGISTRANT
    _ns13._OWN_REGISTRANT = _prev_own17
    door._CTX = _prev_ctx17
check("17 FU-3 (B3): register(ctx) hands the spool the EXACT callback it placed on core's "
      "transform_tool_result hook — the production bind, not only the direct seam "
      "(RED under MB: bind_own_registrant(_fn) replaced by pass keeps the spool unbound)",
      _own17 is _c17.hooks.get("transform_tool_result") is door._notice_tool_result,
      f"bound={_own17 is not None} placed={_c17.hooks.get('transform_tool_result') is not None}")

# ---- 18. est-sy342.144 FU-g + T09 w1-12 — terminal-reason LOCKSTEP, now by
# CONSTRUCTION. The pre-T09 shape was a mirror: `notice_spool._exit_reason_terminal`
# re-typed the prose list `wf._terminal_status` held, kept in step by a comment
# only (MERGE 7577811739 measured the drift risk). T09 folds both onto the ONE
# vocabulary (`wfcommon.verdict_outcome`), so this leg now demands what the fix
# buys: neither helper carries a prose predicate set of its own (a re-learned
# reason reds: that IS the second decoder coming back), both are projections of
# the one classifier, and they classify every write_runner_exit literal reason
# plus the closed-set probes identically.
import ast as _ast18


def _pred_consts18(fn):
    out = set()
    for c in _ast18.walk(fn):
        if isinstance(c, _ast18.Compare):
            for comp in c.comparators:
                if isinstance(comp, _ast18.Constant) and isinstance(comp.value, str):
                    out.add(comp.value)
                elif isinstance(comp, _ast18.Tuple):
                    out.update(e.value for e in comp.elts
                               if isinstance(e, _ast18.Constant) and isinstance(e.value, str))
        elif (isinstance(c, _ast18.Call) and isinstance(c.func, _ast18.Attribute)
                and c.func.attr in ("startswith", "endswith")):
            out.update(a.value for a in c.args
                       if isinstance(a, _ast18.Constant) and isinstance(a.value, str))
    return out


def _fn18(tree, name):
    return next((n for n in _ast18.walk(tree)
                 if isinstance(n, _ast18.FunctionDef) and n.name == name), None)


def _uses18(fn, name):
    return any((isinstance(c, _ast18.Name) and c.id == name)
               or (isinstance(c, _ast18.Attribute) and c.attr == name)
               for c in _ast18.walk(fn))


_tree_wf18 = _ast18.parse((BUILD / "wf.py").read_text())
_tree_sp18 = _ast18.parse((BUILD / "notice_spool.py").read_text())
_tree_cm18 = _ast18.parse((BUILD / "wfcommon.py").read_text())
_fn_ts18 = _fn18(_tree_wf18, "_terminal_status")
_fn_er18 = _fn18(_tree_sp18, "_exit_reason_terminal")
_fn_vo18 = _fn18(_tree_cm18, "verdict_outcome")
_pred_wf18 = _pred_consts18(_fn_ts18) if _fn_ts18 else {"<missing>"}
_pred_sp18 = _pred_consts18(_fn_er18) if _fn_er18 else {"<missing>"}
_lit18 = set()
for _n18 in _ast18.walk(_tree_wf18):
    if (isinstance(_n18, _ast18.Call) and isinstance(_n18.func, _ast18.Name)
            and _n18.func.id == "write_runner_exit" and len(_n18.args) >= 2):
        _a18 = _n18.args[1]
        if isinstance(_a18, _ast18.Constant) and isinstance(_a18.value, str):
            _lit18.add(_a18.value)
        elif isinstance(_a18, _ast18.JoinedStr):
            _head18 = "".join(v.value for v in _a18.values
                              if isinstance(v, _ast18.Constant) and isinstance(v.value, str))
            if _head18:
                _lit18.add(_head18)
_probe18 = _lit18 | {"done", "stopped", "crashed: boom", "blocked by failed n1",
                     "aborted by stop", "graph stuck", "held at remit",
                     "blocked: plugin version handshake", "interrupted: runner killed",
                     "blocked by skip_unvalidated: a", "budget_exhausted"}
_parity18 = all((wf._terminal_status(_r) is not None)
                == door._notice_spool._exit_reason_terminal(_r) for _r in _probe18)
# Did the tables MOVE, not just agree? A heterogeneous probe must split both ways.
_split18 = (any(wf._terminal_status(_r) is not None for _r in _probe18)
            and any(wf._terminal_status(_r) is None for _r in _probe18))
_VO18 = set(door._common.VERDICT_OUTCOMES)
check("18 FU-g (T09): both helpers are PROJECTIONS of the ONE vocabulary — the only predicate "
      "constants either carries are OUTCOME words from wfcommon.VERDICT_OUTCOMES, never a prose "
      "reason of its own (RED when either re-learns one, e.g. a 'crashed:' prefix: that is the "
      "second decoder returning), they classify every write_runner_exit literal reason plus the "
      "closed-set probes identically, and the probe splits both ways",
      _fn_ts18 is not None and _fn_er18 is not None and _fn_vo18 is not None
      and bool(_pred_wf18) and _pred_wf18 == _pred_sp18 and _pred_wf18 <= _VO18
      and _uses18(_fn_ts18, "verdict_outcome") and _uses18(_fn_er18, "verdict_outcome")
      and _parity18 and _split18 and len(_lit18) >= 4,
      f"wf={sorted(_pred_wf18)} spool={sorted(_pred_sp18)} outcomes={sorted(_VO18)} "
      f"parity={_parity18} split={_split18} lits={sorted(_lit18)}")

print("ALL PASS" if ok else "FAILURES PRESENT")

# Script mode keeps its exact contract. Under `python3 -m unittest <this
# module>` (the T09 acceptance line runs three modules in one invocation) an
# import must NOT sys.exit — that aborted the whole run before any other
# module's tests executed — so the legs' verdict becomes an assertable case
# instead, and the run's exit code still reflects them.
if __name__ == "__main__":
    sys.exit(0 if ok else 1)

import unittest as _unittest19


class BatchLegs(_unittest19.TestCase):
    def test_every_leg_passed(self):
        self.assertTrue(ok, "one or more batch legs printed FAIL (see the log above)")