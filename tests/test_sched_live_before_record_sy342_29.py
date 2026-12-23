#!/usr/bin/env python3
"""est-sy342.29: the scheduler pass must sample liveness BEFORE reading records.

The continuous scheduler pass (wf.py `_sched_tick`) built `states` by reading
every node's committed record and only THEN read the live-lane ledger
`_live_ids` — while a lane's worker thread (`_drive`) commits its record and
pops its live-id in `finally` AFTER that. A lane that committed and retired
between those two reads looked 'never ran and is not live' and the ready
filter launched the node a SECOND time. Root cause of the
tests/test_rework_bounded_790.py / test_rework_loop_459 leg-5 CI flake and of
must_fix (b) in the reviewer HOLD on PR #808.

The fix is the READ-ORDER LAW (stated once in the states loop): sample
liveness FIRST, read the record SECOND. Not-live at the sample makes the
record read after it FINAL. Live at the sample puts the id in `_was_live` for
the whole pass: its provisional record is pinned to 'running', the launch
filter never re-launches that id this pass, a retirement observed under an
unsettled read of it re-passes the tick before any launch or terminal verdict
(bounded: at most one re-pass per real retirement), and the RunBudget
never-launched attribution excludes the set. This file forces the ordering
DETERMINISTICALLY (no sleeps) and pins BEHAVIOR only — start counts, event
order, terminal status. It asserts no implementation internal.

The forcing seam replaces no record and no decision — it only controls
scheduling:

  * a `run_child` wrapper parks a victim's FIRST child after the fake has
    produced its answer but before the commit — the record stays a running
    claim (node_rec law reads it 'pending') while the lane holds its live-id;
  * a bounded `node_rec` hook fires the first time a pass reads a parked
    victim's record as pending: it releases the parked victim and waits for
    the lane's retirement, observed by a ThreadPoolExecutor.submit wrapper
    whose event fires AFTER `_drive` returns — i.e. after the `finally` pop.
    The hook returns the original (pending) read unchanged, so the pass stands
    exactly where the race lives: stale 'pending' in `states`, the id already
    gone from the ledger (`mode="after-read"`);
  * `mode="before-read"` inverts the seam INSIDE the same hook: the release
    and the retirement wait happen BEFORE the original read, and the hook only
    arms on a read taken by `_sched_tick` itself. The pass then legitimately
    sees the fresh done record mid-pass — the retire landed after the pass's
    liveness sample but before the record read — and the leg pins that no
    belief from the pinned pass blocks or outlives the pass;
  * the round's opening is observed by the `log` seam (`node.rework_open`),
    which flips a latch — no window to catch, no pass-frequency dependence;
  * a parked SHARED-FIXER sibling is released at the FIRST pass-head record
    read of it after that latch — at any pass cadence — so its retirement
    lands mid-pass exactly like the victim's, shielding the leg's pin on the
    victim, not on timing luck;
  * the leg then counts genuine child starts in fake.log.

Legs:
  (a) PLAIN two-node graph, no rework key anywhere: the forced node must start
      EXACTLY ONCE. At origin/main it starts twice — the bead's stop-condition
      probe that the diagnosis is not rework-specific.
  (b) the captured shared-fixer graph from the incident
      (est-m6n1b/fails/it1/bnd_overlap/workflows/bnd_overlap/graph.json, copied
      verbatim below; same shape as leg A of tests/test_rework_bounded_790.py)
      in BOTH declaration orders, review_b the forced victim (the reviewer's
      harness), review_a parked until the invalidation: each reviewer starts
      EXACTLY TWICE (round 0 plus one re-review), NEVER THREE.
  (c)/(d) a minimal loop_459-shaped rework graph (fix -> review[rework:fix]
      -> report) forced in the two retire orderings. One pass must treat the
      carrier consistently: EITHER the round's face opens in the pass that
      honors its done record, OR the record stays invisible to dependants
      until the pass that opens. (d) after-read — the original double-launch
      window, pinned for the rework shape — red at origin/main. In both legs
      report runs EXACTLY ONCE, against the settled APPROVE, and each reviewer
      starts exactly twice.
  (e) the carrier's HOLD record and an INDEPENDENT machine gate's prerequisite
      retire on one pass (lap-5 must_fix): the fixer must start WHILE the gate
      is still parked — the shipped sibling-progress contract
      (references/grammar.md, Gates and branches).
  (f)/(g) a ready HUMAN hold and a LATER-DECLARED machine gate share one
      retired prerequisite (the lap-6 must_fix shapes): the due hold must be
      served BEFORE the machine gate
      parks (main's hold order), publish starts while that gate pumps, and the
      run closes `done`. Event order decides pass/fail; every latch is bounded
      at 60 s, no sleep decides anything, and the pass cap pins termination
      (every staleness re-pass consumes a real retirement).
  (h) a harvested FINAL partial and an independent lead retire before their
      records are read (lap-6 review hold 1, port of r29 `partial-gate`): the
      after_partial hold is served first, the receipt wait pumps to completion
      on the real publish record, and the run closes `done` — main's event
      order. A FINAL record is not running.
  (i) two metered budget_exhausted refusals, one committed before the scan
      and one committed-and-retired after the pass's liveness sample but
      before the record read (lap-6 review hold 2, port of r29
      `budget-metered`): the closed ledger names BOTH —
      exhausted_nodes ['cap','tail']. A retired lane's committed refusal is
      not 'running' and not never-launched.
  (j) banked r29 `late` window (est-sy342.57, PR #827 review followups[0]):
      the worker commits its final record and retires AFTER the pass's
      ready/re-pass check but BEFORE the terminal `_live()` read — forced at
      the terminal call itself via the banked sys.setprofile seam (caller
      `_sched_tick`, past the ready computation, states still unsettled).
      The stale unsettled read must not close the run `graph stuck` over a
      durable done record: the terminal-verdict leg re-passes on the pass's
      own staleness predicate (`_retired_after_sample()` — the id was live
      at its own pass-head sample and its read never settled) before the
      stuck verdict, and the next pass reads the durable done.
      Deterministic; the pass cap pins termination (every re-pass consumes
      one retirement — est-sy342.29's bound).
  (k) an un-advanceable rework face (B1, HOLD at c2842edf): the rework pass
      deliberately writes `running` over NOT-live ids whose records are
      settled (cone freeze, fixing-phase target holds) while a face is open.
      A terminal guard that re-passed on any pending/running absent id with a
      settled record hot-spun forever on such a face — main closes that run
      `graph stuck`. Port of the reviewer probe (nested review loops, runner
      unpatched): the leg bounds the pass-head record reads — at c2842edf the
      cap trips and the run never closes; with the staleness gate the run
      closes `graph stuck` inside the bound. The totals interleaving is
      event-latched (est-sy342.106 item 3: C1's first child parks until a
      scheduler pass head first reads C2's committed verdict — the commit is
      durable and every downstream verdict is still ahead), which pins the
      RELEASE instant but leaves two legal closed interleavings downstream
      (stuck-with-face-open vs converged-done); the leg asserts the
      disjunction plus the shared invariants, so no SLEEP order decides it.
  (l) the late window with an ALREADY-FAILED sibling (H1 of HOLD 7543967638,
      port of the banked failed-late probe): X's child result is injected
      `failed`, `pre` SLEEPs 1 so X has failed and retired before `tail`
      launches, `tail` (after pre) commits-and-retires inside the terminal
      `_live()` of the pass past its ready computation (the banked r29
      `late` seam), `report` after tail. With the staleness gate standing
      only before the `graph stuck` fall-through this stale pass draws
      `blocked by failed` first: `report` never starts and run.blocked
      names it blocked behind a durably-done node (red at 204f0c63). The
      gate must sit ahead of EVERY terminal verdict: the late run must
      match the no-late-window run — `report` starts and the run closes
      `blocked by failed X` with `blocked: []`.
  (m) the deferred-hold re-entry on a stale quiescent pass (est-sy342.106
      item 1, port of the banked deferred-hold probe): gate G (no
      deps) is ready on the pass that launches `pre`, so it announces and
      DEFERS (`_maybe` non-empty — oaro ruling 3); tail then commits-and-
      retires inside the terminal `_live()` of the pass past ready (the
      banked r29 `late` seam). With the est-sy342.57 guard sitting BELOW
      that re-entry, the stale pass parks G and the run exits `held at G`
      while `report` — independently runnable on tail's durable done —
      never starts (a hold binds DESCENDANTS, never siblings). Red at
      origin/main 4c902508; with the staleness guard ahead of the re-entry
      the pass re-derives: report starts once and only then the run parks
      at G — the fix delays the park, it does not dissolve it.
  (n) the deferred-hold re-entry LEADS THE GATE PICK (est-sy342.77,
      leg-G family): the forced window leaves a deferred hold and a
      ready machine gate on a truly quiescent pass head. Picking first
      lets the machine gate win (deferred holds are excluded from the
      pick) and its pump-less park starve the hold past its deadline —
      the hosted FAIL order `gate.parked < gate.wait_timeout <
      gate.auto_released < node.started publish` with no
      `gate.released by=check` ever logged (47966466657 @716815a5; PR
      #901 run 48233120662 @40c64e10, shard 6). With the re-entry
      above the pick the hold is served first, its successor becomes
      the pump predicate, and the release is by-check — the legG
      contract order restored. Red at origin/main, green at head.
  (o) a DEFERRED plain hold must not bind a SIBLING gate (B2 of the HOLD at
      096e23e2): two ordinary unforced runs where the deferred hold's sibling
      is a ready machine wait, then a ready `when`-false gate. At origin/main
      the sibling moves first (parked → released `by=timer` → `post` starts;
      `gate.skipped` → `node.skipped(post2)`) and the run only then exits
      `held at H`; at 096e23e2 the run exits `held at H` with the sibling
      never acted on — the re-entry counted only spawnable agents as "can
      work still move". A hold that resolves without the operator
      (`hold_timeout` + `default_option`) still leads the pick: legN pins
      that half, so the cure is the sibling case, not the deadline case.
  (o-seam) a lane that retires between the pass head's staleness guard and the
      deferred-hold re-entry's `_live()` read (est-oom0c). A profile seam
      retires the lane at that call. The re-entry must re-check for the
      retirement BEFORE it decides whether to serve the hold, not only when it
      serves it. `legO-seam-partial` pins that: the serve arm is closed, so
      without the early re-check the pass goes on to the gate pick and parks
      the ready check gate W on the outdated sample without a pump; M, the
      successor of a lane that had just ended `partial`, cannot start while W
      waits for it, and W times out. The other legs (`legO-seam`, `-check`,
      `-relax`, `-wrong-held`, `-answer`) are regression cover for the same
      window: they also pass where the re-check sits only inside the serve arm.
  (p) the un-advanceable rework face, DETERMINISTIC (B1 of the HOLD at
      096e23e2): leg (k) reaches the shape only at one cadence, so the same
      board is seeded by hand — a `fixing` face anchored on a fixer whose
      `when` is already false and whose record is a committed `skipped`. The
      re-drive can only re-commit that byte-identical skip, so the anchor
      matches every pass and no round advances: at 096e23e2 (and on
      origin/main's engine, which is why the fix is an engine change) the run
      never closes and trips the read-cap bail with `report` still pending;
      with the cure the face settles `exhausted`, the frozen cone is
      released, `report` runs and the run closes `done`.
  (q) the same face anchored on the SUPERSEDED commit (B1 of the HOLD at
      bf5d9dfa): the fixer was `done` when the face anchored, then a sibling
      carrier's re-drive pruned it to a committed `skipped` — same board
      meaning as (p), anchor `_h != replaces`. At bf5d9dfa the settle did not
      fire (it required the anchor to BE the skip), the face fell through to
      the waiting arm, and the run closed `interrupted / graph stuck` with
      `report` never run — record for record the hosted leg-K red (run
      48383010038, shard 7). Operator ruling: a fixing face whose fixer has
      committed a skip is the same meaning whatever the anchor; settle it.
      Red at bf5d9dfa (deterministic stuck close), green with the widened
      settle, inside the same read budget.
  (r) the CROSS-LOOP settle (est-sy342.121 item 1, review 7564106786 FU1): a
      second loop's face re-drives A, whose fresh commit flips the fixer's
      `when` back to true, so the face that settled over a committed skip now
      has a runnable fixer under it. Pinned answer: the settled face STANDS ON
      ITS STAMP — zero `node.rework_open` naming it, one exhausted row, no
      second round — while the sibling loop closes `approved` on its own facts
      and the fixer's new life runs as ordinary work. Item 5's mechanism
      assertion (`_spy_unlinks`) rides on (p)/(q) so a settle that ever starts
      re-driving the fixer reddens on the re-drive itself, not on the event
      surface a re-committed skip can make identical.

  (t) HOLD 7580849902 B1 — clause (b) over a GENUINELY live sibling (leg N's
      shape, unforced order): the pass that parks machine gate W finds the
      sibling X live with an unsettled record, so the re-entry cannot serve the
      deferred self-serve hold and the pick parks W WITH the pump; X retires
      inside that park, and only pump passes remain — where est-sy342.31 forbids
      service — so H is never served, W's `until_argv` can never see publish.json,
      and the run dies at W's deadline (the reviewer's G1/G3/G4 order, and the
      same shape on main: G2/G5). X's worker is held by an event latch until
      `gate.parked(W)` commits, so the interleaving is a standing fact rather
      than a cadence coin. With the cure a pump pass returns `serve_hold`, the
      park unwinds, the outer re-entry serves H (dwell + `gate.auto_released`),
      and W re-parks on its FIRST-park clock (one `gate.parked` row; the mirror
      keeps the original `started` and `deadline`, so the unwind costs elapsed
      time, never a fresh window). Red at 2ebe971e and red again with only the
      hunk reverted.
  (u) HOLD 7582749989 R1 — the regression the leg-T cure introduced against
      main: an UNWIND while the hold's dwell is still running hands the outer
      pass a SYNCHRONOUS hold park (`pump` is None once the sibling retired),
      so any machine gate that does NOT depend on the hold gets no polls for
      the rest of the dwell while its anchored deadline keeps running — it
      dies on re-park before its first probe, where main polls through and
      releases by check. W1 is independent (no `after`); its check turns true
      only once X's lane has FULLY RETIRED (the marker rides the executor
      seam after `_drive`'s finally popped the live-id, so `check true`
      implies the retirement is observable to the next pump pass, which runs
      at the top of the same park-loop iteration as the probe at its tail).
      H's dwell (8 s) outlives W1's window (6 s) exactly when the polls stop:
      at `6e626cc7` the unconditional `serve_hold` unwinds at retirement +
      one pump tick, the outer re-entry parks H synchronously to +8 s, and
      the anchored re-park reads `now >= deadline (+6.3 s)` before its first
      probe — `gate.wait_timeout(W1)`, run FAILED (the reviewer's
      independent-shape order). With the gated unwind the pump
      keeps polling, W1 releases by check MID-DWELL, the hold then serves on
      a quiescent outer pass, and the run closes `done` — the order on main
      and on the cured engine. The wall-clock drivers are only the declared
      dwell and window, burned by the red face; the single sliver the red
      face yields to is a marker write landing between one iteration's pump
      pass and its probe (the pump precedes the probe in the same iteration
      otherwise), a sub-millisecond window per poll.

Driven in-process like tests/test_rework_bounded_790.py; fake CLI children only;
fresh scratch HOME per leg (issue #651 residency).

Standalone script (no pytest): python3 tests/test_sched_live_before_record_sy342_29.py
"""
import ast
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_spec_iso762 = importlib.util.spec_from_file_location(
    "wf_spawn_isolation_762", Path(__file__).parent / "fixtures" / "wf_spawn_isolation_762.py")
assert _spec_iso762 and _spec_iso762.loader
_iso762 = importlib.util.module_from_spec(_spec_iso762)
_spec_iso762.loader.exec_module(_iso762)
pin_env = _iso762.pin_env

FAKE = str(ROOT / "tests" / "fake")
assert os.path.exists(FAKE), "missing %s -- run from the repo checkout root" % FAKE

# est-sy342.109 item 2: this file pins scheduler/rework law; the pool-wide
# spacing legs live in tests/test_spawn_spacing_40zxg22.py. The pin rides
# os.environ because every drive helper here builds the child env as
# `pin_env(dict(os.environ, ...))`, so it reaches the runner AND its fake
# children. Without it the leg cadence belongs to whoever launched the file:
# scripts/suite.py happens to pin 0 in every case env, so a solo run of this
# file (or any future runner that stops pinning) inherits the shipped 1.0 s
# default and spaces the re-drives — measured 2026-12-10 at origin/main
# 83860f62: the file takes 125.5 s with `WORKFLOW_SPAWN_SPACING_S=2` in the
# launcher's env and 53.3 s pinned, and the knob is only reachable from the
# launcher because the file never set it. legK's own history is exactly this
# shape (T launched once where twice was expected). Every leg here reads the
# decision ledger instead of the wall, so the spacing must be pinned, not
# inherited.
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"

_spec_wf = importlib.util.spec_from_file_location("wf_sched_29", ROOT / "wf.py")
assert _spec_wf and _spec_wf.loader
wf = importlib.util.module_from_spec(_spec_wf)
_spec_wf.loader.exec_module(wf)
WFC = wf.wfcommon

fails = 0
total = 0


def check(name, ok, detail=None):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    fails += 0 if ok else 1


class Cut(RuntimeError):
    pass


# est-sy342.106 item 4: every forcing in this file fires on scheduler-pass
# frames identified by function NAME (nested defs, so there is no attribute
# to import — the frame walk is the seam). A rename of either function would
# silently disarm every latch; legK's read cap would then never trip and
# the leg would idle to the CI per-file wall instead of failing fast. The
# pin below parses wf.py's real AST and fails FIRST when a name goes missing;
# the forcings key on these constants so the rename cannot split the pin and
# the hooks.
_WF_SRC = ast.parse((ROOT / "wf.py").read_text(encoding="utf-8"))


def _wf_fn_defined(name):
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and n.name == name for n in ast.walk(_WF_SRC))


SCHED_FRAME = "_sched_tick"
LIVE_FRAME = "_live"
_anchor_ok = _wf_fn_defined(SCHED_FRAME) and _wf_fn_defined(LIVE_FRAME)
check("anchor: the frame names the forcings key on are defined in wf.py — a "
      "rename that would silently disarm them (and legK's read-cap bail) "
      "fails here instead of hanging the shard (est-sy342.106 item 4)",
      _anchor_ok,
      {SCHED_FRAME: _wf_fn_defined(SCHED_FRAME),
       LIVE_FRAME: _wf_fn_defined(LIVE_FRAME)})
# est-sy342.121 item 2 (review 7561446440 FU2): `check` only COUNTS a failure
# and walks on, so the pin reported a rename without stopping the file — and
# the legs it exists to protect are exactly the ones that cannot report: with
# the frames gone, legK's read-cap bail never arms and the leg idles to the
# shard's per-file wall (the hang the anchor was written to prevent, paid
# anyway, one shard lane later). A guard that cannot stop the run is a
# postmortem, so the anchor now exits on its own failure, before any drive.
if not _anchor_ok:
    print("ANCHOR RED: a scheduler frame the forcings key on is gone from "
          "wf.py — stopping before any leg runs (est-sy342.121 item 2)")
    sys.exit(1)


# ------------------------------------------------------------- forcing harness
class Force:
    """Park the FIRST child of every id in `victims` (released-and-retirement-
    waited at the victim's own first pending pass-head read) and of every id in
    `siblings` (released-and-awaited at the first pass-head read of it AFTER
    the round's opening — the `node.rework_open` log-seam latch — so the
    release is an event wait, never a caught window). The executor seam
    observes retirement as `_drive` returning, i.e. after its `finally` popped
    the live-id. No record and no scheduler decision is replaced."""

    def __init__(self, victims, siblings, start_cap, mode="after-read"):
        self.victims = list(dict.fromkeys(victims))   # declaration order
        self.siblings = set(siblings)
        self.mode = mode                    # retire vs the victim's record read
        self.start_cap = start_cap          # unbounded-loop guard
        self.parked = {}                    # id -> (release_ev, retire_ev)
        self.retire_by_tid = {}             # worker tid -> retire_ev
        self.starts = {}                    # id -> node.started count
        self.fired = False
        self.park_latch = {v: threading.Event() for v in self.victims}
        self.shielded = False
        self.round_open = False             # latch: a node.rework_open was seen
        self.passes_seen = 0                # max _pass_no seen at a pass-head read
        self.retired_clean = True
        self._real_tpe = wf.ThreadPoolExecutor
        self._orig_node_rec = wf.node_rec

    def _wait_retire(self, nid, rel, ret):
        rel.set()
        if not ret.wait(timeout=60):
            raise Cut(f"force: lane {nid} never retired within 60s — waiting on "
                      f"the executor-seam retire event (the lane's _drive return "
                      f"after its finally popped the live-id)")

    # -- executor seam: retirement = _drive fully returned (finally pop done) --
    def tracked_executor(self, *a, **kw):
        outer = self

        class _TPE:
            def __init__(self):
                self._ex = outer._real_tpe(*a, **kw)

            def submit(self, fn, *sa, **skw):
                def traced():
                    try:
                        return fn(*sa, **skw)
                    finally:
                        ev = outer.retire_by_tid.pop(threading.get_ident(), None)
                        if ev is not None:
                            ev.set()
                return self._ex.submit(traced, *sa, **skw)

            def __getattr__(self, name):
                return getattr(self._ex, name)
        return _TPE()

    # -- run_child seam: park the victim's/sibling's first child pre-commit --
    def run_child_wrapper(self, orig):
        outer = self
        parked_once = set()

        def child(meta, node, *a, **kw):
            res = orig(meta, node, *a, **kw)
            nid = node["id"]
            if (nid in outer.victims or nid in outer.siblings) and nid not in parked_once:
                parked_once.add(nid)
                rel, ret = threading.Event(), threading.Event()
                outer.retire_by_tid[threading.get_ident()] = ret
                outer.parked[nid] = (rel, ret)
                if nid in outer.park_latch:
                    outer.park_latch[nid].set()
                if not rel.wait(timeout=60):
                    outer.retired_clean = False
                    raise Cut(f"force: parked lane {nid} never released within 60s — "
                              f"waiting on the release event (victim: the node_rec "
                              f"pending-read hook; sibling: the first pass-head read "
                              f"after the node.rework_open latch)")
            return res
        return child

    # -- node_rec seam: the bounded force (raises on the SCHEDULER thread; a
    #    Cut inside a lane worker would be swallowed at _retire) --
    def node_rec_wrapper(self):
        outer = self

        def rec(r, n, byid, *a, **kw):
            p1 = sys._getframe(1)
            nid = n["id"]
            fr = p1
            while fr is not None and fr.f_code.co_name != SCHED_FRAME:
                fr = fr.f_back
            if fr is not None:
                pn = fr.f_locals.get("_pass_no")
                if isinstance(pn, list) and pn and pn[0] > outer.passes_seen:
                    outer.passes_seen = pn[0]
            if outer.starts.get(nid, 0) >= outer.start_cap:
                raise Cut(f"force: {nid} started {outer.starts[nid]} times (start cap)")
            # A parked sibling releases at the FIRST read after the round's
            # opening (`node.rework_open` seen by the log seam) — an event
            # latch, not a window: every pass re-reads every node's record,
            # so at ANY pass cadence this read lands, and the sibling's
            # retirement still interrupts the pass between its states read
            # and its launch decisions, exactly where the race lives.
            if (nid in outer.siblings and nid in outer.parked
                    and outer.round_open and not outer.shielded):
                outer.shielded = True
                outer._wait_retire(nid, *outer.parked.pop(nid))
            if (nid == outer.victims[0] and not outer.fired
                    and outer.mode == "before-read"
                    and p1.f_code.co_name == SCHED_FRAME
                    and all(p1.f_locals.get("_live_ids", {}).get(v)
                            for v in outer.victims)):
                # BEFORE-read ordering: once every victim lane is live at a
                # pass head, release and await the retirement of EVERY victim
                # FIRST, then take the original read — so this pass (whose
                # liveness sample holds the lanes) legitimately sees the fresh
                # commits. Unparked victims are awaited on their bounded
                # parked latches, so the fire is a scheduling event, never a
                # caught window. The frame gate keeps the fire inside the
                # states loop: a wake-path read firing first would retire the
                # lane between passes and force nothing.
                for v in sorted(outer.victims):
                    if v not in outer.parked and not outer.park_latch[v].wait(60):
                        raise Cut(f"force: victim {v} never parked within 60s — "
                                  f"waiting on its run_child-wrapper parked latch")
                outer.fired = True
                for v in sorted(outer.victims):
                    rel, ret = outer.parked.pop(v)
                    outer._wait_retire(v, rel, ret)
                out = outer._orig_node_rec(r, n, byid, *a, **kw)
                if out[0] != "done":
                    raise Cut(f"force: before-read release/retire landed but "
                              f"_sched_tick read {nid} as {out[0]!r}, not done")
                return out
            out = outer._orig_node_rec(r, n, byid, *a, **kw)
            if (nid in outer.victims and nid in outer.parked and not outer.fired
                    and out[0] == "pending" and outer.mode == "after-read"):
                # parked = the child answered but the lane has NOT committed:
                # this pass reads the running claim (or an absent record),
                # node_rec lawfully maps it to 'pending'. That read is the
                # race instant — release and let the retirement land NOW,
                # mid-pass, and hand the pass back its original stale read.
                outer.fired = True
                rel, ret = outer.parked.pop(nid)
                outer._wait_retire(nid, rel, ret)
            return out
        return rec

    # -- log seam: count genuine starts for the cap; latch the round's opening --
    def log_wrapper(self, orig):
        outer = self

        def log(p, event, **kw):
            orig(p, event, **kw)
            if event == "node.started":
                nid = kw.get("node")
                outer.starts[nid] = outer.starts.get(nid, 0) + 1
            elif event == "node.rework_open":
                outer.round_open = True
        return log


