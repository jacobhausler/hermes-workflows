#!/usr/bin/env python3
"""est-sy342.4 (#459 G3 engine slice): the rework loop RUNS IN ONE RUN.

Primary acceptance from the handoff, executed — not pinned at the door this
time (tests/test_rework_accept_459.py holds the door law): a `verdict:"hold"`
review sends its must_fix to the fixer, the fixer re-runs, the review
re-reviews, ALL inside a single run, with `max_iters` respected, a bounded
stop on a standing HOLD, and zero hand-authored successors.

Driven in-process exactly like tests/test_when_on_agent_engine.py: write
graph.json + run.json (hermes_bin = tests/fake), call wf.main(rid). The door
validator is NOT patched open — the graph carries `rework` through the real
validator, so this file also proves launch acceptance end to end.

Legs (mutant discipline: deleting the `_rework_pass` call at the pass head
reddens legs 1-5 — the loop never runs and the run closes after one review;
deleting the steering injection reddens legs 1,2,5 (fixer's second prompt
carries no must_fix); deleting the settle-time cone unlink reddens leg 5
(`check` spawns once, not twice); deleting the same-pass `states[tgt] =
"pending"` on the round increment reddens legs 1,2,5 with `graph stuck`):

  1  HOLD once, approve after: one re-drive, settled approved, downstream
     runs exactly once against the final review, loop face gone.
  2  HOLD twice at max_iters=2: rounds==2, one node.rework_round event.
  3  HOLD three at max_iters=2: BOUNDED STOP — settled exhausted, the
     standing-HOLD record still closes the run done, downstream once.
  4  re-review crashes: node.rework_aborted, face dropped, run failed.
  5  a sibling of the carrier inside the target's cone is FROZEN during the
     loop (no early release) and RE-DRIVEN at settle (record unlinked):
     the cone's in-loop commits do not stand against the loop's outputs.
  6  the commit->pop window FORCED OPEN (est-sy342.107): the carrier's done
     record is observed while its lane still sits between the commit and the
     live-ledger pop; downstream must stay frozen through that torn pass.
     Legs 1 and 5 also read the engine's own node.started ledger: an early
     release fails the ordering law regardless of stub-line retries.
  7  the same forced window on the TARGET lane live (est-x6v14): the fixer's
     done record is observed while its parked lane still holds its live-id;
     fixer and reviewer each re-run, downstream once after the settle.

Standalone script (no pytest): python3 tests/test_rework_loop_459.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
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

_spec_wf = importlib.util.spec_from_file_location("wf_rework_loop_459", ROOT / "wf.py")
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

def fresh(name, graph):
    root = Path(tempfile.mkdtemp(prefix="rework_loop_"))
    runs = root / "workflows"
    r = runs / name
    r.mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    return root, runs


def drive(root, runs, rid, extra_env=None):
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    env.update(extra_env or {})
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    with patch.dict(os.environ, env, clear=True):   # door validator NOT patched
        wf.main(rid)
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)


def drive_forced(root, runs, rid, park_after):
    """Drive one run with `park_after`'s lane parked in its commit->pop gap
    and released DETERMINISTICALLY at the terminal liveness read of the pass
    that tripped the rework guard (est-x6v14). The lane has committed its
    record (run_agent_node returned) while its live-id is still held; the
    profile seam fires on the `_live()` call that the pass makes after its
    ready pick, releases the parked lane, and waits for its retirement (the
    `_drive` finally pop). No sleep decides the order. Returns (fire, err)."""
    env = pin_env(dict(os.environ, HERMES_HOME=str(root)), runs, home=root)
    env["FAKE_LOG"] = str(root / "fake.log")
    env["FAKE_PROMPT_LOG"] = str(root / "prompts.log")
    env["FAKE_ATTEMPT_DIR"] = str(root / "attempts")
    armed = threading.Event()
    release = threading.Event()
    futs = {}
    fire = []
    err = [None]
    ran = wf.run_agent_node

    def hold_pop(*a, **k):
        n = a[3] if len(a) > 3 else k.get("node")
        res = ran(*a, **k)
        if isinstance(n, dict) and n.get("id") == park_after:
            armed.set()
            if not release.wait(30):
                raise AssertionError(f"leg: parked lane {park_after} never released")
        return res

    real_tpe = wf.ThreadPoolExecutor

    class _Pool(real_tpe):
        def submit(self, fn, /, *a, **kw):
            fut = super().submit(fn, *a, **kw)
            if fn.__name__ == "_drive" and fn.__defaults__:
                futs[fn.__defaults__[0]["id"]] = fut
            return fut

    def profile(frame, event, arg):
        if threading.current_thread() is not threading.main_thread():
            return
        if frame.f_globals is not wf.__dict__:
            return
        if event != "call" or frame.f_code.co_name != "_live":
            return
        parent = frame.f_back
        if parent is None or parent.f_code.co_name != "_sched_tick":
            return
        loc = parent.f_locals
        if fire or not armed.is_set():
            return
        live = {k for k, v in loc.get("_live_ids", {}).items() if v}
        if live != {park_after}:
            return
        if loc.get("states", {}).get("report") != "running":
            return
        fire.append(loc["_pass_no"][0])
        release.set()
        futs[park_after].result(timeout=30)

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    try:
        with patch.object(wf, "run_agent_node", hold_pop), \
                patch.object(wf, "ThreadPoolExecutor", _Pool), \
                patch.dict(os.environ, env, clear=True):
            sys.setprofile(profile)
            try:
                wf.main(rid)
            finally:
                sys.setprofile(None)
    except BaseException as exc:
        err[0] = exc
    finally:
        release.set()
        for fut in list(futs.values()):
            try:
                fut.result(timeout=10)
            except Exception:
                pass
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
    return fire, err[0]


def observe(runs, rid):
    lines = (runs.parent / "fake.log").read_text().splitlines() \
        if (runs.parent / "fake.log").exists() else []
    st = WFC.run_state(runs / rid)
    ev_p = runs / rid / "events.jsonl"
    ev = [json.loads(x) for x in ev_p.read_text().splitlines()] if ev_p.exists() else []
    prompts = (runs.parent / "prompts.log").read_text() \
        if (runs.parent / "prompts.log").exists() else ""
    return st, lines, ev, prompts


def counts(lines, **subs):
    return {k: sum(1 for ln in lines if s in ln) for k, s in subs.items()}


def ev_named(ev, name):
    return [e for e in ev if e.get("event") == name]

def started_of(ev, nid):
    """Indices (event order) of every `node.started` for one node. The engine's
    own spawn ledger — a stub line doubled by a transient retry of an ALREADY
    released node must not read as a second release, and a release the engine
    never logged cannot hide behind a missing line (est-sy342.107)."""
    return [i for i, e in enumerate(ev)
            if e.get("event") == "node.started" and e.get("node") == nid]

def ev_idx(ev, name, node=None):
    for i, e in enumerate(ev):
        if e.get("event") == name and (node is None or e.get("node") == node):
            return i
    return -1


def fix(goal="FIXIT-work"):
    return {"id": "fix", "type": "agent", "goal": goal}


def review(tag, holds, max_iters=2, crash=None, after=("fix",)):
    goal = (f"REVIEW {tag} VERDICT-SEQ {tag} HOLD={holds}"
            + (f" CRASH={crash}" if crash is not None else "")
            + " MUSTFIX=mf")
    return {"id": "review", "type": "agent", "after": list(after),
            "goal": goal, "rework": {"to": "fix", "max_iters": max_iters}}


def report():
    return {"id": "report", "type": "agent", "after": ["review"], "goal": "REPORT-work"}


def rec_of(runs, rid, nid):
    p = runs / rid / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def fix_prompts_with(prompts, needle):
    blocks = [b for b in prompts.split("=====PROMPT=====") if "FIXIT-work" in b]
    return sum(1 for b in blocks if needle in b)


# ---------------------------------------------------------------- leg 1
# HOLD once -> approve: one re-drive in ONE run, downstream released once.
root, runs = fresh("loop_resolve1", [fix(), review("r1", 1),
                                     report()])
drive(root, runs, "loop_resolve1")
st, lines, ev, prompts = observe(runs, "loop_resolve1")
c = counts(lines, fix="FIXIT-work", review="REVIEW r1", report="REPORT-work")
check("leg1 run closes done", st["status"] == "done", st["status"])
check("leg1 fixer re-driven exactly twice", c["fix"] == 2, c)
check("leg1 reviewer re-reviewed exactly twice", c["review"] == 2, c)
check("leg1 downstream runs once (frozen during the loop)", c["report"] == 1, c)
_sr1 = started_of(ev, "report")
check("leg1 engine ledger: one report start, after the settle",
      len(_sr1) == 1 and ev_idx(ev, "node.rework_settled", "review") != -1
      and _sr1[0] > ev_idx(ev, "node.rework_settled", "review"),
      {"spawn_lines": c, "report_starts": _sr1,
       "settled_at": ev_idx(ev, "node.rework_settled", "review")})
check("leg1 must_fix reached the fixer prompt",
      fix_prompts_with(prompts, "mf#r1") == 1 and
      fix_prompts_with(prompts, "REWORK round") == 1)
_rs = rec_of(runs, "loop_resolve1", "review")
check("leg1 carrier stamped settled approved",
      (_rs.get("rework") or {}).get("settled") == "approved" and
      (_rs.get("rework") or {}).get("rounds") == 1, _rs.get("rework"))
check("leg1 no exhausted stamp", "rework_exhausted" not in _rs)
check("leg1 loop face dropped after settle",
      not (runs / "loop_resolve1" / "rework" / "review.json").exists())
check("leg1 one open + one settled event, no round events",
      len(ev_named(ev, "node.rework_open")) == 1 and
      len(ev_named(ev, "node.rework_settled")) == 1 and
      not ev_named(ev, "node.rework_round"))
check("leg1 single run ledger: one run.started",
      len(ev_named(ev, "run.started")) == 1)

# ---------------------------------------------------------------- leg 2
# HOLD twice at max_iters=2: rounds==2, one rework_round event, approves.
root, runs = fresh("loop_resolve2", [fix(), review("r2", 2),
                                     report()])
drive(root, runs, "loop_resolve2")
st, lines, ev, prompts = observe(runs, "loop_resolve2")
c = counts(lines, fix="FIXIT-work", review="REVIEW r2", report="REPORT-work")
check("leg2 run closes done", st["status"] == "done", st["status"])
check("leg2 three fix rounds, three review rounds", c["fix"] == 3 and c["review"] == 3, c)
check("leg2 must_fix of BOTH rounds reached the fixer",
      fix_prompts_with(prompts, "mf#r1") == 1 and fix_prompts_with(prompts, "mf#r2") == 1)
_rs = rec_of(runs, "loop_resolve2", "review")
check("leg2 settled approved at rounds==2",
      (_rs.get("rework") or {}).get("settled") == "approved" and
      (_rs.get("rework") or {}).get("rounds") == 2, _rs.get("rework"))
check("leg2 one rework_round event", len(ev_named(ev, "node.rework_round")) == 1)

# ---------------------------------------------------------------- leg 3
# BOUNDED STOP: a third HOLD at max_iters=2 settles `exhausted` and the run
# closes on the standing HOLD verdict — no relaunch, no hand-authored leg.
root, runs = fresh("loop_exhaust", [fix(), review("r3", 3, max_iters=2), report()])
drive(root, runs, "loop_exhaust")
st, lines, ev, prompts = observe(runs, "loop_exhaust")
c = counts(lines, fix="FIXIT-work", review="REVIEW r3", report="REPORT-work")
check("leg3 run closes done on the standing HOLD", st["status"] == "done", st["status"])
check("leg3 exactly max_iters+1 review rounds", c["review"] == 3 and c["fix"] == 3, c)
_rs = rec_of(runs, "loop_exhaust", "review")
check("leg3 carrier stamped settled exhausted",
      (_rs.get("rework") or {}).get("settled") == "exhausted" and
      (_rs.get("rework") or {}).get("rounds") == 2, _rs.get("rework"))
check("leg3 durable exhausted fact on the record",
      isinstance(_rs.get("rework_exhausted"), dict))
check("leg3 node.rework_exhausted event logged",
      len(ev_named(ev, "node.rework_exhausted")) == 1)
check("leg3 downstream still runs exactly once", c["report"] == 1, c)
check("leg3 face dropped at the bounded stop",
      not (runs / "loop_exhaust" / "rework" / "review.json").exists())

# ---------------------------------------------------------------- leg 4
# The re-review dies mid-loop: the loop aborts, the face goes, the ordinary
# failure law owns the run.
root, runs = fresh("loop_abort", [fix(), review("r4", 1, crash=1),
                                  report()])
drive(root, runs, "loop_abort")
st, lines, ev, prompts = observe(runs, "loop_abort")
c = counts(lines, fix="FIXIT-work", review="REVIEW r4", report="REPORT-work")
check("leg4 run closes failed", st["status"] == "failed", st["status"])
check("leg4 re-review crashed (>=2 review spawns)", c["review"] >= 2, c)
check("leg4 downstream never ran", c["report"] == 0, c)
check("leg4 node.rework_aborted event logged",
      len(ev_named(ev, "node.rework_aborted")) == 1)
check("leg4 face dropped with the failed carrier",
      not (runs / "loop_abort" / "rework" / "review.json").exists())

# ---------------------------------------------------------------- leg 5
# Cone freeze + re-drive: `check` (after the fixer, sibling of the carrier)
# runs in round 0, is frozen while the round is open, loses its stale commit
# at settle, and runs AGAIN — the loop's outputs must propagate downstream.
root, runs = fresh("loop_redrive", [
    fix(),
    review("r5", 1),
    {"id": "check", "type": "agent", "after": ["fix"], "goal": "CHECK-work"},
    report()])
drive(root, runs, "loop_redrive")
st, lines, ev, prompts = observe(runs, "loop_redrive")
c = counts(lines, fix="FIXIT-work", review="REVIEW r5", report="REPORT-work",
           check="CHECK-work")
check("leg5 run closes done", st["status"] == "done", st["status"])
check("leg5 in-cone sibling re-driven at settle (spawns twice)", c["check"] == 2, c)
check("leg5 downstream of the carrier runs once, after the re-drive",
      c["report"] == 1, c)
_sr5 = started_of(ev, "report")
check("leg5 engine ledger: one report start, after the settle",
      len(_sr5) == 1 and ev_idx(ev, "node.rework_settled", "review") != -1
      and _sr5[0] > ev_idx(ev, "node.rework_settled", "review"),
      {"spawn_lines": c, "report_starts": _sr5,
       "settled_at": ev_idx(ev, "node.rework_settled", "review")})
_rs = rec_of(runs, "loop_redrive", "review")
check("leg5 settled approved", (_rs.get("rework") or {}).get("settled") == "approved")

# ---------------------------------------------------------------- leg 6
# est-x6v14 (main CI run 3035): the commit->pop WINDOW, forced open
# deterministically. `_drive` pops the live ledger AFTER run_agent_node
# commits, so a pass whose liveness sample lands in that gap reads the
# carrier's record DONE-with-HOLD while its lane still reads live. The guard
# in `_rework_pass` freezes the carrier's cone for that pass, but it used to
# leave the carrier/target states DONE, so a lane that retired during the
# same pass later fell through the terminal verdict as `graph stuck` (never
# opening the round face, never re-driving the fixer). The wrapper parks the
# review lane after its commit and the profile seam releases it at the
# terminal `_live()` call of the guard-tripped pass — an injection, not a
# sleep, so the torn pass is deterministic. Deleting the guard-trip freeze or
# its running-state mark reddens this leg.
_root6, _runs6 = fresh("loop_window", [fix(), review("r6", 1), report()])
_fire6, _err6 = drive_forced(_root6, _runs6, "loop_window", "review")
st, lines, ev, prompts = observe(_runs6, "loop_window")
c = counts(lines, fix="FIXIT-work", review="REVIEW r6", report="REPORT-work")
check("leg6 commit->pop window was forced at the terminal liveness read",
      len(_fire6) == 1 and _err6 is None, (_fire6, _err6))
check("leg6 run closes done", st["status"] == "done", st["status"])
check("leg6 downstream stays frozen through the forced window",
      c["report"] == 1, c)
_sr6 = started_of(ev, "report")
_set6 = ev_idx(ev, "node.rework_settled", "review")
check("leg6 report starts once, after the settle",
      len(_sr6) == 1 and _set6 != -1 and _sr6[0] > _set6,
      {"spawn_lines": c, "report_starts": _sr6, "settled_at": _set6})

# ---------------------------------------------------------------- leg 7
# The same guard trip with the TARGET lane live instead of the carrier (the
# fixer committed done while its lane still holds its live-id; the review
# then committed its HOLD while the fixer lane was parked). The guard branch
# fires on `live_ids.get(tgt)`, freezes the cone, and the parked fixer
# retires at the pass's terminal liveness read. Without marking the live
# target (and carrier) RUNNING this pass also falls through `graph stuck`
# with a rework round due and no face — the other waiting state the same
# window could hide. `_retired_after_sample` must see the retirement and
# re-pass.
_root7, _runs7 = fresh("loop_window_tgt", [fix(), review("r7", 1), report()])
_fire7, _err7 = drive_forced(_root7, _runs7, "loop_window_tgt", "fix")
st, lines, ev, prompts = observe(_runs7, "loop_window_tgt")
c = counts(lines, fix="FIXIT-work", review="REVIEW r7", report="REPORT-work")
check("leg7 target-live window was forced at the terminal liveness read",
      len(_fire7) == 1 and _err7 is None, (_fire7, _err7))
check("leg7 run closes done", st["status"] == "done", st["status"])
check("leg7 fixer and reviewer each ran twice and report once",
      c["fix"] == 2 and c["review"] == 2 and c["report"] == 1, c)
_sr7 = started_of(ev, "report")
_set7 = ev_idx(ev, "node.rework_settled", "review")
check("leg7 report starts once, after the settle",
      len(_sr7) == 1 and _set7 != -1 and _sr7[0] > _set7,
      {"spawn_lines": c, "report_starts": _sr7, "settled_at": _set7})

print(f"\n{total - fails}/{total} checks passed")
sys.exit(1 if fails else 0)