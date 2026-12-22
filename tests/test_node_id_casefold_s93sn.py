#!/usr/bin/env python3
"""est-s93sn: node ids compare with case folded at every door and runner boot.

A case-ignoring filesystem (the default APFS) treats `nodes/Build.json` and
`nodes/build.json` as one file, so two node ids that differ only in case share
one record path and one overwrites the other. The same one-path fault reaches
the fan-item rule (`nodes/x.0.json` is both node `x.0` and item 0 of node `X`)
and the gate-face rule (`gates/A.Held.json` beside gate `A`).

Acceptance pinned here for BOTH shapes:
  - validate, submit, amend and runner boot refuse the graph;
  - the refusal names both ids;
  - ids that are not equal with case folded stay legal (teeth).
Each check is RED at origin/main 5f0a2572 (the case-only duplicate and the
folded fan stem validate clean there) and GREEN at the fix head.
"""
import atexit
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = Path(tempfile.mkdtemp(prefix="wf-s93sn-"))
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)
atexit.register(lambda: shutil.rmtree(HOME, ignore_errors=True))
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WORKFLOW_DOOR"] = "off"
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()

specd = importlib.util.spec_from_file_location("hw_s93sn_door", BUILD / "__init__.py")
door = importlib.util.module_from_spec(specd)
specd.loader.exec_module(door)
import wf_test_isolation as _iso  # noqa: E402

_iso.install(door)
door._respawn_runner = lambda r: None
door._route_liveness_ping = lambda routes: []

FAKE = str(BUILD / "tests" / "fake")
(HOME / "config.yaml").write_text("model:\n  default: seat-default\n")
# Explicit env: the launch is a fresh top-level family (no ambient caller
# identity), and this file is not a counted os.environ inheritor.
ENV = {
    "HOME": str(HOME),
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
    "HERMES_HOME": str(HOME),
    "WF_RUNS_ROOT": str(RUNS),
    "HERMES_WF_HERMES_BIN": FAKE,
    "WORKFLOW_DOOR": "off",
    "FAKE_LOG": str(HOME / "fake.log"),
}

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label
          + (f"  -- {detail}" if detail and not cond else ""), flush=True)
    fails += 0 if cond else 1


def call(**args):
    return json.loads(door.handle(args))


def mk(rid, nodes):
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": FAKE, "concurrency": 2, "node_timeout": 30,
         "retry_backoff": [0.05, 0.05]}))
    return r


def boot(rid, timeout=90):
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                       env=ENV, capture_output=True, text=True, timeout=timeout)
    return p.stdout.strip()