def drive_forced(root, runs, rid, graph, victims, siblings=(),
                 start_cap=6, mode="after-read"):
    """Run wf.main with the force installed."""
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    f = Force(victims, siblings, start_cap, mode)
    orig_log, orig_child = wf.log, wf.run_child
    wf.ThreadPoolExecutor = f.tracked_executor
    wf.log = f.log_wrapper(orig_log)
    wf.run_child = f.run_child_wrapper(orig_child)
    wf.node_rec = f.node_rec_wrapper()
    try:
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    except Cut as c:
        print(f"CUT at {rid}: {c}")
        f.retired_clean = False
    finally:
        wf.log, wf.run_child, wf.node_rec = orig_log, orig_child, f._orig_node_rec
        wf.ThreadPoolExecutor = f._real_tpe
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return f


def observe(root, runs, rid):
    lines = (root / "fake.log").read_text().splitlines() if (root / "fake.log").exists() else []
    ev_p = runs / rid / "events.jsonl"
    ev = [json.loads(x) for x in ev_p.read_text().splitlines()] if ev_p.exists() else []
    return {"status": WFC.run_state(runs / rid)["status"], "lines": lines, "ev": ev}


def counts(lines, **subs):
    return {k: sum(1 for ln in lines if s in ln) for k, s in subs.items()}


def ev_named(ev, name):
    return [e for e in ev if e.get("event") == name]


def fresh(rid):
    root = Path(tempfile.mkdtemp(prefix="sched_live_29_"))
    runs = root / "workflows"
    r = runs / rid
    r.mkdir(parents=True)
    return root, runs


def drive_plain(rid, graph):
    """Ordinary unforced run on fake CLI children: no seam, no window, no
    patched clock — the shape's own ordering decides everything. Returns
    (root, runs)."""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    finally:
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return root, runs


# --------------------------------------------------------------- leg (a): plain
# Two plain agent nodes, NO rework key anywhere. The forced node `a` must start
# exactly once; at origin/main the mid-pass commit+retire makes it look
# 'pending and not live' at the ready filter and it starts twice.
root, runs = fresh("plain_ab")
nodes_a = [{"id": "a", "type": "agent", "goal": "A-plain-work"},
           {"id": "b", "type": "agent", "after": ["a"], "goal": "B-plain-work"}]
f = drive_forced(root, runs, "plain_ab", nodes_a, victims=["a"])
o = observe(root, runs, "plain_ab")
check("legA the commit/retire window was really forced (hook fired, lane retired)",
      f.fired and f.retired_clean, (f.fired, f.retired_clean))
check("legA the forced node started exactly once",
      counts(o["lines"], a="A-plain-work", b="B-plain-work") == {"a": 1, "b": 1},
      counts(o["lines"], a="A-plain-work", b="B-plain-work"))
check("legA run closes done", o["status"] == "done", o["status"])
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------- leg (b): captured shared-fixer graph
# Verbatim literal of est-m6n1b/fails/it1/bnd_overlap/workflows/bnd_overlap/
# graph.json (the incident's captured shared-fixer graph; same shape as leg A of
# tests/test_rework_bounded_790.py). Both carriers always HOLD at max_iters=1:
# each reviewer's honest total is 2 starts (round 0 + one re-review). review_b is
# the forced victim (the reviewer's adversary forced exactly this node);
# review_a stays parked until its round opens — the release rides the
# `node.rework_open` latch — so the leg pins the victim's double launch,
# never the sibling's timing luck.
BND = {"nodes": [
    {"id": "fix", "type": "agent", "goal": "FIXIT-work"},
    {"id": "review_a", "type": "agent", "after": ["fix"],
     "goal": "REVIEW a VERDICT-SEQ a HOLD=999 MUSTFIX=mf",
     "rework": {"to": "fix", "max_iters": 1}},
    {"id": "review_b", "type": "agent", "after": ["fix"],
     "goal": "REVIEW b VERDICT-SEQ b HOLD=999 MUSTFIX=mf",
     "rework": {"to": "fix", "max_iters": 1}}]}


def leg_b(rid, nodes):
    root, runs = fresh(rid)
    f = drive_forced(root, runs, rid, nodes,
                     victims=["review_b"], siblings=["review_a"])
    o = observe(root, runs, rid)
    face_dir = runs / rid / "rework"
    left = sorted(p.name for p in face_dir.glob("*.json")) if face_dir.is_dir() else []
    check(f"{rid} the commit/retire window was really forced (hook fired, lanes retired)",
          f.fired and f.shielded and f.retired_clean,
          (f.fired, f.shielded, f.retired_clean))
    check(f"{rid} each reviewer starts exactly twice (round 0 + one re-review), never three",
          counts(o["lines"], a="REVIEW a", b="REVIEW b") == {"a": 2, "b": 2},
          counts(o["lines"], a="REVIEW a", b="REVIEW b"))
    check(f"{rid} both carriers open exactly one round",
          len(ev_named(o["ev"], "node.rework_open")) == 2,
          [e.get("node") for e in ev_named(o["ev"], "node.rework_open")])
    check(f"{rid} run closes done", o["status"] == "done", o["status"])
    check(f"{rid} no faces remain at settle", left == [], left)
    shutil.rmtree(root, ignore_errors=True)


leg_b("bnd_force_original", BND["nodes"])
_swapped = [BND["nodes"][0], BND["nodes"][2], BND["nodes"][1]]
leg_b("bnd_force_swapped", _swapped)

# ------------------------------- legs (c)/(d): rework loop, both retire orders
# Minimal loop_459 shape: fix -> review[rework:fix] -> report. The carrier's
# first child is parked and forced mid-pass in both retire orderings; report
# is the dependant that must never see a done record whose face opening was
# deferred. review starts exactly twice (round 0 + the re-review), report
# exactly once, against the settled APPROVE.
RW = [{"id": "fix", "type": "agent", "goal": "FIXIT-work"},
      {"id": "review", "type": "agent", "after": ["fix"],
       "goal": "REVIEW r VERDICT-SEQ r HOLD=1 MUSTFIX=mf",
       "rework": {"to": "fix", "max_iters": 2}},
      {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}]


def leg_rw(rid, mode):
    root, runs = fresh(rid)
    f = drive_forced(root, runs, rid, RW, victims=["review"], mode=mode)
    o = observe(root, runs, rid)
    face_dir = runs / rid / "rework"
    left = sorted(p.name for p in face_dir.glob("*.json")) if face_dir.is_dir() else []
    c = counts(o["lines"], fix="FIXIT-work", review="REVIEW r", report="REPORT-work")
    check(f"{rid} the commit/retire window was really forced (hook fired, lane retired)",
          f.fired and f.retired_clean, (f.fired, f.retired_clean))
    check(f"{rid} the reviewer starts exactly twice (round 0 + one re-review)",
          c["review"] == 2, c)
    check(f"{rid} downstream of the carrier runs exactly once",
          c["report"] == 1, c)
    prompts = (root / "prompts.log").read_text() if (root / "prompts.log").exists() else ""
    blocks = [b for b in prompts.split("=====PROMPT=====") if "REPORT-work" in b]
    check(f"{rid} the single report consumed the settled APPROVE, not the HOLD",
          len(blocks) == 1 and '"verdict": "approve"' in blocks[0],
          (len(blocks), [('"verdict": "approve"' in b) for b in blocks]))
    opens = len(ev_named(o["ev"], "node.rework_open"))
    check(f"{rid} exactly one round opens and no face remains at settle",
          opens == 1 and left == [], (opens, left))
    check(f"{rid} run closes done", o["status"] == "done", o["status"])
    shutil.rmtree(root, ignore_errors=True)


leg_rw("rw_before_read", "before-read")
leg_rw("rw_after_read", "after-read")

# ---------------------------------------------------------------- leg (e): park
# est-sy342.29 lap-5 must_fix: the HOLD carrier's record and an INDEPENDENT
# machine gate's prerequisite retire on the SAME pass, after the pass's
# liveness sample and before the pass reads their records. The fixer must
# start WHILE the gate is still parked: a park that entered with work able to
# move must carry the pump (the shipped sibling-progress contract,
# references/grammar.md, Gates and branches), and a re-passed or re-derived
# pass must reach that pump no later than the pass that first sees the settle.
PK = [{"id": "fix", "type": "agent", "goal": "FIXIT-work"},
      {"id": "review", "type": "agent", "after": ["fix"],
       "goal": "REVIEW r5 VERDICT-SEQ r5 HOLD=1 MUSTFIX=mf",
       "rework": {"to": "fix", "max_iters": 2}},
      {"id": "lead", "type": "agent", "goal": "LEAD-work"},
      {"id": "park", "type": "gate", "after": ["lead"], "wait": {"wait_s": 6}},
      {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}]
root, runs = fresh("rw_park_forced")
f = drive_forced(root, runs, "rw_park_forced", PK,
                 victims=["review", "lead"], mode="before-read")
o = observe(root, runs, "rw_park_forced")
c = counts(o["lines"], fix="FIXIT-work", review="REVIEW r5", report="REPORT-work")
check("legE the double mid-pass retire was really forced (hook fired, both lanes retired)",
      f.fired and f.retired_clean, (f.fired, f.retired_clean))


def ev_ix(ev, name, **subs):
    return [i for i, e in enumerate(ev) if e.get("event") == name
            and all(e.get(k) == v for k, v in subs.items())]


parked = ev_ix(o["ev"], "gate.parked", node="park")
fixes = ev_ix(o["ev"], "node.started", node="fix")
released = [i for i in ev_ix(o["ev"], "gate.released", node="park")
            if o["ev"][i].get("by") == "timer"]
opens = ev_ix(o["ev"], "node.rework_open")
face_dir = runs / "rw_park_forced" / "rework"
left = sorted(p.name for p in face_dir.glob("*.json")) if face_dir.is_dir() else []
check("legE honest totals: one park, one timer release, two fixer starts, one round",
      len(parked) == 1 and len(released) == 1 and len(opens) == 1
      and c == {"fix": 2, "review": 2, "report": 1} and left == [],
      (parked, [released, fixes, opens, c, left]))
check("legE the fixer started WHILE the independent gate was still parked — no pump-less park (missing: gate.parked / second fix node.started / gate.released by=timer, or the fix start sits after the release)",
      len(parked) == 1 and len(fixes) == 2 and len(released) == 1
      and parked[0] < fixes[1] < released[0],
      {"parked": parked, "fix_starts": fixes, "timer_release": released})
prompts = (root / "prompts.log").read_text() if (root / "prompts.log").exists() else ""
blocks = [b for b in prompts.split("=====PROMPT=====") if "REPORT-work" in b]
check("legE the single report consumed the settled APPROVE, not the HOLD",
      len(blocks) == 1 and '"verdict": "approve"' in blocks[0],
      (len(blocks), [('"verdict": "approve"' in b) for b in blocks]))
check("legE run closes done", o["status"] == "done", o["status"])
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------------ leg (f): retire-mid-pass hold
# est-sy342.29 lap-6 must_fix: a ready HUMAN hold and a
# LATER-DECLARED machine gate share one prerequisite whose commit+retire is
# forced mid-pass, after the pass's liveness sample and before the record
# read (before-read). Whatever the pass's own belief, the rule is behavior:
# the due hold is parked IN TURN first, after which the machine gate parks
# with its pump (the publish lane is live). Event order decides pass/fail; no
# sleep does. The pass cap pins termination: every staleness re-pass consumes
# a mid-pass retirement, so passes are bounded by the lanes launched and the
# run cannot pass-storm.
CHECK_DONE = ('import json, pathlib, sys; p=pathlib.Path(sys.argv[1]); '
              'sys.exit(0 if p.is_file() and json.loads(p.read_text()).get("status") == "done" else 1)')


def leg_deferred(mode_name, wait_at):
    rid = "dh_" + mode_name
    root, runs = fresh(rid)
    graph = [{"id": "lead", "type": "agent", "goal": "LEAD-work"},
             {"id": "hold", "type": "gate", "after": ["lead"],
              "question": "Proceed?", "options": ["go", "stop"],
              "hold_timeout": 1, "default_option": "go"},
             {"id": "wait", "type": "gate", "after": ["lead"],
              "wait": wait_at(runs / rid)},
             {"id": "publish", "type": "agent", "after": ["hold"],
              "goal": "PUBLISH-work"}]
    f = drive_forced(root, runs, rid, graph, victims=["lead"], mode="before-read")
    o = observe(root, runs, rid)
    held = ev_ix(o["ev"], "gate.held", node="hold")
    auto = ev_ix(o["ev"], "gate.auto_released", node="hold")
    wpark = ev_ix(o["ev"], "gate.parked", node="wait")
    wrel = [i for i in ev_ix(o["ev"], "gate.released", node="wait")
            if o["ev"][i].get("by") in ("timer", "check")]
    pstart = ev_ix(o["ev"], "node.started", node="publish")
    check(f"legF-{mode_name} the mid-pass retire was really forced "
          f"(hook fired after the pass's liveness sample, lane retired)",
          f.fired and f.retired_clean, (f.fired, f.retired_clean))
    check(f"legF-{mode_name} the due hold was served BEFORE the later-declared machine gate parked, and publish started before the gate released (missing or misordered: gate.held@{held} gate.auto_released@{auto} gate.parked@{wpark} node.started publish@{pstart} gate.released by=timer/check@{wrel})",
          (len(held) == len(auto) == len(wpark) == len(wrel) == len(pstart) == 1
           and held[0] < auto[0] < wpark[0] < pstart[0] < wrel[0]),
          {"held": held, "auto": auto, "wait_park": wpark,
           "publish_started": pstart, "wait_release": wrel})
    c = counts(o["lines"], lead="LEAD-work", publish="PUBLISH-work")
    check(f"legF-{mode_name} honest totals: one lead start, one publish start, run closes done",
          c == {"lead": 1, "publish": 1} and o["status"] == "done",
          (c, o["status"]))
    check(f"legF-{mode_name} scheduler terminated on a bounded pass count — no staleness re-pass storm (cap 100, observed {f.passes_seen})",
          f.passes_seen <= 100, f"passes_seen={f.passes_seen}")
    shutil.rmtree(root, ignore_errors=True)


leg_deferred("timer", lambda run: {"wait_s": 6})
leg_deferred("receipt", lambda run: {
    "until_argv": [sys.executable, "-c", CHECK_DONE,
                   str(run / "nodes/publish.json")],
    "every_s": 1, "timeout_s": 9})

# --------------------------------------------- leg (g): settle before machine park
# est-sy342.29 lap-6 must_fix (a): the port of the
# reviewer's forcing. A round-1 APPROVE carrier and an independent lead lane
# retire DURING the pass that reads them (before-read on the re-driven
# carrier). The pass whose liveness sample held those lanes must not carry any
# blocking decision derived from the pinned beliefs: if it lets the
# later-declared machine gate win the pick, its synchronous park defers the
# newly eligible hold until the wait's deadline — the snapshot design's head
# 72b288b6 ends `failed` at the timeout here where origin/main serves the hold
# after 1 s and closes `done`. The staleness re-pass precedes ANY launch or
# terminal verdict; the re-derived pass parks the hold in turn, then the
# machine gate with its pump. Event order decides pass/fail; every latch is
# bounded at 60 s and the pass cap pins termination (each re-pass consumes one
# real retirement).
GG = [{"id": "fix", "type": "agent", "goal": "FIXIT-work"},
      {"id": "review", "type": "agent", "after": ["fix"],
       "goal": "REVIEW r5 VERDICT-SEQ r5 HOLD=1 MUSTFIX=mf",
       "rework": {"to": "fix", "max_iters": 2}},
      {"id": "lead", "type": "agent", "goal": "LEAD-work"},
      {"id": "hold", "type": "gate", "after": ["review"],
       "question": "Proceed?", "options": ["go", "stop"],
       "hold_timeout": 1, "default_option": "go"},
      {"id": "wait", "type": "gate", "after": ["lead"]},
      {"id": "publish", "type": "agent", "after": ["hold"],
       "goal": "PUBLISH-work"}]


