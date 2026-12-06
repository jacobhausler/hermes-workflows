#!/usr/bin/env python3
"""est-sy342.21 — the clean-lane verdict reaches the DOOR, and the boot scan is
scoped to the lanes that will actually re-run.

Field shape (live 2.3.1, run 20261205-160817-rc11-reskin-v2): `workflow amend` on
an INTERRUPTED run answered `applies: runner respawned` and nothing else; the
respawned boot then refused with lane_wreckage (offender `pen` already `done` and
replay-skipped), the run kept reading interrupted, `redrive` answered "not failed",
and the owner parsed events.jsonl to learn the cause.

Rows:
  A  boot scope (ask 2): dirty lane of a DONE-committed node + a clean pending lane
     -> the re-drive proceeds (WORKFLOW verdict without wreckage, the node spawns,
     no run.lane_wreckage event); the UNSCOPED scan over the same bytes still names
     the done node's lane (the retry seam est-orcj9.383 keeps its law); def-drifting
     pen's record stale turns the scoped scan back on (a lane this re-drive walks
     onto is scanned, a CURRENT verdict is not).
  D  amend response (ask 1): amend of an interrupted run whose re-run node owns a
     dirty lane -> the response carries lane_wreckage [{node,lane,dirty,
     bank_patch,bank_cmd}], applies names the BLOCKED re-drive instead of promising
     automatic continuation, and the respawn is still attempted (lifecycle unchanged,
     the graph swap is durable).
  S  status/next/explain (ask 3): interrupted + a recorded lane_wreckage refusal ->
     out.lane_wreckage rides, explain names the blocker, the `next` row carries
     blocked_by with a note naming the bank command; bank the WIP and the same read
     returns a bare wait (the fresh scan is the truth, not the stale refusal).
  G  fact gate: interrupted whose runner_exit names a DIFFERENT blocker, and an
     interrupted whose nodes declare no `repo:` at all -> no lane_wreckage key
     (the door never nags beyond the recorded refusal; scan-free law holds).

Stdlib + throwaway git lanes only; liveness and respawn faked at the door (the
83v pattern), no network, no real runner except row A's in-process boot.
"""
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-laneverdict21-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root
from wfcommon import efp, FP_RULE_VERSION, lane_wreckage_scan

door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model", "manager": "seat-model", "frontier": "seat-model"}
    if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network

RUNS = Path(os.environ["WF_RUNS_ROOT"])
RESPAWN_CALLS: list[str] = []
door._respawn_runner = lambda r: RESPAWN_CALLS.append(Path(r).name)

FAILS = []
def check(name: str, cond: object, detail: object = "") -> None:
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

REFUSAL = ("blocked: lane wreckage — bank the previous attempt's WIP before "
           "re-drive (error_class lane_wreckage)")

def lane_repo(path):
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", str(path)],
                   check=True, capture_output=True)
    (path / "tracked.txt").write_text("base\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-qm", "base"], check=True, capture_output=True)
    return path

def dirty(lane):
    (lane / "tracked.txt").write_text("base\nhalf-finished fix from the dead child\n")

def stash(lane):
    subprocess.run(["git", "-C", str(lane), "-c", "user.email=t@t", "-c", "user.name=t",
                    "stash", "push", "-m", "bank-the-wip"], check=True, capture_output=True)

# ================= row A: the boot scan is scoped to will-rerun =================
spec = importlib.util.spec_from_file_location("runner_lane_verdict", BUILD / "wf.py")
assert spec and spec.loader
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)

