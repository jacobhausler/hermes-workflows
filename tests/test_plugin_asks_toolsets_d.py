#!/usr/bin/env python3
"""spool key c258f0730346b426 (from est-2ek.1.142): the `toolsets` node field
passes the validator but a hostile shape crashes the runner at spawn with a
TypeError (the reported death: toolsets:["terminal"] -> PathLike TypeError).

Root cause: the field was accepted by the closed-set validator (toolsets in
AGENT_KEYS) with no SHAPE check, so anything non-List[str] survived validation
and detonated at spawn.

Disposition: HONOR (trivially). The door and the runner's load-time net reject
a non-list-of-strings toolsets at VALIDATE with a message naming the node, the
key, and the offending value — never a spawn-time TypeError. SLIM-30 WP-10
retired the runner's -t argv face (the pair died at the frozen-route strip
before Popen), so spawn is plain chat plumbing for any declared selection and
the door net is the whole enforcement.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

# ---- (1) GREEN: the door REFUSES those shapes at validation, naming the key ----
dhome = BUILD / "home_166d"
shutil.rmtree(dhome, ignore_errors=True)
dhome.mkdir(parents=True)
os.environ["HERMES_HOME"] = str(dhome)
os.environ["WF_RUNS_ROOT"] = str(dhome / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(BUILD / "fake")
dspec = importlib.util.spec_from_file_location("asksD_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(dspec)
dspec.loader.exec_module(door)
import wf_test_isolation
wf_test_isolation.install(door)

def run_err(graph):
    e = door._validation_error(dict(graph, name="asksD"))
    return (e or {}).get("error", ""), json.dumps(e or {})

for shape in ([{"a": 1}], [123], {"web": "x"}, 5, [["terminal"]]):
    err, blob = run_err({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                    "toolsets": shape}]})
    check(f"(1) door rejects toolsets={shape!r} naming node+key",
          "error" in blob and "toolsets" in blob and "a" in blob, err[:160])

for good in (["terminal"], "terminal", ["web", "files"]):
    err, blob = run_err({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                    "toolsets": good}]})
    check(f"(1) door ACCEPTS toolsets={good!r} (shape honored)", "error" not in blob,
          err[:160])

# issue #427: `[]` was BLESSED as honored here pre-#427; an empty selection
# cannot be carried at -t (empty collapses to config defaults, omission
# broadens), so the door now REFUSES it at graph load. See test file
# tests/test_toolsets_empty_427.py for the full contract.
err, blob = run_err({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                "toolsets": []}]})
check("(2) door REFUSES toolsets=[] (issue #427: empty selection broadens)",
      "error" in blob and "EMPTY" in blob and '"a"' in blob, err[:200])

# ---- (3) honored end-to-end: toolsets:["terminal"] spawns as plain chat ----
# ---- plumbing — the -t pair is never BUILT (WP-10 retired the argv face), ----
# ---- the spawn does not crash, the node commits done. ----
HOME = BUILD / "home_ts166"
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS = HOME / "workflows"
RUNS.mkdir()
env = dict(os.environ, HERMES_HOME=str(HOME), FAKE_LOG=str(BUILD / "fake_ts166.log"),
           WF_RUNS_ROOT=str(RUNS))

r = RUNS / "asksD-honor"
if r.exists():
    shutil.rmtree(r)
(r / "nodes").mkdir(parents=True)
(r / "gates").mkdir()
(r / "graph.json").write_text(json.dumps(
    {"name": "asksD-honor", "nodes": [{"id": "a", "type": "agent",
                                       "goal": "GO asksD-honor",
                                       "toolsets": ["terminal"]}]}))
(r / "run.json").write_text(json.dumps({"hermes_bin": str(BUILD / "fake"),
                                        "node_timeout": 60}))
argv_log = BUILD / "argv_ts166.log"
argv_log.unlink(missing_ok=True)
p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", "asksD-honor"],
                   env=dict(env, FAKE_ARGV_LOG=str(argv_log)),
                   capture_output=True, text=True, timeout=120)
rec = json.loads((r / "nodes" / "a.json").read_text())
line = argv_log.read_text().splitlines()[0] if argv_log.exists() else ""
# WP-10 truth: the runner no longer builds a -t pair at all (it died at the
# frozen-route strip before Popen), so the honored selection is inert argv-wise
# and no strip event is owed for it.
check("(3) honored: child spawns (chat plumbing, no crash) — no -t pair on argv",
      "-t" not in line.split() and "terminal" not in line and "chat --query-file" in line,
      line[:200])
check("(3) node commits done (no PathLike/TypeError death)",
      rec.get("status") == "done",
      json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")})[:300])

print("FAILURES:", fails)
sys.exit(1 if fails else 0)