def drive_settle(root, runs, rid, graph):
    """Lap-6 forcing: park `lead`'s first child and the round-1 (APPROVE)
    child of `review` (the round-0 HOLD child returns normally so the face
    opens), then release BOTH and await both retirements at the FIRST
    `_sched_tick` read of review after its re-drive (two submitted review
    lanes). No record and no decision is replaced; no sleep decides
    anything."""
    r = runs / rid
    graph[4]["wait"] = {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                       str(r / "nodes/publish.json")],
                        "every_s": 1, "timeout_s": 8}
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    armed = {n: threading.Event() for n in ("lead", "review")}
    release = {n: threading.Event() for n in armed}
    futs = {"lead": [], "review": []}
    forced = []
    calls = []
    real_tpe = wf.ThreadPoolExecutor
    orig_child, orig_rec = wf.run_child, wf.node_rec

    class _Pool(real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__ \
                    and fn.__defaults__[0]["id"] in futs:
                futs[fn.__defaults__[0]["id"]].append(fut)
            return fut

    def child(meta, node, *a, **kw):
        res = orig_child(meta, node, *a, **kw)
        nid = node["id"]
        if nid == "lead" or (nid == "review" and res["status"] == "done"
                             and not wf._rework_hold(res)):
            assert not armed[nid].is_set(), f"duplicate {nid} answer"
            assert res["status"] == "done", res
            armed[nid].set()
            if not release[nid].wait(60):
                raise AssertionError(
                    f"legG: parked lane {nid} never released within 60s — the "
                    "node_rec forcing hook never reached the re-driven "
                    "carrier's pass-head read")
        return res

    def record(run, node, byid, *a, **kw):
        fr = sys._getframe(1)
        if (fr.f_code.co_name == SCHED_FRAME and node["id"] == "review"
                and len(futs["review"]) == 2 and not forced):
            loc = fr.f_locals
            assert not loc["pump_mode"], "legG: forcing fired inside a pump pass"
            assert dict(loc["_live_ids"]) == {"review": 1, "lead": 1}, \
                f"legG: both victim lanes must be live at the forced pass head: {loc['_live_ids']}"
            for nid in ("lead", "review"):
                if not armed[nid].wait(60):
                    raise AssertionError(
                        f"legG: lane {nid} never armed within 60s — its "
                        "parked child never produced the expected answer")
                release[nid].set()
                futs[nid][-1].result(timeout=60)
            out = orig_rec(run, node, byid, *a, **kw)
            assert out[0] == "done" and out[1]["output"]["verdict"] == "approve" \
                and not loc["_live_ids"], out
            forced.append(loc["_pass_no"][0])
            return out
        return orig_rec(run, node, byid, *a, **kw)

    def profile(frame, event, arg):
        if frame.f_code.co_name == SCHED_FRAME and event == "call":
            calls.append(1)
            assert len(calls) < 100, \
                "legG: pass storm — staleness re-passes must consume retirements"

    err = None
    try:
        sys.setprofile(profile)
        with patch.object(wf, "ThreadPoolExecutor", _Pool), \
                patch.object(wf, "run_child", child), \
                patch.object(wf, "node_rec", record), \
                patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    except AssertionError as exc:
        err = str(exc)
    finally:
        sys.setprofile(None)
        wf.run_child, wf.node_rec = orig_child, orig_rec
        wf.ThreadPoolExecutor = real_tpe
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return bool(forced), err


root, runs = fresh("settle_before_park")
forced_once, gerr = drive_settle(root, runs, "settle_before_park", GG)
o = observe(root, runs, "settle_before_park")
settled = ev_ix(o["ev"], "node.rework_settled", node="review")
held = ev_ix(o["ev"], "gate.held", node="hold")
auto = ev_ix(o["ev"], "gate.auto_released", node="hold")
wpark = ev_ix(o["ev"], "gate.parked", node="wait")
wtimeout = ev_ix(o["ev"], "gate.wait_timeout", node="wait")
wrel = [i for i in ev_ix(o["ev"], "gate.released", node="wait")
        if o["ev"][i].get("by") == "check"]
pstart = ev_ix(o["ev"], "node.started", node="publish")
check("legG the second-round APPROVE and the lead retire were really forced "
      "mid-pass (hook fired, both lanes retired)",
      forced_once and gerr is None, gerr)
check("legG the settled APPROVE is announced exactly once, never as a hold",
      len(settled) == 1 and all(o["ev"][i].get("verdict") != "hold"
                                for i in settled),
      (settled, [o["ev"][i].get("verdict") for i in settled]))
check("legG the due hold was served BEFORE the later-declared machine gate "
      "parked, publish started while that gate pumped, and the gate released "
      "on the real publish receipt (missing or misordered: node.rework_settled@%s "
      "gate.held@%s gate.auto_released@%s gate.parked@%s node.started publish@%s "
      "gate.released by=check@%s, gate.wait_timeout@%s)"
      % (settled, held, auto, wpark, pstart, wrel, wtimeout),
      len(held) == len(auto) == len(wpark) == len(wrel) == len(pstart) == 1
      and not wtimeout
      and settled[0] < held[0] < auto[0] < wpark[0] < pstart[0] < wrel[0],
      {"settled": settled, "held": held, "auto": auto, "wait_park": wpark,
       "wait_timeout": wtimeout, "publish_started": pstart, "wait_release": wrel})
c = counts(o["lines"], fix="FIXIT-work", review="REVIEW r5", lead="LEAD-work",
           publish="PUBLISH-work")
check("legG honest totals: two fixer and two reviewer starts, one lead, one "
      "publish, run closes done",
      c == {"fix": 2, "review": 2, "lead": 1, "publish": 1}
      and o["status"] == "done", (c, o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ---------------- legs (h)/(i): a FINAL record read after retirement is RUNNING
# est-sy342.29 lap-6 review HOLDs (must_fix (a)×2), ports of
# the reviewer's r29 forcings (a retirement-window probe, modes
# `partial-gate` and `budget-metered`) in leg G's hook shape. A lane live at
# its liveness sample that retires BEFORE its record is read has a FINAL
# record in hand (the pop proves the commit landed) — a pin that outlives its
# reason still calls it running: leg H parks a receipt wait without its pump
# (the after_partial hold never gets its turn; the wait times out), leg I
# closes the RunBudget ledger without the retired lane's committed refusal.
# Both legs pin main's BEHAVIOR — served hold order / closed ledger — at the
# same forcing point; nothing else about the graphs differs.

# ------------------------------------------------------------- leg (h): partial-gate
PG = [{"id": "tail", "type": "agent", "goal": "OK tail"},
      {"id": "lead", "type": "agent", "goal": "LEAD-work"},
      {"id": "hold", "type": "gate", "after": ["tail"], "after_partial": True,
       "question": "Proceed?", "options": ["go", "stop"],
       "hold_timeout": 1, "default_option": "go"},
      {"id": "wait", "type": "gate", "after": ["lead"]},
      {"id": "publish", "type": "agent", "after": ["hold"], "goal": "PUBLISH-work"}]


def drive_windows(rid, graph, parked, victims, wait_at=False, seed_budget=False,
                  drain_join=(), child_results=None, vacate_fn=None, late=False):
    """Reviewer's retirement-window forcings in this file's harness.

    Parked lanes block at their FIRST launch and are released only when the
    scheduler is mid-`_sched_tick` about to read the first victim's record;
    every parked lane retires (commits its final record, pops its live-id)
    inside that read. The run then closes under its unpatched terminal
    quiescence. Returns (forced_fired, run_error). vacate_fn(node_id,
    child_result) -> the status the lane's FIRST child result must carry —
    checks the fake's honesty, never scheduler internals.

    late=True ports the banked r29 `late` mode (est-sy342.57): the parked
    lanes instead commit-and-retire inside the TERMINAL `_live()` call of
    the pass that already computed its ready list — after the ready/re-pass
    check, before liveness is read — observed on the banked sys.setprofile
    seam (never a sleep, never a caught window). The pass keeps its stale
    unsettled read; the leg then asserts what the run does with it.
    """
    real_tpe = wf.ThreadPoolExecutor
    orig_child, orig_rec = wf.run_child, wf.node_rec
    orig_drain = wf._cascade_drain
    root, runs = fresh(rid)
    run = runs / rid
    if wait_at:
        graph[3]["wait"] = {
            "until_argv": [sys.executable, "-c", CHECK_DONE,
                           str(run / "nodes/publish.json")],
            "every_s": 1, "timeout_s": 5}
    (run / "graph.json").write_text(json.dumps({"nodes": graph}))
    if seed_budget:
        # Isolated prior spend exactly as the reviewer's forcing and
        # test_run_budget_3acn.py: real state.db rows, unpatched RunBudget.
        with sqlite3.connect(root / "state.db") as db:
            db.execute(
                "CREATE TABLE sessions (title TEXT, model TEXT,"
                " input_tokens INTEGER, output_tokens INTEGER,"
                " cache_read_tokens INTEGER, reasoning_tokens INTEGER,"
                " api_call_count INTEGER, tool_call_count INTEGER,"
                " estimated_cost_usd REAL, last_activity_at TEXT,"
                " last_activity_description TEXT, ended_at TEXT,"
                " started_at TEXT)")
            db.executemany(
                "INSERT INTO sessions (title, model, input_tokens,"
                " output_tokens, api_call_count, tool_call_count,"
                " last_activity_at, started_at)"
                " VALUES (?, 'test-model', 600, 400, 1, 1,"
                " '2026-10-15T12:00:00', '2026-10-15T11:00:00')",
                ((f"wf:{rid}:{n['id']}",) for n in graph))

    armed = {n: threading.Event() for n in parked}
    release = {n: threading.Event() for n in parked}
    futs = {}
    fired = []
    err = [None]

    def child(meta, node, *a, **kw):
        nid = node["id"]
        if child_results is not None and nid in child_results:
            res = dict(child_results[nid])
        else:
            res = orig_child(meta, node, *a, **kw)
        if nid in armed and not armed[nid].is_set():
            want = vacate_fn(nid, res) if vacate_fn else "done"
            assert res["status"] == want, \
                f"leg: lane {nid} first child status {res}"
            armed[nid].set()
            assert release[nid].wait(60), f"leg: parked lane {nid} never released"
        return res

    def record(r, node, byid, *a, **kw):
        fr = sys._getframe(1)
        if (fr.f_code.co_name == SCHED_FRAME and node["id"] == victims[0]
                and not fired and victims[0] in futs):
            loc = fr.f_locals
            assert loc["_live_ids"].get(victims[0]) == 1 \
                and not futs[victims[0]].done(), \
                f"leg: lane {victims[0]} was not live at the pass head"
            if not late:
                for nid in reversed(parked):
                    assert armed[nid].wait(60), f"leg: lane {nid} never armed"
                    release[nid].set()
                    futs[nid].result(timeout=60)
            out = orig_rec(r, node, byid, *a, **kw)
            want = vacate_fn(node["id"], None) if vacate_fn else "done"
            if late:
                # The banked `late` window: the commit-and-retire rides the
                # terminal _live() seam (profile below), so this pass keeps
                # its stale unsettled read — return exactly that read.
                fired.append(loc["_pass_no"][0])
                return out
            assert out[0] == want and not loc["_live_ids"], \
                f"leg: {node['id']} read {out[0]} not final at the read"
            fired.append(loc["_pass_no"][0])
            return out
        return orig_rec(r, node, byid, *a, **kw)

    late_fire = []

    def profile(frame, event, arg):
        # Banked r29 `late` forcing: the retire seam
        # sits INSIDE the terminal _live() call of the scheduler pass — the
        # caller frame has its `ready` list computed (the ready/re-pass check
        # is behind it) and its states still unsettled for the victim. The
        # caller is read as frame.f_back (the call event pushes the callee
        # before the profiler runs — sys._getframe(1) inside the callback
        # answers the callee on 3.14; f_back is the stable form).
        if threading.current_thread() is not threading.main_thread():
            return
        if frame.f_globals is not wf.__dict__:
            return
        if event != "call" or frame.f_code.co_name != LIVE_FRAME:
            return
        parent = frame.f_back
        if parent is None or parent.f_code.co_name != SCHED_FRAME:
            return
        loc = parent.f_locals
        if not (late and fired and not late_fire
                and "ready" in loc and loc["ready"] == []):
            return
        v = victims[0]
        assert loc["states"][v] in ("pending", "running"), \
            f"leg-late: seam reached with {v} already settled ({loc['states'][v]}) — forcing missed the window"
        assert loc["_live_ids"].get(v) == 1 and not futs[v].done(), \
            f"leg-late: {v} was not live at the terminal liveness read"
        for nid in reversed(parked):
            assert armed[nid].wait(60), f"leg-late: lane {nid} never armed"
            release[nid].set()
            futs[nid].result(timeout=60)
        late_fire.append({"pass": loc["_pass_no"][0],
                          "stale_state": loc["states"][v]})

    def drain(*a, **kw):
        if drain_join and any(n in futs for n in drain_join):
            for n in drain_join:
                if n in futs:
                    futs[n].result(timeout=60)
            dr = list(drain_join)
            drain_join.clear()
            drain_join.extend(dr)
            drain_join[:] = []
        return orig_drain(*a, **kw)

    class _Pool(real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__:
                futs[fn.__defaults__[0]["id"]] = fut
            return fut

    (run / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                              "concurrency": 4}))
    env = pin_env(dict(os.environ, WF_MAX_PARALLEL="8", WF_NOTIFY="0",
                       WF_ALLOW_CONFLICT="1"), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    with patch.object(wf, "ThreadPoolExecutor", _Pool), \
            patch.object(wf, "run_child", child), \
            patch.object(wf, "node_rec", record), \
            patch.object(wf, "_cascade_drain", drain), \
            patch.dict(os.environ, env, clear=True):
        try:
            if late:
                sys.setprofile(profile)
            wf.main(rid)
        except SystemExit:
            pass
        except BaseException as exc:
            err[0] = exc
        finally:
            if late:
                sys.setprofile(None)
            for evx in (list(armed.values()) + list(release.values())):
                evx.set()
            for th in threading.enumerate():
                if th is not threading.current_thread() and not th.daemon:
                    th.join(timeout=10)
            if wf._LOCK_FD is not None:
                os.close(wf._LOCK_FD)
                setattr(wf, "_LOCK_FD", None)
            wf._EXIT_WRITTEN[0] = False
    return root, runs, bool(fired), err[0], late_fire


# Leg H starts at the child-result boundary. Harvest itself is exercised by
# test_harvest_cap_retry_ggqs.py; this leg tests what the scheduler does with
# the resulting final partial. The runner still commits and retires both lanes.
root, runs, h_forced, herr, _ = drive_windows(
    "partial_gate_29", [dict(n) for n in PG], parked=["tail", "lead"],
    victims=["tail"], wait_at=True,
    child_results={
        "tail": {"status": "partial", "error_class": "cap_exhausted", "ms": 0,
                 "harvest": {"declared_status": None}, "remaining": [],
                 "output": {"result": "census-complete"}},
        "lead": {"status": "done", "ms": 0, "output": {"result": "ready"}},
    },
    vacate_fn=lambda nid, res: "partial" if nid == "tail" else "done")
o = observe(root, runs, "partial_gate_29")
held = ev_ix(o["ev"], "gate.held", node="hold")
auto = ev_ix(o["ev"], "gate.auto_released", node="hold")
wpark = ev_ix(o["ev"], "gate.parked", node="wait")
wtimeout = ev_ix(o["ev"], "gate.wait_timeout", node="wait")
wrel = [i for i in ev_ix(o["ev"], "gate.released", node="wait")
        if o["ev"][i].get("by") == "check"]
pstart = ev_ix(o["ev"], "node.started", node="publish")
check("legH the harvested final partial and the lead's done retired before "
      "their records were read (hook fired, both lanes retired, no pass storm)",
      h_forced and herr is None, herr)
check("legH the after_partial hold is SERVED: held < auto-released < wait "
      "parked < publish started (inside the pump) < wait released on the real "
      "receipt, and the wait never times out (missing or misordered: "
      "gate.held@%s gate.auto_released@%s gate.parked@%s node.started publish@%s "
      "gate.released by=check@%s, gate.wait_timeout@%s)"
      % (held, auto, wpark, pstart, wrel, wtimeout),
      len(held) == len(auto) == len(wpark) == len(wrel) == len(pstart) == 1
      and not wtimeout
      and held[0] < auto[0] < wpark[0] < pstart[0] < wrel[0],
      {"held": held, "auto": auto, "wait_park": wpark, "wait_timeout": wtimeout,
       "publish_started": pstart, "wait_release": wrel})
starts_h = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("tail", "lead", "publish")}
check("legH honest totals: one start per lane and the run closes done — main's "
      "outcome for the same bytes",
      starts_h == {"tail": 1, "lead": 1, "publish": 1} and o["status"] == "done",
      (starts_h, o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ---------------------------------------------------------- leg (i): budget-metered
BM = [{"id": "cap", "type": "agent", "goal": "OK cap", "budget": {"tokens": 1000}},
      {"id": "tail", "type": "agent", "goal": "OK tail", "budget": {"tokens": 1000}}]
root, runs, i_forced, ierr, _ = drive_windows(
    "budget_metered_29", [dict(n) for n in BM], parked=["tail"],
    victims=["tail"], seed_budget=True, drain_join=["cap"],
    vacate_fn=lambda nid, res: "failed" if nid == "tail" else None)
o = observe(root, runs, "budget_metered_29")
r = runs / "budget_metered_29"
refused = ev_named(o["ev"], "dispatch.refused")
check("legI two real unpatched RunBudget refusals were forced, cap committed "
      "before the scan and tail retired after its sample before its read",
      i_forced and ierr is None
      and {e.get("node") for e in refused
           if e.get("error_class") == "budget_exhausted"} == {"cap", "tail"},
      (i_forced, ierr, [(e.get("node"), e.get("error_class")) for e in refused]))
ledger_i = json.loads((r / "budget_ledger.json").read_text()) \
    if (r / "budget_ledger.json").exists() else {}
recs_i = {n["id"]: wf.node_rec(r, n, {x["id"]: x for x in BM})[0] for n in BM}
check("legI the closed ledger names BOTH metered refusals — exhausted_nodes "
      "['cap','tail'] with both durable records failed (a retired lane's "
      "committed refusal is not 'running' and not never-launched)",
      ledger_i.get("exhausted_nodes") == ["cap", "tail"]
      and recs_i == {"cap": "failed", "tail": "failed"},
      (ledger_i.get("exhausted_nodes"), recs_i))
exit_i = json.loads((r / "runner_exit.json").read_text())
check("legI the run still closes budget_exhausted",
      exit_i.get("reason") == "budget_exhausted", exit_i)
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------- leg (j): the banked `late` window
# est-sy342.57 (PR #827 review followups[0], a captured review
# table row `late`): the worker commits its done record and retires AFTER
# the pass's ready/re-pass check but BEFORE the terminal `_live()` read.
# Port of the banked retirement-window forcing: the sys.setprofile seam
# fires the commit-and-retire inside the terminal liveness call of the pass
# whose ready list is already computed and whose states still hold the
# victim's stale unsettled read. The complementary stale-window on the
# terminal-verdict side must NOT close the run `graph stuck` over a durable
# done record: the staleness re-pass (est-sy342.57, not a settle re-read —
# est-sy342.106 item 2) consumes the retirement and the run settles. Red at origin/main 3cbc7bb4 (the run closes `failed`,
# runner_exit reason `graph stuck`, while the done record is durable).
LATE = [{"id": "tail", "type": "agent", "goal": "OK tail"},
        {"id": "report", "type": "agent", "after": ["tail"], "goal": "REPORT-work"}]
root, runs, j_forced, jerr, jfire = drive_windows(
    "late_window_57", [dict(n) for n in LATE], parked=["tail"],
    victims=["tail"], late=True)
o = observe(root, runs, "late_window_57")
rj = runs / "late_window_57"
exit_j = json.loads((rj / "runner_exit.json").read_text()) \
    if (rj / "runner_exit.json").exists() else {}
rec_j = wf.node_rec(rj, LATE[0], {x["id"]: x for x in LATE})[0]
starts_j = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("tail", "report")}
check("legJ the late window was really forced: exactly one commit-and-retire "
      "inside the terminal _live() of the pass past its ready computation, "
      "with the victim live and its pass states unsettled at the seam",
      j_forced and jerr is None and len(jfire) == 1
      and isinstance(jfire[0].get("pass"), int)
      and jfire[0]["stale_state"] in ("pending", "running"),
      (j_forced, jerr, jfire))
check("legJ the victim's done record is durable and it started exactly once "
      "(the retirement carried a final commit; no re-launch)",
      rec_j == "done" and starts_j.get("tail") == 1,
      (rec_j, starts_j))
check("legJ the stale unsettled read does not close the run `graph stuck`: "
      "the staleness re-pass consumes the retirement and the run closes done",
      o["status"] == "done" and exit_j.get("reason") == "done",
      (o["status"], exit_j.get("reason")))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------- leg (k): an un-advanceable face
# est-sy342.57 B1 (HOLD on head c2842edf): the terminal guard must re-pass on
# the ONE staleness predicate the pass already owns — `_retired_after_sample()`
# — not on every pending/running absent id whose record reads settled. The
# rework pass deliberately writes `running` over not-live ids with settled
# records (cone freeze, fixing-phase target holds) while a face is open; on an
# un-advanceable face the broader predicate hot-spins the pump forever and the
# #804 mf1 fall-through never lands. Port of the reviewer probe
# (nested review loops; the graph is validator-clean and
# the runner is otherwise UNPATCHED): the only seam is a counting `node_rec`
# wrapper that raises once `_sched_tick` itself has taken `read_cap` record
# reads. A live pass re-reads every node at its head, so real progress adds
# ~one read per node per pass, while a spinning fall-through trips the cap in
# seconds. The cap replaces no record and no verdict — it bounds the leg,
# never the engine. Red at c2842edf: the cap trips and the run never closes;
# with the staleness gate the run closes `graph stuck` well inside the bound,
# exactly like origin/main.
# est-sy342.106 item 3: the totals check's interleaving used to be decided by
# SLEEP ORDER (C1 SLEEP 2 against T SLEEP 1): a seat whose C1-approve chain
# won the pass produced T:1 with C2 skipped (run `done`) or C2 started with T
# never re-driven, so the leg went red or green at cadence. C1's FIRST child
# now parks and releases at the first pass-head read of C2's committed verdict
# — an event latch that pins the release instant at any cadence (the two legal
# closed interleavings downstream are asserted as a disjunction).
KCAP = 1000
# The graph's own round bounds: A is re-driven by C1's rework (max_iters 2), T
# by C2's (max_iters 3). A node may therefore start at most 1 + max_iters times
# — the CHURN bound the leg asserts, in place of the exact per-node totals the
# first version pinned (a cadence bet: hosted observed a third closed shape at
# {A:2, C1:3, T:3, C2:2, report:0} on 096e23e2).
FS = [
    {"id": "A", "type": "agent", "goal": "VERDICT-SEQ a HOLD=1 MUSTFIX=x"},
    {"id": "C1", "type": "agent", "after": ["A"],
     "goal": "REVIEW c1 SLEEP 2 VERDICT-SEQ c1 HOLD=1 MUSTFIX=m1",
     "rework": {"to": "A", "max_iters": 2}},
    {"id": "T", "type": "agent", "after": ["A"], "goal": "T-work SLEEP 1",
     "when": "out.A.verdict == 'hold'", "on_skip": "prune",
     # est-orcj9.18.1 (#927): the rework can re-pass A to a non-hold verdict,
     # and then T prunes under green C2/report (hosted cadence, run
     # 48411547015 shard 7) — a closed shape the leg must tolerate. The skip
     # is incidental to what legK pins (boundedness + settle); pay the ledger
     # explicitly so the close stays `done` on every interleaving.
     "skip_ok": True},
    {"id": "C2", "type": "agent", "after": ["T"],
     "goal": "REVIEW c2 VERDICT-SEQ c2 HOLD=99 MUSTFIX=m2",
     "rework": {"to": "T", "max_iters": 3}},
    {"id": "report", "type": "agent", "after": ["C2"], "goal": "REPORT-work"},
]


def drive_bounded(rid, graph, read_cap, park_node=None,
              release_on_verdict_of=None, seeds=None, pre=None):
    """Run `graph` on fake CLI children with a counting node_rec hook (raises
    after `read_cap` reads taken directly by `_sched_tick`).    `seeds` writes literal
    files into the run dir before the launch (path -> text); `pre` is a hook
    called with the run dir (the seeded-board leg writes its records with the
    engine's own save_node, so the bytes cannot drift from what a real commit
    would have written). Either way the board is seeded by hand instead of
    being reached at one cadence. Returns (root, runs, error, reads).

    est-sy342.106 item 3: when `park_node` is named its FIRST child parks
    (answer produced, commit held) and releases — synchronously, on the
    scheduler thread — the first time a scheduler pass-head read of
    `release_on_verdict_of` returns a COMMITTED verdict (`done`/`partial`/
    `failed`; a prune-commit's `skipped` read cannot arm, and the read is
    frame-gated to `_sched_tick` so wake-path reads never fire it between
    passes): the commit is durable, every verdict downstream is still
    ahead, and the flip cannot have happened yet — it needs the parked
    lane's own commit, which this latch is holding. Without the park the
    leg's totals were a SLEEP-order bet (C1 SLEEP 2 against T SLEEP 1): a
    seat whose C1-approve chain won the pass closed the run `done` with C2
    skipped, or started C2 with T never re-driven, so the leg went red or
    green at cadence rather than at law. The latch pins the RELEASE
    instant; downstream the engine still has more than one legal closed
    interleaving, so the leg asserts what every cadence shares — the run
    closes inside the budget with every record terminal and the rework
    ledger settled, and no node churns past its graph-declared round —
    rather than a pinned totals disjunction. (Two earlier latch variants
    lost the ordering at this seat: arming on the first LIVE sighting armed
    at the launch claim — before T's done was durably read — and an
    un-framed done-read let a wake-path read fire the latch between
    passes.)"""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    for _rel, _text in (seeds or {}).items():
        _p = r / _rel
        _p.parent.mkdir(parents=True, exist_ok=True)
        _p.write_text(_text)
    if pre is not None:
        pre(r)
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False

    class BoundedCut(Exception):
        pass

    orig_rec = wf.node_rec
    orig_child = wf.run_child
    reads = [0]
    armed = threading.Event()
    park_release = threading.Event()
    parked_fut = [None]
    released = [False]
    park_err = []

    def child_wrapper(meta, node, *a, **kw):
        if park_node and node["id"] == park_node and parked_fut[0] is None:
            def child():
                res = orig_child(meta, node, *a, **kw)
                armed.set()
                if not park_release.wait(60):
                    park_err.append(
                        f"force: parked lane {park_node} never released "
                        f"within 60s — no scheduler pass ever read "
                        f"{release_on_verdict_of} while it was live")
                    park_release.set()
                return res
            parked_fut[0] = wf.ThreadPoolExecutor(1).submit(child)
            return parked_fut[0]
        return orig_child(meta, node, *a, **kw)

    def rec(rn, n, byid, *a, **kw):
        if sys._getframe(1).f_code.co_name == SCHED_FRAME:
            reads[0] += 1
            if reads[0] > read_cap:
                raise BoundedCut(f"force: {reads[0]} _sched_tick record reads "
                                 f"(cap {read_cap}) — the pump never closed "
                                 f"the run (hot spin)")
        out = orig_rec(rn, n, byid, *a, **kw)
        if (park_node and not released[0] and n["id"] == release_on_verdict_of
                and sys._getframe(1).f_code.co_name == SCHED_FRAME
                and out[0] in ("done", "partial", "failed")):
            # Event latch, not a window: the scheduler pass head reads the
            # release node's OWN committed verdict (`skipped` reads as
            # `skipped`, never `done` — a prune cannot arm this). The commit
            # is durable, every verdict downstream is still ahead, and the
            # flip cannot have happened yet: it needs the parked lane's
            # commit, which this latch is holding. Releasing here
            # deterministically orders the release node's face-open, the
            # parked lane's HOLD read, the one-pass co-launch of both face
            # re-drives, and the later re-drive's post-flip prune.
            released[0] = True
            assert armed.wait(60), "force: parked lane never armed"
            park_release.set()
            parked_fut[0].result(timeout=60)
        return out

    wf.node_rec = rec
    wf.run_child = child_wrapper
    err = [None]
    try:
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    except BoundedCut as c:
        err[0] = c
    finally:
        park_release.set()
        if parked_fut[0] is not None:
            try:
                parked_fut[0].result(timeout=60)
            except Exception:
                pass
        wf.node_rec = orig_rec
        wf.run_child = orig_child
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    if park_err and err[0] is None:
        err[0] = Cut("; ".join(park_err))
    return root, runs, err[0], reads[0]


root, runs, kerr, kreads = drive_bounded(
    "face_stuck_57", [dict(n) for n in FS], KCAP,
    park_node="C1", release_on_verdict_of="C2")
o = observe(root, runs, "face_stuck_57")
rk = runs / "face_stuck_57"
exit_k = json.loads((rk / "runner_exit.json").read_text()) \
    if (rk / "runner_exit.json").exists() else {}
starts_k = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("A", "C1", "T", "C2", "report")}
recs_k = {n["id"]: wf.node_rec(rk, n, {x["id"]: x for x in FS})[0]
          for n in FS}
# The forcing pins the RELEASE instant (C2's first committed HOLD read at a
# scheduler pass head, while C1's own HOLD is still parked). Downstream the
# engine may legally take several closed interleavings — which one happens is
# the SLEEP-ordered coin the pre-forcing leg bet on — so the leg asserts the
# INVARIANT every cadence shares and the round-derived CHURN bound, not exact
# per-node totals (HOLD 7561446440 B1: the pinned totals left a third closed
# shape unadmitted, and the same latch trips the read cap over origin/main's
# engine too — the hot spin is an engine face state, not this leg's forcing).
ev_c2_start = ev_ix(o["ev"], "node.started", node="C2")
ev_t_done = ev_ix(o["ev"], "node.finished", node="T")
_fails_before_k = fails
check("legK the forcing held: C2's FIRST start is observed by the scheduler "
      "only after T's record is already terminal (the park spanned T's "
      "first death), and the run closed inside the read budget",
      kerr is None and ev_c2_start and ev_t_done
      and min(ev_t_done) < min(ev_c2_start)
      and kreads < KCAP,
      (kerr, ev_c2_start, ev_t_done, kreads))
if fails > _fails_before_k:
    print("legK: the anchor is red — the release instant was not pinned, so "
          "the shape assertions downstream would prove nothing; stopping the "
          "leg", flush=True)
    shutil.rmtree(root, ignore_errors=True)
else:
    check("legK the run CLOSES inside the read budget on every closed "
          "interleaving (never on the hot-spin cap): a terminal record for "
          "every node, A/C1 done, and either the downstream chain ran (`report` "
          "done) or the prune cascade paid it (T/C2/report skipped): a rework "
          "face anchored on its fixer's committed skip settles instead of "
          "re-driving a lane that can only re-commit that skip (the settle "
          "releases the frozen cone, so the downstream chain runs; red at "
          "096e23e2: the run hit the cap with T `skipped` and report "
          "`pending`, 16k re-skips)",
          kerr is None and kreads < KCAP
          and o["status"] == "done" and exit_k.get("reason") == "done"
          and recs_k["A"] == "done" and recs_k["C1"] == "done"
          and recs_k["T"] in ("done", "skipped")
          and recs_k["C2"] in ("done", "skipped")
          and recs_k["report"] in ("done", "skipped")
          and (recs_k["report"] == "done"
               or (recs_k["T"] == "skipped" and recs_k["C2"] == "skipped"))
          and not (rk / "rework" / "C2.json").exists()
          and not (rk / "rework" / "C1.json").exists(),
          (kerr, o["status"], exit_k.get("reason"), recs_k, kreads))
    check("legK the churn is bounded by the graph's OWN round bounds (one fix "
          "plus one lane per declared round: A/C1 ≤ 1+2, T/C2 ≤ 1+3, and the "
          "un-reworked `report` exactly once when it runs) — no cadence may "
          "reach a round the ledger did not consume",
          starts_k["A"] <= 3 and starts_k["C1"] <= 3
          and starts_k["T"] <= 4 and starts_k["C2"] <= 4
          and starts_k["report"] == (0 if recs_k["report"] == "skipped" else 1),
          (starts_k, kreads))
    shutil.rmtree(root, ignore_errors=True)

# --------------------------- leg (l): the late window with a failed sibling
# H1 of HOLD 7543967638 (port of the banked failed-late probe): the staleness
# gate must sit AHEAD OF EVERY terminal verdict, not only before the stuck
# fall-through. With X durably failed and tail's commit-and-retire landing
# inside the terminal `_live()` of the pass past its ready computation, a
# gate placed late lets the same stale pass draw `blocked by failed` first:
# report never starts and run.blocked names it blocked behind a durably-done
# node (red at 204f0c63). With the gate ahead of the terminal verdicts the
# late run matches the no-late-window run: report starts, and the run closes
# `blocked by failed X` with `blocked: []`.
FL = [{"id": "X", "type": "agent", "goal": "X-work"},
      {"id": "pre", "type": "agent", "goal": "pre-work SLEEP 1"},
      {"id": "tail", "type": "agent", "after": ["pre"], "goal": "OK tail"},
      {"id": "report", "type": "agent", "after": ["tail"], "goal": "REPORT-work"}]
root, runs, l_forced, lerr, lfire = drive_windows(
    "failed_late_57", [dict(n) for n in FL], parked=["tail"],
    victims=["tail"], late=True,
    child_results={"X": {"status": "failed", "error_class": "declared_failure",
                         "ms": 0, "error": "legL: X declared failure"}})
o = observe(root, runs, "failed_late_57")
rl = runs / "failed_late_57"
exit_l = json.loads((rl / "runner_exit.json").read_text()) \
    if (rl / "runner_exit.json").exists() else {}
starts_l = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("X", "pre", "tail", "report")}
blk_l = [e for e in o["ev"] if e.get("event") == "run.blocked"]
check("legL the late window was really forced on a failed-sibling shape: "
      "exactly one commit-and-retire inside the terminal _live() of the pass "
      "past its ready computation, with the victim live and its pass states "
      "unsettled at the seam",
      l_forced and lerr is None and len(lfire) == 1
      and isinstance(lfire[0].get("pass"), int)
      and lfire[0]["stale_state"] in ("pending", "running"),
      (l_forced, lerr, lfire))
check("legL the stale pass re-passes BEFORE drawing any terminal verdict: "
      "report starts and the closed run.blocked row is blocked [] / "
      "unconverged [] — the no-late-window outcome (red at 204f0c63: report "
      "never starts, blocked ['report'])",
      len(blk_l) == 1
      and blk_l[-1].get("failed") == ["X"]
      and blk_l[-1].get("blocked") == []
      and blk_l[-1].get("unconverged") == []
      and starts_l["report"] == 1,
      (starts_l, [ {k: e.get(k) for k in ("failed", "blocked", "unconverged")}
                   for e in blk_l]))
recs_l = {n["id"]: wf.node_rec(rl, n, {x["id"]: x for x in FL})[0] for n in FL}
check("legL honest totals: every lane started exactly once, pre/tail/report "
      "durable done, X failed, and the run closes blocked by failed X",
      starts_l == {"X": 1, "pre": 1, "tail": 1, "report": 1}
      and recs_l == {"X": "failed", "pre": "done", "tail": "done",
                     "report": "done"}
      and o["status"] == "failed"
      and exit_l.get("reason") == "blocked by failed X",
      (starts_l, recs_l, o["status"], exit_l.get("reason")))
shutil.rmtree(root, ignore_errors=True)

# ----------------------- leg (m): the deferred-hold re-entry on a stale pass
# est-sy342.106 item 1 (PR #902 follow-up; port of the banked
# deferred-hold probe): gate G is
# announced while `tail` is live, so it DEFERS (est-sy342.31 — a hold defers
# for the lane's sake and binds DESCENDANTS, never siblings). tail then
# commits-and-retires inside the terminal `_live()` of the pass past ready
# (the banked r29 `late` seam). With the est-sy342.57 re-pass guard BELOW the
# deferred-hold re-entry, that stale quiescent pass parks G and the run exits
# `held at G` while `report` — independently runnable on tail's durable done
# — never starts. Red at origin/main 4c902508 (the probe: late-window run
# exits `held at G`, report 0 starts, record pending; the no-late control
# starts report once). With the guard ahead of the re-entry the pass
# re-derives, report starts, and the run still parks at G — the fix delays
# the park, it does not dissolve it.
DEF106 = [{"id": "G", "type": "gate", "question": "hold? answer go",
           "options": ["go"]},
          {"id": "pre", "type": "agent", "goal": "pre-work SLEEP 1"},
          {"id": "tail", "type": "agent", "after": ["pre"], "goal": "OK tail"},
          {"id": "report", "type": "agent", "after": ["tail"],
           "goal": "REPORT-work"},
          {"id": "post", "type": "agent", "after": ["G"], "goal": "POST-work"}]
root, runs, m_forced, merr, mfire = drive_windows(
    "deferred_hold_106", [dict(n) for n in DEF106], parked=["tail"],
    victims=["tail"], late=True)
o = observe(root, runs, "deferred_hold_106")
rm = runs / "deferred_hold_106"
exit_m = json.loads((rm / "runner_exit.json").read_text()) \
    if (rm / "runner_exit.json").exists() else {}
rec_m = wf.node_rec(rm, DEF106[2], {x["id"]: x for x in DEF106})[0]
starts_m = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("pre", "tail", "report", "post")}
check("legM the late window was forced on the pass that had DEFERRED the "
      "gate: exactly one commit-and-retire inside the terminal _live() of a "
      "pass past its ready computation, victim live and its pass states "
      "unsettled at the seam",
      m_forced and merr is None and len(mfire) == 1
      and isinstance(mfire[0].get("pass"), int)
      and mfire[0]["stale_state"] in ("pending", "running"),
      (m_forced, merr, mfire))