FAKE = """#!/usr/bin/env python3
import sys
print("```json\\n{\\"ok\\": true}\\n```")
"""

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    binary = tmp / "fake"
    binary.write_text(FAKE)
    binary.chmod(0o755)
    runs = tmp / "workflows"
    rA = runs / "lv-boot-scope"
    rA.mkdir(parents=True)
    laneA = lane_repo(tmp / "laneA")      # pen's lane: DONE node, dirt AFTER its commit
    laneB = lane_repo(tmp / "laneB")      # fix's lane: pending node, clean
    dirty(laneA)
    nodes = [{"id": "pen", "type": "agent", "goal": "paint", "repo": str(laneA)},
             {"id": "fix", "type": "agent", "goal": "fix", "after": ["pen"], "repo": str(laneB)}]
    (rA / "graph.json").write_text(json.dumps({"nodes": nodes}))
    (rA / "run.json").write_text(json.dumps({"hermes_bin": str(binary), "concurrency": 1}))
    byid = {n["id"]: n for n in nodes}
    (rA / "nodes").mkdir()
    (rA / "nodes" / "pen.json").write_text(json.dumps(
        {"status": "done", "efp": efp(byid, byid["pen"]), "output": {"ok": True}}))

    # the UNSCOPED scan (retry-seam semantics) still names the done node's dirty lane
    unscoped = wf._boot_lane_assert(rA, nodes)
    check("A unscoped scan still names the done node's dirty lane (383 law intact)",
          [o["node"] for o in unscoped] == ["pen"], unscoped)
    # the SCOPED scan (boot semantics) does not
    scoped = wf._boot_lane_assert(rA, nodes, skip_committed=True)
    check("A scoped scan replays past the done node's lane", scoped == [], scoped)
    # def-drift pen's record stale -> the scoped scan turns back on
    drifted = [dict(nodes[0], model="m-next"), nodes[1]]
    scoped2 = lane_wreckage_scan(rA, drifted, skip_committed=True)
    check("A stale verdict stays scanned (the lane this re-drive walks onto)",
          [o["node"] for o in scoped2] == ["pen"], scoped2)

    # and the boot itself proceeds: pen's dirt must not block fix's re-drive
    with patch.dict(os.environ, {"HERMES_HOME": str(tmp), "WF_RUNS_ROOT": str(runs)}, clear=False), \
         patch.object(wf, "validate_graph", return_value=None):
        try:
            verdict = wf.main("lv-boot-scope")
        except SystemExit as e:
            verdict = f"system_exit:{e.code}"
    rec_fix = json.loads((rA / "nodes" / "fix.json").read_text()) if (rA / "nodes" / "fix.json").exists() else {}
    evA = (rA / "events.jsonl").read_text() if (rA / "events.jsonl").exists() else ""
    check("A boot proceeds past a finished lane (node spawns, no lane_wreckage refusal)",
          rec_fix.get("status") == "done" and "run.lane_wreckage" not in evA,
          (verdict, rec_fix, evA[:200]))
    check("A the banked-elsewhere dirt is left untouched by the scan", "half-finished" in
          (laneA / "tracked.txt").read_text())

# ================= fixtures for the door rows =================
def seed_interrupted(rid, nodes, exit_reason=REFUSAL, stamp_current=True):
    """A dead interrupted run: pending node(s), the boot's refusal on disk, no holder."""
    g = {"name": rid, "nodes": nodes}
    g = door._common.apply_graph_defaults(g)
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps(g))
    (r / "run.json").write_text(json.dumps({"name": rid}))
    (r / "runner_exit.json").write_text(json.dumps(
        {"reason": exit_reason, "at": "2026-12-06T01:01:53+00:00",
         "graph_fingerprint": door._common.graph_fingerprint(g) if stamp_current else "0" * 16,
         "fp_rule_version": FP_RULE_VERSION}))
    (r / "events.jsonl").write_text(
        '{"ts":"2026-12-06T01:01:50+00:00","event":"run.started"}\n'
        + ('{"ts":"2026-12-06T01:01:53+00:00","event":"run.lane_wreckage"}\n'
           if exit_reason is REFUSAL else ""))
    (r / "runner.lock").touch()   # present, unheld -> not live
    st = door.run_state(r)
    assert st["status"] == "interrupted", (rid, st["status"])
    return r, g

def agent(rid_id, repo=None, model="manager"):
    n = {"id": rid_id, "type": "agent", "goal": "g", "model": model}
    if repo:
        n["repo"] = str(repo)
    return n

