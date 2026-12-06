#!/usr/bin/env python3
"""est-sy342.4 (#459 G3, PR #790 post-merge HOLD remediation): the rework loop's
bound, namespace, and recovery law.

The independent review of #790 (receipts/review-pr790.md) held on five faults.
Each leg below reproduces one at base 9164556 and pins the fix; deleting the
fix reddens its leg. Driven in-process like tests/test_rework_loop_459.py with
the door validator unpatched; `python3 tests/fake` children only.

  A  SHARED FIXER IS BOUNDED (MF1): two always-HOLD carriers on one fixer at
     max_iters=1 settle exhausted exactly once each — a settle must never
     unlink a node that declares its own rework (that record IS its durable
     exhaustion fact; unlinked, carriers refill each other forever), and a
     freeze must never override a sibling carrier's pass state (both faces
     freezing the other's carrier wedges a shared target permanently; #795
     followup). The overlap window is PINNED via the run_child seam and both
     branch orders run — the leg no longer races wall-clock child timing.
  B  FACE NAMESPACE (MF2): loop faces live under rework/, so a legal node id
     `review.rework` (its record is nodes/review.rework.json) neither aliases
     the carrier `review`'s face nor gets deleted by the loop.
  C  OPEN FACE IS NOT DONE (MF3a): a runner that dies with a round open leaves
     the run `interrupted` (never `done` over the face), and `wait` respawns
     it; the resumed run finishes the missing round and bounded-stops.
  D  SETTLE INVALIDATES FIRST (MF3b): a crash inside settle lands either way
     of an INVALIDATE-then-stamp-then-drop order, so a restart can never
     accept a downstream commit made against the superseded fix generation.
  E  THE ROUND CHAIN RE-RUNS IN-ROUND (MF4): fix -> mid -> review and
     fix -> fan-out -> review re-drive the between-nodes INSIDE the round
     before the re-review (per-round fan-out, #459 G3); the freeze excludes
     the carrier's own ancestors inside the target cone.
  F  A SKIPPED CARRIER ENDS THE LOOP (MF5): a carrier whose re-drive lands on
     `when: false; on_skip: prune` aborts the loop typed (face dropped) and
     the run closes done honestly — never `graph stuck` behind a face the
     public read cannot see.
  G  THE ROUND TRANSITION IS CRASH-HONEST (round-2 review MF2): a hard exit at
     the fixing->reviewing flip must never leave the round chain's PRE-FIX
     commit standing — the chain is freeze-exempt and settle-kept, so the only
     safe order is UNLINK-then-persist-the-flip (the settle law, MF3b, applied
     to the transition this loop adds).
  H  AN AMEND ORPHAN IS NOT UNFINISHED WORK (round-2 review MF1): removing a
     carrier's `rework` key mid-round leaves a face no carrier will ever settle.
     ONE terminal predicate (the runner's and the read model's) closes such a
     run `done` — otherwise `status` reads `interrupted` forever and `wait` /
     the watchdog respawn the runner without bound.
  I  A DIFFERENT-TARGET CARRIER STAYS FROZEN (#804 review must_fix 2): the
     freeze exemption covers only a carrier that shares the open round's
     fixer. A carrier reworking a different node still sits in the fixer's
     after-cone, and a mid-round re-drive there commits an approval against a
     superseded version; main held it until the round settled (final version).
  J  A SETTLE NEVER CLOSES OVER A SIBLING'S OPEN FACE (#804 review must_fix 1):
     the settle-side re-derive must not overwrite the sibling carrier's live
     pass state with its provisional (in-loop) on-disk commit, and the runner
     must not publish run.done with a face still open. The re-review child is
     pinned to retire INSIDE the settling pass — the commit/retire ordering
     that false-greened the author leg at head (its repeats 3 and 6).

Standalone script (no pytest): python3 tests/test_rework_bounded_790.py
"""
import importlib.util
import json
import os
import shutil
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
R = Path(os.environ.get("PR790_RUNS") or (ROOT / "runs")).resolve()


def teardown(root):
    if os.environ.get("PR790_KEEP"):
        (root / "KEEP").write_text("kept for inspection\n")
        return
    shutil.rmtree(root, ignore_errors=True)

_spec_wf = importlib.util.spec_from_file_location("wf_rework_bounded_790", ROOT / "wf.py")
assert _spec_wf and _spec_wf.loader
wf = importlib.util.module_from_spec(_spec_wf)
_spec_wf.loader.exec_module(wf)
WFC = wf.wfcommon