check("legM the stale quiescent pass does NOT park the deferred hold over "
      "the retirement: the re-pass reads tail's durable done and launches "
      "the independent sibling `report` before the run parks at G (a hold "
      "binds DESCENDANTS, never siblings — red at origin/main: exit `held "
      "at G` with report 0 starts and record pending)",
      starts_m.get("report") == 1 and rec_m == "done",
      (starts_m, rec_m, exit_m.get("status"), exit_m.get("reason")))
check("legM honest tail: one start, and the run parks at G only after "
      "re-deriving — the held verdict survives (the guard delays the park, "
      "it does not dissolve it)",
      starts_m.get("tail") == 1 and o["status"] == "held"
      and exit_m.get("reason") == "held at G",
      (starts_m, o["status"], exit_m))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------- leg (n): a deferred hold leads the
# est-sy342.77 (leg-G family, reopened on the second hosted recurrence —
# PR #901 run 48233120662 @40c64e10, shard 6). The order is forced, not
# raced: hold H (no deps) announces on the launch pass and DEFERS (work can
# still move — oaro ruling 3); `pre` then commits-and-retires inside the
# terminal `_live()` seam (the banked r29 `late` window) and `mid` (SLEEP 1)
# keeps the pass quiescent-past-ready until both siblings are durable done.
# The next pass head finds the run truly quiescent with TWO pending gates:
# deferred H and the ready machine gate W (after `mid`, until_argv on
# publish.json — `publish` is H's only successor, so the pump predicate is
# empty exactly while H is starved). At origin/main the pick runs first:
# declaration order cannot save H (deferred holds are excluded from the
# pick), W wins, and its park is SYNCHRONOUS (no pump — the only successor
# is blocked behind the deferred hold itself): W's `gate.wait_timeout` fires
# and it auto-releases with no `by=check` release ever logged, while H's
# dwell burns inside the park — the hosted FAIL order
# `gate.parked < gate.wait_timeout < gate.auto_released < node.started
# publish`. With the re-entry relocated above the pick (guard leading, same
# staleness predicate, same bound), H parks and auto-releases FIRST (its
# deadline already burned), `publish` becomes the pump predicate, and W
# parks WITH the pump: publish starts mid-park, the check passes, and the
# release is `by=check` — the legG contract order restored. Every latch is
# bounded at 60 s; the pass-cap in the other legs stays untouched here.
DEFN = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
         "hold_timeout": 1, "default_option": "go"},
        {"id": "pre", "type": "agent", "goal": "PRE-work"},
        {"id": "mid", "type": "agent", "goal": "MID-work SLEEP 1"},
        {"id": "W", "type": "gate", "after": ["mid"]},
        {"id": "publish", "type": "agent", "after": ["H"],
         "goal": "PUBLISH-work"}]
root, runs, n_forced, nerr, nfire = drive_windows(
    "pick_vs_hold_77", [dict(x) for x in DEFN], parked=["pre"],
    victims=["pre"], late=True, wait_at=True)
o = observe(root, runs, "pick_vs_hold_77")
rn77 = runs / "pick_vs_hold_77"
ev_held = ev_ix(o["ev"], "gate.held", node="H")
ev_hauto = ev_ix(o["ev"], "gate.auto_released", node="H")
ev_park = ev_ix(o["ev"], "gate.parked", node="W")
ev_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_wauto = ev_ix(o["ev"], "gate.auto_released", node="W")
ev_start = ev_ix(o["ev"], "node.started", node="publish")
ev_released = [(i, o["ev"][i].get("by"))
               for i in ev_ix(o["ev"], "gate.released", node="W")]
check("legN the deferral window was forced: exactly one commit-and-retire "
      "inside the terminal _live() of a pass past its ready computation, "
      "victim live and its pass states unsettled at the seam",
      n_forced and nerr is None and len(nfire) == 1
      and isinstance(nfire[0].get("pass"), int)
      and nfire[0]["stale_state"] in ("pending", "running"),
      (n_forced, nerr, nfire))
check("legN the machine gate never timed out: no gate.wait_timeout(W) — "
      "the deferred hold was served BEFORE the pick could park W "
      "synchronously (hosted red order: parked < wait_timeout < "
      "auto_released < node.started publish, no by=check)",
      not ev_tout and not ev_wauto, (ev_tout, ev_wauto))
check("legN W released by CHECK, not by the clock: the FIRST "
      "gate.released(W) carries by=check (the pump until_argv settle); at "
      "most one follow-on release may appear, and it is the park-settle "
      "echo of the same answer (wf.py _settle_park_hold logs gate.released "
      "with no `by` when it settles the already-released hold), never a "
      "timer release",
      ev_released and ev_released[0][1] == "check"
      and len(ev_released) <= 2 and not ev_wauto and not ev_tout,
      ev_released)
check("legN the legG contract order holds: gate.held(H) < "
      "gate.auto_released(H) < gate.parked(W) < node.started(publish) — "
      "the hold leads the park, the park pumps the successor it starved",
      ev_held and ev_hauto and ev_park and ev_start
      and ev_held[0] < ev_hauto[0] < ev_park[0] < ev_start[0]
      and ev_released and ev_park[0] < ev_released[0][0],
      (ev_held, ev_hauto, ev_park, ev_start, ev_released))
check("legN honest tail: publish started exactly once and the run closed "
      "done; pre and mid each started once",
      len(ev_start) == 1 and o["status"] == "done"
      and len(ev_ix(o["ev"], "node.started", node="pre")) == 1
      and len(ev_ix(o["ev"], "node.started", node="mid")) == 1,
      (len(ev_start), o["status"]))
shutil.rmtree(root, ignore_errors=True)

def drive_sib_seam(rid, graph, hold_id="H", live_id="L", park_id="W"):
    """est-oom0c: force the deferred-hold re-entry's guard->serve window.

    The sibling lane is parked after its child answered, so it is live with an
    unsettled 'pending' record when the re-entry calls `_live()`. That call is
    intercepted on the profile seam (caller `_sched_tick`, `_dh` set, stale
    sibling state, sibling still in `_live_ids`): the parked lane is released
    and its retirement awaited (commit + pop + future done) BEFORE `_live()`
    answers False. No record and no scheduler decision is replaced — only
    scheduling is controlled. Returns (root, runs, forcing).
    """
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    real_tpe = wf.ThreadPoolExecutor
    orig_child = wf.run_child
    futs = {}
    fire = []
    armed, release = threading.Event(), threading.Event()
    err = [None]

    class _Pool(real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__:
                futs[fn.__defaults__[0]["id"]] = fut
            return fut

    def child(meta, node, *a, **kw):
        res = orig_child(meta, node, *a, **kw)
        if node.get("id") == live_id and not armed.is_set():
            armed.set()
            if not release.wait(60):
                raise Cut(f"legO-seam: parked lane {live_id} never released")
        return res

    def profile(frame, event, arg):
        if threading.current_thread() is not threading.main_thread():
            return
        if frame.f_globals is not wf.__dict__:
            return
        if event != "call" or frame.f_code.co_name != LIVE_FRAME:
            return
        parent = frame.f_back
        if parent is None or parent.f_code.co_name != SCHED_FRAME:
            return
        loc = parent.f_locals
        if fire or "_dh" not in loc or loc.get("_dh") is None:
            return
        if loc.get("pump_mode"):
            return
        if loc.get("_dh", {}).get("id") != hold_id:
            return
        st = loc.get("states") or {}
        if st.get(live_id) not in ("pending", "running"):
            return
        if not (loc.get("_live_ids") or {}).get(live_id):
            return
        ft = futs.get(live_id)
        if ft is None:
            return
        fire.append({"pass": (loc.get("_pass_no") or [0])[0],
                     "stale_state": st.get(live_id),
                     "was_live": sorted(loc.get("_was_live") or []),
                     "pick_gate_is_none": loc.get("_pick_gate") is None})
        if not armed.wait(60):
            raise Cut(f"legO-seam: lane {live_id} never reached its parked child")
        release.set()
        ft.result(timeout=60)
        fire[-1]["retired_mid_window"] = True

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        with patch.object(wf, "ThreadPoolExecutor", _Pool), \
                patch.object(wf, "run_child", child), \
                patch.dict(os.environ, env, clear=True):
            sys.setprofile(profile)
            try:
                wf.main(rid)
            except SystemExit:
                pass
    except BaseException as exc:  # noqa: BLE001 — leg reports the red row
        err[0] = f"{type(exc).__name__}: {exc}"
    finally:
        sys.setprofile(None)
        release.set()
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return root, runs, {"fire": fire, "err": err[0]}


# ------------------- leg (o): a DEFERRED plain hold never binds a SIBLING gate
# B2 of HOLD 7561446440 (port of the reviewer's banked shape probe
# sibwait/sibwhen). Ordinary unforced runs — no seam, no window. H (no
# deps) announces and DEFERS while `L` is live; L retires, and on that
# quiescent pass the sibling gate W is ready: a machine wait in the first
# shape, a `when`-false gate in the second. Neither has any relation to H, and
# both move without the operator. At origin/main (3/3) the pick runs first: W
# parks and releases `by=timer` and `post` starts (first shape), or W skips and
# the prune cascade commits `node.skipped(post2)` (second) — and only then does
# the run exit `held at H`. At 096e23e2 (3/3) the run exits `held at H` with
# W never parked and post at 0 starts, or with neither the `gate.skipped` nor
# the prune-commit: the pass-head re-entry counted only spawnable AGENTS as
# "can work still move", so a deferred hold bound a SIBLING — exactly what the
# shipped contract forbids (references/grammar.md, Continuous scheduling,
# bd_2026-11-13-oaro ruling 3: "a gate holds its DESCENDANTS, never its
# siblings … the runner returns the `held` verdict only when the rest of the
# graph can no longer progress"). The cure hands the quiescent pass to the pick
# whenever the pick can act on a non-deferred gate; a hold that resolves
# WITHOUT the operator (`hold_timeout` + `default_option`) still leads, because
# its dwell clock is already burning — legN pins that half.
SIB = [{"id": "H", "type": "gate", "question": "hold? answer go",
        "options": ["go"]},
       {"id": "L", "type": "agent", "goal": "L-work SLEEP 1"},
       {"id": "W", "type": "gate", "after": ["L"], "wait": {"wait_s": 1}},
       {"id": "post", "type": "agent", "after": ["W"], "goal": "POST-work"},
       {"id": "ship", "type": "agent", "after": ["H"], "goal": "SHIP-work"}]
root, runs = drive_plain("sibwait_b2", [dict(n) for n in SIB])
o = observe(root, runs, "sibwait_b2")
ro = runs / "sibwait_b2"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wrel = [i for i in ev_ix(o["ev"], "gate.released", node="W")
           if o["ev"][i].get("by") == "timer"]
ev_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_post = ev_ix(o["ev"], "node.started", node="post")
ev_held = ev_ix(o["ev"], "gate.held", node="H")
check("legO a deferred plain hold does not bind its sibling machine gate: W "
      "parks and releases `by=timer` (never on the timeout) and `post` "
      "starts, and only after that does the run exit `held at H` — red at "
      "096e23e2: `held at H` with W never parked and post at 0 starts",
      ev_wpark and ev_wrel and ev_post and not ev_tout
      and o["status"] == "held" and exit_o.get("reason") == "held at H"
      and wf.node_rec(ro, SIB[3], {x["id"]: x for x in SIB})[0] == "done"
      and not ev_ix(o["ev"], "node.started", node="ship"),
      (ev_wpark, ev_wrel, ev_tout, ev_post, exit_o.get("reason")))
shutil.rmtree(root, ignore_errors=True)

SIBW = [{"id": "H", "type": "gate", "question": "hold? answer go",
         "options": ["go"]},
        {"id": "L", "type": "agent", "goal": "L-work SLEEP 1"},
        {"id": "W", "type": "gate", "after": ["L"],
         "question": "Q? answer go", "options": ["go"],
         "when": "out.L.verdict == 'hold'"},
        {"id": "post2", "type": "agent", "after": ["W"], "goal": "POST2-work"},
        {"id": "ship", "type": "agent", "after": ["H"], "goal": "SHIP-work"}]
root, runs = drive_plain("sibwhen_b2", [dict(n) for n in SIBW])
o = observe(root, runs, "sibwhen_b2")
ro = runs / "sibwhen_b2"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
ev_wskip = ev_ix(o["ev"], "gate.skipped", node="W")
ev_pskip = ev_ix(o["ev"], "node.skipped", node="post2")
check("legO and a `when`-false sibling gate skips BEFORE the hold binds "
      "anything: `gate.skipped(W)` and the cascade's `node.skipped(post2)` "
      "are committed and post2's record is `skipped`, then the run exits "
      "`held at H` — red at 096e23e2: `held at H` with neither commit "
      "landed (the hold parked the pass ahead of the pick)",
      ev_wskip and ev_pskip
      and wf.node_rec(ro, SIBW[3], {x["id"]: x for x in SIBW})[0] == "skipped"
      and o["status"] == "held" and exit_o.get("reason") == "held at H",
      (ev_wskip, ev_pskip, exit_o.get("reason")))
shutil.rmtree(root, ignore_errors=True)

# --------- leg (o-seam): the deferred plain hold's guard->serve stale sibling
# est-oom0c: the pass head's ONE staleness guard (est-sy342.29) runs before the
# deferred-hold re-entry, but the re-entry's own `_live()` read can land after
# a sibling lane retired inside that guard->serve window (its _drive committed,
# popped _live_ids and its future completed). The pass then holds a stale
# 'pending' read of the sibling: `_pick_gate` is None (the sibling's successor
# W is not ready on stale states), `_live()` is False, and with no re-check at
# all a plain hold parks pump-less and exits `held at H` before W is ever armed.
# Regression cover: a re-check inside the serve arm alone also passes this leg;
# legO-seam-partial is the one that needs it ahead of the serve decision.
root, runs, seam = drive_sib_seam("sibwait_seam_oom0c",
                                  [dict(n) for n in SIB])
o = observe(root, runs, "sibwait_seam_oom0c")
ro = runs / "sibwait_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wrel = [i for i in ev_ix(o["ev"], "gate.released", node="W")
           if o["ev"][i].get("by") == "timer"]
