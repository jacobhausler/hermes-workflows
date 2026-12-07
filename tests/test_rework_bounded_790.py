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
     the carrier's own ancestors inside the target cone. legE2-E4 pin the
     neighbour isolation of that re-drive: dropping a target's fan-out ledger
     must not touch a node the ledger does not OWN — a sibling whose name
     carries a non-decimal tail (`fan.7report`), an exact `<fan id>.<decimal>`
     sibling whose name IS the item-record shape, or a decimal sibling of a
     target that is no fan at all (`fix.7` beside `fix`) — each keeps its bytes
     and its single child call through every invalidation of the round
     (est-sy342.40, #835).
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

Standalone script (no pytest): python3 tests/test_rework_bounded_790.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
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

# --- leg E2 (est-sy342.40, exact-head hold 2 on #835): the fan's item ledger is
# named by the fan's FULL id. A node id may carry dots and digits
# (`fan.7report` validates), so a `<fan>.[0-9]*` filename wildcard is NOT a
# statement about the fan: it also matches the aggregate record of that
# independent node. The whole-ledger unlink must drop the fan's OWN item
# records only — the sibling's receipt and its invocation count stand.
root, runs = fresh("bnd_fanledger", [
    fix_node(),
    {"id": "fan", "type": "agent", "after": ["fix"], "goal": "fan-work",
     "fanout": {"items": ["alpha", "beta"], "goal": "member {item}"}},
    {"id": "fan.7report", "type": "agent", "goal": "INDEPENDENT-CHILD"},
    rev("review", "j", 1, mi=1, after=("fan", "fan.7report")),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}])
drive(root, runs, "bnd_fanledger")
o = observe(root, runs, "bnd_fanledger")
c = counts(o["lines"], alpha="member alpha", beta="member beta",
           indep="INDEPENDENT-CHILD", report="REPORT-work")
side = started_at(o["ev"], "fan.7report")
side_rec = rec_of(runs, "bnd_fanledger", "fan.7report")
check("legE2 the fan's OWN item ledger still drops with the fan: both members ran "
      "in round 0 and again inside the round (the whole-ledger law stands)",
      o["status"] == "done" and c["alpha"] >= 2 and c["beta"] >= 2,
      (o["status"], c))
check("legE2 (red at 340b3ad0: `fan.[0-9]*.json` matched this node's aggregate and "
      "the round re-spawned it) a numeric-prefix node OUTSIDE the fan's ledger is "
      "not invalidated with it: one child call, one node.started, its own receipt",
      c["indep"] == 1 and len(side) == 1 and side_rec.get("status") == "done",
      (c, side, {k: side_rec.get(k) for k in ("status", "committed_at")}))
check("legE2 the loop closes over an untouched sibling: settled approved, downstream "
      "once, no faces",
      (rec_of(runs, "bnd_fanledger", "review").get("rework") or {}).get("settled") == "approved"
      and c["report"] == 1 and faces(runs, "bnd_fanledger") == [],
      (rec_of(runs, "bnd_fanledger", "review").get("rework"), c,
       faces(runs, "bnd_fanledger")))

# --- leg E3 / leg E4 (est-sy342.40, exact-head hold 3 on #835): the DECIMAL-SUFFIX
# sibling. legE2's neighbour carried a non-decimal tail (`fan.7report`), which the
# full-id + decimal-tail predicate rejects. A sibling named EXACTLY `fan.7` is the
# harder shape: `<fan id>.<decimal>` IS an item-record name, so a predicate over the
# filename still claims it, and legE4 is the same claim by a target that is no fan at
# all (`fix.7` beside the fixer `fix`). Owning a record is a fact about the GRAPH —
# which node ids exist, and which of them declare a fan-out — not about a name's tail:
# the fan declares two items so index 7 never exists, and the sibling's receipt must
# survive every invalidation of the round byte-for-byte at its own session key, while
# the fan's OWN ledger still drops with it.
def rework_ledger_round(rid, graph_nodes, watched):
    """Drive one HOLD=1 rework loop with a spy wrapped around the loop's OWN unlink
    seam. Every invalidation records the runner's record-hash (wf._rework_rec_hash:
    sha256 of the current record bytes, None when absent — the bytes the loop itself
    anchors on) for each watched node before and after, as rows {cid, nid, before,
    after}. Returns (obs, runs, rows)."""
    root, runs = fresh(rid, graph_nodes)
    orig = wf._rework_record_unlink
    rows = []

    def spy(run, cid, *a):
        before = {n: wf._rework_rec_hash(run, n) for n in watched}
        orig(run, cid, *a)
        rows.extend({"cid": cid, "nid": n, "before": before[n],
                     "after": wf._rework_rec_hash(run, n)} for n in watched)
    wf._rework_record_unlink = spy
    try:
        drive(root, runs, rid)
    finally:
        wf._rework_record_unlink = orig
    return observe(root, runs, rid), runs, rows