_spec_door = importlib.util.spec_from_file_location("door_rework_bounded_790", ROOT / "__init__.py")
assert _spec_door and _spec_door.loader
DOOR = importlib.util.module_from_spec(_spec_door)
_spec_door.loader.exec_module(DOOR)
# Leg H writes through the door IN-PROCESS (the amend), so this file owes the #71
# writer contract: `WF_RUNS_ROOT` alone is not a sandbox — the plugin's
# `settings.runs_root` outranks it, and a ctx-less door raw-reads the lane's own
# config.yaml, so a lane on a production host would amend into the estate shelf.
# Neutralize that second door at the resolver (tests/wf_test_isolation.py answers
# `runs_root` from the env pin the legs already carry).
sys.path.insert(0, str(Path(__file__).parent))
import wf_test_isolation as _iso790
_iso790.install(DOOR)

fails = 0
total = 0


def check(name, ok, detail=None):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    fails += 0 if ok else 1


class Cut(RuntimeError):
    pass


def fresh(rid, graph):
    if os.environ.get("PR790_KEEP"):
        root = R / rid
        if root.exists():
            teardown(root)
    else:
        root = Path(tempfile.mkdtemp(prefix="rework_bounded_790_"))
    runs = root / "workflows"
    r = runs / rid
    r.mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    return root, runs


def env_of(root, runs):
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    return env


def _cleanup():
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False


def drive(root, runs, rid, hook=None, cut=None):
    """Run wf.main to completion, or through a Cut raised by the log `hook`
    (event, calls-so-far); a Cut leaves the run exactly as a crash would.
    `cut` wraps wf._rework_face_drop instead (the inside-settle crash)."""
    env = env_of(root, runs)
    _cleanup()
    orig_log = wf.log
    orig_drop = wf._rework_face_drop
    seen = {}

    def log(p, event, **kw):
        orig_log(p, event, **kw)
        if hook:
            seen[event] = seen.get(event, 0) + 1
            hook(event, seen[event])

    def drop(p, nid):
        if cut:
            cut(p, nid)
        else:
            orig_drop(p, nid)
    wf.log = log
    wf._rework_face_drop = drop
    try:
        with patch.dict(os.environ, env, clear=True):
            wf.main(rid)
    except Cut:
        pass
    finally:
        wf.log = orig_log
        wf._rework_face_drop = orig_drop
        _cleanup()
    return env


def observe(root, runs, rid):
    lines = (root / "fake.log").read_text().splitlines() if (root / "fake.log").exists() else []
    ev_p = runs / rid / "events.jsonl"
    ev = [json.loads(x) for x in ev_p.read_text().splitlines()] if ev_p.exists() else []
    return {"status": WFC.run_state(runs / rid)["status"], "lines": lines, "ev": ev}


def counts(lines, **subs):
    return {k: sum(1 for ln in lines if s in ln) for k, s in subs.items()}


def ev_named(ev, name):
    return [e for e in ev if e.get("event") == name]


def started_at(ev, node):
    return [i for i, e in enumerate(ev)
            if e.get("event") == "node.started" and e.get("node") == node]


def rec_of(runs, rid, nid):
    p = runs / rid / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def fix_node(goal="FIXIT-work"):
    return {"id": "fix", "type": "agent", "goal": goal}


def rev(nid, tag, holds, mi=1, after=("fix",), **kw):
    n = {"id": nid, "type": "agent", "after": list(after),
         "goal": f"REVIEW {tag} VERDICT-SEQ {tag} HOLD={holds} MUSTFIX=mf",
         "rework": {"to": "fix", "max_iters": mi}}
    n.update(kw)
    return n


def faces(runs, rid):
    d = runs / rid / "rework"
    return sorted(p.name for p in d.glob("*.json")) if d.is_dir() else []


def bound_cut(limit):
    """A log hook that cuts at `limit` opens: an unbounded loop reddens the
    leg instead of hanging the suite."""
    def hook(event, n):
        if event == "node.rework_open" and n >= limit:
            raise Cut(f"safety cut at rework_open #{n}")
    return hook


def _committed_out(run_dir, nid):
    """The committed output of a node record as it stands on disk right now —
    the version-discipline probe's only source of truth (never pass memory)."""
    try:
        out = json.loads((run_dir / "nodes" / f"{nid}.json").read_text())["output"]
    except (OSError, ValueError, KeyError):
        return {}
    return out if isinstance(out, dict) else {}


def stamp_spy(run_dir, out_key):
    """Mutate committed child output at the run_child seam: every done `fix`
    commit carries {out_key: ordinal}; a done `mid` reads the CURRENT fix
    record's artifact/keep state, a done `review` stamps the `mid` version it
    actually read, and a done `report` books what it certifies against the
    CURRENT `fix` (the reviewer's version-discipline probe)."""
    state = {"fix": 0}
    orig = wf.run_child

    def child(meta, node, *a, **kw):
        res = orig(meta, node, *a, **kw)
        if res.get("status") != "done":
            return res
        if node["id"] == "fix":
            state["fix"] += 1
            res["output"] = ({out_key: state["fix"]} if out_key == "artifact_version"
                             else {out_key: state["fix"] == 1})
        if node["id"] == "mid":
            fv = _committed_out(run_dir, "fix")
            res["output"] = {"checked_version": (fv.get("artifact_version")
                                                or fv.get("keep") and 1 or 0)}
        if node["id"] == "review":
            mv = _committed_out(run_dir, "mid").get("checked_version")
            if mv is not None:
                res["output"] = dict(res.get("output") or {}, checked_version=mv)
        if node["id"] == "report":
            ro = _committed_out(run_dir, "review")
            res["output"] = {"certified_version": ro.get("checked_version"),
                             "artifact_version": _committed_out(run_dir, "fix").get(
                                 "artifact_version"),
                             "verdict": ro.get("verdict")}
        return res
    return child