ev_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_post = ev_ix(o["ev"], "node.started", node="post")
check("legO-seam the guard->serve window was really forced: the re-entry's "
      "`_live()` read ran with the sibling settled after its own sample — one "
      "fire, stale 'pending' state, sibling was-live, retired mid-window, no "
      "seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") in ("pending", "running")
      and seam["fire"][0].get("was_live") == ["L"]
      and seam["fire"][0].get("retired_mid_window") is True,
      (seam, exit_o.get("reason")))
check("legO-seam a deferred plain hold does not park over a stale-unsettled "
      "sibling: W parks and releases `by=timer` (never on the timeout), "
      "`post` starts after that, and only then does the run exit `held at H` "
      "— red without any staleness re-check at the re-entry: `held at H` with W "
      "never parked and post pending",
      ev_wpark and ev_wrel and ev_post and not ev_tout
      and ev_wpark[0] < ev_wrel[0] < ev_post[0]
      and o["status"] == "held" and exit_o.get("reason") == "held at H"
      and wf.node_rec(ro, SIB[3], {x["id"]: x for x in SIB})[0] == "done"
      and not ev_ix(o["ev"], "node.started", node="ship"),
      (ev_wpark, ev_wrel, ev_tout, ev_post, exit_o.get("reason"),
       seam["err"]))
shutil.rmtree(root, ignore_errors=True)

_DOOR_ANSWER = {}


def _door_for_answer():
    """Load the real tool/UI door for a valid operator receipt (review 252:
    a plain hold answered through the UI writer while a lane retires)."""
    if "door" not in _DOOR_ANSWER:
        spec = importlib.util.spec_from_file_location("door_oom0c_answer",
                                                      ROOT / "__init__.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _DOOR_ANSWER["door"] = mod
    return _DOOR_ANSWER["door"]


def drive_oom0c_seam(rid, graph, hold_id="H", victim_id="L", mode="pending",
                     answer_id=None, answer_val="go", final="failed",
                     fake_mode=None):
    """est-oom0c refix: force the deferred-hold serve-point window on the REAL
    scheduler pass (no mocked scheduler decision, no mocked node record).

    The victim lane is held live with an unsettled sampled record (modes
    'pending' / 'relax') or with a committed failed record pinned 'running'
    ('failed'; `final` names the committed status, `fake_mode` the child that
    produces it) when the pass reaches the deferred-hold re-entry.  A profile
    seam releases it at the real `_live()` call that licenses the serve: the
    serve-line call for 'pending'/'failed', the `_relax` line for 'relax' (a
    committed S remains ledger-live so `_relax` reads True).  The victim's
    commit, live-id pop and future completion are awaited inside that call;
    `_live()` then reads the retired ledger and the pass proceeds on stale
    `states`.  With `answer_id` set, the operator answer is written through
    the real UI door (`_release_core(..., ui=True)`) inside that same window,
    after the retirement is durable and before `_live()` returns.
    """
    root, runs = fresh(rid)
    r = runs / rid
    if callable(graph):
        graph = graph(r)
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    if fake_mode:
        env["FAKE_MODE"] = fake_mode
    byid = {n["id"]: n for n in graph}
    src = (ROOT / "wf.py").read_text(encoding="utf-8").splitlines()
    sub = ("_relax = (_selfserve and _live()" if mode == "relax"
           else "(not _live() or _relax)")
    seam_lines = [i for i, ln in enumerate(src, 1) if sub in ln]
    if len(seam_lines) != 1:
        raise Cut(f"legO-seam-{mode}: seam line {sub!r} found {seam_lines}")
    seam_line = seam_lines[0]
    real_tpe = wf.ThreadPoolExecutor
    orig_child = wf.run_child
    orig_agent = wf.run_agent_node
    futs = {}
    fire = []
    armed, release = threading.Event(), threading.Event()
    done_s, release_s = threading.Event(), threading.Event()
    err = [None]

    class _Pool(real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__:
                nid = fn.__defaults__[0]["id"]
                futs[nid] = fut
                if mode == "failed" and nid == victim_id:
                    if not armed.wait(60):
                        raise Cut(f"legO-seam-{mode}: lane {victim_id} never failed")
            return fut

    def child(meta, node, *a, **kw):
        res = orig_child(meta, node, *a, **kw)
        if node.get("id") == victim_id and mode in ("pending", "relax") \
                and not armed.is_set():
            armed.set()
            if not release.wait(60):
                raise Cut(f"legO-seam-{mode}: parked lane {victim_id} never released")
        return res

    def agent(run, meta, nodes, node, *a, **kw):
        res = orig_agent(run, meta, nodes, node, *a, **kw)
        nid = node.get("id")
        if mode == "relax" and nid == "S":
            done_s.set()
            if not release_s.wait(60):
                raise Cut(f"legO-seam-{mode}: settled lane S never released")
        if mode == "failed" and nid == victim_id:
            if wf.node_rec(r, node, nodes)[0] != final:
                raise Cut(f"legO-seam-{mode}: lane {victim_id} did not commit {final}")
            armed.set()
            if not release.wait(60):
                raise Cut(f"legO-seam-{mode}: failed lane {victim_id} never released")
        return res

    def profile(frame, event, arg):
        if threading.current_thread() is not threading.main_thread():
            return
        if frame.f_globals is not wf.__dict__:
            return
        fn = frame.f_code.co_name
        parent = frame.f_back
        if event == "call" and fn == "_park" and parent is not None \
                and parent.f_code.co_name == SCHED_FRAME and mode == "relax":
            loc = frame.f_locals
            g = loc.get("gate") or loc.get("node") or loc.get("g")
            gid = g.get("id") if isinstance(g, dict) else None
            if gid in ("H", "W"):
                release_s.set()
            return
        if event != "call" or fn != LIVE_FRAME:
            return
        if parent is None or parent.f_code.co_name != SCHED_FRAME:
            return
        if parent.f_lineno != seam_line:
            return
        loc = parent.f_locals
        if fire or "_dh" not in loc or loc.get("_dh") is None:
            return
        if loc.get("pump_mode"):
            return
        if loc.get("_dh", {}).get("id") != hold_id:
            return
        st = loc.get("states") or {}
        if st.get(victim_id) not in ("pending", "running"):
            return
        if mode == "failed" and st.get(victim_id) != "running":
            return
        if not (loc.get("_live_ids") or {}).get(victim_id):
            return
        ft = futs.get(victim_id)
        if ft is None:
            return
        if mode == "relax":
            if not done_s.wait(60):
                raise Cut(f"legO-seam-{mode}: S never committed")
            if st.get("S") != "done" or not (loc.get("_live_ids") or {}).get("S"):
                return
        mark = {"pass": (loc.get("_pass_no") or [0])[0],
                "stale_state": st.get(victim_id),
                "was_live": sorted(loc.get("_was_live") or []),
                "line": parent.f_lineno,
                "pick_gate": (loc.get("_pick_gate") or {}).get("id"),
                "relax": loc.get("_relax") if "_relax" in loc else None,
                "s_state": st.get("S"),
                "s_live": bool((loc.get("_live_ids") or {}).get("S"))}
        if not armed.wait(60):
            raise Cut(f"legO-seam-{mode}: lane {victim_id} never reached its hold")
        release.set()
        ft.result(timeout=60)
        expect = final if mode == "failed" else "done"
        if victim_id in (loc.get("_live_ids") or {}) \
                or wf.node_rec(r, byid[victim_id], byid)[0] != expect:
            raise Cut(f"legO-seam-{mode}: {victim_id} did not retire with {expect}")
        mark["retired_mid_window"] = True
        if answer_id is not None:
            door = _door_for_answer()
            receipt = door._release_core(r, answer_id, answer_val, ui=True)
            if receipt.get("ok") is not True:
                raise Cut(f"legO-seam-{mode}: answer {answer_id} refused: {receipt}")
            ans = wf.wfcommon.gate_answer_valid(r, byid[answer_id], byid)
            if not (isinstance(ans, dict) and ans.get("_ui") is True
                    and ans.get("answer") == answer_val
                    and ans.get("at") == receipt.get("at")):
                raise Cut(f"legO-seam-{mode}: answer receipt mismatch: {ans} vs {receipt}")
            if wf.node_rec(r, byid[answer_id], byid)[0] != "pending":
                raise Cut(f"legO-seam-{mode}: gate {answer_id} committed before "
                          f"_live() returned")
            mark["answer"] = {"ui": True, "answer": ans.get("answer"),
                              "at": receipt.get("at"),
                              "status_before_commit": "pending"}
        fire.append(mark)

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        with patch.object(wf, "ThreadPoolExecutor", _Pool), \
                patch.object(wf, "run_child", child), \
                patch.object(wf, "run_agent_node", agent), \
                patch.dict(os.environ, env, clear=True):
            sys.setprofile(profile)
            try:
                wf.main(rid)
            except SystemExit:
                pass
    except BaseException as exc:  # noqa: BLE001 — leg reports the red row
        err[0] = f"{type(exc).__name__}: {exc}"
    finally:
        sys.setprofile(None)
        release_s.set()
        release.set()
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
        for fut in list(futs.values()):
            try:
                fut.result(timeout=10)
            except BaseException:
                pass
    return root, runs, {"fire": fire, "err": err[0]}


# -------------- leg (o-seam-check): stale pass must not park a ready machine
# check before a timed/default hold's dwell: selecting W on the stale sample
# starts W's deadline ahead of H's service, W times out and strands `post`
# (HOLD 249 BLOCKER 1, plain face).
CHECK_DONE = ("import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); "
              "sys.exit(0 if p.is_file() and json.loads(p.read_text())['status']=='done' else 1)")


def _check_nodes(r):
    return [{"id": "H", "type": "gate", "question": "hold H?",
             "options": ["go"], "hold_timeout": 6, "default_option": "go"},
            {"id": "L", "type": "agent", "goal": "L result"},
            {"id": "W", "type": "gate",
             "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                     str(r / "nodes" / "H.json")],
                      "every_s": 1, "timeout_s": 3}},
            {"id": "post", "type": "agent", "after": ["W"], "goal": "post result"},
            {"id": "ship", "type": "agent", "after": ["H"], "goal": "ship result"}]


root, runs, seam = drive_oom0c_seam("check_seam_oom0c", _check_nodes,
                                    hold_id="H", victim_id="L", mode="pending")
o = observe(root, runs, "check_seam_oom0c")
ro = runs / "check_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
ev_hauto = ev_ix(o["ev"], "gate.auto_released", node="H")
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wcheck = [i for i in ev_ix(o["ev"], "gate.released", node="W")
             if o["ev"][i].get("by") == "check"]
ev_wtout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_post = ev_ix(o["ev"], "node.started", node="post")
ev_ship = ev_ix(o["ev"], "node.started", node="ship")
check("legO-seam-check the serve window was really forced: one fire at the "
      "serve `_live()` call, stale unsettled state, sibling was-live, retired "
      "mid-window, stale pick would be W, no seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") in ("pending", "running")
      and seam["fire"][0].get("was_live") == ["L"]
      and seam["fire"][0].get("pick_gate") == "W"
      and seam["fire"][0].get("retired_mid_window") is True,
      (seam, exit_o.get("reason")))
byid_ck = {n["id"]: n for n in _check_nodes(ro)}
check("legO-seam-check the stale sample is re-derived before ANY gate pick: "
      "H auto-releases BEFORE W parks, W releases by check (never on its "
      "timeout), post and ship finish and the run closes done",
      ev_hauto and ev_wpark and ev_hauto[0] < ev_wpark[0]
      and ev_wcheck and not ev_wtout and ev_post and ev_ship
      and o["status"] == "done" and exit_o.get("reason") == "done"
      and wf.node_rec(ro, byid_ck["post"], byid_ck)[0] == "done",
      (ev_hauto, ev_wpark, ev_wcheck, ev_wtout, ev_post, ev_ship,
       o["status"], exit_o.get("reason"),
       wf.node_rec(ro, byid_ck["post"], byid_ck)[0], seam["err"]))
shutil.rmtree(root, ignore_errors=True)


# -------------- leg (o-seam-relax): same stale pass with a settled lane S
# still ledger-live (`_relax` True): the stale pick still parks W before H's
# dwell even though the serve arm was licensed by `_relax` (HOLD 249 BLOCKER 1,
# payload `_relax=True` face).
def _relax_nodes(r):
    return [{"id": "H", "type": "gate", "question": "hold H?",
             "options": ["go"], "hold_timeout": 6, "default_option": "go"},
            {"id": "L", "type": "agent", "goal": "L result"},
            {"id": "S", "type": "agent", "goal": "S result"},
            {"id": "W", "type": "gate", "after": ["S"],
             "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                     str(r / "nodes" / "H.json")],
                      "every_s": 1, "timeout_s": 3}},
            {"id": "post", "type": "agent", "after": ["W"], "goal": "post result"},
            {"id": "ship", "type": "agent", "after": ["H"], "goal": "ship result"}]


root, runs, seam = drive_oom0c_seam("relax_seam_oom0c", _relax_nodes,
                                    hold_id="H", victim_id="L", mode="relax")
o = observe(root, runs, "relax_seam_oom0c")
ro = runs / "relax_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
ev_hauto = ev_ix(o["ev"], "gate.auto_released", node="H")
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wcheck = [i for i in ev_ix(o["ev"], "gate.released", node="W")
             if o["ev"][i].get("by") == "check"]
ev_wtout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_post = ev_ix(o["ev"], "node.started", node="post")
ev_ship = ev_ix(o["ev"], "node.started", node="ship")
check("legO-seam-relax the `_relax` serve window was really forced: one fire "
      "at the `_relax` `_live()` call with S settled and still ledger-live, "
      "stale unsettled L, both was-live, L retired mid-window, stale pick W, "
      "no seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") in ("pending", "running")
      and seam["fire"][0].get("was_live") == ["L", "S"]
      and seam["fire"][0].get("s_state") == "done"
      and seam["fire"][0].get("s_live") is True
      and seam["fire"][0].get("pick_gate") == "W"
      and seam["fire"][0].get("retired_mid_window") is True,
      (seam, exit_o.get("reason")))
check("legO-seam-relax with `_relax=True` the stale sample is still re-derived "
      "before any pick: H auto-releases BEFORE W parks, W releases by check "
      "(never on its timeout), post and ship finish and the run closes done",
      ev_hauto and ev_wpark and ev_hauto[0] < ev_wpark[0]
      and ev_wcheck and not ev_wtout and ev_post and ev_ship
      and o["status"] == "done" and exit_o.get("reason") == "done",
      (ev_hauto, ev_wpark, ev_wcheck, ev_wtout, ev_post, o["status"],
       exit_o.get("reason"), seam["err"]))
shutil.rmtree(root, ignore_errors=True)


# -------------- leg (o-seam-wrong-held): premature `held at J`: with a ready
# plain hold J, L's real failed commit pinned `running` at the sample, and a
# timed/default hold H, the stale pass must not park J pump-less before H's
# dwell releases it and `ship` commits (HOLD 249 BLOCKER 2).
WRONG_HELD_NODES = [
    {"id": "H", "type": "gate", "question": "hold H?", "options": ["go"],
     "hold_timeout": 1, "default_option": "go"},
    {"id": "L", "type": "agent", "goal": "CRASHME",
     "retry": {"transient": 0, "bounded": 0}},
    {"id": "J", "type": "gate", "question": "hold J?", "options": ["go"]},
    {"id": "ship", "type": "agent", "after": ["H"], "goal": "ship result"}]
root, runs, seam = drive_oom0c_seam("wrong_held_seam_oom0c",
                                    [dict(n) for n in WRONG_HELD_NODES],
                                    hold_id="H", victim_id="L", mode="failed")
o = observe(root, runs, "wrong_held_seam_oom0c")
ro = runs / "wrong_held_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
byid_w = {n["id"]: n for n in WRONG_HELD_NODES}
ev_hauto = ev_ix(o["ev"], "gate.auto_released", node="H")
ev_jheld = ev_ix(o["ev"], "gate.held", node="J")
ev_ship = ev_ix(o["ev"], "node.started", node="ship")
check("legO-seam-wrong-held the serve window was really forced: one fire at "
      "the serve `_live()` call, L's real failed commit pinned 'running', "
      "L was-live, retired mid-window with its failed record durable, stale "
      "pick J, no seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") == "running"
      and seam["fire"][0].get("was_live") == ["L"]
      and seam["fire"][0].get("pick_gate") == "J"
      and seam["fire"][0].get("retired_mid_window") is True
      and wf.node_rec(ro, byid_w["L"], byid_w)[0] == "failed",
      (seam, exit_o.get("reason")))
check("legO-seam-wrong-held no premature `held at J`: H auto-releases and its "
      "successor `ship` commits done BEFORE the run exits `held at J`",
      ev_hauto and ev_jheld and ev_ship and ev_hauto[0] < ev_ship[0]
      and wf.node_rec(ro, byid_w["ship"], byid_w)[0] == "done"
      and wf.node_rec(ro, byid_w["H"], byid_w)[0] == "done"
      and wf.node_rec(ro, byid_w["J"], byid_w)[0] == "pending"
      and exit_o.get("reason") == "held at J",
      (ev_hauto, ev_jheld, ev_ship, o["status"], exit_o.get("reason"),
       {n: wf.node_rec(ro, byid_w[n], byid_w)[0] for n in byid_w},
       seam["err"]))
shutil.rmtree(root, ignore_errors=True)


# -------------- leg (o-seam-answer): a plain hold answered while a lane retires
# (review 252 / HOLD 326e40d2, blocker: "A newly ready machine check fails
# ahead of an already-answered plain hold"). On the fresh pass the sibling W
# is pickable, so the serve predicate must still let a valid deferred answer
# through (`_dh_answered`) and commit H BEFORE W parks; otherwise W parks
# pump-less, times out on attempt 3 and strands `post` while H's answer waits.
def _answer_nodes(r):
    return [{"id": "H", "type": "gate", "question": "hold H?",
             "options": ["go"]},
            {"id": "L", "type": "agent", "goal": "L result"},
            {"id": "W", "type": "gate", "after": ["L"],
             "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                     str(r / "nodes" / "H.json")],
                      "every_s": 1, "timeout_s": 3}},
            {"id": "post", "type": "agent", "after": ["W"], "goal": "post result"},
            {"id": "ship", "type": "agent", "after": ["H"], "goal": "ship result"}]


root, runs, seam = drive_oom0c_seam("answer_seam_oom0c", _answer_nodes,
                                    hold_id="H", victim_id="L", mode="pending",
                                    answer_id="H", answer_val="go")
o = observe(root, runs, "answer_seam_oom0c")
ro = runs / "answer_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
byid_a = {n["id"]: n for n in _answer_nodes(ro)}
ev_hheld = ev_ix(o["ev"], "gate.held", node="H")
ev_hrel = ev_ix(o["ev"], "gate.released", node="H")
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wcheck = [i for i in ev_ix(o["ev"], "gate.released", node="W")
             if o["ev"][i].get("by") == "check"]
ev_wtout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_post = ev_ix(o["ev"], "node.started", node="post")
ev_ship = ev_ix(o["ev"], "node.started", node="ship")
check("legO-seam-answer the guard->serve window was really forced: one fire at "
      "the serve `_live()` call with L's stale pending state, L was-live and "
      "retired mid-window, the UI answer receipt valid (ui=True, answer 'go', "
      "same `at`) while H's record is still pending, no seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") in ("pending", "running")
      and seam["fire"][0].get("was_live") == ["L"]
      and seam["fire"][0].get("retired_mid_window") is True
      and seam["fire"][0].get("answer", {}).get("ui") is True
      and seam["fire"][0].get("answer", {}).get("answer") == "go"
      and seam["fire"][0].get("answer", {}).get("status_before_commit") == "pending"
      and ev_hheld,
      (seam, exit_o.get("reason")))
check("legO-seam-answer a plain hold answered while its sibling lane retires "
      "commits BEFORE the fresh-pass gate pick: H releases ahead of W's park "
      "(event order), W releases `by=check` on attempt 1 (never its timeout), "
      "`post` and `ship` finish and the run closes done",
      ev_hrel and ev_wpark and ev_hrel[0] < ev_wpark[0] and ev_wcheck
      and o["ev"][ev_wcheck[0]].get("attempt") == 1
      and not ev_wtout and ev_post and ev_ship
      and o["status"] == "done" and exit_o.get("reason") == "done"
      and wf.node_rec(ro, byid_a["H"], byid_a)[0] == "done"
      and wf.node_rec(ro, byid_a["post"], byid_a)[0] == "done"
      and wf.node_rec(ro, byid_a["ship"], byid_a)[0] == "done",
      (ev_hrel, ev_wpark, ev_wcheck, ev_wtout, ev_post, ev_ship,
       o["status"], exit_o.get("reason"), seam["err"]))
shutil.rmtree(root, ignore_errors=True)


# -------------- leg (o-seam-partial): the re-pass must run BEFORE the serve
# predicate, not inside the serve arm. H is a plain unanswered hold and W a
# ready sibling check, so the serve arm is closed and the pass goes to the gate
# pick. L really committed `partial` but still reads `running` in the sample,
# so its `after_partial` successor M is not launchable there: the stale pick
# parks W without a pump, M cannot start, and W times out waiting for M.
def _partial_nodes(r):
    return [{"id": "H", "type": "gate", "question": "hold H?",
             "options": ["go"]},
            {"id": "L", "type": "agent", "goal": "DIETEST L",
             "retry": {"transient": 0, "bounded": 0}},
            {"id": "W", "type": "gate",
             "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                     str(r / "nodes" / "M.json")],
                      "every_s": 1, "timeout_s": 10}},
            {"id": "M", "type": "agent", "after": ["L"], "after_partial": True,
             "goal": "M result"},
            {"id": "post", "type": "agent", "after": ["W"], "goal": "post result"}]


root, runs, seam = drive_oom0c_seam("partial_seam_oom0c", _partial_nodes,
                                    hold_id="H", victim_id="L", mode="failed",
                                    final="partial", fake_mode="die_after_json")
o = observe(root, runs, "partial_seam_oom0c")
ro = runs / "partial_seam_oom0c"
exit_o = json.loads((ro / "runner_exit.json").read_text()) \
    if (ro / "runner_exit.json").exists() else {}
byid_p = {n["id"]: n for n in _partial_nodes(ro)}
ev_wpark = ev_ix(o["ev"], "gate.parked", node="W")
ev_wcheck = [i for i in ev_ix(o["ev"], "gate.released", node="W")
             if o["ev"][i].get("by") == "check"]
ev_wtout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
ev_m = ev_ix(o["ev"], "node.started", node="M")
ev_post = ev_ix(o["ev"], "node.started", node="post")
check("legO-seam-partial the serve window was really forced: one fire at the "
      "serve `_live()` call, L's real partial commit pinned 'running', L was-live "
      "and retired mid-window, stale pick W, no seam error",
      not seam["err"] and len(seam["fire"]) == 1
      and seam["fire"][0].get("stale_state") == "running"
      and seam["fire"][0].get("was_live") == ["L"]
      and seam["fire"][0].get("pick_gate") == "W"
      and seam["fire"][0].get("retired_mid_window") is True
      and wf.node_rec(ro, byid_p["L"], byid_p)[0] == "partial",
      (seam, exit_o.get("reason")))