o, runs, rows = rework_ledger_round("bnd_fanledger_decimal", [
    fix_node(),
    {"id": "fan", "type": "agent", "after": ["fix"], "goal": "fan-work",
     "fanout": {"items": ["alpha", "beta"], "goal": "member {item}"}},
    {"id": "fan.7", "type": "agent", "goal": "INDEPENDENT-CHILD"},
    rev("review", "j2", 1, mi=1, after=("fan", "fan.7")),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}],
    ("fan.7",))
c = counts(o["lines"], alpha="member alpha", beta="member beta",
           indep="INDEPENDENT-CHILD", report="REPORT-work")
side = started_at(o["ev"], "fan.7")
fan_rows = [x for x in rows if x["cid"] == "fan"]
check("legE3 the round really invalidated the fan (the leg is not vacuous)",
      fan_rows != [], str([(x["cid"], x["nid"]) for x in rows]))
check("legE3 (red at 3d0d6354: `<fan id>.<decimal>` IS the item-record shape, so the "
      "suffix predicate claims an independent node's aggregate, the round drops its "
      "receipt and re-spawns it) no invalidation of the fan moved the sibling's bytes",
      all(x["before"] == x["after"] and x["before"] is not None for x in rows
          if x["nid"] == "fan.7"),
      str([x for x in rows if x["nid"] == "fan.7"][:4]))
check("legE3 the sibling is one child call, one node.started, its own receipt at "
      "those bytes",
      c["indep"] == 1 and len(side) == 1
      and rec_of(runs, "bnd_fanledger_decimal", "fan.7").get("status") == "done"
      and wf._rework_rec_hash(runs / "bnd_fanledger_decimal", "fan.7")
          == (rows[0]["before"] if rows else None),
      (c["indep"], len(side), side, wf._rework_rec_hash(runs / "bnd_fanledger_decimal", "fan.7")))
check("legE3 the whole-ledger law stands, at the acceptance's count: BOTH members ran "
      "in round 0 and again inside the round — exactly two each (the fan is in `inter`, "
      "so `_rework_settle` exempts it from a third unlink and the invalidation-induced "
      "generations are two, not one and not three)",
      o["status"] == "done" and c["alpha"] == 2 and c["beta"] == 2, (o["status"], c))
check("legE3 the loop closes over an untouched decimal-suffix sibling: settled "
      "approved, downstream once, no faces",
      (rec_of(runs, "bnd_fanledger_decimal", "review").get("rework") or {}).get("settled") == "approved"
      and c["report"] == 1 and faces(runs, "bnd_fanledger_decimal") == [],
      (rec_of(runs, "bnd_fanledger_decimal", "review").get("rework"), c,
       faces(runs, "bnd_fanledger_decimal")))

# legE4: the same claim by a rework target that is NOT a fan. `fix.7` is an
# independent node's aggregate; `fix` owns no item ledger at all, so nothing about
# the graph licenses dropping `fix.7.json` when the fixer's own record is invalidated.
o, runs, rows = rework_ledger_round("bnd_nonfanledger_decimal", [
    fix_node(),
    {"id": "fix.7", "type": "agent", "goal": "INDEPENDENT-CHILD"},
    rev("review", "j2", 1, mi=1, after=("fix", "fix.7")),
    {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}],
    ("fix.7",))
c = counts(o["lines"], fix="FIXIT-work", indep="INDEPENDENT-CHILD", report="REPORT-work")
side = started_at(o["ev"], "fix.7")
fix_rows = [x for x in rows if x["cid"] == "fix"]
check("legE4 the round really invalidated the non-fan target (the leg is not vacuous)",
      fix_rows != [], str([(x["cid"], x["nid"]) for x in rows]))
check("legE4 (red at 3d0d6354: the target's own name plus a decimal tail was claim "
      "enough, with no fan-out declared and no graph consulted) no invalidation of "
      "the fixer moved the decimal-suffix sibling's bytes",
      all(x["before"] == x["after"] and x["before"] is not None for x in rows
          if x["nid"] == "fix.7"),
      str([x for x in rows if x["nid"] == "fix.7"][:4]))
check("legE4 the sibling is one child call, one node.started, its own receipt at "
      "those bytes, and the fixer itself still ran the round's two generations",
      c["indep"] == 1 and len(side) == 1 and c["fix"] == 2 and o["status"] == "done"
      and rec_of(runs, "bnd_nonfanledger_decimal", "fix.7").get("status") == "done"
      and wf._rework_rec_hash(runs / "bnd_nonfanledger_decimal", "fix.7")
          == (rows[0]["before"] if rows else None),
      (c, len(side), wf._rework_rec_hash(runs / "bnd_nonfanledger_decimal", "fix.7")))
check("legE4 the loop closes over a non-fan target's untouched sibling: settled "
      "approved, downstream once, no faces",
      (rec_of(runs, "bnd_nonfanledger_decimal", "review").get("rework") or {}).get("settled") == "approved"
      and c["report"] == 1 and faces(runs, "bnd_nonfanledger_decimal") == [],
      (rec_of(runs, "bnd_nonfanledger_decimal", "review").get("rework"), c,
       faces(runs, "bnd_nonfanledger_decimal")))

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

print(f"\n{total - fails}/{total} checks passed")
sys.exit(1 if fails else 0)