# ---------------------------------------------------------------- leg A (MF1)
# Shared fixer, two always-HOLD carriers, max_iters=1: ONE bounded round each.
# The overlap is PINNED, not raced (#795 followup): the second landing
# carrier's first child blocks at the run_child seam until the scheduler has
# durably opened the first carrier's face, so the round-in-flight window that
# used to mutual-freeze the graph is entered on every machine. Both branch
# orders run — node declaration order decides which carrier's face branch
# executes first, and the shared-fixer freeze wedged either arrival order.
def overlap_gate(run_dir, first, second, landed):
    """run_child wrapper: `second`'s first child returns only after
    `first`'s face is durably open (the overlap window). `landed` records
    that the window was really entered — the leg is not silently downgraded
    to a serial arrival."""
    orig = wf.run_child

    def child(meta, node, *a, **kw):
        if node["id"] == second and not landed:
            face = run_dir / "rework" / f"{first}.json"
            deadline = time.monotonic() + 30
            while not face.exists():
                if time.monotonic() > deadline:
                    raise Cut(f"overlap gate: {first}'s face never opened")
                time.sleep(0.005)
            landed.append(True)
        return orig(meta, node, *a, **kw)
    return child


def leg_a(rid, nodes, first, second):
    root, runs = fresh(rid, nodes)
    landed = []
    _save_child = wf.run_child
    wf.run_child = overlap_gate(runs / rid, first, second, landed)
    try:
        drive(root, runs, rid, hook=bound_cut(3))
    finally:
        wf.run_child = _save_child
    o = observe(root, runs, rid)
    ra, rb = rec_of(runs, rid, "review_a"), rec_of(runs, rid, "review_b")
    check(f"{rid} the overlap window was pinned (sibling face seen open)",
          landed == [True], landed)
    check(f"{rid} opens stop at one round per carrier",
          len(ev_named(o["ev"], "node.rework_open")) == 2,
          [e.get("node") for e in ev_named(o["ev"], "node.rework_open")])
    check(f"{rid} run closes done", o["status"] == "done", o["status"])
    check(f"{rid} both carriers hold the durable exhausted fact",
          isinstance(ra.get("rework_exhausted"), dict)
          and isinstance(rb.get("rework_exhausted"), dict),
          (ra.get("rework_exhausted"), rb.get("rework_exhausted")))
    check(f"{rid} each review ran its round-0 commit + its own re-review (2 spawns)",
          counts(o["lines"], a="REVIEW a", b="REVIEW b") == {"a": 2, "b": 2},
          counts(o["lines"], a="REVIEW a", b="REVIEW b"))
    check(f"{rid} no faces remain", faces(runs, rid) == [], faces(runs, rid))


leg_a("bnd_overlap",
      [fix_node(), rev("review_a", "a", 999), rev("review_b", "b", 999)],
      first="review_b", second="review_a")
leg_a("bnd_overlap_swapped",
      [fix_node(), rev("review_b", "b", 999), rev("review_a", "a", 999)],
      first="review_a", second="review_b")