check("legO-seam-partial a ready check gate is never parked pump-less on the "
      "stale sample: M starts while W is parked, W releases `by=check` (never "
      "its timeout), `post` finishes and only the plain hold is left",
      ev_wpark and ev_m and ev_wcheck and ev_post and not ev_wtout
      and ev_wpark[0] < ev_m[0] < ev_wcheck[0] < ev_post[0]
      and wf.node_rec(ro, byid_p["post"], byid_p)[0] == "done"
      and exit_o.get("reason") == "held at H",
      (ev_wpark, ev_m, ev_wcheck, ev_wtout, ev_post, o["status"],
       exit_o.get("reason"), seam["err"]))
shutil.rmtree(root, ignore_errors=True)


# ------------- leg (p): the un-advanceable rework face, SEEDED (B1 teeth)
# Leg (k) reaches this face at one cadence, so the same board is seeded by hand
# and the assertion holds at every one: a `fixing` face whose anchor is the
# hash of the fixer's committed `skipped` record (the shape leg (k)'s latch
# drives the engine into, and the shape a sibling carrier's re-drive reaches
# whenever the fixer's `when` flips while its face sits in fixing). The re-drive
# can only re-commit that byte-identical skip — no output, efp unchanged, so the
# anchor matches every pass and no round advances; each pass leaves through the
# ready arm's `return "pass"`, so the #804 open-face bound below the gate
# decision is never reached. Red at 096e23e2 AND on origin/main's engine (the
# same read-cap bail, 150 re-skips, run never closes — which is why this is an
# engine change and not a leg fix): the pump hot-spins until the shard's own
# budget kills it. With the cure the face settles `exhausted` — a standing HOLD
# whose fixer can no longer run is the iteration bound in all but name, and the
# stamp is what keeps the durable HOLD from reopening the loop — the frozen cone
# is released, `report` runs, and the run closes `done`.
SC = [{"id": "A", "type": "agent", "goal": "a-work"},
      {"id": "T", "type": "agent", "after": ["A"], "goal": "T-work",
       "when": "out.A.verdict == 'hold'", "on_skip": "prune",
       # est-orcj9.18.1 (#927): the fixture seeds A `approve`, so T's prune
       # under a green C2/report owes a ledger justification. The skip is
       # incidental to what legs (p)/(q) pin (the rework-face settle); pay it
       # explicitly.
       "skip_ok": True},
      {"id": "C2", "type": "agent", "after": ["T"],
       "goal": "REVIEW c2 VERDICT-SEQ c2 HOLD=99 MUSTFIX=m2",
       "rework": {"to": "T", "max_iters": 3}},
      {"id": "report", "type": "agent", "after": ["C2"], "goal": "REPORT-work"}]
_sc_byid = {n["id"]: n for n in SC}


def _spy_unlinks(fn):
    """est-sy342.121 item 5: run `fn` with `wf._rework_record_unlink` wrapped, so a
    leg can pin the re-drive MECHANISM rather than only its event surface. In this
    engine a re-drive IS an unlink — every transition point (`_rework_invalidate`,
    the settle's cone pass) drops the record and lets the ordinary pending
    machinery re-launch it — so an unlink spy sees a re-drive even when the
    re-driven lane re-commits bytes so alike the originals that the ledger cannot
    tell them apart (the leg-P/Q shape exactly: a re-pruned `when`-false fixer
    re-commits a byte-identical skip, same efp, no output), and it sees one even
    when the run closes before the relaunch lands. Returns (fn's return, the ids
    unlinked, in call order)."""
    seen = []
    real = wf._rework_record_unlink

    def spy(run, cid):
        seen.append(cid)
        return real(run, cid)

    wf._rework_record_unlink = spy
    try:
        out = fn()
    finally:
        wf._rework_record_unlink = real
    return out, seen


def _seed_face(r, anchor):
    """Legs (p)/(q): A done-approve, T a COMMITTED `skipped` (its `when` is
    false), C2 done-HOLD, and a `fixing` face C2->T. `anchor` picks the
    commit `replaces` hashes: "match" — the skip itself; "miss" — T's
    earlier `done`, superseded when the prune landed after the face
    anchored."""
    wf.save_node(r, _sc_byid["A"], _sc_byid,
                 {"status": "done", "ms": 0,
                  "output": {"verdict": "approve", "must_fix": [],
                             "summary": "", "lines_changed": 0}})
    _old = None
    if anchor == "miss":
        wf.save_node(r, _sc_byid["T"], _sc_byid,
                     {"status": "done", "ms": 0,
                      "output": {"verdict": "fixed", "summary": "round-1 fix"}})
        _old = wf._rework_rec_hash(r, "T")
    wf.save_node(r, _sc_byid["T"], _sc_byid, {"status": "skipped", "ms": 0})
    wf.save_node(r, _sc_byid["C2"], _sc_byid,
                 {"status": "done", "ms": 0,
                  "output": {"verdict": "hold", "must_fix": ["m2#r2"],
                             "summary": "", "lines_changed": 0}})
    wf._rework_face_save(r, "C2", {
        "to": "T", "max_iters": 3, "round": 2, "phase": "fixing",
        "efp": wf.efp(_sc_byid, _sc_byid["C2"], memo={}),
        "replaces": _old if anchor == "miss" else wf._rework_rec_hash(r, "T"),
        "feedback": {"verdict": "hold", "must_fix": ["m2#r2"], "summary": ""},
        "history": [{"round": 0, "verdict": "hold", "at": 0},
                    {"round": 1, "verdict": "hold", "at": 0}],
        "snapshot": {"status": "done"}})


root, runs, perr, preads = drive_bounded("face_skip_anchor_77",
                                         [dict(n) for n in SC], 600,
                                         pre=lambda r: _seed_face(r, "match"))
o = observe(root, runs, "face_skip_anchor_77")
rp = runs / "face_skip_anchor_77"
exit_p = json.loads((rp / "runner_exit.json").read_text()) \
    if (rp / "runner_exit.json").exists() else {}
starts_p = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("A", "T", "C2", "report")}
recs_p = {n["id"]: wf.node_rec(rp, n, _sc_byid)[0] for n in SC}
check("legP a `fixing` face anchored on its fixer's committed skip settles "
      "instead of re-driving a lane that can only re-commit that skip: the "
      "run closes inside the read budget with `report` done and the face "
      "gone — red at 096e23e2 and on origin/main's engine (the cap trips, "
      f"`report` stays pending); cap 600, observed {preads} reads, "
      f"{starts_p}, {recs_p}",
      perr is None and preads < 600 and o["status"] == "done"
      and exit_p.get("reason") == "done"
      and recs_p == {"A": "done", "T": "skipped", "C2": "done",
                     "report": "done"}
      and not (rp / "rework" / "C2.json").exists()
      and (wf.node_rec(rp, _sc_byid["C2"], _sc_byid)[1] or {}
           ).get("rework", {}).get("settled") == "exhausted"
      and len(ev_ix(o["ev"], "node.rework_exhausted", node="C2")) == 1
      and starts_p == {"A": 0, "T": 0, "C2": 0, "report": 1},
      (perr, preads, o["status"], exit_p.get("reason"), recs_p, starts_p))
check("legP the settle is the ONLY thing that moved: one exhausted stamp, no "
      "re-drive of a skipped fixer (`node.started` never names T) and no "
      "`agent.skipped` storm — the pump consumed no round it did not record",
      not starts_p["T"]
      and len(ev_ix(o["ev"], "agent.skipped", node="T")) == 0,
      (starts_p, len(ev_ix(o["ev"], "agent.skipped", node="T"))))
shutil.rmtree(root, ignore_errors=True)

(qroot, qruns, qerr, qreads), unlinks_q = _spy_unlinks(
    lambda: drive_bounded("face_skip_anchor_77_miss",
                          [dict(n) for n in SC], 600,
                          pre=lambda r: _seed_face(r, "miss")))
root, runs = qroot, qruns
o = observe(root, runs, "face_skip_anchor_77_miss")
rq = runs / "face_skip_anchor_77_miss"
exit_q = json.loads((rq / "runner_exit.json").read_text()) \
    if (rq / "runner_exit.json").exists() else {}
starts_q = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("A", "T", "C2", "report")}
recs_q = {n["id"]: wf.node_rec(rq, n, _sc_byid)[0] for n in SC}
check("legQ a `fixing` face anchored on the fixer's SUPERSEDED `done` settles "
      "on the committed skip just the same: the run closes inside the read "
      "budget with `report` done and the face settled `exhausted` — red at "
      "bf5d9dfa (closes `interrupted / graph stuck`, report `pending`: the "
      f"hosted leg-K red, run 48383010038 shard 7); cap 600, observed "
      f"{qreads} reads, {starts_q}, {recs_q}",
      qerr is None and qreads < 600 and o["status"] == "done"
      and exit_q.get("reason") == "done"
      and recs_q == {"A": "done", "T": "skipped", "C2": "done",
                     "report": "done"}
      and not (rq / "rework" / "C2.json").exists()
      and (wf.node_rec(rq, _sc_byid["C2"], _sc_byid)[1] or {}
           ).get("rework", {}).get("settled") == "exhausted"
      and len(ev_ix(o["ev"], "node.rework_exhausted", node="C2")) == 1
      and starts_q == {"A": 0, "T": 0, "C2": 0, "report": 1},
      (qerr, qreads, o["status"], exit_q.get("reason"), recs_q, starts_q))
check("legQ the settle is the only thing that moved: no re-drive of the "
      "skipped fixer (`node.started` never names T) and no `agent.skipped` "
      "storm — the anchor relation decided nothing",
      not starts_q["T"]
      and len(ev_ix(o["ev"], "agent.skipped", node="T")) == 0,
      (starts_q, len(ev_ix(o["ev"], "agent.skipped", node="T"))))
check("legQ and the settle did not re-drive the fixer by MECHANISM: the "
      "`_rework_record_unlink` spy saw the settle's own cone pass (`report` is "
      "in the list, so this is not the vacuous pass the event-surface check "
      "made at the held head, where nothing moved at all) and it never named T "
      "— a future settle that re-drives a skipped fixer drops its record and "
      "reddens here even on a green close (est-sy342.121 item 5, review "
      "7564106786 FU4's leg-Q half; reversal: adding `_rework_record_unlink"
      "(run, tgt)` inside the skip-settle arm puts 'T' in this list and reddens "
      "the leg — receipt row ITEM 4)",
      "T" not in unlinks_q and "report" in unlinks_q, (unlinks_q,))
shutil.rmtree(root, ignore_errors=True)

# ------------- leg (r): the cross-loop settle (est-sy342.121 item 1, FU1) ----
# Legs (p)/(q) pin the skip-settle on a one-loop board. The carried FU asks what
# the settled face does when a DIFFERENT loop is turning at the same time: C1's
# face re-drives A, and A's fresh commit flips T's `when` back to true — the
# fixer C2 settled over has become runnable again. Two answers are legal-looking
# and they are not the same machine: REOPEN (the exhausted stamp is treated as a
# round the loop may still spend, so C2 restarts and drives another fix round)
# vs STAND ON THE STAMP (the stamp is the durable fact that a standing HOLD never
# reopens the loop, so C2 stays settled and T's new life is the ordinary ready
# pick's business, not the loop's).
#
# PINNED ANSWER: C2 STANDS ON THE STAMP. The board is seeded so C2's face settles
# on the committed skip on the FIRST pass, before any of the sibling loop's
# effects: the forcing is the declaration order (C2 ahead of C1), because C1's
# in-branch freeze clobbers T's `skipped` pass state to `running` inside that same
# pass, so a sibling-first pass takes C2 around the loop instead (measured: swap
# the two declarations and legR's second and third checks below go red — T starts
# twice and C2 starts once on a reopened round, while the run still closes done).
# The FU's "no red observed" is a cadence coin, and this hands it the
# deterministic face. Downstream the
# sibling settles and its cone pass unlinks T's stale skip, T's `when` is true
# against A's HOLD, and T runs for real: the leg pins that the running fixer does
# NOT reopen C2 (zero `node.rework_open` for C2, C2 starts zero times, one
# exhausted row), that C1's loop closes `approved` on its own facts, and that the
# run closes `done`. Reversal: deleting the reopen guard's
# `not isinstance(_rec.get("rework_exhausted"), dict)` clause re-opens C2 the
# moment T commits its fresh fix — a second `node.rework_open`/`node.rework_exhausted`
# pair, C2 and T both starting again, and every total below moves (receipt row
# ITEM 4).
XR = [{"id": "A", "type": "agent", "goal": "a-work VERDICT-SEQ a HOLD=1 MUSTFIX=x"},
      {"id": "T", "type": "agent", "after": ["A"], "goal": "T-work",
       "when": "out.A.verdict == 'hold'", "on_skip": "prune",
       # The seeded skip is hand-written, so it owes no ledger row; the RE-RUN
       # (the flip landing first) is what `skip_ok` pays for, and it is the face
       # this leg exists to pin.
       "skip_ok": True},
      {"id": "C2", "type": "agent", "after": ["T"],
       "goal": "REVIEW c2 VERDICT-SEQ c2 HOLD=99 MUSTFIX=m2",
       "rework": {"to": "T", "max_iters": 3}},
      {"id": "C1", "type": "agent", "after": ["A"],
       "goal": "REVIEW c1 VERDICT-SEQ c1 HOLD=0 MUSTFIX=m1",
       "rework": {"to": "A", "max_iters": 2}},
      # `report` sits after BOTH carriers: an independent lane after only one
      # carrier closes the run `stuck` over the other's frozen cone (the leg-K
      # lesson), which would answer this leg's question about the wrong thing.
      {"id": "report", "type": "agent", "after": ["C1", "C2"],
       "goal": "REPORT-work"}]
_xr_byid = {n["id"]: n for n in XR}


def _seed_cross_loop(r):
    """The two-loop board: see leg (r)'s comment. Both faces are `fixing` and
    anchored on the commit the sibling's re-drive will supersede."""
    wf.save_node(r, _xr_byid["A"], _xr_byid,
                 {"status": "done", "ms": 0,
                  "output": {"verdict": "approve", "must_fix": [],
                             "summary": "", "lines_changed": 0}})
    wf.save_node(r, _xr_byid["T"], _xr_byid, {"status": "skipped", "ms": 0})
    wf.save_node(r, _xr_byid["C2"], _xr_byid,
                 {"status": "done", "ms": 0,
                  "output": {"verdict": "hold", "must_fix": ["m2#r2"],
                             "summary": "", "lines_changed": 0}})
    wf._rework_face_save(r, "C2", {
        "to": "T", "max_iters": 3, "round": 2, "phase": "fixing",
        "efp": wf.efp(_xr_byid, _xr_byid["C2"], memo={}),
        "replaces": wf._rework_rec_hash(r, "T"),
        "feedback": {"verdict": "hold", "must_fix": ["m2#r2"], "summary": ""},
        "history": [{"round": 0, "verdict": "hold", "at": 0},
                    {"round": 1, "verdict": "hold", "at": 0}],
        "snapshot": {"status": "done"}})
    wf.save_node(r, _xr_byid["C1"], _xr_byid,
                 {"status": "done", "ms": 0,
                  "output": {"verdict": "hold", "must_fix": ["m1#r1"],
                             "summary": "", "lines_changed": 0}})
    wf._rework_face_save(r, "C1", {
        "to": "A", "max_iters": 2, "round": 1, "phase": "fixing",
        "efp": wf.efp(_xr_byid, _xr_byid["C1"], memo={}),
        "replaces": wf._rework_rec_hash(r, "A"),
        "feedback": {"verdict": "hold", "must_fix": ["m1#r1"], "summary": ""},
        "history": [{"round": 0, "verdict": "hold", "at": 0}],
        "snapshot": {"status": "done"}})


root, runs, rerr, rreads = drive_bounded("cross_loop_settle_121",
                                         [dict(n) for n in XR], 600,
                                         pre=_seed_cross_loop)
o = observe(root, runs, "cross_loop_settle_121")
rr = runs / "cross_loop_settle_121"
exit_r = json.loads((rr / "runner_exit.json").read_text()) \
    if (rr / "runner_exit.json").exists() else {}
starts_r = {n: len(ev_ix(o["ev"], "node.started", node=n))
            for n in ("A", "T", "C1", "C2", "report")}
recs_r = {n["id"]: wf.node_rec(rr, n, _xr_byid)[0] for n in XR}
rec_r = {n: (wf.node_rec(rr, _xr_byid[n], _xr_byid)[1] or {})
         for n in ("A", "T", "C1", "C2", "report")}
_exhausted_r = [o["ev"][i] for i in ev_ix(o["ev"], "node.rework_exhausted", node="C2")]
_settled_r = [o["ev"][i] for i in ev_ix(o["ev"], "node.rework_settled", node="C1")]
check("legR a cross-loop settle STANDS ON THE STAMP: with a second loop's face "
      "re-driving A (so the fixer's `when` goes true again), C2 settles "
      "exhausted over the committed skip on the pass it is consulted, the "
      "sibling's settle then re-lives T as ordinary work, and the run closes "
      f"done inside the read budget — cap 600, observed {rreads} reads, "
      f"{starts_r}, {recs_r}",
      rerr is None and rreads < 600 and o["status"] == "done"
      and exit_r.get("reason") == "done"
      and recs_r == {"A": "done", "T": "done", "C1": "done", "C2": "done",
                     "report": "done"},
      (rerr, rreads, o["status"], exit_r.get("reason"), recs_r))
check("legR and the flip really landed (this is not leg P with an extra node): "
      "A was re-driven once and its live commit is a HOLD, T's `when` was true "
      "against it and T started exactly once — the settled face never denied "
      "the fixer its new life",
      starts_r["A"] == 1 and starts_r["T"] == 1
      and (rec_r["A"].get("output") or {}).get("verdict") == "hold",
      (starts_r, (rec_r["A"].get("output") or {}).get("verdict")))
check("legR C2 STOOD on the stamp: no reopen at all — zero `node.rework_open` "
      "naming C2, exactly ONE `node.rework_exhausted` naming C2 (the seeded "
      "round 2, `to` T), the durable stamp on its record, no face file left, "
      "and C2 started zero times",
      len(ev_ix(o["ev"], "node.rework_open", node="C2")) == 0
      and len(_exhausted_r) == 1
      and _exhausted_r[0].get("rounds") == 2
      and _exhausted_r[0].get("to") == "T"
      and isinstance(rec_r["C2"].get("rework_exhausted"), dict)
      and rec_r["C2"]["rework_exhausted"].get("to") == "T"
      and not (rr / "rework" / "C2.json").exists()
      and starts_r["C2"] == 0,
      (ev_ix(o["ev"], "node.rework_open", node="C2"), _exhausted_r,
       rec_r["C2"].get("rework_exhausted"), starts_r["C2"]))
check("legR the sibling loop closed on its OWN facts and released the cone: C1 "
      "settled `approved` once (its re-review saw the HOLD it asked for), its "
      "re-review started exactly once, and `report` — downstream of both "
      "carriers — ran once on the released board",
      len(ev_ix(o["ev"], "node.rework_settled", node="C1")) == 1
      and starts_r["C1"] == 1 and starts_r["report"] == 1
      and (rec_r["C1"].get("rework") or {}).get("settled") == "approved",
      (_settled_r, starts_r, (rec_r["C1"].get("rework") or {}).get("settled")))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------- leg (s): the commit→pop window
# est-sy342.77 REOPEN (hosted main run 48499512346 @5d95dfef): leg (n)'s
# window lands the retirement BEFORE the park, so it only races the pick.
# The hosted FAIL order lives in the OTHER seam: `_drive` commits the lane's
# done record inside `run_agent_node` and pops its live-id only when that
# call returns, so a pass head inside that gap reads the record SETTLED and
# the lane still LIVE — `_live()` is true (the staleness gate stays silent: a
# durable done is settled), the shipped re-entry conjunct `not _live()`
# skips, and the pick parks machine gate W. No pump pass can serve a deferred
# hold (est-sy342.31), so W dies at its deadline while H's dwell burns:
# `gate.parked(W) < gate.wait_timeout(W) < gate.auto_released(H) <
# node.started publish`, no by=check release, run FAILED — the reopen order
# verbatim. This leg makes the gap a STANDING FACT, not a race: `mid`'s
# worker is held (event waits, no sleeps, no host stress) after its done
# commit is durable and before the pop, and may only leave the window when
# the scheduler ENTERS the deferred hold's park (the cure's service point) or
# commits `gate.parked(W)` — whichever comes FIRST. A cured scheduler reaches
# the service point while the window is open (release there, with zero
# parked-W rows); at origin/main the pick wins and the W-park commit releases
# the lane, so the FAIL order reproduces deterministically. The only
# wall-clock drivers are H's own dwell (hold_timeout, as in leg F/N) and W's
# declared deadline (4 s — burned only on the red face).
DEF_S = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 1, "default_option": "go"},
         {"id": "mid", "type": "agent", "goal": "MID-work"},
         {"id": "W", "type": "gate", "after": ["mid"],
          "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                  "nodes/publish.json"],
                   "every_s": 1, "timeout_s": 4}},
         {"id": "publish", "type": "agent", "after": ["H"],
          "goal": "PUBLISH-work"}]


def drive_poplag(rid, graph, lag, hold_id, park_id):
    """Run `rid` with the commit→pop window pinned open: LAG's worker halts
    between its durable done commit and the `_live_ids` pop, and resumes at
    the first of (the scheduler entering the deferred hold's park, the
    machine gate's `gate.parked` commit). Records where the release landed
    and how many `gate.parked(park_id)` rows existed at that instant."""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    forcing = {"held": 0, "released_at": "", "parked_rows_at_release": -1,
               "timed_out": False}
    ev_rel = threading.Event()

    def _parked_rows(run_):
        p = Path(run_) / "events.jsonl"
        rows = 0
        try:
            for ln in p.read_text().splitlines():
                try:
                    e = json.loads(ln)
                except Exception:
                    continue
                if e.get("event") == "gate.parked" and e.get("node") == park_id:
                    rows += 1
        except OSError:
            pass
        return rows

    def _release(where, run_):
        if not forcing["released_at"] and not ev_rel.is_set():
            forcing["released_at"] = where
            forcing["parked_rows_at_release"] = _parked_rows(run_)
        ev_rel.set()

    orig_ran = wf.run_agent_node
    orig_park = wf.park_gate
    orig_log = wf.log

    def ran_wrapper(*a, **k):
        out = orig_ran(*a, **k)
        node = a[3] if len(a) > 3 else k.get("node")
        if node is not None and node.get("id") == lag \
                and not forcing["held"]:
            # the done commit is durable (it happens inside the call that
            # just returned) and the live-id has NOT popped: this return IS
            # the commit→pop window, held open by an event wait.
            forcing["held"] = 1
            if not ev_rel.wait(60):
                forcing["timed_out"] = True
                forcing["released_at"] = "seam-timeout-60s"
        return out

    def park_wrapper(run_, gate_, byid_, *a, **kw):
        if isinstance(gate_, dict) and gate_.get("id") == hold_id:
            _release("hold-park", run_)
        return orig_park(run_, gate_, byid_, *a, **kw)

    def log_wrapper(p, event, **kw):
        orig_log(p, event, **kw)
        if event == "gate.parked" and kw.get("node") == park_id:
            _release(f"gate.parked({park_id})", p)

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        wf.run_agent_node = ran_wrapper
        wf.park_gate = park_wrapper
        wf.log = log_wrapper
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    finally:
        wf.run_agent_node, wf.park_gate, wf.log = orig_ran, orig_park, orig_log
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return root, runs, forcing


root, runs, s_force = drive_poplag("pick_vs_hold_poplag_77",
                                   [dict(n) for n in DEF_S],
                                   lag="mid", hold_id="H", park_id="W")
