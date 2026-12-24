#!/usr/bin/env python3
"""est-ouq67: a door-stamped successor that boots onto a finished run retires
only when runner_exit.json carries the SAME outcome as the run state it reads
(wf.py boot admission guard, est-obiqe).

Three shapes against the real `wf.py run` (fake child, real runner):
  A. all nodes committed done, no run.done event, NO runner_exit.json (a dead
     predecessor that finalized nothing): the stamped successor must NOT retire
     silently; it finalizes and emits run.done exactly once.
  B. same, but runner_exit.json names a DIFFERENT outcome (interrupted while
     the derived run state is done): the guard must not retire; run.done once.
  C. control: runner_exit.json names outcome done and the run state is done:
     the stamped successor retires silently, no new run.resumed or run.done.

Teeth: removing the outcome comparison at the guard turns A and B into silent
retirees with zero run.done (review 629 on #151).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if not cond and detail else ""))
    if not cond:
        fails.append(name)


def read_events(run):
    p = run / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def boot(work, name, stamped):
    runs = work / "runs"
    run = runs / name
    (run / "nodes").mkdir(parents=True)
    graph = {"name": name, "nodes": [{"id": "say_hi", "type": "agent", "goal": "say hi"}]}
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": str(ROOT / "tests" / "fake"),
         "started": "2099-01-01T00:00:00+00:00"}))
    env = {k: v for k, v in os.environ.items()
           if k not in ("HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA",
                        "HERMES_QUIET_TURN_REPORT_FILE", "HERMES_HOME", "WF_RUNS_ROOT",
                        "PYTHONPATH", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID", "WF_RUN_ID",
                        "HERMES_WF_SPAWNED_BY")}
    env.update({"HERMES_HOME": str(work), "WF_RUNS_ROOT": str(runs),
                "HERMES_WF_HERMES_BIN": str(ROOT / "tests" / "fake"),
                "FAKE_LOG": str(work / f"fake-{name}.log")})
    return run, graph, env


def run_wf(run, env, stamped=False):
    e = dict(env)
    if stamped:
        e["HERMES_WF_SPAWNED_BY"] = run.name
    return subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run.name],
                          capture_output=True, text=True, timeout=60, env=e, cwd=str(ROOT))


def strip_run_done(run):
    lines = [l for l in (run / "events.jsonl").read_text().splitlines()
             if l.strip() and json.loads(l).get("event") != "run.done"]
    (run / "events.jsonl").write_text("\n".join(lines) + "\n")


def seed_finalized(work, name, verdict):
    """Run once to done, strip run.done, then set runner_exit.json per verdict:
    None = absent, 'mismatch' = an interrupted verdict on the same graph (all
    nodes committed done => run state is done, record outcome is interrupted),
    'match' = keep the original done verdict."""
    run, graph, env = boot(work, name, stamped=False)
    p1 = run_wf(run, env)
    check(f"{name}: first run reaches done", p1.returncode == 0 and "WORKFLOW_DONE" in p1.stdout,
          (p1.returncode, p1.stdout[-300:], p1.stderr[-300:]))
    strip_run_done(run)
    if verdict is None:
        (run / "runner_exit.json").unlink()
    elif verdict == "mismatch":
        wfcommon.write_runner_exit_record(
            run, wfcommon.runner_exit_record("interrupted: runner killed", graph))
    return run, graph, env


work = Path(tempfile.mkdtemp(prefix="wf-successor-exit-ouq67-"))
try:
    # A: no runner_exit.json -> the stamped successor must finalize, not retire.
    rA, _gA, eA = seed_finalized(work, "succ-missing", None)
    pA = run_wf(rA, eA, stamped=True)
    evA = read_events(rA)
    check("A: missing runner_exit.json does not silent-retire the stamped successor",
          pA.returncode == 0 and "run already finalized" not in pA.stdout, pA.stdout[-300:])
    check("A: successor finalizes with run.done exactly once",
          [e["event"] for e in evA].count("run.done") == 1,
          [e["event"] for e in evA])
    check("A: durable verdict on disk is done",
          (wfcommon.runner_exit_read(rA) or {}).get("outcome") == "done",
          (rA / "runner_exit.json").read_text()[:200]
          if (rA / "runner_exit.json").exists() else "no runner_exit.json")

    # B: outcome mismatch (verdict says interrupted, run state is done) -> finalize.
    rB, _gB, eB = seed_finalized(work, "succ-mismatch", "mismatch")
    check("B: seeded runner_exit outcome mismatches the derived run status",
          (wfcommon.runner_exit_read(rB) or {}).get("outcome") == "interrupted"
          and wfcommon.run_state(rB).get("status") == "done")
    pB = run_wf(rB, eB, stamped=True)
    evB = read_events(rB)
    check("B: mismatching runner_exit.json outcome does not retire the successor",
          pB.returncode == 0 and "run already finalized" not in pB.stdout, pB.stdout[-300:])
    check("B: successor finalizes with run.done exactly once",
          [e["event"] for e in evB].count("run.done") == 1,
          [e["event"] for e in evB])
    check("B: durable verdict on disk is done",
          (wfcommon.runner_exit_read(rB) or {}).get("outcome") == "done",
          (rB / "runner_exit.json").read_text()[:200]
          if (rB / "runner_exit.json").exists() else "no runner_exit.json")

    # C: matching verdict -> the duplicate-consumer guard still retires silently.
    rC, _gC, eC = seed_finalized(work, "succ-match", "match")
    evC_before = [e["event"] for e in read_events(rC)]
    rxC_before = (rC / "runner_exit.json").read_bytes()
    pC = run_wf(rC, eC, stamped=True)
    evC_after = [e["event"] for e in read_events(rC)]
    check("C: matching runner_exit outcome retires the stamped successor silently",
          pC.returncode == 0 and "run already finalized" in pC.stdout, pC.stdout[-300:])
    check("C: retirement logs no new event and leaves the verdict intact",
          evC_after == evC_before and "run.done" not in evC_after
          and (rC / "runner_exit.json").read_bytes() == rxC_before,
          (evC_before, evC_after))
finally:
    shutil.rmtree(work, ignore_errors=True)

print(f"\nsuccessor_retire_runner_exit_ouq67: {'ALL PASS' if not fails else 'FAILED ' + json.dumps(fails)}")
sys.exit(1 if fails else 0)