CASES = [
    ("ids differ only in case",
     [{"id": "Build", "type": "agent", "goal": "GOAL-S93 Build"},
      {"id": "build", "type": "agent", "goal": "GOAL-S93 build"}],
     None, "nodes", ("'Build'", "'build'", "differ only in case")),
    ("x.0 beside fan X",
     [{"id": "X", "type": "agent", "goal": "GOAL-S93 fan",
       "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
      {"id": "x.0", "type": "agent", "goal": "GOAL-S93 lower"}],
     "x.0", "id", ("'X'", "'x.0'", "fan item 0", "nodes/x.0.json")),
    ("Y.0 beside fan y",
     [{"id": "y", "type": "agent", "goal": "GOAL-S93 fan",
       "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
      {"id": "Y.0", "type": "agent", "goal": "GOAL-S93 upper"}],
     "Y.0", "id", ("'y'", "'Y.0'", "fan item 0", "nodes/Y.0.json")),
]

for n, (label, nodes, want_node, want_field, want_tokens) in enumerate(CASES):
    key = f"s93-{n}"
    graph = {"name": key, "nodes": nodes}

    # ---- validate (validator + door) ----
    rows = wfcommon.validate_graph_errors(nodes)
    hit = [e for e in rows if e.get("field") == want_field]
    check(f"{label}: validate_graph_errors refuses with one row on "
          f"{want_node!r}/{want_field} naming both ids",
          len(rows) == 1 and len(hit) == 1 and hit[0].get("node") == want_node
          and all(t in hit[0].get("msg", "") for t in want_tokens),
          json.dumps(rows))
    v = call(action="validate", graph=graph)
    check(f"{label}: VALIDATE door refuses and names both ids",
          v.get("ok") is False
          and [(e.get("node"), e.get("field")) for e in v.get("errors", [])]
              == [(want_node, want_field)]
          and all(t in json.dumps(v) for t in want_tokens),
          json.dumps(v)[:500])

    # ---- submit ----
    sub = call(action="submit", graph=graph,
               why_not_library="est-s93sn refusal pin; checked library entries for a "
                               "case-folded duplicate-id graph and found none; minimal graph needed")
    check(f"{label}: SUBMIT door refuses graph_invalid and names both ids",
          sub.get("error_class") == "graph_invalid"
          and "submitted" not in sub
          and all(t in json.dumps(sub) for t in want_tokens),
          json.dumps(sub)[:500])

    # ---- amend ----
    ar = mk(f"{key}-amend", [{"id": "base", "type": "echo", "output": {"k": 1}}])
    before = (ar / "graph.json").read_text()
    am = call(action="amend", run_id=f"{key}-amend", graph=graph)
    check(f"{label}: AMEND door refuses graph_invalid, graph.json untouched, "
          f"names both ids",
          am.get("error_class") == "graph_invalid"
          and (ar / "graph.json").read_text() == before
          and all(t in json.dumps(am) for t in want_tokens),
          json.dumps(am)[:500])

    # ---- runner boot ----
    br = mk(f"{key}-boot", nodes)
    bout = boot(f"{key}-boot")
    bex = (json.loads((br / "runner_exit.json").read_text())
           if (br / "runner_exit.json").exists() else {})
    check(f"{label}: RUNNER BOOT refuses on a disk graph: graph invalid, both "
          f"ids named, zero node records",
          "WORKFLOW_FAILED" in bout and "graph invalid" in bout
          and all(t in bout for t in want_tokens)
          and bex.get("reason") == "crashed: graph invalid"
          and not list((br / "nodes").glob("*.json")),
          (bout[-300:], bex))

# ---- teeth: unequal folded ids and unrelated dotted ids stay legal ----
ok_a = [{"id": "Build", "type": "agent", "goal": "GOAL-S93 Build"},
        {"id": "rebuild", "type": "agent", "goal": "GOAL-S93 rebuild"}]
check("teeth: Build beside rebuild validates clean", wfcommon.validate_graph_errors(ok_a) == [],
      json.dumps(wfcommon.validate_graph_errors(ok_a)))
ok_b = [{"id": "X", "type": "agent", "goal": "GOAL-S93 fan",
         "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
        {"id": "y.0", "type": "agent", "goal": "GOAL-S93 other"}]
check("teeth: y.0 beside fan X validates clean (stem differs)",
      wfcommon.validate_graph_errors(ok_b) == [],
      json.dumps(wfcommon.validate_graph_errors(ok_b)))
ok_c = [{"id": "X", "type": "agent", "goal": "GOAL-S93 fan",
         "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
        {"id": "x.other", "type": "agent", "goal": "GOAL-S93 dotted"}]
check("teeth: dotted x.other beside fan X validates clean (not decimal item)",
      wfcommon.validate_graph_errors(ok_c) == [],
      json.dumps(wfcommon.validate_graph_errors(ok_c)))

# ---- gate-face rule still folds case through the same helper ----
gates = [{"id": "A", "type": "gate", "question": "A?", "options": ["go"]},
         {"id": "A.Held", "type": "gate", "question": "A.Held?", "options": ["go"]}]
grows = wfcommon.validate_graph_errors(gates)
check("gate face A.Held beside gate A still refused naming both files",
      len(grows) == 1 and grows[0].get("field") == "id"
      and "'A'" in grows[0].get("msg", "")
      and "gates/A.Held.json" in grows[0].get("msg", "")
      and "gates/A.held.json" in grows[0].get("msg", ""),
      json.dumps(grows))

print("OVERALL", "PASS" if not fails else f"FAIL {fails}")
sys.exit(0 if not fails else 1)