o = observe(root, runs, "pick_vs_hold_poplag_77")
s_held = ev_ix(o["ev"], "gate.held", node="H")
s_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
s_park = ev_ix(o["ev"], "gate.parked", node="W")
s_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
s_wauto = ev_ix(o["ev"], "gate.auto_released", node="W")
s_start = ev_ix(o["ev"], "node.started", node="publish")
s_rel = [(i, o["ev"][i].get("by"))
         for i in ev_ix(o["ev"], "gate.released", node="W")]
check("legS the commit→pop window was pinned open and the scheduler reached "
      "the hold's service point INSIDE it: the lane's done commit was durable "
      "while its live-id had not popped, the hold park was entered at that "
      "instant, and zero gate.parked(W) rows existed yet (origin/main: the "
      "pick wins and the release lands at the W-park commit with a parked "
      "row already logged)",
      s_force["held"] == 1 and not s_force["timed_out"]
      and s_force["released_at"] == "hold-park"
      and s_force["parked_rows_at_release"] == 0,
      s_force)
check("legS the machine gate never timed out: no gate.wait_timeout(W), no "
      "auto_released(W) — the deferred hold was served before the pop-lag "
      "pass could hand it to the pick (hosted red order: parked < wait_timeout "
      "< auto_released < node.started publish)",
      not s_tout and not s_wauto, (s_tout, s_wauto))
check("legS W released by CHECK, not by the clock: the FIRST gate.released(W) "
      "carries by=check; at most one follow-on release may appear and it is "
      "the park-settle echo, never a timer release",
      s_rel and s_rel[0][1] == "check" and len(s_rel) <= 2
      and not s_wauto and not s_tout,
      s_rel)
check("legS the legG contract order holds: gate.held(H) < "
      "gate.auto_released(H) < gate.parked(W) < node.started(publish) < first "
      "gate.released(W) — the hold leads the park across the commit→pop "
      "window too",
      s_held and s_auto and s_park and s_start and s_rel
      and s_held[0] < s_auto[0] < s_park[0] < s_start[0] < s_rel[0][0],
      (s_held, s_auto, s_park, s_start, s_rel))
check("legS honest tail: publish started exactly once and the run closed "
      "done; mid started once",
      len(s_start) == 1 and o["status"] == "done"
      and len(ev_ix(o["ev"], "node.started", node="mid")) == 1,
      (len(s_start), o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------- leg (t): a live sibling, then retirement
# INSIDE the machine gate's park (HOLD 7580849902 B1 — clause (b), leg N's shape
# with the independent sibling renamed X and no commit→pop window). Leg N forces
# the retirement BEFORE the park, so only the pick races it; leg S pins the
# commit→pop gap, where the re-entry itself parks the hold. The residual
# interleaving is the ordinary one: X is genuinely live (record still a claim)
# when `mid` finishes, so `_relax` is False and the pass-head re-entry cannot
# serve the deferred self-serve hold; the pick then parks machine gate W WITH THE
# PUMP (`_live()`), X retires inside that park, and every pass left is a pump
# pass — where est-sy342.31 forbids serving a deferred hold. H is therefore never
# served, W's check can never see publish.json, publish never starts, and W dies
# at its own deadline while the hold sits servable: the reviewer's G1/G3/G4 order
# (and the same on main, G2/G5), run FAILED. The cure: a pump pass that finds the
# re-entry's service predicate true for a deferred self-serve hold returns
# `serve_hold`, park_gate unwinds on it, the OUTER pass serves H, and W re-parks
# on its first-park clock. X's worker is held by an event latch until
# `gate.parked(W)` commits, so the ordering is a standing fact, not a cadence
# coin; the only wall-clock drivers are H's dwell (hold_timeout 2) and W's
# declared 10 s window — burned only on the red face.
# SERVICE-LATENCY BOUND (FU-7 of HOLD 7582749989): the pump's unwind defers
# the hold's service by ONE park-loop tick (the pump cadence caps at 2 s), so
# a leg pinning a B1-shape window must carry slack GREATER than the dwell plus
# one tick, or it legitimately times out instead of pinning. Leg T gives it:
# W's window is 10 s against a 2 s dwell, and every observed release-by-check
# landed ~2 s after the park row.
DEF_T = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 2, "default_option": "go"},
         {"id": "X", "type": "agent", "goal": "X-work"},
         {"id": "mid", "type": "agent", "goal": "MID-work"},
         {"id": "W", "type": "gate", "after": ["mid"],
          "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                  "nodes/publish.json"],
                   "every_s": 1, "timeout_s": 10}},
         {"id": "publish", "type": "agent", "after": ["H"],
          "goal": "PUBLISH-work"}]


def drive_livepark(rid, graph, live_id, park_id):
    """Run `rid` with LIVE_ID's worker blocked (event wait, no sleep) until the
    scheduler commits `gate.parked(park_id)`: the lane is live with an unsettled
    record at the park pass and retires inside the park. Records the wall instant
    of the FIRST park row (the anchor proof reads the park mirror against it) and
    how many park rows the run wrote."""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    forcing = {"held": 0, "released_at": "", "timed_out": False,
               "first_park_ts": 0.0, "parked_rows": 0}
    ev_rel = threading.Event()
    _park_rows = [0]
    orig_ran = wf.run_agent_node
    orig_log = wf.log

    def ran_wrapper(*a, **k):
        node = a[3] if len(a) > 3 else k.get("node")
        if node is not None and node.get("id") == live_id \
                and not forcing["held"]:
            # live, and its record is still a pre-commit claim: the lane may
            # only run once the scheduler has parked the machine gate over it
            forcing["held"] = 1
            if not ev_rel.wait(60):
                forcing["timed_out"] = True
                forcing["released_at"] = "seam-timeout-60s"
        return orig_ran(*a, **k)

    def log_wrapper(p, event, **kw):
        orig_log(p, event, **kw)
        if event == "gate.parked" and kw.get("node") == park_id:
            _park_rows[0] += 1
            if _park_rows[0] == 1:
                forcing["first_park_ts"] = time.time()
                forcing["released_at"] = f"gate.parked({park_id})"
                ev_rel.set()

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        wf.run_agent_node = ran_wrapper
        wf.log = log_wrapper
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    finally:
        wf.run_agent_node, wf.log = orig_ran, orig_log
        ev_rel.set()
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    forcing["parked_rows"] = _park_rows[0]
    return root, runs, forcing


root, runs, t_force = drive_livepark("live_sibling_park_77",
                                     [dict(n) for n in DEF_T],
                                     live_id="X", park_id="W")
o = observe(root, runs, "live_sibling_park_77")
rt = runs / "live_sibling_park_77"
t_held = ev_ix(o["ev"], "gate.held", node="H")
t_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
t_park = ev_ix(o["ev"], "gate.parked", node="W")
t_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
t_wauto = ev_ix(o["ev"], "gate.auto_released", node="W")
t_start = ev_ix(o["ev"], "node.started", node="publish")
t_rel = [(i, o["ev"][i].get("by"))
         for i in ev_ix(o["ev"], "gate.released", node="W")]
_tmirror = rt / "gates" / "W.parked.json"
t_mirror = json.loads(_tmirror.read_text()) if _tmirror.exists() else {}
check("legT the live-sibling window was pinned: X's worker was held while the "
      "scheduler committed gate.parked(W) exactly once, and the lane retired "
      "inside that park (no seam timeout)",
      t_force["held"] == 1 and not t_force["timed_out"]
      and t_force["released_at"] == "gate.parked(W)"
      and t_force["parked_rows"] == 1,
      t_force)
check("legT the machine gate never timed out: no gate.wait_timeout(W), no "
      "auto_released(W) — the deferred hold became servable mid-park and the "
      "pump unwound the park instead of starving it (head red order: parked < "
      "wait_timeout < auto_released < node.started publish)",
      not t_tout and not t_wauto, (t_tout, t_wauto))
check("legT the hold was served INSIDE the park and before the gate could die: "
      "gate.held(H) < gate.parked(W) < gate.auto_released(H), and no "
      "gate.wait_timeout(W) precedes the hold's release — clause (b) over a live "
      "sibling (the hold's dwell burned during the pump park, not before it)",
      t_held and t_park and t_auto and t_held[0] < t_park[0] < t_auto[0]
      and not t_tout,
      (t_held, t_park, t_auto, t_tout))
check("legT W released by CHECK on a single park: exactly one gate.parked(W), "
      "the FIRST gate.released(W) carries by=check, and at most one follow-on "
      "release (the park-settle echo), never a timer release",
      len(t_park) == 1 and t_rel and t_rel[0][1] == "check" and len(t_rel) <= 2
      and not t_wauto and not t_tout,
      (t_park, t_rel))
check("legT the unwind did not buy a fresh window: the park mirror's clock is "
      "still the FIRST park's (started within the park entry that logged the "
      "row, deadline within the declared timeout_s of it, and the release face "
      "committed on that same clock) — H's 2 s dwell necessarily elapsed before "
      "the re-park, so an unanchored re-park would read >= hold_timeout late",
      t_force["first_park_ts"] > 0.0
      and t_mirror.get("state") == "released"
      and abs(float(t_mirror.get("started", -1e18)) - t_force["first_park_ts"]) < 0.5
      and 0.0 <= float(t_mirror.get("deadline", -1e18)) - t_force["first_park_ts"] <= 10.0 + 1.0,
      (t_mirror.get("started"), t_mirror.get("deadline"),
       t_force["first_park_ts"], t_mirror.get("state")))
check("legT honest tail: publish started exactly once and the run closed done; "
      "X and mid each started once",
      len(t_start) == 1 and o["status"] == "done"
      and len(ev_ix(o["ev"], "node.started", node="X")) == 1
      and len(ev_ix(o["ev"], "node.started", node="mid")) == 1,
      (len(t_start), o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------- leg (u): an INDEPENDENT parked gate vs
# the served hold's dwell (R1 of HOLD 7582749989 — the regression leg T's cure
# introduced against main; see the module docstring). W1 (no `after`) parks
# WITH the pump while X's worker is latched on the park row; X retires inside
# the park; the check turns true only at the retirement instant (executor
# seam, after the finally popped the live-id). H's 8 s dwell outlives W1's
# 6 s window exactly when the unwind stops the polls: the unconditional
# serve_hold at 6e626cc7 loses W1, the gated unwind and main both release it
# by check mid-dwell and close done.
# BOUND STATED (FU-12 of HOLD 7583887816): the green side assumes X's fake
# child spawns and retires inside W1's 6 s window — the observed `by=check`
# release lands ~2 s after the park row. A runner starved enough to delay the
# child past ~4 s turns this leg red with a legitimate `gate.wait_timeout(W1)`:
# that is the window's own contract, not a pin failure.
CHECK_MARK = ('import pathlib, sys; '
              'sys.exit(0 if pathlib.Path(sys.argv[1]).is_file() else 1)')
DEF_U = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 8, "default_option": "go"},
         {"id": "X", "type": "agent", "goal": "X-work"},
         {"id": "W1", "type": "gate",
          "wait": {"until_argv": [sys.executable, "-c", CHECK_MARK,
                                  "x-retired.marker"],
                   "every_s": 1, "timeout_s": 6}},
         {"id": "publish", "type": "agent", "after": ["H"],
          "goal": "PUBLISH-work"}]


def drive_indwell(rid, graph, live_id, park_id, marker_name, on_park=None):
    """drive_livepark's latch (LIVE_ID's worker blocks on an event until the
    scheduler commits `gate.parked(park_id)`) plus a retirement marker: the
    machine gate's check turns true on `marker_name`, written at the executor
    seam AFTER `_drive` fully returned — done record committed, `finally`
    popped the live-id. `check true` therefore implies the retirement is
    visible to the next pump pass, and the pump pass runs at the top of the
    park-loop iteration whose probe sits at its tail: the leg's faces are
    event-ordered, not timed. `on_park` runs synchronously on the scheduler
    thread at that first park row, BEFORE the latch releases (leg Y degrades a
    face there); its return value is recorded as `forcing["on_park"]`."""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE,
                                            "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    forcing = {"held": 0, "released_at": "", "timed_out": False,
               "first_park_ts": 0.0, "parked_rows": 0, "on_park": None}
    ev_rel = threading.Event()
    _park_rows = [0]
    _marker_written = [False]
    marker = r / marker_name
    orig_ran = wf.run_agent_node
    orig_log = wf.log
    orig_tpe = wf.ThreadPoolExecutor

    def ran_wrapper(*a, **k):
        node = a[3] if len(a) > 3 else k.get("node")
        if node is not None and node.get("id") == live_id \
                and not forcing["held"]:
            # live, record still a pre-commit claim: the lane may only run
            # once the scheduler has parked the machine gate over it
            forcing["held"] = 1
            if not ev_rel.wait(60):
                forcing["timed_out"] = True
                forcing["released_at"] = "seam-timeout-60s"
        return orig_ran(*a, **k)

    def log_wrapper(p, event, **kw):
        orig_log(p, event, **kw)
        if event == "gate.parked" and kw.get("node") == park_id:
            _park_rows[0] += 1
            if _park_rows[0] == 1:
                forcing["first_park_ts"] = time.time()
                forcing["released_at"] = f"gate.parked({park_id})"
                if on_park is not None:
                    # synchronous on the scheduler thread, BEFORE the latch
                    # releases: the leg mutates a face while the latched lane
                    # cannot yet retire (leg Y degrades the dwell face here)
                    forcing["on_park"] = on_park(p)
                ev_rel.set()

    def tracked_executor(*a, **kw):
        ex = orig_tpe(*a, **kw)
        real_submit = ex.submit

        def submit(fn, *sa, **skw):
            def traced():
                try:
                    return fn(*sa, **skw)
                finally:
                    # the retirement instant: `_drive` fully returned (done
                    # committed, finally popped the live-id) — the check may
                    # now turn true (est-sy342.29's executor-seam law)
                    if not _marker_written[0]:
                        _marker_written[0] = True
                        marker.write_text("retired\n")
            return real_submit(traced, *sa, **skw)

        ex.submit = submit
        return ex

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        wf.run_agent_node = ran_wrapper
        wf.log = log_wrapper
        wf.ThreadPoolExecutor = tracked_executor
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    finally:
        wf.run_agent_node, wf.log, wf.ThreadPoolExecutor = \
            orig_ran, orig_log, orig_tpe
        ev_rel.set()
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    forcing["parked_rows"] = _park_rows[0]
    return root, runs, forcing


root, runs, u_force = drive_indwell("indep_gate_dwell_77",
                                    [dict(n) for n in DEF_U],
                                    live_id="X", park_id="W1",
                                    marker_name="x-retired.marker")
o = observe(root, runs, "indep_gate_dwell_77")
ur = runs / "indep_gate_dwell_77"
u_held = ev_ix(o["ev"], "gate.held", node="H")
u_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
u_park = ev_ix(o["ev"], "gate.parked", node="W1")
u_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W1")
u_start = ev_ix(o["ev"], "node.started", node="publish")
u_rel = [(i, o["ev"][i].get("by"))
         for i in ev_ix(o["ev"], "gate.released", node="W1")]
_umirror = ur / "gates" / "W1.parked.json"
u_mirror = json.loads(_umirror.read_text()) if _umirror.exists() else {}
check("legU the independent-gate window was pinned: X's worker was held while "
      "the scheduler committed gate.parked(W1) exactly once and the lane "
      "retired inside that park (no seam timeout)",
      u_force["held"] == 1 and not u_force["timed_out"]
      and u_force["released_at"] == "gate.parked(W1)"
      and u_force["parked_rows"] == 1,
      u_force)
check("legU the independent machine gate never timed out: no "
      "gate.wait_timeout(W1) and the run closed done — the served hold's "
      "dwell must not cost a parked gate that does not depend on it its "
      "polls (R1 red face at 6e626cc7: parked < wait_timeout, run FAILED)",
      not u_tout and o["status"] == "done", (u_tout, o["status"]))
check("legU W1 released by CHECK while the hold's dwell was still running: "
      "gate.held(H) < gate.parked(W1) < first gate.released(W1) by=check < "
      "gate.auto_released(H) — on main and on the cure the gate is released "
      "by its check before the hold auto-releases, not by the clock",
      u_held and u_park and u_rel and u_auto
      and u_rel[0][1] == "check"
      and u_held[0] < u_park[0] < u_rel[0][0] < u_auto[0]
      and not u_tout,
      (u_held, u_park, u_rel, u_auto, u_tout))
check("legU the single park kept its own clock: one gate.parked(W1) row and "
      "the park mirror is that first park's released face (started within "
      "0.5 s of the row instant, deadline within the declared timeout_s + 1 s "
      "of it) — the cure never traded parked polls for a re-park window",
      len(u_park) == 1 and u_mirror.get("state") == "released"
      and abs(float(u_mirror.get("started", -1e18))
              - u_force["first_park_ts"]) < 0.5
      and 0.0 <= float(u_mirror.get("deadline", -1e18))
              - u_force["first_park_ts"] <= 6.0 + 1.0,
      (u_mirror.get("started"), u_mirror.get("deadline"),
       u_force["first_park_ts"], u_mirror.get("state")))
check("legU honest tail: publish started exactly once, only after the hold's "
      "auto-release, and the run closed done; X started once",
      len(u_start) == 1 and o["status"] == "done"
      and u_auto and u_auto[0] < u_start[0]
      and len(ev_ix(o["ev"], "node.started", node="X")) == 1,
      (len(u_start), o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ============ legs (v)-(aa): the #967 follow-ups (est-sy342.156, wave-11)
# Legs S/T/U pin the deferred-hold cure's ORDERS. Its reviews recorded that
# four parts of it were UNPINNED — mutants D1/D2/D3 and the degraded dwell face
# each left this file green — and that a hold parked by the re-entry leaves a
# stale `_deferred_holds` member behind (FU-4 of HOLD 7580849902). Legs V/W/X
# kill D1/D2/D3, leg Y pins the degraded face as accepted behaviour, and leg Z
# pins the one re-pend route the stale member could ever have bitten (the
# reload, which clears the set together with the announce memory).
# FU-9 of HOLD 7583887816 asked for the `or _hht is None` disjunct to be either
# deleted with a proof or labelled defensive; it is labelled in the code and in
# the changelog, and the label's reachability claim is pinned HERE by leg Y,
# which decides pump actions with the dwell face gone. HOLD 25 B1 added leg AA:
# the review's LITERAL single-site D3 is live on the bare plain-hold shape
# (no pickable sibling to shield the arm) — leg X survives it only because its
# graph carries the sibling wait gate that shields it.

def drive_gap(rid, graph, gap_id, park_id, hold_id, gap="after-commit",
              cap=20, on_log=None, bail_on_pump=False, bail_on_timeout=True):
    """Latch the lane `gap_id` at one of two scheduler-visible seams and release
    it at the FIRST of (the scheduler committing `gate.parked(park_id)`, the
    scheduler entering `park_gate` for `hold_id`):

      gap="after-commit" — the lane's done record is durable and its live-id has
        NOT been popped (the commit→pop window leg S pins);
      gap="before-run"  — the lane is live with no record at all: a genuinely
        live lane whose record still reads `pending`.

    Records WHERE the release landed, so a leg that pins which arm fired first
    reads the forcing rather than the wall. The FIRST entry for `hold_id` also
    records its pump argument as `park_pump`: `"none"`, `"pump"`, or `""` (the
    hold never entered a park) — leg X pins that a plain hold's re-entry park
    carries NO pump. `on_log(event, run_dir)` sees every event (leg Z uses it to
    amend mid-park). `bail_on_timeout` posts an operator answer for `hold_id`
    when the latch times out, and `bail_on_pump` posts it at the FIRST
    pump-carrying entry: on a red face a PLAIN hold parked WITH a pump never
    takes park_gate's `ht is None and pump is None` → `held` exit and has no
    expiry and takes no verdict until someone answers, and the leg must report a
    red instead of idling the file to the shard wall. `bail_on_timeout=False`
    lets the latch expire WITHOUT posting an answer — the bare-shape leg (AA)
    must close the window on the timeout alone, because a posted answer would
    release the hold at the pick and the hold would never enter a park at all.
    The forcing also counts `window_passes`: the distinct scheduler passes that
    ran while the latch was held and not yet released, so a leg can pin that
    its window really contained a pass (a starved runner that ran none must
    read red, never green with the arm unevaluated). Returns (root, runs,
    forcing)."""
    root, runs = fresh(rid)
    r = runs / rid
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    forcing = {"held": 0, "released_at": "", "timed_out": False, "bailed": False,
               "parked_rows": 0, "first_park_ts": 0.0, "on_log": None,
               "park_pump": "", "window_passes": 0}
    ev_rel = threading.Event()
    _gate = next(n for n in graph if n["id"] == hold_id)
    _byid = {n["id"]: n for n in graph}

    def _release(where):
        if not forcing["released_at"]:
            forcing["released_at"] = where
        ev_rel.set()

    def _bail():
        forcing["bailed"] = True
        (r / "gates").mkdir(exist_ok=True)
        (r / "gates" / f"{hold_id}.json").write_text(json.dumps(
            {"answer": _gate.get("default_option", "go"), "by": "operator",
             "_def": WFC.efp(_byid, _gate),
             "fp_rule_version": WFC.FP_RULE_VERSION}))

    orig_ran, orig_park, orig_log = wf.run_agent_node, wf.park_gate, wf.log
    orig_rec = wf.node_rec
    _win_seen = set()

    def rec_wrapper(r_, n_, byid_, *a, **kw):
        # Count the distinct scheduler passes that run while the latch holds
        # (FU-H, HOLD 29): the pass-head record read is the one call every pass
        # makes, and `_pass_no` is the pass's own counter (read from the
        # `_sched_tick` frame, the seam the Force class already keys on).
        rec = orig_rec(r_, n_, byid_, *a, **kw)
        if forcing["held"] and not forcing["released_at"]:
            fr = sys._getframe(1)
            while fr is not None and fr.f_code.co_name != SCHED_FRAME:
                fr = fr.f_back
            pn = fr.f_locals.get("_pass_no") if fr is not None else None
            if isinstance(pn, list) and pn and pn[0] not in _win_seen:
                _win_seen.add(pn[0])
                forcing["window_passes"] += 1
        return rec

    def ran_wrapper(*a, **k):
        node = a[3] if len(a) > 3 else k.get("node")
        is_gap = node is not None and node.get("id") == gap_id and not forcing["held"]
        if is_gap and gap == "before-run":
            forcing["held"] = 1
            if not ev_rel.wait(cap):
                forcing["timed_out"] = True
                if bail_on_timeout:
                    _bail()
        out = orig_ran(*a, **k)
        if is_gap and gap == "after-commit":
            forcing["held"] = 1
            if not ev_rel.wait(cap):
                forcing["timed_out"] = True
                if bail_on_timeout:
                    _bail()
        return out

    def park_wrapper(run_, gate_, byid_, *a, **kw):
        if isinstance(gate_, dict) and gate_.get("id") == hold_id:
            _pumped = kw.get("pump") is not None or (len(a) > 1 and a[1] is not None)
            if not forcing["park_pump"]:
                forcing["park_pump"] = "pump" if _pumped else "none"
            if _pumped and bail_on_pump:
                _bail()
            _release("hold-park")
        return orig_park(run_, gate_, byid_, *a, **kw)

    def log_wrapper(p, event, **kw):
        orig_log(p, event, **kw)
        if event == "gate.parked" and kw.get("node") == park_id:
            forcing["parked_rows"] += 1
            if forcing["parked_rows"] == 1:
                forcing["first_park_ts"] = time.time()
                _release(f"gate.parked({park_id})")
        if on_log is not None:
            forcing["on_log"] = on_log(event, p)

    try:
        wf.run_agent_node = ran_wrapper
        wf.park_gate = park_wrapper
        wf.log = log_wrapper
        wf.node_rec = rec_wrapper
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    finally:
        wf.run_agent_node, wf.park_gate, wf.log = orig_ran, orig_park, orig_log
        wf.node_rec = orig_rec
        ev_rel.set()
    return root, runs, forcing


# -------------------------------------------------- leg (v): the pump rides the
# re-entry's own hold park (FU-1 of HOLD 7580849902; mutant D1). Leg U proved
# the pump inside a MACHINE gate's park; this proves it in the re-entry's HOLD
# park, the other site #967's arm touches. D1 (`pump=None` on that park) left
# this file green — leg U's park is a machine gate's, so nothing re-entered —
# and it is observable: the sibling gate's `when`-false skip is a pump-pass
# action, so it lands mid-dwell only when the park pumps.
DEF_V = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 3, "default_option": "go"},
         {"id": "mid", "type": "agent", "goal": "MID-work"},
         {"id": "gskip", "type": "gate", "after": ["mid"], "question": "Q2?",
          "options": ["go"], "when": "out.mid.verdict == 'ship'"},
         {"id": "post", "type": "agent", "after": ["gskip"], "goal": "POST-work"},
         {"id": "publish", "type": "agent", "after": ["H"], "goal": "PUBLISH-work"}]