# ---- row D: the amend response carries the lane verdict (ask 1) ----
laneD = lane_repo(HOME / "laneD")
dirty(laneD)
_, gD = seed_interrupted("lv-amend", [agent("fix", repo=laneD)])
RESPAWN_CALLS.clear()
outD = door.act_amend({"run_id": "lv-amend",
                       "graph": {"name": "lv-amend", "nodes": [agent("fix", repo=laneD, model="worker")]}})
lwD = outD.get("lane_wreckage") or []
check("D amend response carries lane_wreckage naming the offending node+lane",
      outD.get("ok") and [o.get("node") for o in lwD] == ["fix"]
      and lwD[0].get("lane") == str(laneD)
      and any("tracked.txt" in d for d in lwD[0].get("dirty", [])), outD)
check("D the verdict rides the boot's shape (bank_cmd + bank_patch)",
      bool(lwD) and lwD[0]["bank_cmd"].startswith("git -C ") and "stash push -m redrive:lv-amend:fix"
      in lwD[0]["bank_cmd"] and lwD[0]["bank_patch"].endswith("wip/fix.patch"), lwD)
dumpD = json.dumps(outD).lower()
check("D applies names the BLOCKED re-drive, not automatic continuation",
      "blocked" in outD.get("applies", "").lower()
      and "continuation is automatic" not in dumpD and "respawned;" not in dumpD, outD)
check("D hint leads with the bank command", "bank first" in outD.get("hint", ""), outD)
check("D the lifecycle is unchanged: respawn still attempted, graph swap durable",
      RESPAWN_CALLS == ["lv-amend"] and '"worker"' in (RUNS / "lv-amend" / "graph.json").read_text(),
      RESPAWN_CALLS)

# ---- row S: status/next/explain name the bank command (ask 3) ----
laneS = lane_repo(HOME / "laneS")
dirty(laneS)
_, gS = seed_interrupted("lv-status", [agent("fix", repo=laneS)])
outS = door.act_status({"run_id": "lv-status"})
check("S status payload carries the structured lane_wreckage rows",
      [o.get("node") for o in outS.get("lane_wreckage") or []] == ["fix"], outS.get("lane_wreckage"))
check("S explain names the blocker and the banking path",
      "lane_wreckage" in (outS.get("explain") or "") and "bank" in (outS.get("explain") or ""),
      outS.get("explain"))
rowS = (outS.get("next") or [{}])[0]
check("S next names the BANK command, not a bare wait",
      rowS.get("blocked_by") == "lane_wreckage" and "stash push" in rowS.get("note", "")
      and str(laneS) in rowS.get("note", ""), rowS)
stash(laneS)   # the incident's recovery: bank the WIP
outS2 = door.act_status({"run_id": "lv-status"})
check("S banked lane: the SAME read returns a bare wait (fresh scan is the truth)",
      "lane_wreckage" not in outS2 and outS2.get("next") == [{"action": "wait"}],
      (outS2.get("next"), outS2.get("lane_wreckage")))

# ---- row G: the door stays inside the recorded fact ----
laneG = lane_repo(HOME / "laneG")
dirty(laneG)
seed_interrupted("lv-other", [agent("fix", repo=laneG)],
                 exit_reason="blocked: proctree boot sweep unknown")
outG = door.act_status({"run_id": "lv-other"})
check("G a DIFFERENT recorded blocker earns no lane verdict (no nagging)",
      "lane_wreckage" not in outG and outG.get("next") == [{"action": "wait"}], outG)
laneG2 = lane_repo(HOME / "laneG2")
dirty(laneG2)
seed_interrupted("lv-norepo", [agent("fix")])   # dirty repo on disk, NO repo: declaration
outG2 = door.act_status({"run_id": "lv-norepo"})
check("G scan-free law holds at the door: no declaration = no scan",
      "lane_wreckage" not in outG2, outG2)

print("FAILURES" if FAILS else "ALL PASS")
sys.exit(1 if FAILS else 0)
