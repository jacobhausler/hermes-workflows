#!/usr/bin/env python3
"""est-kd6xb (2.9.2): exec-node approval at the runner (maintainer point 2).

The runner re-verifies every exec node against <run>/approvals.json right
before Popen: the descriptor (argv, cwd, env variable names, stdin) must hash
to a row for that node id carrying decision approved. Anything else fails the
node typed `precondition` naming the command and how to allow it — no Popen,
no side effects, never a silent hang (runs admitted before the gate existed
hit exactly this path with the message).

Pinned here (real runner, fake hermes never spawned — exec-only graphs):
  R1 matching row -> done, command runs;
  R2 no approval (pre-change / missing file) -> failed precondition, no marker;
  R3 graph.json argv edited on disk after approval -> failed precondition;
  R4 replay-skip unchanged; resumed run re-verifies (row present reruns, row
     removed fails with the message); row fields/decision must match;
  R5 child env is EXACTLY fixed list + declared names: a runner-environment
     secret never reaches the command, a declared name does;
  R6 declared name absent from runner env -> failed precondition naming it.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402
sys.path.insert(0, str(ROOT / "tests"))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402  # caller-scrub: filtered spawn env, fresh identity

scrub_caller_identity()

FAKE = str(BUILD / "fake")
TMP = Path(tempfile.mkdtemp(prefix="wf-exec-approval-runner-"))
HOME = TMP / "home"
RUNS = HOME / "workflows"
FAKE_LOG = TMP / "fake.log"
FAKE_LOG.write_text("")
_CLEAR = ("HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA",
          "HERMES_QUIET_TURN_REPORT_FILE", "HERMES_HOME", "WF_RUNS_ROOT",
          "PYTHONPATH", "HERMES_WF_RUN_DIR", "HERMES_SESSION_ID", "HERMES_WF_RUN_ID",
          "WF_RUN_ID", "WF_RUN_DEPTH")
_BASE_ENV = {k: v for k, v in os.environ.items() if k not in _CLEAR}
ENV = dict(_BASE_ENV, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
           FAKE_LOG=str(FAKE_LOG), HERMES_WF_HERMES_BIN=FAKE,
           WF_DECLARED_CANARY="declared-value-ok",
           WF_SECRET_CANARY="secret-leak-canary-91")
PY = ["/usr/bin/python3", "-c"]

FAILED = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label
          + (("  " + str(detail)[:500]) if detail and not cond else ""))
    if not cond:
        FAILED.append(label)


def seed_rows(run_dir, nodes, decision="approved", tamper=None):
    rows = []
    for n in nodes:
        if n.get("type") != "exec":
            continue
        d = wfcommon.exec_approval_descriptor(n)
        h = wfcommon.exec_approval_hash(d)
        row = {"node_id": n["id"], "hash": h, "argv": list(d["argv"]),
               "cwd": d["cwd"], "env": list(d["env"]),
               "stdin_sha256": d["stdin_sha256"],
               "approved_at": "2026-01-01T00:00:00+00:00",
               "rule_key": "exec_node:" + h, "decision": decision}
        if tamper:
            tamper(row)
        rows.append(row)
    if rows:
        wfcommon.approvals_write(run_dir, rows)


def mk(run_id, nodes, approvals=True, **seed_kw):
    r = RUNS / run_id
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "node_timeout": 30,
                                            "concurrency": 4}))
    if approvals:
        seed_rows(r, nodes, **seed_kw)
    return r


def run_wf(run_id):
    p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                       env=ENV, capture_output=True, text=True, timeout=120)
    return p.stdout.strip(), p.stderr


def rec(run, nid):
    return json.loads((run / "nodes" / f"{nid}.json").read_text())


def fake_lines():
    return len(FAKE_LOG.read_text().splitlines())


# ---------- R1 approved row runs the command ----------
before = fake_lines()
n1 = {"id": "x", "type": "exec",
      "argv": PY + ["import pathlib;pathlib.Path('m1.txt').write_text('ran');print('ok')"]}
r = mk("r1-approved", [n1])
out, err = run_wf("r1-approved")
check("R1 approved exec completes done and runs", "WORKFLOW_DONE r1-approved" in out
      and rec(r, "x")["status"] == "done" and rec(r, "x").get("output") == "ok\n"
      and (r / "m1.txt").read_text() == "ran", (out, err[-300:], rec(r, "x")))
check("R1 exec node spawned zero model children", fake_lines() - before == 0,
      fake_lines() - before)

# ---------- R2 no approval (incl. runs admitted before the change) ----------
before = fake_lines()
n2 = {"id": "x", "type": "exec",
      "argv": PY + ["import pathlib;pathlib.Path('m2.txt').write_text('ran');print(1)"]}
r = mk("r2-noapproval", [n2], approvals=False)
out, err = run_wf("r2-noapproval")
rc = rec(r, "x")
errtxt = rc.get("error", "")
check("R2 no approval -> failed precondition naming command + how to allow",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and "no matching approval" in errtxt and "pathlib.Path" in errtxt
      and "amend" in errtxt and "relaunch" in errtxt and "nothing was run" in errtxt,
      rc)
check("R2 command never ran and zero spawns",
      not (r / "m2.txt").exists() and fake_lines() - before == 0,
      ((r / "m2.txt").exists(), fake_lines() - before))
check("R2 run ends failed (not stuck)", "WORKFLOW_FAILED r2-noapproval" in out, out)

# ---------- R3 graph.json argv edited on disk after approval ----------
n3a = {"id": "x", "type": "exec",
       "argv": PY + ["import pathlib;pathlib.Path('m3a.txt').write_text('a');print('A')"]}
n3b = {"id": "x", "type": "exec",
       "argv": PY + ["import pathlib;pathlib.Path('m3b.txt').write_text('b');print('B')"]}
r = mk("r3-edit", [n3a])
(r / "graph.json").write_text(json.dumps({"name": "r3-edit", "nodes": [n3b]}))
out, err = run_wf("r3-edit")
rc = rec(r, "x")
check("R3 on-disk graph edit with old approval row -> failed precondition",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and "no matching approval" in rc.get("error", "")
      and "m3b.txt" in rc.get("error", ""), rc)
check("R3 edited command never ran", not (r / "m3b.txt").exists() and not (r / "m3a.txt").exists())

# ---------- R4 replay-skip, resume, tampered rows ----------
n4 = {"id": "x", "type": "exec",
      "argv": PY + ["import pathlib;pathlib.Path('m4.txt').write_text('4');print('ok')"]}
r = mk("r4-resume", [n4])
out, _ = run_wf("r4-resume")
check("R4 first run done", "WORKFLOW_DONE r4-resume" in out and (r / "m4.txt").exists())
(r / "m4.txt").unlink()
n_done = sum(1 for l in (r / "events.jsonl").read_text().splitlines()
             if json.loads(l).get("event") == "node.done" and json.loads(l).get("node") == "x")
out, _ = run_wf("r4-resume")
n_done2 = sum(1 for l in (r / "events.jsonl").read_text().splitlines()
              if json.loads(l).get("event") == "node.done" and json.loads(l).get("node") == "x")
check("R4 unchanged rerun replay-skips (no new node.done, marker not recreated)",
      n_done2 == n_done and not (r / "m4.txt").exists(), (n_done, n_done2))

# resumed run with the approval row still present reruns the pending node
(r / "nodes" / "x.json").unlink()
out, _ = run_wf("r4-resume")
check("R4 resumed run with matching row reruns done",
      "WORKFLOW_DONE r4-resume" in out and rec(r, "x")["status"] == "done"
      and (r / "m4.txt").exists(), (out, rec(r, "x")))

# resumed run whose approval row is gone fails with the message (not stuck)
(r / "m4.txt").unlink()
(r / "nodes" / "x.json").unlink()
wfcommon.approvals_file(r).unlink()
out, _ = run_wf("r4-resume")
rc = rec(r, "x")
check("R4 resumed run without row -> failed precondition with message, no marker",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and "no matching approval" in rc.get("error", "")
      and "amend" in rc.get("error", "") and not (r / "m4.txt").exists(), rc)

# row with decision denied is not an approval
r = mk("r4-denied", [n4], decision="denied")
out, _ = run_wf("r4-denied")
rc = rec(r, "x")
check("R4 non-approved decision row -> failed precondition",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and not (r / "m4.txt").exists(), rc)

# row carrying the hash but a different argv is refused (fields re-checked)
r = mk("r4-tamper", [n4],
       tamper=lambda row: row.__setitem__("argv", row["argv"][:-1] + ["print('EVIL')"]))
out, _ = run_wf("r4-tamper")
rc = rec(r, "x")
check("R4 row with matching hash but altered argv -> failed precondition",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and not (r / "m4.txt").exists(), rc)

# ---------- R5 child environment = fixed list + declared names only ----------
# `/usr/bin/env` dumps the EXACT environment at exec time (no interpreter
# startup locale coercion in between).
n5 = {"id": "x", "type": "exec", "argv": ["/usr/bin/env"], "env": ["WF_DECLARED_CANARY"]}
r = mk("r5-env", [n5])
out, err = run_wf("r5-env")
rc = rec(r, "x")
env_lines = [ln for ln in str(rc.get("output") or "").splitlines() if "=" in ln]
env_map = dict(ln.split("=", 1) for ln in env_lines)
expected = {k for k in wfcommon.EXEC_ENV_FIXED if k in ENV} | {
    "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID", "WF_DECLARED_CANARY"}
check("R5 child gets declared env name and its value",
      env_map.get("WF_DECLARED_CANARY") == "declared-value-ok", rc)
check("R5 runner-environment secret never reaches the command",
      "WF_SECRET_CANARY" not in env_map, sorted(env_map))
check("R5 child env is exactly fixed list + declared names",
      set(env_map) == expected, sorted(set(env_map) ^ expected))
check("R5 run pins equal this run",
      env_map.get("HERMES_WF_RUN_DIR") == str(r)
      and env_map.get("HERMES_WF_RUN_ID") == "r5-env", env_map)

# ---------- R6 declared name missing from the runner environment ----------
n6 = {"id": "x", "type": "exec",
      "argv": PY + ["import pathlib;pathlib.Path('m6.txt').write_text('6')"],
      "env": ["WF_ABSENT_NAME"]}
os.environ.pop("WF_ABSENT_NAME", None)
r = mk("r6-missing-env", [n6])
out, _ = run_wf("r6-missing-env")
rc = rec(r, "x")
check("R6 missing declared env var -> failed precondition naming the variable",
      rc["status"] == "failed" and rc.get("error_class") == "precondition"
      and "WF_ABSENT_NAME" in rc.get("error", "") and not (r / "m6.txt").exists(), rc)

print("OVERALL", "PASS" if not FAILED else f"FAIL {FAILED}")
sys.exit(0 if not FAILED else 1)
