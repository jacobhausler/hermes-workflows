#!/usr/bin/env python3
"""est-orcj9.383 — a timeout must not blind-retry onto a dirty `repo:` lane.

Mechanism (verified at e9f7b1b0): the bounded retry ladder probes prior-process
death (`_isolate_prior`) and session persistence (`_session_has_messages`) but
never the git lane; the dirty-lane verdict fires only at the commit-time review
(`_lane_gate`). A timeout that died mid-write therefore burns its one re-drive
on a deterministic 'lane dirty after commit-time review' death (field: run
20261003-031144-fb-fix-2dd8de73-r13, implB a0 -> a1). The fix reuses the boot
assert's porcelain scan (`_boot_lane_assert`) at the retry seam: a declared lane
still holding the dead attempt's TRACKED wreckage fails typed `lane_wreckage`
BEFORE the backoff wait, the budget draw, and the spawn — naming the stash/WIP
banking paths, the #131 corpse bank pointer, and scripts/lane_recover.py.

Rows:
  W  dead timeout record + DIRTY lane      -> refusal typed; respawn never called;
                                              budget untouched; banked rides;
                                              attempts_log carries the refusal;
                                              node.retry_refused logged, node.retry NOT
  L  same, dead attempt COMMITTED (clean)  -> today's resume re-drive, byte-identical
  G  lane dirty but NO `repo:` declaration -> scan-free re-drive (the lane contract)
  H  timeout carrying a harvest            -> refusal keeps the harvest on the record
  X  a different bounded class (cap_exhausted) on a dirty lane -> re-drive unchanged
  E  full subprocess run, real wall death mid-write: one child only, node.failed
     carries lane_wreckage, verify never spawns
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import importlib.util as _ilu  # fixture loads by PATH (est-4vnq finding-4 shape —
                               # test_packaging's import-closure probe only knows the
                               # shipped root/tests/dashboard sys.path)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import wf  # noqa: E402
_spec = _ilu.spec_from_file_location(
    "wf_spawn_isolation_762", HERE / "fixtures" / "wf_spawn_isolation_762.py")
_iso = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_iso)
launch_env = _iso.launch_env

FAILS = []


def check(name, cond):
    print(("PASS" if cond else "FAIL"), name)
    if not cond:
        FAILS.append(name)


def lane_repo(path):
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", str(path)],
                   check=True, capture_output=True)
    (path / "tracked.txt").write_text("base\n")
    (path / "scratch.log").write_text("orig\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-qm", "base"], check=True, capture_output=True)
    return path


def events(run, kind):
    p = Path(run) / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()
            if json.loads(l)["event"] == kind]


def probe(runs_root, lane, node, dead_rec, respawn_calls):
    """Run one bounded-retry pass in-process with every OTHER guard pinned open
    (progress yes, isolation clean, backoff zero) — the lane probe is the only
    variable. D4's harness shape (test_bank_the_corpse_131)."""
    meta = {"_run": Path(runs_root), "_stop": threading.Event(),
            "_procs_lock": threading.Lock(), "_retries_left": 5}
    (Path(runs_root) / "nodes").mkdir(parents=True, exist_ok=True)

    def respawn(**kw):
        respawn_calls.append(kw)
        return {"status": "done", "output": {"answer": "x"}, "spawn": kw.get("attempt", 1)}

    with patch.object(wf, "_tool_progress", return_value=True), \
         patch.object(wf, "_BOUNDED_RETRY_BACKOFF", 0), \
         patch.object(wf, "_isolate_prior", return_value=None), \
         patch.object(wf, "_attempt_counts", return_value={"spawn_n": 0, "spawn_n1": 1}):
        return wf._bounded_retry(meta, dead_rec, respawn, "node",
                                 {"node": "w", "lane": str(lane)}, node=node), meta


