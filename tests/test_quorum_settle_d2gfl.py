#!/usr/bin/env python3
"""est-d2gfl: quorum_mode:"settle" — the all-settled fan-out commit policy.

Worker swarms follow the Promise.allSettled shape: wait for every item to
settle, commit `done` as soon as ONE item committed (the failed lanes named in
failed_items / all_results), and fail typed only when zero items committed.
This file pins:
  - validation accepts "settle", refuses other values, and refuses the
    conflicting numeric quorum / quorum_drain_s combinations for it too;
  - fan_quorum_face returns the any-one commit bar for settle and leaves the
    existing default race / "all" / explicit-quorum arithmetic byte-identical;
  - the door echo names mode "settle" with bar 1;
  - the real runner commits a 2-item wave done with 1 failed item under
    settle, a downstream `after` consumer spawns, and the same wave under
    quorum_mode:"all" still dies `quorum` (the negative control that proves
    the new policy is what changed the outcome);
  - a zero-success settle wave fails typed (no green-on-empty).
Stdlib-only; prints PASS/FAIL lines; exit 0 = green.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import wfcommon
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()

ok = True


def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


spec = importlib.util.spec_from_file_location("settle_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)


def plan(policy, items=None):
    return {"name": "quorum-settle", "nodes": [{
        "id": "crew", "type": "agent",
        "fanout": {"items": items or ["first", "second"],
                   "goal": "Review {item} independently", **policy},
    }]}


def errors(policy):
    return wfcommon.validate_graph_errors(plan(policy)["nodes"], admission=True)


# --- admission -----------------------------------------------------------------
check("settle is accepted by admission", errors({"quorum_mode": "settle"}) == [])
for value in ("majority", "ALL", "Settle", "", None, True, ["settle"]):
    errs = errors({"quorum_mode": value})
    check(f"unknown quorum_mode {value!r} refused",
          any(e["field"] == "fanout.quorum_mode" and "must be" in e["msg"] for e in errs))
check("settle + numeric quorum refused",
      any(e["field"] == "fanout.quorum_mode" and "cannot" in e["msg"]
          for e in errors({"quorum_mode": "settle", "quorum": 2})))
check("settle + quorum_drain_s refused",
      any(e["field"] == "fanout.quorum_drain_s"
          for e in errors({"quorum_mode": "settle", "quorum_drain_s": 1})))

# --- the one arithmetic --------------------------------------------------------
check("settle face: waits all, any-one bar",
      wfcommon.fan_quorum_face({"quorum_mode": "settle"}, 4) == ("settle", False, 1, 1))
check("all face unchanged",
      wfcommon.fan_quorum_face({"quorum_mode": "all"}, 4) == ("all", False, 3, 4))
check("explicit face unchanged",
      wfcommon.fan_quorum_face({"quorum": 2}, 4) == ("explicit", True, 2, 2))
check("default race unchanged",
      wfcommon.fan_quorum_face({}, 4) == ("race", True, 3, 3))
check("n<=2 wait-all face unchanged",
      wfcommon.fan_quorum_face({}, 2) == ("all", False, 2, 2))

echo = door._fan_quorum_echo(plan({"quorum_mode": "settle"}))
check("door echo names settle with bar 1",
      echo.get("crew") == {"items": 2, "quorum": 1, "mode": "settle"}, echo)


# --- real runner ---------------------------------------------------------------
def run_wave(home, policy, items):
    home.mkdir()
    run = home / "workflows" / "quorum-settle"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    graph = plan(policy, items)
    graph["nodes"].append({
        "id": "afterward", "type": "agent", "after": ["crew"],
        "goal": "Summarize the crew result.", "max_turns": 5, "timeout": 60,
    })
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps({
        "hermes_bin": str(HERE / "fake"), "concurrency": 1,
        "item_concurrency": 1, "node_timeout": 10, "max_seats": 0,
    }))
    env = dict(os.environ, HERMES_HOME=str(home), WF_RUNS_ROOT=str(run.parent),
               WORKFLOW_MAX_SEATS="0")
    env.pop("HERMES_WF_RUN_DIR", None)
    subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run.name],
                   env=env, capture_output=True, text=True, timeout=90)
    return run


with tempfile.TemporaryDirectory(prefix="wf-settle-") as tmp:
    t = Path(tmp)
    run = run_wave(t / "settle", {"quorum_mode": "settle"}, ["ok-lane", "FAILME"])
    rec = json.loads((run / "nodes/crew.json").read_text())
    rows = rec.get("output", {}).get("all_results", [])
    by_item = {r.get("item"): r for r in rows}
    check("settle 2-item wave commits done with one failed lane",
          rec.get("status") == "done" and rec["output"].get("failed_items") == 1, rec)
    check("surviving lane committed done", by_item.get("ok-lane", {}).get("status") == "done", rows)
    check("failed lane kept in all_results", "FAILME" in by_item
          and by_item["FAILME"].get("status") not in ("done", "partial"), rows)
    # The downstream consumer's Inputs carry the failed lane's name, and the
    # fake child blanks on the literal FAILME token — so the proof is the
    # spawned record/event itself, not that node's answer.
    after = run / "nodes/afterward.json"
    evs = (run / "events.jsonl").read_text()
    check("downstream after-consumer spawns over the settle aggregate",
          after.is_file() and '"node": "afterward"' in evs)

    # n=4 one-failure shape: quorum_mode "all" would commit at its majority
    # bar (3) here, so one failure is the boundary case; settle commits at 1.
    four = run_wave(t / "settle-4-one", {"quorum_mode": "settle"},
                    ["ok-a", "ok-b", "ok-c", "FAILME"])
    frec = json.loads((four / "nodes/crew.json").read_text())
    check("settle 4-item wave commits done with one failed lane",
          frec.get("status") == "done" and frec["output"].get("failed_items") == 1
          and len(frec["output"].get("all_results", [])) == 4, frec)

    # n=4 two-failure shape: the bead's stated consequence (majority bar 3
    # kills the batch with two survivors); settle keeps the two committed lanes.
    four2 = run_wave(t / "settle-4-two", {"quorum_mode": "settle"},
                     ["ok-a", "FAILME", "ok-b", "FAILME"])
    f2rec = json.loads((four2 / "nodes/crew.json").read_text())
    f2rows = f2rec.get("output", {}).get("all_results", [])
    check("settle 4-item wave with two failures commits done, failed_items=2",
          f2rec.get("status") == "done" and f2rec["output"].get("failed_items") == 2
          and sum(1 for r in f2rows if r.get("status") == "done") == 2, f2rec)
    check("4-item settle wave spawns its downstream after-consumer",
          (four2 / "nodes/afterward.json").is_file(), f2rec)

    base = run_wave(t / "all-mode", {"quorum_mode": "all"}, ["ok-lane", "FAILME"])
    brec = json.loads((base / "nodes/crew.json").read_text())
    bevs = (base / "events.jsonl").read_text()
    check("NEGATIVE CONTROL: quorum_mode all still dies quorum on a 2-item one-fail wave",
          brec.get("status") == "failed" and "items failed" in (brec.get("error") or "")
          and '"error_class": "quorum"' in bevs, brec)
    check("downstream does not spawn over the failed all-mode aggregate",
          not (base / "nodes/afterward.json").exists())

    zero = run_wave(t / "zero", {"quorum_mode": "settle"}, ["FAILME"])
    zrec = json.loads((zero / "nodes/crew.json").read_text())
    zevs = (zero / "events.jsonl").read_text()
    check("zero-success settle wave fails typed (no green-on-empty)",
          zrec.get("status") == "failed" and "items failed" in (zrec.get("error") or "")
          and "all-settled fan-out: zero items committed" in zevs
          and '"error_class": "quorum"' in zevs, zrec)

sys.exit(0 if ok else 1)