# ---------------------------------------------------------------- leg B (MF2)
# A legal node id `review.rework` must neither alias nor be deleted by the
# carrier `review`'s face — the face lives in its own directory.
root, runs = fresh("bnd_collision", [
    {"id": "review.rework", "type": "echo", "output": {"retained": "ordinary node output"}},
    fix_node(),
    rev("review", "c", 1),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
probe = {}


def at_open(event, n):
    if event == "node.rework_open" and n >= 4:
        raise Cut("safety cut: the collision loop is reopening forever")
    if event == "node.rework_open" and n == 1 and not probe:
        r = runs / "bnd_collision"
        try:
            probe["record"] = json.loads((r / "nodes" / "review.rework.json").read_text())
        except (OSError, ValueError):
            probe["record"] = {}
        probe["face_at_open"] = (r / "rework" / "review.json").is_file()


drive(root, runs, "bnd_collision", hook=at_open)
o = observe(root, runs, "bnd_collision")
echo_rec = rec_of(runs, "bnd_collision", "review.rework")
check("legB the dotted-id record survives the face write (at open: intact)",
      probe.get("record", {}).get("output", {}).get("retained") == "ordinary node output"
      and "phase" not in probe.get("record", {}), probe.get("record"))
check("legB the face lives under rework/ while the round is open",
      probe.get("face_at_open") is True, probe)
check("legB the loop ran its one round and settled approved",
      o["status"] == "done"
      and (rec_of(runs, "bnd_collision", "review").get("rework") or {}).get("settled") == "approved",
      (o["status"], rec_of(runs, "bnd_collision", "review").get("rework")))
check("legB the echo record is intact at the end and no faces remain",
      echo_rec.get("output", {}).get("retained") == "ordinary node output"
      and echo_rec.get("status") == "done"
      and faces(runs, "bnd_collision") == [], echo_rec)

# ---------------------------------------------------------------- leg C (MF3a)
# Hard exit with a round open: the run must read interrupted, wait must
# respawn, and the resumed run must finish the round and bounded-stop.
root, runs = fresh("bnd_hardcut", [
    fix_node(),
    rev("review", "d", 999, mi=1)])


def cut_first_open(event, n):
    if event == "node.rework_open" and n == 1:
        raise Cut("post-restart fixture")


drive(root, runs, "bnd_hardcut", hook=cut_first_open)
r = runs / "bnd_hardcut"
(r / "runner_exit.json").unlink(missing_ok=True)  # an abrupt exit writes no receipt
st_cut = WFC.run_state(r)
check("legC an open face is never a terminal done",
      st_cut["status"] == "interrupted", st_cut["status"])
check("legC the face persisted through the cut", faces(runs, "bnd_hardcut") == ["review.json"],
      faces(runs, "bnd_hardcut"))
env = env_of(root, runs)
with patch.dict(os.environ, env, clear=True):
    with patch.object(DOOR, "_respawn_runner") as rr:
        DOOR.act_wait({"run_id": "bnd_hardcut", "timeout": 0})
check("legC wait respawns the run that still owes a round", rr.call_count == 1, rr.call_count)
drive(root, runs, "bnd_hardcut")
o = observe(root, runs, "bnd_hardcut")
_rs = rec_of(runs, "bnd_hardcut", "review")
check("legC the resumed run completes the missing round and bounded-stops",
      o["status"] == "done"
      and (rec_of(runs, "bnd_hardcut", "fix") or {}).get("status") == "done"
      and (_rs.get("rework") or {}).get("settled") == "exhausted"
      and counts(o["lines"], fix="FIXIT-work", review="REVIEW d") == {"fix": 2, "review": 2},
      (o["status"], _rs.get("rework"), counts(o["lines"], fix="FIXIT-work", review="REVIEW d")))
check("legC no faces remain after the bounded stop", faces(runs, "bnd_hardcut") == [])

# ---------------------------------------------------------------- leg D (MF3b)
# A crash inside settle (between the face drop and the sibling invalidation
# at base) must never let a restart accept a commit made against the
# superseded fix generation.
root, runs = fresh("bnd_settlecrash", [
    fix_node(),
    {"id": "mid", "type": "agent", "after": ["fix"], "goal": "MID-work"},
    rev("review", "e", 1, mi=1, after=("fix", "mid")),
    {"id": "report", "type": "agent", "after": ["mid"], "goal": "REPORT-work"}])
r = runs / "bnd_settlecrash"
_orig_child = wf.run_child
_orig_drop = wf._rework_face_drop
spy = stamp_spy(r, "artifact_version")


def drop_then_cut(p, nid):
    if (Path(p) / "rework" / f"{nid}.json").exists():   # the SETTLING face only
        _orig_drop(p, nid)
        raise Cut("after settle drop, before sibling invalidation")
    _orig_drop(p, nid)


wf.run_child = spy
try:
    drive(root, runs, "bnd_settlecrash", hook=None, cut=drop_then_cut)
    drive(root, runs, "bnd_settlecrash")
finally:
    wf._rework_face_drop = _orig_drop
    wf.run_child = _orig_child
o = observe(root, runs, "bnd_settlecrash")
_mid = rec_of(runs, "bnd_settlecrash", "mid")
_fix = rec_of(runs, "bnd_settlecrash", "fix")
_rs = rec_of(runs, "bnd_settlecrash", "review")
check("legD resume closes done", o["status"] == "done", o["status"])
check("legD no stale commit survives under a settled record (mid checked the CURRENT fix)",
      (_mid.get("output") or {}).get("checked_version")
      == (_fix.get("output") or {}).get("artifact_version") == 2,
      (_mid.get("output"), _fix.get("output")))
check("legD the cut landed inside settle (record stamped approved, one open, downstream re-driven exactly once at settle)",
      (_rs.get("rework") or {}).get("settled") == "approved"
      and counts(o["lines"], report="REPORT-work", review="REVIEW e", mid="MID-work")
      == {"report": 2, "review": 2, "mid": 2}
      and len(ev_named(o["ev"], "node.rework_open")) == 1,
      (_rs.get("rework"), counts(o["lines"], report="REPORT-work",
                                 review="REVIEW e", mid="MID-work")))
check("legD no faces remain", faces(runs, "bnd_settlecrash") == [])

# ---------------------------------------------------------------- leg E (MF4)
# Transitive and fan-out BETWEEN the endpoints: the round chain re-runs
# inside the round; the re-review sees fresh prerequisites.
root, runs = fresh("bnd_transitive", [
    fix_node(),
    {"id": "mid", "type": "agent", "after": ["fix"], "goal": "MID-work"},
    rev("review", "f", 1, mi=1, after=("mid",)),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
drive(root, runs, "bnd_transitive")
o = observe(root, runs, "bnd_transitive")
op = [i for i, e in enumerate(o["ev"]) if e.get("event") == "node.rework_open"]
mid_st, rev_st = started_at(o["ev"], "mid"), started_at(o["ev"], "review")
check("legE transitive run closes done with the chain re-reviewed in the round",
      o["status"] == "done"
      and len(rev_st) == 2 and len(mid_st) >= 2
      and op and op[0] < mid_st[1] < rev_st[1],
      (o["status"], mid_st, rev_st, op))
check("legE settle re-drives the cone once more and downstream runs once",
      counts(o["lines"], report="REPORT-work") == {"report": 1}
      and (rec_of(runs, "bnd_transitive", "review").get("rework") or {}).get("settled") == "approved",
      (counts(o["lines"], report="REPORT-work"),
       rec_of(runs, "bnd_transitive", "review").get("rework")))
check("legE no faces remain", faces(runs, "bnd_transitive") == [])

root, runs = fresh("bnd_fanbetween", [
    fix_node(),
    {"id": "fan", "type": "agent", "after": ["fix"], "goal": "fan-work",
     "fanout": {"items": ["alpha", "beta"], "goal": "member {item}"}},
    rev("review", "g", 1, mi=1, after=("fan",)),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
drive(root, runs, "bnd_fanbetween")
o = observe(root, runs, "bnd_fanbetween")
op = [i for i, e in enumerate(o["ev"]) if e.get("event") == "node.rework_open"]
items = [i for i, e in enumerate(o["ev"])
         if e.get("event") == "item.started" and e.get("node") == "fan"]
rev_st = started_at(o["ev"], "review")
c = counts(o["lines"], alpha="member alpha", beta="member beta")
check("legE fan-between closes done with a SECOND full fan-out inside the round",
      o["status"] == "done" and len(rev_st) == 2
      and op and len([i for i in items if op[0] < i]) >= 2,
      (o["status"], rev_st, items, op))
check("legE both members ran in round 0 and again in the round (and at settle)",
      c["alpha"] >= 2 and c["beta"] >= 2, c)
check("legE settled approved, downstream once, no faces",
      (rec_of(runs, "bnd_fanbetween", "review").get("rework") or {}).get("settled") == "approved"
      and counts(o["lines"], report="REPORT-work") == {"report": 1}
      and faces(runs, "bnd_fanbetween") == [],
      (rec_of(runs, "bnd_fanbetween", "review").get("rework"),
       counts(o["lines"], report="REPORT-work"), faces(runs, "bnd_fanbetween")))

# ---------------------------------------------------------------- leg F (MF5)
# The carrier itself prunes on the re-drive: explicit typed abort, honest
# done, no face left behind.
root, runs = fresh("bnd_prunecarrier", [
    fix_node(),
    rev("review", "h", 1, mi=1, when="out.fix.keep == true", on_skip="prune"),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
r = runs / "bnd_prunecarrier"
wf.run_child = stamp_spy(r, "keep")
_orig_child = wf.run_child
try:
    drive(root, runs, "bnd_prunecarrier")
finally:
    wf.run_child = _orig_child
o = observe(root, runs, "bnd_prunecarrier")
ab = ev_named(o["ev"], "node.rework_aborted")
exit_rec = json.loads((r / "runner_exit.json").read_text()) if (r / "runner_exit.json").exists() else {}
check("legF a skipped carrier ends the loop typed",
      len(ab) == 1 and "skip" in str(ab[0].get("why", "")).lower(), ab)
check("legF the run closes done — not graph stuck — with no face",
      o["status"] == "done" and exit_rec.get("reason") != "graph stuck"
      and faces(runs, "bnd_prunecarrier") == [],
      (o["status"], exit_rec))
check("legF the carrier committed skipped and its re-review never spawned a child",
      rec_of(runs, "bnd_prunecarrier", "review").get("status") == "skipped"
      and counts(o["lines"], review="REVIEW h") == {"review": 1},
      (rec_of(runs, "bnd_prunecarrier", "review"), counts(o["lines"], review="REVIEW h")))

# ---------------------------------------------------------------- leg G (r2 MF2)
# A hard exit AT the fixing->reviewing flip. The face write is what the cut
# follows, so the window tested is the one the transition actually leaves open:
# at the reviewed head the round chain's PRE-FIX commit is still durable there
# (the chain is freeze-exempt at the pass head and settle-kept), so the resume
# re-reviews the superseded artifact and the certify leg books version 1 while
# the fixer sits on version 2. Invalidate must land BEFORE the flipped face.
root, runs = fresh("bnd_phasecut", [
    fix_node(),
    {"id": "mid", "type": "agent", "after": ["fix"], "goal": "MID-work"},
    rev("review", "i", 1, mi=1, after=("fix", "mid")),
    {"id": "report", "type": "agent", "after": ["mid"], "goal": "REPORT-work"}])
r = runs / "bnd_phasecut"
_orig_child = wf.run_child
_orig_save = wf._rework_face_save
spy = stamp_spy(r, "artifact_version")
phase_cut = {"armed": True}


def save_then_cut(p, nid, face):
    _orig_save(p, nid, face)
    if phase_cut["armed"] and face.get("phase") == "reviewing":
        phase_cut["armed"] = False
        raise Cut("after the durable reviewing face, before the round-chain unlink")


wf.run_child = spy
wf._rework_face_save = save_then_cut
try:
    drive(root, runs, "bnd_phasecut")
    (r / "runner_exit.json").unlink(missing_ok=True)   # an abrupt exit writes no receipt
    drive(root, runs, "bnd_phasecut")
finally:
    wf._rework_face_save = _orig_save
    wf.run_child = _orig_child
o = observe(root, runs, "bnd_phasecut")
_mid = rec_of(runs, "bnd_phasecut", "mid")
_fix = rec_of(runs, "bnd_phasecut", "fix")
_rep = rec_of(runs, "bnd_phasecut", "report")
check("legG the cut fired at the reviewing flip", phase_cut["armed"] is False, phase_cut)
check("legG the resume re-runs the round chain — no pre-fix commit survives the flip",
      (_mid.get("output") or {}).get("checked_version")
      == (_fix.get("output") or {}).get("artifact_version") == 2,
      (_mid.get("output"), _fix.get("output")))
check("legG the certify leg books the CURRENT artifact, and the run closes done",
      o["status"] == "done" and (_rep.get("output") or {}).get("certified_version") == 2
      and (_rep.get("output") or {}).get("verdict") == "approve"
      and faces(runs, "bnd_phasecut") == [],
      (o["status"], _rep.get("output"), faces(runs, "bnd_phasecut")))

# ---------------------------------------------------------------- leg H (r2 MF1)
# The amend that removes a carrier's `rework` key mid-round: the runner has no
# loop to advance, so it closes the run (`run.done`, runner_exit reason=done) —
# and the read model must agree. If the face file alone decides, `status` reads
# `interrupted` forever and every `wait` (and every watchdog tick) respawns a
# runner that immediately finishes, unboundedly.
root, runs = fresh("bnd_amendorphan", [
    fix_node(),
    rev("review", "j", 999, mi=2),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
r = runs / "bnd_amendorphan"


def cut_first_open_h(event, n):
    if event == "node.rework_open" and n == 1:
        raise Cut("post-restart fixture")


drive(root, runs, "bnd_amendorphan", hook=cut_first_open_h)
(r / "runner_exit.json").unlink(missing_ok=True)
st_pre = WFC.run_state(r)
check("legH the open round is unfinished work before the amend",
      st_pre["status"] == "interrupted" and faces(runs, "bnd_amendorphan") == ["review.json"],
      (st_pre["status"], faces(runs, "bnd_amendorphan")))
_new_graph = json.loads((r / "graph.json").read_text())
for _n in _new_graph["nodes"]:
    if _n["id"] == "review":
        _n.pop("rework", None)
env = env_of(root, runs)
with patch.dict(os.environ, env, clear=True):
    with patch.object(DOOR, "_resume_after_action", return_value="live"):
        am = DOOR.act_amend({"run_id": "bnd_amendorphan", "graph": _new_graph})
check("legH the amend that removes the rework key applies",
      am.get("ok") is True, {k: am.get(k) for k in ("ok", "error", "invalidate_committed")})
drive(root, runs, "bnd_amendorphan")
o = observe(root, runs, "bnd_amendorphan")
exit_rec = json.loads((r / "runner_exit.json").read_text()) if (r / "runner_exit.json").exists() else {}
check("legH the amended run closes done over the orphan face (run.done exactly once)",
      o["status"] == "done" and exit_rec.get("reason") == "done"
      and len(ev_named(o["ev"], "run.done")) == 1,
      (o["status"], exit_rec, len(ev_named(o["ev"], "run.done"))))
with patch.dict(os.environ, env, clear=True):
    with patch.object(DOOR, "_respawn_runner") as rr:
        w = DOOR.act_wait({"run_id": "bnd_amendorphan", "timeout": 0})
check("legH wait on the closed run is terminal, not a respawn loop",
      w.get("status") == "done" and rr.call_count == 0,
      (w.get("status"), rr.call_count, faces(runs, "bnd_amendorphan")))

# ---------------------------------------------------------------- leg I (r804 MF2)
# A CARRIER ON A DIFFERENT TARGET STAYS FROZEN by a sibling's open round. The
# #804 head exempted every declared carrier from the freeze, and the shared-
# fixer probe caught the cost: the different-target carrier re-drove mid-round
# and its re-review committed an approval against a SUPERSEDED fixer version
# (r804 must_fix 2). Main froze it until the round settled and it certified the
# final version — the exemption must stay same-target only. The report node is
# not scenery: it keeps the pass that settles review_a from finalizing over
# review_b's frozen round-0 commit (the shape main's probe exercised: the
# re-review certifies the FINAL version).
root, runs = fresh("bnd_crosstarget", [
    fix_node(),
    {"id": "alt", "type": "agent", "goal": "ALT-work"},
    rev("review_a", "a", 999, mi=2),
    {"id": "review_b", "type": "agent", "after": ["fix", "alt"],
     "goal": "REVIEW b VERDICT-SEQ b HOLD=999 MUSTFIX=mf",
     "rework": {"to": "alt", "max_iters": 1}},
    {"id": "report", "type": "agent", "after": ["review_b"], "goal": "REPORT-work"}])
r = runs / "bnd_crosstarget"
_ct_state = {"fix": 0, "b": 0}
_save_child = wf.run_child
_ct_gate = overlap_gate(r, "review_a", "review_b", _ct_landed := [])


def _ct_child(meta, node, *a, **kw):
    _nid = node["id"]
    if _nid == "fix":
        _res = _ct_gate(meta, node, *a, **kw)
        if _res.get("status") == "done":
            _ct_state["fix"] += 1
            _res["output"] = {"artifact_version": _ct_state["fix"]}
        return _res
    if _nid == "review_b":
        _ct_state["b"] += 1
        _ct_state[f"b{_ct_state['b']}_entry"] = {
            "fix_version": _committed_out(r, "fix").get("artifact_version"),
            "a_face_open": (r / "rework" / "review_a.json").exists()}
    return _ct_gate(meta, node, *a, **kw)


wf.run_child = _ct_child
try:
    drive(root, runs, "bnd_crosstarget", hook=bound_cut(4))  # safety: opens stay at 2
finally:
    wf.run_child = _save_child
o = observe(root, runs, "bnd_crosstarget")
_ev = o["ev"]
_ex = [i for i, e in enumerate(_ev)
       if e.get("event") == "node.rework_exhausted" and e.get("node") == "review_a"]
_bs = started_at(_ev, "review_b")
_entry = _ct_state.get("b2_entry", {})
_final_v = _committed_out(r, "fix").get("artifact_version")
check("bnd_crosstarget the overlap window was pinned (B's round-0 landed mid-round)",
      _ct_landed == [True], _ct_landed)
check("bnd_crosstarget B's re-drive started only after A's round settled",
      len(_ex) == 1 and len(_bs) == 2 and _bs[1] > _ex[0], (_ex, _bs))
check("bnd_crosstarget B never re-reviewed under an open sibling face",
      _entry.get("a_face_open") is False, _ct_state)
check("bnd_crosstarget B certified the fixer's FINAL version (>= v3: A's rounds all landed; the entry equals what stands at close)",
      _entry.get("fix_version") == _final_v and _final_v >= 3, (_entry, _final_v))
check("bnd_crosstarget run closes done, no faces, both carriers stamped",
      o["status"] == "done" and faces(runs, "bnd_crosstarget") == []
      and isinstance(rec_of(runs, "bnd_crosstarget", "review_a").get("rework_exhausted"), dict)
      and isinstance(rec_of(runs, "bnd_crosstarget", "review_b").get("rework_exhausted"), dict),
      (o["status"], faces(runs, "bnd_crosstarget")))
check("bnd_crosstarget bounded spawns: alt x2 (B's round spends its one re-drive), review_a x3 (round-0 + its two round re-reviews), review_b x2 (round-0 + its own re-review), report once after every settle; fix x3 or x4 (each open round re-drives A's fixer; the re-anchor seam may let the settle-side re-drive land an extra fixer round — the version checks below, not this count, are the discipline under test)",
      counts(o["lines"], f="FIXIT-work", a="REVIEW a", b="REVIEW b",
             alt="ALT-work", report="REPORT-work")
      in ({"f": 3, "a": 3, "b": 2, "alt": 2, "report": 1},
          {"f": 4, "a": 3, "b": 2, "alt": 2, "report": 1}),
      counts(o["lines"], f="FIXIT-work", a="REVIEW a", b="REVIEW b",
             alt="ALT-work", report="REPORT-work"))


# ---------------------------------------------------------------- leg J (r804 MF1)
# A SETTLE OVER A LIVE SIBLING ROUND. Both carriers share the fixer (the
# exempt lane); review_b is DECLARED FIRST so its branch precedes review_a's
# re-derive when A settles. B's re-review child is blocked at the run_child
# seam and released exactly at A's node.rework_exhausted log, so its commit and
# lane retirement land INSIDE the settle pass — the ordering that false-greened
# the author leg at head (repeats 3 and 6, r804 must_fix 1): the settle
# re-derive overwrote B's live `running` with B's provisional on-disk `done`,
# every state read done, and the runner emitted run.done with review_b.json
# still open (status `interrupted` over a dead runner). A's own re-review is
# held until B's re-drive exists, so the race is entered by construction, not
# by timing luck.
root, runs = fresh("bnd_settlelive", [
    fix_node(),
    rev("review_b", "b", 999),      # declared FIRST: B's branch precedes
    rev("review_a", "a", 999)])
r = runs / "bnd_settlelive"
_sl_started, _sl_release = threading.Event(), threading.Event()
_sl_state = {"a": 0, "b": 0, "fix": 0}
_save_child = wf.run_child
_sl_gate = overlap_gate(r, "review_a", "review_b", _sl_landed := [])


def _sl_child(meta, node, *a, **kw):
    _nid = node["id"]
    if _nid == "review_a":
        _sl_state["a"] += 1
        if _sl_state["a"] == 2:
            if not _sl_started.wait(30):        # B's re-drive must exist first
                raise Cut("legJ: the sibling carrier never re-drove")
            return {"status": "done", "output": {"verdict": "hold",
                                                 "must_fix": ["mf#ra"]}, "ms": 1}
    elif _nid == "review_b":
        _sl_state["b"] += 1
        if _sl_state["b"] == 1:
            return _sl_gate(meta, node, *a, **kw)
        _sl_started.set()
        if not _sl_release.wait(30):
            raise Cut("legJ: the settling carrier never reached its bound")
        return {"status": "done", "output": {"verdict": "hold",
                                             "must_fix": ["mf#rb"]}, "ms": 1}
    if _nid == "fix" and _sl_state["fix"] == 2:
        # Determinism pin (the re-anchor seam): A's round-1 fixer re-drive may
        # not commit until B's round-0 hold is durable, so B's face always
        # opens against a LANDED v2 and spends exactly its own re-drive (fix
        # x3 total) — the order-dependent 2-vs-3 spawn count is the incident's
        # own signature and gets pinned out, not asserted around.
        _sl_state["fix"] += 1
        deadline = time.monotonic() + 30
        while not (r / "nodes" / "review_b.json").exists():
            if time.monotonic() > deadline:
                raise Cut("legJ: B's round-0 commit never landed")
            time.sleep(0.005)
    elif _nid == "fix":
        _sl_state["fix"] += 1
    return _sl_gate(meta, node, *a, **kw)


wf.run_child = _sl_child


def _sl_hook(event, n):
    bound_cut(3)(event, n)                      # safety: opens stay at 2
    if event == "node.rework_exhausted" and n == 1:
        _sl_release.set()
        time.sleep(0.2)                         # the child lands + retires HERE


try:
    drive(root, runs, "bnd_settlelive", hook=_sl_hook)
finally:
    wf.run_child = _save_child
o = observe(root, runs, "bnd_settlelive")
_sl_exit = json.loads((r / "runner_exit.json").read_text()) if (r / "runner_exit.json").exists() else {}
check("bnd_settlelive the overlap window was pinned (B's round-0 landed mid-round)",
      _sl_landed == [True], _sl_landed)
check("bnd_settlelive run closes done with no face left (false done = the incident)",
      o["status"] == "done" and faces(runs, "bnd_settlelive") == [],
      (o["status"], faces(runs, "bnd_settlelive")))
check("bnd_settlelive both carriers hold durable settled facts",
      isinstance(rec_of(runs, "bnd_settlelive", "review_a").get("rework_exhausted"), dict)
      and isinstance(rec_of(runs, "bnd_settlelive", "review_b").get("rework_exhausted"), dict),
      [(e.get("event"), e.get("node")) for e in o["ev"]][-3:])
check("bnd_settlelive B re-drove exactly twice (no false-done relaunch)",
      _sl_state["b"] == 2 and _sl_state["a"] == 2, _sl_state)
check("bnd_settlelive honest close: fix x3 exactly (initial + A's round re-drive [pinned to B's round-0 commit] + B's own re-drive), one run.done, exit reason done",
      counts(o["lines"], f="FIXIT-work", b="REVIEW b") == {"f": 3, "b": 1}
      and sum(1 for e in o["ev"] if e.get("event") == "run.done") == 1
      and _sl_exit.get("reason") == "done",
      (counts(o["lines"], f="FIXIT-work", b="REVIEW b"), _sl_exit))


print(f"\n{total - fails}/{total} checks passed")
sys.exit(1 if fails else 0)