root, runs, v_force = drive_gap("pump_mid_dwell_156", [dict(n) for n in DEF_V],
                                gap_id="mid", park_id="gskip", hold_id="H")
o = observe(root, runs, "pump_mid_dwell_156")
v_held = ev_ix(o["ev"], "gate.held", node="H")
v_park = ev_ix(o["ev"], "gate.parked", node="H")
v_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
v_skip = ev_ix(o["ev"], "gate.skipped", node="gskip")
v_pskip = ev_ix(o["ev"], "node.skipped", node="post")
v_start = ev_ix(o["ev"], "node.started", node="publish")
check("legV the commit→pop window was pinned and the scheduler parked the hold "
      "INSIDE it, so the release rode the hold's own park entry and not a "
      "gate.parked row (a gate.parked row means the sibling gate was picked "
      "first: the re-entry never fired)",
      v_force["held"] == 1 and not v_force["timed_out"]
      and v_force["released_at"] == "hold-park", v_force)
check("legV the re-entry's hold park RUNS THE PUMP: the sibling gate's "
      "`when`-false skip and the cascade's `node.skipped(post)` are BOTH "
      "committed while the hold's dwell is still running. Mutant D1 "
      "(pump=None on that park) leaves the pump-less park to burn the dwell and "
      "commits both only after gate.auto_released(H); the review's own replay "
      "got held 4 s / parked 10 s / 0 skips / run FAILED",
      v_held and v_auto and v_skip and v_pskip
      and v_skip[0] < v_auto[0] and v_pskip[0] < v_auto[0]
      and not v_force["timed_out"],
      (v_held, v_skip, v_pskip, v_auto, v_force))
check("legV the pump bought service, not a second park: no `gate.parked(H)` row "
      "exists (a hold's park logs none — its mirror is the held face), exactly "
      "one gate.held(H) announce for the generation, one auto-release, publish "
      "started exactly once after it, the run closed done and no lane ran twice",
      not v_park and len(v_held) == 1 and len(v_auto) == 1
      and not ev_ix(o["ev"], "gate.wait_timeout", node="H")
      and len(v_start) == 1 and v_auto[0] < v_start[0]
      and o["status"] == "done"
      and len(ev_ix(o["ev"], "node.started", node="mid")) == 1,
      (v_park, v_held, v_auto, v_start, o["status"]))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------- leg (w): the all-settled restriction is
# load-bearing (FU-2 of HOLD 7580849902; mutant D2). Leg N already pins the
# pump's OWN pick rule, so the pump must stay at the first parked machine gate
# (its `every_s 1` cadence). Here the lane is live with NO record at all — a
# pre-commit claim, not a retirement — so D2 (drop the `all(... settled ...)`
# conjunct) parks the hold over a lane that is genuinely still working and
# loses the sibling's poll to the dwell.
DEF_W = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 4, "default_option": "go"},
         {"id": "X", "type": "agent", "goal": "X-work"},
         {"id": "W", "type": "gate",
          "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE, "nodes/X.json"],
                   "every_s": 1, "timeout_s": 12}},
         {"id": "X2", "type": "agent", "after": ["X"], "goal": "X2-work"},
         {"id": "publish", "type": "agent", "after": ["H"], "goal": "PUBLISH-work"}]
root, runs, w_force = drive_gap("unsettled_sibling_156", [dict(n) for n in DEF_W],
                                gap_id="X", park_id="W", hold_id="H",
                                gap="before-run")
o = observe(root, runs, "unsettled_sibling_156")
w_parkW = ev_ix(o["ev"], "gate.parked", node="W")
w_relW = [i for i in ev_ix(o["ev"], "gate.released", node="W")
          if o["ev"][i].get("by") == "check"]
w_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
w_x2 = ev_ix(o["ev"], "node.started", node="X2")
check("legw the hold was NOT parked over an unsettled record: the pass head "
      "handed the pick to the sibling gate, so the release rode "
      "`gate.parked(W)` and not a `park_gate` entry for the hold. Mutant D2 "
      "(the all-settled conjunct gone) parks the hold at the latch instant "
      "instead — the review's replay shows `gate.held(H) < gate.parked(W)`, "
      "the machine gate's first probe 4 s late and its successor waiting out "
      "the dwell behind the synchronous park",
      w_force["held"] == 1 and not w_force["timed_out"]
      and w_force["released_at"] == "gate.parked(W)", w_force)
check("legw the sibling lane and its successor both moved BEFORE the dwell "
      "landed (the restriction is load-bearing, not cosmetic) and no pump-less "
      "park or watchdog re-arm is involved anywhere",
      w_parkW and w_auto and w_x2 and w_relW
      and w_parkW[0] < w_auto[0] and w_x2[0] < w_auto[0] and w_relW[0] < w_auto[0]
      and not ev_ix(o["ev"], "gate.wait_timeout", node="W")
      and not ev_ix(o["ev"], "gate.watchdog_settled"),
      (w_parkW, w_relW, w_x2, w_auto))
check("legw run closes done with one lane start each, and the release rode a "
      "real park — the wait gate's park mirror is on disk (the anchor clock law "
      "legT already pins is not re-claimed here)",
      o["status"] == "done" and len(w_parkW) == 1
      and len(w_x2) == 1
      and len(ev_ix(o["ev"], "node.started", node="X")) == 1
      and (runs / "unsettled_sibling_156" / "gates" / "W.parked.json").exists(),
      (o["status"], w_parkW, w_x2))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------- leg (x): a PLAIN hold in the window
# keeps the old law (FU-3 of HOLD 7580849902; mutant D3). A plain hold parked in
# the pop gap never takes park_gate's `ht is None and pump is None` → held
# exit (its pump is NOT None once the relaxation reaches it), so D3 does not
# merely print differently: the runner sits resident in a park that has no
# expiry and takes no answer until an operator answers, and the lane's
# successor runs when it should never have. The green face pins the whole
# shape; the bail seam ends a red run instead of hanging the file.
DEF_X = [{"id": "H", "type": "gate", "question": "hold? answer go",
          "options": ["go"]},
         {"id": "mid", "type": "agent", "goal": "MID-work"},
         {"id": "W", "type": "gate", "after": ["mid"],
          "wait": {"until_argv": [sys.executable, "-c", CHECK_DONE,
                                  "nodes/mid.json"],
                   "every_s": 1, "timeout_s": 8}},
         {"id": "publish", "type": "agent", "after": ["H"], "goal": "PUBLISH-work"}]
root, runs, x_force = drive_gap("plain_hold_popgap_156", [dict(n) for n in DEF_X],
                                gap_id="mid", park_id="W", hold_id="H",
                                bail_on_pump=True)
o = observe(root, runs, "plain_hold_popgap_156")
x_exit = json.loads((runs / "plain_hold_popgap_156" / "runner_exit.json")
                    .read_text()) \
    if (runs / "plain_hold_popgap_156" / "runner_exit.json").exists() else {}
x_parkH = ev_ix(o["ev"], "gate.parked", node="H")
x_parkW = ev_ix(o["ev"], "gate.parked", node="W")
x_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W")
x_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
x_start = ev_ix(o["ev"], "node.started", node="publish")
check("legX the POP GAP alone does not relax the defer for a PLAIN hold: the "
      "hold was not served inside the window — the release rode "
      "`gate.parked(W)`, the hold's re-entry park carried NO pump (a pump there "
      "is the D3 face: `ht is None and pump is None` never fires and the runner "
      "goes resident), no `gate.parked(H)` row exists (holds log none), and no "
      "bail answer was needed. Mutant D3 (the `_selfserve` protection gone from "
      "both `_relax` and the arm's last conjunct) parks the plain hold WITH A "
      "PUMP at the latch instant, so the release rides `hold-park` and only the "
      "bail answer ends the run",
      x_force["held"] == 1 and not x_force["timed_out"] and not x_force["bailed"]
      and x_force["released_at"] == "gate.parked(W)"
      and x_force["park_pump"] == "none"
      and x_parkW and not x_parkH, x_force)
check("legX the pop-gap relaxation must not reach a plain hold's release: no "
      "auto-release, no answer face, and its successor never started",
      x_auto == [] and x_start == []
      and not (runs / "plain_hold_popgap_156" / "gates" / "H.json").exists(),
      (x_auto, x_start))
check("legX the runner still exits `held at H` for a plain hold, so the exit "
      "face is the same as main's (leg O pins the pump-less park); under D3 the "
      "run closes `done` with the publish lane spawned instead",
      o["status"] == "held"
      and x_exit.get("reason") == "held at H"
      and x_parkW and not x_tout,
      (o["status"], x_exit.get("reason"), x_parkW, x_tout))
shutil.rmtree(root, ignore_errors=True)

# --------------------------------------- leg (y): the degraded dwell face keeps
# pumping (FU-8 of HOLD 7583887816; mutmiss). Leg U pins the arm's three GOOD
# faces; none of them covered the case the refix receipt left open. The face is
# removed at the instant the independent gate's park row commits — before the
# lane retires, so every pump pass of that park decides with no `since` to read.
def _y_on_park(run_dir):
    """FU-8: drop the dwell face at the park row and report whether it was there."""
    p = Path(run_dir) / "gates" / "H.held.json"
    existed = p.exists()
    try:
        p.unlink()
    except OSError:
        pass
    return {"existed": existed}


root, runs, y_force = drive_indwell("degraded_dwell_face_156",
                                    [dict(n) for n in DEF_U],
                                    live_id="X", park_id="W1",
                                    marker_name="x-retired.marker",
                                    on_park=_y_on_park)
o = observe(root, runs, "degraded_dwell_face_156")
y_park = ev_ix(o["ev"], "gate.parked", node="W1")
y_held = ev_ix(o["ev"], "gate.held", node="H")
y_tout = ev_ix(o["ev"], "gate.wait_timeout", node="W1")
y_rel = [i for i in ev_ix(o["ev"], "gate.released", node="W1")
         if o["ev"][i].get("by") == "check"]
y_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
check("legY the degraded face was really degraded while the hold was still "
      "deferred: the dwell face existed and was removed at the park row, with "
      "the latch pinned on that row (a `hold-park` release means the hold "
      "parked first — a different shape than the one this leg pins)",
      isinstance(y_force.get("on_park"), dict) and y_force["on_park"]["existed"]
      and y_force["held"] == 1 and y_park
      and y_force["released_at"] == "gate.parked(W1)", y_force)
check("legY a hold whose dwell face is missing/unreadable keeps the pump alive "
      "instead of unwinding: the independent gate's `by=check` release lands "
      "BEFORE the hold's auto-release and the run closes done. The reversal "
      "(mutmiss: the arm returns `serve_hold` on a non-numeric `since`) unwinds "
      "the park, re-clocks a fresh dwell whose whole window is the synchronous "
      "park, and W1 dies on its own anchored deadline — the review's replay "
      "gives parked(W1) < auto_released(H) < wait_timeout(W1) and a FAILED run",
      y_rel and y_auto and y_rel[0] < y_auto[0] and not y_tout
      and o["status"] == "done",
      (y_park, y_rel, y_auto, y_tout, o["status"]))
check("legY the degraded face cost one park, not a re-park: exactly one "
      "gate.parked(W1) row, no watchdog re-arm, and the mirror's terminal face "
      "is `released`",
      len(y_park) == 1 and not ev_ix(o["ev"], "gate.watchdog_settled")
      and json.loads((runs / "degraded_dwell_face_156" / "gates"
                      / "W1.parked.json").read_text()).get("state") == "released",
      (y_park, o["ev"][ev_ix(o["ev"], "gate.watchdog_settled")[0]]
       if ev_ix(o["ev"], "gate.watchdog_settled") else None))
shutil.rmtree(root, ignore_errors=True)

# ------------------------------------------ leg (z): the stale deferred id dies
# with the park (FU-4 of HOLD 7580849902). The pick re-adds a hold parked by the
# re-entry on every pump pass inside its own park, so the id outlives the
# release; the pick then SKIPS deferred ids, which is exactly what would swallow
# the `gate.held` announce (and the dwell re-seed and the operator wake) for a
# re-pended gate. TWO routes re-pend a released gate: the reload (which clears
# the announce memory with the set) and REWORK — `_rework_pass` →
# `_rework_invalidate(inter | {nid})` unlinks the round-chain records and reads
# them PENDING with no reload, and the validator forbids a gate only as carrier
# or target, so a hold between the fixer and the carrier re-pends this way
# (FU-A of HOLD 25). On the rework route the efp does not move, and the
# (id, efp) announce memory `_gate_phase` is popped at the pass head for every
# gate that leaves `pending` — a released gate's announce memory is already
# gone when the re-pend lands, so the stale-deferred-member cure is
# behaviour-neutral there too: a re-pended hold re-announces, and a hold whose
# answer face still validates re-releases at the pick before any announce or
# park (by code read; the rework route is not probed by this leg). DECISION: a
# reworked round's hold is a fresh pending gate — it re-announces and re-reads
# its dwell face (`read_held_face` carries a valid `since`; park_gate re-clocks
# only a missing or efp-invalid face), never a silent swallow — and THIS leg is
# the pin for the law the stale member would otherwise break: a re-pended
# deferred hold re-announces for its new efp.
_z_state = {"amended": False, "err": ""}


def _z_on_log(event, run_dir):
    if event != "gate.skipped" or _z_state["amended"]:
        return None
    _z_state["amended"] = True
    try:
        g2 = [dict(n) for n in DEF_Z]
        g2[0]["question"] = "Q amended?"
        d = Path(run_dir)
        (d / "graph.json").write_text(json.dumps({"nodes": g2}))
        (d / "restart.request").write_text("amend-legz-156")
    except Exception as exc:            # noqa: BLE001 — the leg reports, not raises
        _z_state["err"] = f"{type(exc).__name__}: {exc}"
    return {"amended": True}


DEF_Z = [{"id": "H", "type": "gate", "question": "Q?", "options": ["go"],
          "hold_timeout": 3, "default_option": "go"},
         {"id": "mid", "type": "agent", "goal": "MID-work"},
         {"id": "gskip", "type": "gate", "after": ["mid"], "question": "Q2?",
          "options": ["go"], "when": "out.mid.verdict == 'ship'"},
         {"id": "post", "type": "agent", "after": ["gskip"], "goal": "POST-work"},
         {"id": "publish", "type": "agent", "after": ["H"], "goal": "PUBLISH-work"}]
root, runs, z_force = drive_gap("repend_reannounce_156", [dict(n) for n in DEF_Z],
                                gap_id="mid", park_id="gskip", hold_id="H",
                                on_log=_z_on_log)
o = observe(root, runs, "repend_reannounce_156")
z_held = ev_ix(o["ev"], "gate.held", node="H")
z_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
z_re = ev_ix(o["ev"], "graph.reloaded")
z_skip = ev_ix(o["ev"], "gate.skipped", node="gskip")
z_tout = ev_ix(o["ev"], "gate.wait_timeout", node="H")
z_start = ev_ix(o["ev"], "node.started", node="publish")
check("legz the amend landed INSIDE the hold's pump park: the hold parked at "
      "the latch, the pump pass then committed the sibling's skip, and the "
      "reload was consumed after that skip (a `graph.reloaded` row must exist "
      "and sit after `gate.skipped(gskip)`)",
      z_force["held"] == 1 and not z_force["timed_out"]
      and not _z_state["err"] and _z_state["amended"] and z_re and z_skip
      and z_re[0] > z_skip[0], (z_force, _z_state, z_re, z_skip))
check("legz the re-pended deferred hold RE-ANNOUNCES for its new efp: exactly "
      "two gate.held(H) rows and the second one sits after the reload. The harm "
      "this pins is a stale `_deferred_holds` member — the pick skips deferred "
      "ids, so a re-pended hold would park with no announce, no dwell re-seed "
      "and no operator wake (one `gate.held(H)` row and an auto-release with "
      "nobody woken)",
      len(z_held) == 2 and z_re and z_held[1] > z_re[0],
      (z_held, z_re, _z_state))
check("legz the re-pend served once and closed the run: one auto-release, no "
      "wait_timeout, and the publish lane started exactly once — AFTER the "
      "second `gate.held(H)` row, so the re-parked hold was served on a fresh "
      "dwell (the reload invalidated the marker: park_gate re-seeded `since`), "
      "not swallowed by a stale deferred member",
      len(z_auto) == 1 and not z_tout and len(z_start) == 1
      and z_held and z_start[0] > z_held[-1]
      and o["status"] == "done",
      (z_auto, z_tout, z_start, z_held, o["status"]))
shutil.rmtree(root, ignore_errors=True)

# -------------------------------------- leg (aa): the BARE plain hold in the
# window — no sibling gate anywhere (HOLD 25 B1: the review's literal D3 is
# LIVE on this shape; the "inert behind the `_pick_gate` shield / a plain-hold
# shape always has the sibling pickable" premise was false). The reviewer's
# probe (head and forge/main exit
# `held at H` with a pump-less first park; the literal single-site mutant
# D3a crashes the runner; this file was 108/108 under D3a) is the before-face.
# Leg X survives the same mutant only because its graph carries a sibling
# wait gate W — that gate is leg X's shield. Here there is no second gate, so
# the arm's `(_selfserve or _pick_gate is None)` conjunct passes by ABSENCE
# and the mutant's `_relax` reaches it inside the commit→pop window. The
# latch is the after-commit seam with `bail_on_timeout=False`: the GREEN face
# is the latch surviving the whole window (cap 4 s against the one-tick
# ≤ 2 s cadence bound leg T states) AND the window having spanned at least one
# scheduler pass (`window_passes >= 1`, FU-H of HOLD 29: a starved runner that
# ran no pass inside the window reads RED here instead of green with the arm
# unexercised), no answer posted, and H's first park arriving only after the
# pop, pump-less, exiting `held at H` — main's face.
# Under D3a the park lands INSIDE the window WITH the pump and `park_gate`'s
# hold dwell arithmetic dies at `if _hs >= ht` (`TypeError: '>=' not supported
# between instances of 'int' and 'NoneType'`, ht None): that crash is this
# leg's red face, and the leg CATCHES it (FU-G of HOLD 29) so the leg reports
# a FAIL row and the file still prints its totals line — an uncaught traceback
# aborted the file before the totals and left any leg appended after AA unrun
# under the mutant.
DEF_AA = [{"id": "H", "type": "gate", "question": "hold? answer go",
           "options": ["go"]},
          {"id": "mid", "type": "agent", "goal": "MID-work"},
          {"id": "publish", "type": "agent", "after": ["H"],
           "goal": "PUBLISH-work"}]
check("legAA the shape is bare: ONE gate node in the graph — the deferred "
      "hold itself, with no hold_timeout — so the arm's `(_selfserve or "
      "_pick_gate is None)` conjunct passes by ABSENCE of any pickable "
      "sibling and the literal single-site mutant has no second shield to "
      "hide behind (leg X's shield is its wait gate W). This pins the shape, "
      "so a later edit cannot silently turn this leg into a second legX",
      sum(1 for n in DEF_AA if n["type"] == "gate") == 1
      and DEF_AA[0]["id"] == "H" and not DEF_AA[0].get("hold_timeout"),
      DEF_AA)
root = runs = None
aa_err = ""
aa_force = {"held": 0, "timed_out": False, "bailed": False, "park_pump": "",
            "released_at": "", "window_passes": 0}
try:
    root, runs, aa_force = drive_gap("bare_hold_popgap_156",
                                     [dict(n) for n in DEF_AA],
                                     gap_id="mid", park_id="W", hold_id="H",
                                     cap=4, bail_on_timeout=False)
    o = observe(root, runs, "bare_hold_popgap_156")
except Exception as exc:    # noqa: BLE001 — the leg reports a red row, not an abort
    aa_err = f"{type(exc).__name__}: {exc}"
    o = {"ev": [], "status": ""}
aa_ro = runs / "bare_hold_popgap_156" if runs is not None else None
aa_exit = json.loads((aa_ro / "runner_exit.json").read_text()) \
    if aa_ro is not None and (aa_ro / "runner_exit.json").exists() else {}
aa_held = ev_ix(o["ev"], "gate.held", node="H")
aa_parkH = ev_ix(o["ev"], "gate.parked", node="H")
aa_auto = ev_ix(o["ev"], "gate.auto_released", node="H")
aa_tout = ev_ix(o["ev"], "gate.wait_timeout", node="H")
aa_start = ev_ix(o["ev"], "node.started", node="publish")
check("legAA the POP GAP does not park a bare plain hold: the after-commit "
      "latch survived the whole window — it ended on its timeout with NO "
      "answer posted (bailed False, no answer face on disk) — the window "
      "spanned at least one scheduler pass (`window_passes` >= 1, so the arm "
      "was really evaluated; a starved runner with zero passes reads RED here "
      "rather than green with the teeth unexercised) — and H's first "
      "park_gate entry landed AFTER the pop carrying NO pump; no "
      "`gate.parked(H)` row exists (holds log none). The review's literal "
      "D3a (`_selfserve` out of `_relax` at the one site) parks it INSIDE "
      "the window WITH the pump — park_gate's hold dwell test then reads "
      "`if _hs >= ht` with ht None and the runner dies on the TypeError, "
      "which this leg catches and reports as this FAIL row",
      not aa_err and aa_force["held"] == 1 and aa_force["timed_out"]
      and aa_force["window_passes"] >= 1
      and not aa_force["bailed"] and aa_force["park_pump"] == "none"
      and aa_force["released_at"] == "hold-park" and not aa_parkH,
      (aa_force, aa_err))
check("legAA the pump-less park takes main's face unchanged: the hold "
      "announced exactly once, the runner exits `held at H`, publish never "
      "started, and no auto-release, no wait_timeout and no answer face "
      "were needed — the same exit head and forge/main give on this shape "
      "(the probe's table: only the mutant crashes)",
      not aa_err and len(aa_held) == 1 and o["status"] == "held"
      and aa_exit.get("reason") == "held at H"
      and not aa_start and not aa_auto and not aa_tout
      and not (aa_ro / "gates" / "H.json").exists(),
      (aa_held, o["status"], aa_exit.get("reason"), aa_start, aa_auto, aa_err))
if root is not None:
    shutil.rmtree(root, ignore_errors=True)

print(f"{total - fails}/{total} checks passed")
sys.exit(1 if fails else 0)