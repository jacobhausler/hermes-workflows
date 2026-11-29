#!/usr/bin/env python3
"""issue #427 (reporter marcobox): `toolsets: []` on an agent node omitted -t
and silently BROADENED the child to the seat's full default toolsets — the
exact opposite of the author's declared minimisation.

Disposition (unchanged): the core cannot express zero toolsets at -t
(hermes_cli/oneshot.py _normalize_toolsets collapses an empty value to "use
config defaults"), so the honored branch of the issue's expectation is
impossible and the REFUSED branch stands: validate_graph_errors (the door)
REJECTS a declared-EMPTY selection at graph load, naming node+key+value and
offering the author's real options. SLIM-30 WP-10 retired the runner's -t
argv face entirely (the pair died at the frozen-route strip before Popen),
so the door net is the whole contract now.
"""
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))

fails = 0
total = 0
def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

# ---- the door REFUSES every declared-empty spelling, naming ----
# ---- node+key+value and offering the real escape (a name, or "none").     ----
dhome = BUILD / "home_e427"
shutil.rmtree(dhome, ignore_errors=True)
dhome.mkdir(parents=True)
os.environ["HERMES_HOME"] = str(dhome)
os.environ["WF_RUNS_ROOT"] = str(dhome / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(BUILD / "fake")
dspec = importlib.util.spec_from_file_location("e427_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(dspec)
dspec.loader.exec_module(door)
import wf_test_isolation
wf_test_isolation.install(door)

def run_err(graph):
    e = door._validation_error(dict(graph, name="e427"))
    return (e or {}).get("error", ""), json.dumps(e or {})

for bad in ([], "", "   ", ",", " ,, "):
    err, blob = run_err({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                    "toolsets": bad}]})
    ok = ("error" in blob and "toolsets" in blob and '"a"' in blob
          and "EMPTY" in blob and "BROADENS" in blob and "opt out" in blob)
    check(f"(1) door REFUSES toolsets={bad!r} naming node+key+value", ok, err[:200])

for good in (["terminal"], "terminal", ["web", "files"], "none", "all",
             ["none"], "file,mcp__x"):
    err, blob = run_err({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                    "toolsets": good}]})
    check(f"(1) door ACCEPTS toolsets={good!r} (honored shapes intact)",
          "error" not in blob, err[:200])
print(f"ALL PASS ({total})" if not fails else f"{fails} FAILURE(S)")
sys.exit(0 if not fails else 1)