def dead_rec(runs_root, **over):
    r = {"status": "failed", "error_class": "timeout", "error": "timeout after 2s",
         "raw": "wall", "log_path": "logs/w.a0.log", "spawn": 0, "skey": "k",
         "banked": str(Path(runs_root) / "nodes" / "w.corpus")}
    r.update(over)
    return r


def rows_inprocess():
    home = Path(tempfile.mkdtemp(prefix="wf-383-unit-"))
    node_repo = {"id": "w", "type": "agent", "repo": str(home / "lane")}
    node_plain = {"id": "w", "type": "agent"}

    # W: dirty lane -> typed refusal BEFORE the re-drive
    lane = lane_repo(home / "lane")
    (lane / "tracked.txt").write_text("base\ndead-attempt-mid-write\n")   # TRACKED dirt
    calls = []
    out, meta = probe(home / "runsW", lane, node_repo, dead_rec(home / "runsW"), calls)
    check("W the re-drive is never spawned", calls == [])
    check("W refused typed lane_wreckage",
          out.get("error_class") == "lane_wreckage" and out.get("status") == "failed")
    check("W the refusal names the wreckage and the banking paths",
          "tracked.txt" in out.get("error", "") and "stash push" in out.get("error", "")
          and "wip/w.patch" in out.get("error", "")
          and "lane_recover.py" in out.get("error", ""))
    check("W the corpse pointer rides the refusal (#131/D4)",
          out.get("banked") == str(home / "runsW" / "nodes" / "w.corpus"))
    entry = (out.get("attempts_log") or [{}])[-1]
    check("W attempts_log keeps the timeout and the typed refusal",
          entry.get("error_class") == "timeout"
          and entry.get("retry_refused") == "lane_wreckage"
          and entry.get("banked") == out.get("banked"))
    check("W lane_dirty carries the dirty paths (same field as the commit gate)",
          out.get("lane_dirty") == [" M tracked.txt"])
    check("W the refusal happens BEFORE the budget draw", meta["_retries_left"] == 5)
    evs = events(home / "runsW", "node.retry_refused")
    check("W node.retry_refused logged with the class",
          len(evs) == 1 and evs[0].get("error_class") == "lane_wreckage")
    check("W no node.retry event (the rung was never taken)",
          events(home / "runsW", "node.retry") == [])

    # L: clean lane (the dead attempt committed its work) -> today's resume
    lane2 = lane_repo(home / "lane2")
    (lane2 / "tracked.txt").write_text("base\ndead attempt finished its write\n")
    subprocess.run(["git", "-C", str(lane2), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(lane2), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-qm", "dead attempt commit"], check=True, capture_output=True)
    n2 = dict(node_repo, repo=str(lane2))
    calls = []
    out2, meta2 = probe(home / "runsL", lane2, n2, dead_rec(home / "runsL"), calls)
    check("L clean lane keeps today's resume re-drive", len(calls) == 1
          and out2.get("status") == "done")
    check("L the re-drive merge is untouched (resume attempt logged)",
          (out2.get("attempts_log") or [{}])[0].get("resume") is True)
    check("L node.retry logged on the resume path",
          len(events(home / "runsL", "node.retry")) == 1
          and not events(home / "runsL", "node.retry_refused"))
    check("L the budget draw still happens on a taken rung", meta2["_retries_left"] == 4)

    # G: dirty lane WITHOUT a `repo:` declaration stays scan-free
    lane3 = lane_repo(home / "lane3")
    (lane3 / "tracked.txt").write_text("base\ndirt nobody declared\n")
    calls = []
    out3, _ = probe(home / "runsG", lane3, node_plain, dead_rec(home / "runsG"), calls)
    check("G an undeclared lane is never scanned (re-drive proceeds)",
          len(calls) == 1 and out3.get("status") == "done")

    # H: timeout carrying a harvest -> the harvest rides the refusal
    (lane / "tracked.txt").write_text("base\ndirt again\n")
    calls = []
    out4, _ = probe(home / "runsH", lane, node_repo,
                    dead_rec(home / "runsH", status="partial",
                             harvest={"answer": "partial-body"}), calls)
    check("H refusal keeps the harvest readable",
          out4.get("harvest") == {"answer": "partial-body"}
          and out4.get("error_class") == "lane_wreckage")
    entry = (out4.get("attempts_log") or [{}])[-1]
    check("H a harvested death stays in the ledger", entry.get("harvested") is True)

    # X: a DIFFERENT bounded class on a dirty lane re-drives unchanged
    (lane / "tracked.txt").write_text("base\ndirt again\n")
    calls = []
    out5, _ = probe(home / "runsX", lane, node_repo,
                    dead_rec(home / "runsX", error_class="cap_exhausted"), calls)
    check("X the guard is scoped to timeout (other classes untouched)",
          len(calls) == 1 and out5.get("status") == "done")


# ---------------------------------------------------------------- subprocess e2e
BUILD = HERE.parent
# Same 15-column ledger row the repo's own fakes write (dead_session_102): the
# state.db join is the ONLY tool-progress evidence the bounded gate opens on.
STUB = r'''
import json, os, subprocess, sys, time, sqlite3
a = sys.argv[1:]
q = open(a[a.index("--query-file") + 1]).read()
p = os.path.join(os.environ["FAKE_CNT"], "attempts")
os.makedirs(os.environ["FAKE_CNT"], exist_ok=True)
cnt = int(open(p).read()) if os.path.exists(p) else 0
open(p, "w").write(str(cnt + 1))
if cnt == 0:
    lane = q.split("LANE=", 1)[1].split()[0]
    if "--continue" in a:
        title = a[a.index("--continue") + 1]
        row = ("f-" + title, title, "fake", "fake", 0, 0, 0, 0, 1, 1, 0.0,
               time.time(), "", None, time.time())
        # The RUNNER writes the same state.db (spawn ledger) — a 2-3s wall can
        # land inside the lock handoff, so the witness insert retries briefly.
        for _ in range(40):
            try:
                c = sqlite3.connect(os.path.join(os.environ["HERMES_HOME"], "state.db"),
                                    timeout=0.25)
                c.execute("create table if not exists sessions (id text primary key,"
                          " title text, model text, billing_provider text,"
                          " input_tokens int, output_tokens int, cache_read_tokens int,"
                          " reasoning_tokens int, api_call_count int, tool_call_count int,"
                          " estimated_cost_usd real, last_activity_at real,"
                          " last_activity_description text, ended_at real, started_at real)")
                c.execute("insert or replace into sessions values"
                          " (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
                c.commit()
                c.close()
                break
            except sqlite3.OperationalError:
                time.sleep(0.05)
    if "DIRTY" in q:
        open(os.path.join(lane, "scratch.log"), "a").write("wreckage\n")
    if "COMMIT-IT" in q:
        open(os.path.join(lane, "scratch.log"), "a").write("finished write\n")
        g = ["git", "-C", lane]
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t",
                            "commit", "-qm", "dead attempt commit"], check=True)
    print("STILL-WRITING when the wall lands", flush=True)
    time.sleep(60)                   # past the declared wall (2s + 1s grant)
print("```json\n" + json.dumps({"result": "answered after the wall-death"}) + "\n```")
'''


def stub_run(home, runs_root, run_id, nodes, cnt):
    (runs_root / run_id / "nodes").mkdir(parents=True)
    (runs_root / run_id / "gates").mkdir()
    (runs_root / run_id / "graph.json").write_text(
        json.dumps({"name": run_id, "nodes": nodes}))
    (runs_root / run_id / "run.json").write_text(
        json.dumps({"hermes_bin": str(home / "stub_lane383.py"),
                    "concurrency": 1, "node_timeout": 30,
                    # est-sy342.102 H1: the e2e F row leaves an un-ended
                    # row and re-drives — pin the proof window short so
                    # the dead row rides the gateway_absent pass instead
                    # of paying the derived unset default (floor 135 s).
                    "owner_turn_proof_s": 0.5}))
    env = launch_env(home, runs_root, extra={"FAKE_CNT": str(cnt)})
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                          env=env, capture_output=True, text=True, timeout=180,
                          cwd=str(BUILD))


def row_e2e():
    home = Path(tempfile.mkdtemp(prefix="wf-383-e2e-"))
    runs = home / "runs"
    runs.mkdir()
    (home / "stub_lane383.py").write_text("#!" + sys.executable + "\n" + STUB)
    (home / "stub_lane383.py").chmod(0o755)

    # E: real wall timeout with real tracked dirt on the declared lane
    lane = lane_repo(home / "laneE")
    r = runs / "l383-e2e"
    p = stub_run(home, runs, "l383-e2e", [
        {"id": "w", "type": "agent", "goal": f"LANE={lane} DIRTY wall-die here",
         "repo": str(lane), "timeout": 3, "retry": {"transient": 3, "bounded": 1}},
        {"id": "verify", "type": "agent", "after": ["w"], "goal": "must never run"}],
        home / "cntE")
    logs = sorted(x.name for x in (r / "logs").glob("w.a*.log"))
    rec = json.loads((r / "nodes" / "w.json").read_text())
    check("E one child spawn only (the re-drive was refused)", logs == ["w.a0.log"])
    check("E node.failed carries error_class lane_wreckage",
          rec.get("error_class") == "lane_wreckage" and rec.get("status") == "failed")
    check("E the record error names stash, wip patch, banked corpse, lane_recover",
          all(t in rec.get("error", "") for t in
              ("stash push", "wip/w.patch", "w.corpus", "lane_recover.py")))
    check("E the dead attempt keeps its #131 bank pointer",
          rec.get("banked") == str(r / "nodes" / "w.corpus"))
    check("E the refusal is an attempt-log fact (attempts=1)",
          (rec.get("attempts_log") or [{}])[-1].get("retry_refused") == "lane_wreckage"
          and rec.get("attempts") == 1)
    check("E the refusal event is pinned",
          [e for e in events(r, "node.retry_refused")
           if e.get("error_class") == "lane_wreckage"])
    check("E no re-drive event", events(r, "node.retry") == [])
    check("E the corpse bank still exists", (r / "nodes" / "w.corpus").exists())
    vrec = json.loads((r / "nodes" / "verify.json").read_text()) \
        if (r / "nodes" / "verify.json").exists() else None
    check("E the downstream never executed onto the wreckage",
          (vrec is None or vrec.get("status") != "done")
          and not list((r / "logs").glob("verify.a*")))
    check("E the run verdict is failed", "WORKFLOW_FAILED" in p.stdout)

    # F: same wall death, clean lane -> today's resume still completes
    lane2 = lane_repo(home / "laneF")
    r2 = runs / "l383-clean"
    p2 = stub_run(home, runs, "l383-clean", [
        {"id": "l", "type": "agent", "goal": f"LANE={lane2} COMMIT-IT wall-die here",
         "repo": str(lane2), "timeout": 3, "retry": {"transient": 3, "bounded": 1}},
        {"id": "verify2", "type": "agent", "after": ["l"], "goal": "verify"}],
        home / "cntF")
    logs2 = sorted(x.name for x in (r2 / "logs").glob("l.a*.log"))
    rec2 = json.loads((r2 / "nodes" / "l.json").read_text())
    check("F clean lane: the re-drive happens and completes done",
          logs2 == ["l.a0.log", "l.a1.log"] and rec2.get("status") == "done")
    check("F clean lane: downstream verifies, run completes",
          json.loads((r2 / "nodes" / "verify2.json").read_text()).get("status") == "done"
          and "WORKFLOW_DONE" in p2.stdout)


if __name__ == "__main__":
    rows_inprocess()
    row_e2e()
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS else
                  "est-orcj9.383: all rows green"))
    sys.exit(1 if FAILS else 0)
