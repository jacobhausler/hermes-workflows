#!/usr/bin/env python3
"""est-ouq67 — a really broken graph prints WORKFLOW_FAILED once.

Two runners started together on a broken graph: est-aice1 made the flock loser
retire quietly (WORKFLOW_BUSY, nothing written, no notice). The remaining
duplicate is the LATE second runner — one that reaches the lock after the
first EXITED: it takes the lock, re-validates the same bytes and printed
WORKFLOW_FAILED a second time (8/8 races at 2.9.5, 5/8 at 2.9.6; the durable
runner_exit.json and the owner wake were already single).

main() now skips the repeat line when runner_exit.json already records this
exact pre-start failure — same reason, same detail, same graph fingerprint.
A different error, or the same error on an amended graph, is new information
and still prints.

Legs:
  1  two sequential boots of the same broken graph print ONE WORKFLOW_FAILED
     line in total and leave one durable verdict; the second boot exits 0.
  2  the same first error on an AMENDED graph (another fingerprint) prints
     again: the guard is bound to the verdict it repeats, not a blanket mute.
  3  two runners started at the same moment on a broken graph (4 races): one
     WORKFLOW_FAILED line in total, one runner_exit verdict.

Run: WF_RUNS_ROOT=$(mktemp -d) /opt/hermes/.venv/bin/python tests/test_broken_graph_single_failed_line_ouq67.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
FAKE = str(HERE / "fake")
TMP = Path(tempfile.mkdtemp(prefix="wf-ouq67-failed-"))
HOME = TMP / "home"
RUNS = TMP / "runs"
for _d in (HOME, RUNS):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(BUILD))
import wfcommon as wfc  # noqa: E402

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:400]}"), flush=True)
    if not cond:
        fails += 1


def mkrun(name, nodes):
    r = RUNS / name
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": FAKE, "concurrency": 1, "node_timeout": 30}))
    return r


def boot(run_id):
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                       env=dict(RUN_ENV), capture_output=True, text=True, timeout=120)
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode, out, sum(1 for ln in out.splitlines()
                                  if ln.strip().startswith("WORKFLOW_FAILED"))


BROKEN = [{"id": "a", "type": "agent"}]                 # no goal: graph invalid
AMENDED = [{"id": "a", "type": "agent"}, {"id": "b", "type": "agent"}]
# A filtered spawn env (built here, never a copy of os.environ): the runner
# gets no ambient seat pins, and the shelf-isolation count of env-inheriting
# door spawns stays put.
RUN_ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(HOME),
           "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
           "HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
           "WORKFLOW_CHILD_MANAGED": "0", "WORKFLOW_SPAWN_SPACING_S": "0"}

# ---------------- 1 — the late second runner stays quiet -------------------
r = mkrun("broken-once", BROKEN)
rc1, out1, n1 = boot("broken-once")
verdict = json.loads((r / "runner_exit.json").read_text())
check("1a the first boot reports the broken graph once and records the verdict",
      rc1 == 0 and n1 == 1 and "graph invalid" in out1
      and verdict.get("reason") == "crashed: graph invalid",
      (rc1, n1, out1[-300:], verdict))
rc2, out2, n2 = boot("broken-once")
verdict2 = json.loads((r / "runner_exit.json").read_text())
check("1b a late second boot of the same broken graph prints no second "
      "WORKFLOW_FAILED line (exits the same way)",
      rc2 == 0 and n2 == 0 and "WORKFLOW_FAILED" not in out2,
      (rc2, n2, out2[-400:]))
check("1c the durable verdict is unchanged (same reason and detail)",
      verdict2.get("reason") == verdict.get("reason")
      and verdict2.get("detail") == verdict.get("detail")
      and verdict2.get("graph_fingerprint") == verdict.get("graph_fingerprint"),
      json.dumps([verdict, verdict2])[:400])

# ---------------- 2 — new information still prints -------------------------
r2 = mkrun("broken-amended", BROKEN)
_, _, a1 = boot("broken-amended")
(r2 / "graph.json").write_text(json.dumps({"name": "broken-amended", "nodes": AMENDED}))
_, out3, a2 = boot("broken-amended")
check("2a the same first error on an amended graph prints again (another fingerprint)",
      a1 == 1 and a2 == 1 and "WORKFLOW_FAILED" in out3,
      (a1, a2, out3[-300:]))

# ---------------- 3 — the race, N times -----------------------------------
one_line = 0
single_verdict = 0
RACES = 4
for i in range(RACES):
    rid = f"broken-race-{i}"
    rr = mkrun(rid, BROKEN)
    env = dict(RUN_ENV)
    ps = [subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rid],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True) for _ in range(2)]
    outs = []
    for p in ps:
        so, se = p.communicate(timeout=120)
        outs.append((so or "") + (se or ""))
    lines = sum(1 for o in outs for ln in o.splitlines()
                if ln.strip().startswith("WORKFLOW_FAILED"))
    if lines == 1:
        one_line += 1
    ve = json.loads((rr / "runner_exit.json").read_text())
    if ve.get("reason") == "crashed: graph invalid":
        single_verdict += 1
check(f"3a two runners started together on a broken graph print ONE line "
      f"({RACES}/{RACES} races)",
      one_line == RACES, f"{one_line}/{RACES}")
check(f"3b every race leaves one graph-invalid runner_exit verdict",
      single_verdict == RACES, f"{single_verdict}/{RACES}")

print(f"TOTAL {total - fails} PASS {fails} FAIL")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
